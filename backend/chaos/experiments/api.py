import asyncio, base64, hashlib, io, json, uuid, zipfile, os, re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlencode
from fastapi import APIRouter, HTTPException, Request
from .models import Project, Target, Experiment, MAX_PROJECT
from . import store
from .broker import TARGETS, Broker, resolve_target
from .runtime import Workspace, command

router = APIRouter(prefix="/api/experiments", tags=["Executable experiments"])
TASKS = {}
GATE = asyncio.Semaphore(1)


def now():
    return datetime.now(timezone.utc).isoformat()


def get(kind, id):
    try:
        return store.read(kind, id)
    except KeyError:
        raise HTTPException(404, "Not found")


@router.get("/capabilities")
def capabilities():
    return {
        "modes": [
            {
                "name": "Architecture model",
                "status": "available",
                "scope": "Synthetic capacity, costs and fault propagation; no code execution.",
            },
            {
                "name": "Local handler execution",
                "status": "available",
                "scope": "Python 3.12 and Node 22; HTTP API payload v2 adapter; imported files and optional isolated dependency preparation.",
            },
            {
                "name": "Connected backend",
                "status": "available",
                "scope": "Explicit named HTTP endpoints through the faultline_backend adapter; bounded requests and scoped credentials.",
            },
            {
                "name": "Native cloud staging",
                "status": "not connected",
                "scope": "IAM, provider scaling, cold starts, managed failover and real billing require provider-side validation.",
            },
        ],
        "limits": {
            "project_bytes": MAX_PROJECT,
            "files": 200,
            "calls_per_invocation": 20,
            "invocations_per_run": 15,
        },
        "runner": "Local Docker. No hosted or distributed runner is configured.",
    }


@router.post("/projects", status_code=201)
def create_project(body: Project):
    return store.write(
        "projects",
        {**body.model_dump(), "revision": body.revision(), "updated_at": now()},
    )


@router.put("/projects/{id}")
def update_project(id: str, body: Project):
    get("projects", id)
    return store.write(
        "projects",
        {**body.model_dump(), "revision": body.revision(), "updated_at": now()},
        id,
    )


@router.get("/projects")
def projects():
    return [
        {
            k: p[k]
            for k in ("id", "name", "runtime", "handler", "revision", "updated_at")
        }
        for p in store.listing("projects")
    ]


@router.get("/projects/{id}")
def project(id: str):
    return get("projects", id)


def unpack_zip(raw):
    files = {}
    skipped = []
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = [i for i in archive.infolist() if not i.is_dir()]
        if len(entries) > 2000 or sum(i.file_size for i in entries) > 10_000_000:
            raise ValueError("Archive expands beyond the 10 MB inspection limit")
        # Strip a single enclosing repository directory, preserving relative project paths.
        root = (
            entries[0].filename.split("/")[0] + "/"
            if entries and "/" in entries[0].filename
            else ""
        )
        if not all(i.filename.startswith(root) for i in entries):
            root = ""
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in entry.filename
                or "\x00" in entry.filename
            ):
                raise ValueError("Unsafe archive path")
            name = entry.filename[len(root) :]
            if (entry.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Symbolic links are not supported")
            if any(
                p in {".git", ".venv", "node_modules", "__pycache__"}
                or p.startswith(".env")
                for p in name.split("/")
            ):
                skipped.append(name)
                continue
            if entry.file_size > MAX_PROJECT:
                raise ValueError("A file exceeds 2 MB")
            try:
                content = archive.read(entry).decode("utf-8")
            except UnicodeDecodeError:
                skipped.append(name)
                continue
            if name in files:
                raise ValueError("Duplicate archive path")
            files[name] = content
    return files, skipped


@router.post("/import/zip")
async def import_zip(request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 5_000_000:
            raise HTTPException(413, "ZIP must be below 5 MB")
    try:
        files, skipped = unpack_zip(raw)
        config = json.loads(files.get("faultline.json", "{}"))
        runtime = config.get("runtime", "node" if "package.json" in files else "python")
        handler = config.get(
            "handler", "index.handler" if runtime == "node" else "app.handler"
        )
        body = Project(
            name=config.get("name", "Imported project"),
            runtime=runtime,
            handler=handler,
            files=files,
        )
        return {"project": create_project(body), "skipped": skipped}
    except (ValueError, zipfile.BadZipFile, KeyError, RuntimeError) as exc:
        raise HTTPException(422, str(exc))


@router.post("/import/openapi")
async def import_openapi(request: Request):
    raw = await request.body()
    if len(raw) > MAX_PROJECT:
        raise HTTPException(413, "OpenAPI JSON must be below 2 MB")
    try:
        spec = json.loads(raw)
    except ValueError:
        raise HTTPException(422, "Upload OpenAPI JSON")
    if not isinstance(spec, dict) or not isinstance(spec.get("paths"), dict):
        raise HTTPException(422, "Missing OpenAPI paths")
    routes = []
    for path, methods in list(spec["paths"].items())[:100]:
        if not isinstance(methods, dict):
            continue
        for method, op in methods.items():
            if method.upper() not in {
                "GET",
                "POST",
                "PUT",
                "PATCH",
                "DELETE",
            } or not isinstance(op, dict):
                continue
            try:
                content = (
                    op.get("requestBody", {})
                    .get("content", {})
                    .get("application/json", {})
                )
                if not isinstance(content, dict):
                    raise ValueError()
            except (AttributeError, ValueError):
                raise HTTPException(422, "Malformed OpenAPI requestBody")
            routes.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "summary": op.get("summary", ""),
                    "body": content.get(
                        "example", content.get("schema", {}).get("example")
                    ),
                }
            )
    return {
        "routes": routes,
        "note": "Routes and inline JSON examples imported. Authorizers, remote references and infrastructure are not inferred.",
    }


@router.post("/targets", status_code=201)
async def create_target(body: Target):
    try:
        await resolve_target(body)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc))
    id = uuid.uuid4().hex
    TARGETS[id] = body
    return {
        "id": id,
        "name": body.name,
        "url": body.url,
        "method": body.method,
        "note": "Credential lives only in this API process; reconnect after restart.",
    }


@router.get("/targets")
def targets():
    return [
        {"id": id, **t.model_dump(exclude={"bearer_token"})}
        for id, t in TARGETS.items()
    ]


@router.delete("/targets/{id}")
def delete_target(id: str):
    TARGETS.pop(id, None)
    return {"removed": True}


def event_for(spec, request_id):
    headers = {k.lower(): v for k, v in spec.headers.items()}
    return {
        "version": "2.0",
        "routeKey": f"{spec.method} {spec.path}",
        "rawPath": spec.path,
        "rawQueryString": urlencode(spec.query),
        "headers": headers,
        "queryStringParameters": spec.query or None,
        "requestContext": {
            "requestId": request_id,
            "routeKey": f"{spec.method} {spec.path}",
            "stage": "$default",
            "http": {
                "method": spec.method,
                "path": spec.path,
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "Faultline local runner",
            },
        },
        "body": None
        if spec.body is None
        else spec.body
        if isinstance(spec.body, str)
        else json.dumps(spec.body),
        "isBase64Encoded": False,
    }


def normalize(output):
    if isinstance(output, dict) and "statusCode" in output:
        status = output["statusCode"]
        body = output.get("body", "")
        if type(status) != int or not 100 <= status <= 599 or not isinstance(body, str):
            raise ValueError(
                "Gateway response needs an integer statusCode and string body"
            )
        if output.get("isBase64Encoded"):
            body = base64.b64decode(body, validate=True).decode()
        try:
            parsed = json.loads(body)
        except ValueError:
            parsed = None
        return {
            "status": status,
            "body": body,
            "json": parsed,
            "headers": output.get("headers", {}),
        }
    return {
        "status": 200,
        "body": json.dumps(output),
        "json": output,
        "headers": {"content-type": "application/json"},
    }


def check(row, exp):
    checks = [
        {"name": "Handler completed", "passed": not row.get("error")},
        {
            "name": f"HTTP {exp.expected_status}",
            "passed": row.get("response", {}).get("status") == exp.expected_status,
        },
        {
            "name": f"≤ {exp.max_latency_ms} ms",
            "passed": row.get("elapsed_ms", 1e9) <= exp.max_latency_ms,
        },
    ]
    if exp.expected_json_path:
        value = row.get("response", {}).get("json")
        try:
            for part in exp.expected_json_path.split("."):
                value = value[int(part)] if isinstance(value, list) else value[part]
            ok = value == exp.expected_json_value
        except (KeyError, IndexError, TypeError, ValueError):
            ok = False
        checks.append({"name": f"JSON {exp.expected_json_path} matches", "passed": ok})
    return checks


def explanations(row):
    findings = []
    for call in row.get("calls", []):
        if call.get("injected"):
            findings.append(
                {
                    "kind": "fault applied",
                    "message": f"{call['target']} call #{call['index']}: {call['fault']}",
                    "source": call.get("source"),
                }
            )
    if row.get("error"):
        findings.append(
            {
                "kind": "handler failure",
                "message": row["error"],
                "stack": row.get("stack"),
            }
        )
    elif row.get("response", {}).get("status", 200) >= 500:
        findings.append(
            {
                "kind": "application response",
                "message": "The handler returned a server-error response. Inspect the dependency spans and handler source; infrastructure failure has not been inferred.",
            }
        )
    if len(row.get("calls", [])) > 1:
        findings.append(
            {
                "kind": "observed calls",
                "message": f"This invocation made {len(row['calls'])} brokered dependency calls. Compare their source locations to distinguish retries from intended work.",
            }
        )
    return findings


async def execute(id, exp, project_data):
    record = get("runs", id)
    workspace = None
    try:
        async with GATE:
            record["status"] = "preparing"
            store.write("runs", record, id)
            project = Project(**project_data)
            workspace = Workspace(project)
            record["workspace_id"] = workspace.id
            store.write("runs", record, id)
            await workspace.prepare()
            linked = {TARGETS[t].name: TARGETS[t] for t in exp.target_ids}
            semaphore = asyncio.Semaphore(exp.concurrency)
            for phase in ("baseline", "fault", "recovery"):
                record["status"] = phase
                store.write("runs", record, id)

                async def one(index):
                    async with semaphore:
                        request_id = uuid.uuid4().hex
                        broker = Broker(exp, linked, phase)
                        row = await workspace.invoke(
                            event_for(exp.request, request_id), broker, exp.timeout_ms
                        )
                        if row.get("elapsed_ms", 0) > exp.timeout_ms:
                            row["error"] = "Handler exceeded configured deadline"
                        if not row.get("error"):
                            try:
                                row["response"] = normalize(row.get("output"))
                            except (ValueError, TypeError) as exc:
                                row["error"] = str(exc)
                        row.update(
                            {
                                "phase": phase,
                                "index": index,
                                "request_id": request_id,
                                "recorded_at": now(),
                            }
                        )
                        row["checks"] = check(row, exp)
                        row["passed"] = all(c["passed"] for c in row["checks"])
                        row["explanations"] = explanations(row)
                        return row

                rows = await asyncio.gather(
                    *(one(i + 1) for i in range(exp.requests_per_phase))
                )
                record["invocations"].extend(rows)
                store.write("runs", record, id)
            rows = record["invocations"]
            record["passed"] = all(r["passed"] for r in rows)
            record["summary"] = {
                "invocations": len(rows),
                "passed": sum(r["passed"] for r in rows),
                "backend_calls": sum(len(r["calls"]) for r in rows),
                "max_ms": max(r["elapsed_ms"] for r in rows),
            }
            record["status"] = "complete"
            record["completed_at"] = now()
    except asyncio.CancelledError:
        record["status"] = "cancelled"
        record["error"] = "Stopped by user"
        raise
    except Exception as exc:
        record["status"] = "failed"
        record["error"] = str(exc)
    finally:
        if workspace:
            await asyncio.shield(workspace.close())
        store.write("runs", record, id)
        TASKS.pop(id, None)


@router.post("/runs", status_code=202)
async def create_run(body: Experiment):
    project_data = get("projects", body.project_id)
    if len(TASKS) >= 3:
        raise HTTPException(
            429, "Runner queue is full; stop or finish an experiment first"
        )
    if body.mode == "connected" and not body.target_ids:
        raise HTTPException(422, "Connect an authorized backend endpoint first")
    if any(id not in TARGETS for id in body.target_ids):
        raise HTTPException(422, "Backend connection expired; reconnect")
    names = [TARGETS[id].name for id in body.target_ids]
    if len(names) != len(set(names)):
        raise HTTPException(422, "Backend names must be unique")
    if body.fault.kind != "none" and body.fault.target not in (
        names if body.mode == "connected" else ["inventory"]
    ):
        raise HTTPException(422, "Fault target must be an attached backend name")
    config = body.model_dump()
    comparison = {k: v for k, v in config.items() if k != "project_id"}
    record = store.write(
        "runs",
        {
            "status": "queued",
            "owner_pid": os.getpid(),
            "created_at": now(),
            "project": project_data,
            "experiment": config,
            "comparison_key": hashlib.sha256(
                json.dumps(comparison, sort_keys=True).encode()
            ).hexdigest(),
            "invocations": [],
            "scope": "Real local handler execution; gateway contract adapted. Backend faults are broker-injected; no cloud resources are modified.",
        },
    )
    TASKS[record["id"]] = asyncio.create_task(execute(record["id"], body, project_data))
    return {"id": record["id"], "status": record["status"]}


@router.get("/runs")
def runs():
    return [
        {
            "id": r["id"],
            "status": r["status"],
            "created_at": r["created_at"],
            "project_name": r["project"]["name"],
            "revision": r["project"]["revision"],
            "summary": r.get("summary"),
            "passed": r.get("passed"),
        }
        for r in store.listing("runs")
    ]


@router.get("/runs/{id}")
def run(id: str):
    return get("runs", id)


@router.post("/runs/{id}/stop")
async def stop(id: str):
    task = TASKS.get(id)
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        TASKS.pop(id, None)
        record = get("runs", id)
        if record["status"] not in {"complete", "failed", "cancelled"}:
            record["status"] = "cancelled"
            store.write("runs", record, id)
    return get("runs", id)


@router.get("/compare/{before}/{after}")
def compare(before: str, after: str):
    a, b = get("runs", before), get("runs", after)
    if a["status"] != "complete" or b["status"] != "complete":
        raise HTTPException(409, "Both experiments must be complete")
    if a["comparison_key"] != b["comparison_key"]:
        raise HTTPException(
            422,
            "Workload, targets, faults and assertions must match for a controlled comparison",
        )
    return {
        "before": {
            "id": before,
            "revision": a["project"]["revision"],
            "summary": a["summary"],
        },
        "after": {
            "id": after,
            "revision": b["project"]["revision"],
            "summary": b["summary"],
        },
        "delta_passed": b["summary"]["passed"] - a["summary"]["passed"],
        "delta_max_ms": round(b["summary"]["max_ms"] - a["summary"]["max_ms"], 2),
        "note": "Same configured experiment; local timing is variable. A passing check proves only its stated assertion.",
    }


@router.get("/presets/{runtime}")
def preset(runtime: str):
    if runtime not in {"python", "node"}:
        raise HTTPException(404, "Preset not found")
    root = Path(__file__).resolve().parents[3] / "examples" / "handler-studio" / runtime
    files = {p.name: p.read_text() for p in root.iterdir() if p.is_file()}
    config = json.loads(files["faultline.json"])
    return {**config, "files": files, "install_dependencies": False}


async def recover_interrupted():
    """Retire runs left by an exited local process; never stop another live runner."""
    for record in store.listing("runs"):
        if record["status"] in {"complete", "failed", "cancelled", "interrupted"}:
            continue
        owner = record.get("owner_pid")
        if owner:
            try:
                os.kill(owner, 0)
                continue
            except ProcessLookupError:
                pass
            except PermissionError:
                continue
        record["status"] = "interrupted"
        record["error"] = "The local runner exited before completing this experiment."
        wid = record.get("workspace_id", "")
        if re.fullmatch(r"faultline-exec-[0-9a-f]{12}", wid):
            try:
                names = await command(
                    "docker",
                    "ps",
                    "-a",
                    "--filter",
                    "name=" + wid,
                    "--format",
                    "{{.Names}}",
                    timeout=5,
                )
                for name in names.splitlines():
                    if name.startswith(wid + "-"):
                        await command("docker", "rm", "-f", name, timeout=5)
                await command("docker", "volume", "rm", "-f", wid + "-files", timeout=5)
            except Exception as exc:
                record["cleanup_note"] = "Cleanup could not finish: " + str(exc)
        store.write("runs", record, record["id"])
