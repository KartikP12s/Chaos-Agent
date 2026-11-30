"""Outbound-polling customer connector. Endpoints and credentials stay in this process.

python -m chaos.connected.connector enroll --config ... --credentials ...
python -m chaos.connected.connector run --config ... --credentials ...
"""

import argparse
import asyncio
import json
import os
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from .models import Plan, Registration, Evidence, Sample, Workload
from .store import now
from ..experiments.broker import outbound
from ..experiments.models import Target


def target(binding, path=None, method=None):
    url = binding["url"] if path is None else binding["url"].rstrip("/") + path
    return Target(
        name="connected",
        url=url,
        method=method or binding.get("method", "GET"),
        allow_private=binding.get("allow_private", False),
        authorized=True,
        bearer_token=os.getenv(binding.get("token_env", "FAULTLINE_UNUSED_TOKEN"), "")
        if binding.get("token_env")
        else "",
    )


async def hook(config, method, path, body=None):
    response = await outbound(target(config["hook"], path, method), method, body, 5)
    if response["status"] >= 300:
        raise RuntimeError(f"Application adapter returned HTTP {response['status']}")
    return response["json"]


def pick(data, path):
    for segment in path.split("."):
        data = data[int(segment)] if isinstance(data, list) else data[segment]
    if not isinstance(data, (str, int, float, bool, type(None))):
        raise ValueError("Only scalar assertions are exported")
    if isinstance(data, str) and len(data) > 300:
        raise ValueError("Assertion value exceeds export limit")
    return data


async def execute(job, config, cancel=None, on_progress=None, persist_native=None):
    plan = Plan(**job["plan"])
    run_id = job["id"]
    started = time.perf_counter()
    events = []
    samples = []
    spans = []
    cleanup = "not-needed"
    error = None
    stopped = False
    revision = "unreported"
    opened = False
    native = None

    async def check_stop():
        if time.perf_counter() - started > 540:
            raise TimeoutError("Experiment deadline reached")
        if cancel and await cancel():
            raise asyncio.CancelledError()

    async def set_phase(phase):
        if opened:
            await hook(config, "PUT", f"/sessions/{run_id}/phase", {"phase": phase})
        events.append(
            {
                "phase": phase,
                "timestamp": now(),
                "message": f"{phase.capitalize()} phase started",
            }
        )

    try:
        bindings = config["workloads"]
        binding = bindings.get(plan.workload)
        registration = Registration(**config["registration"])
        from .api import validate

        env = {**registration.model_dump(), "stop_latch": False}
        validate(
            plan, env
        )  # Enforce customer-owned policy again; server cannot grant new capabilities.
        if not binding:
            raise ValueError("Workload binding absent from connector config")
        workload = next(w for w in registration.workloads if w.id == plan.workload)
        if job.get("workload") and Workload(**job["workload"]) != workload:
            raise ValueError("Local workload contract changed since enrollment")
        if (
            binding.get("method", "GET") != workload.method
            or urlsplit(binding["url"]).path != workload.path
        ):
            raise ValueError("Workload URL/method differs from registered contract")
        if registration.inventory.environment == "production" and not config.get(
            "allow_production", False
        ):
            raise ValueError("Local connector does not authorize production")
        if plan.adapter == "application-hook":
            hello = await hook(
                config,
                "POST",
                "/sessions",
                {"run_id": run_id, "plan": plan.model_dump()},
            )
            opened = True
            cleanup = "unknown"
            revision = hello["revision"]
            if workload.revision != "unreported" and revision != workload.revision:
                raise ValueError(
                    "Deployed source revision differs from the registered workload"
                )
        else:
            if os.getenv("FAULTLINE_ENABLE_AWS_EXECUTION") != "1":
                raise ValueError(
                    "AWS execution is disabled. Use local adapters; explicitly enable AWS only after reviewing costs and resource scope."
                )
            from .native import FISAdapter

            native = FISAdapter(config, plan, persist_native)
            if registration.inventory.environment == "production" and (
                not native.config.get("expected_account_id")
                or not native.config.get("allowed_alarm_arns")
            ):
                raise ValueError(
                    "Production FIS requires an expected AWS account and explicit stop alarm allowlist"
                )
            await native.preflight()
            cleanup = "unknown"
            revision = workload.revision
        for phase in ("baseline", "fault", "recovery"):
            await check_stop()
            if phase != "baseline":
                await set_phase(phase)
            else:
                events.append(
                    {
                        "phase": phase,
                        "timestamp": now(),
                        "message": "Baseline phase started",
                    }
                )
            if native and phase == "fault":
                await native.start(run_id)
            if native and phase == "recovery":
                await native.stop()
            failures = 0
            for index in range(plan.requests_per_phase):
                await check_stop()
                request_id = uuid.uuid4().hex
                t = time.perf_counter()
                status = None
                values = {}
                sample_error = None
                try:
                    if workload.steps:
                        from .journeys import run_journey

                        response = await run_journey(
                            workload,
                            binding,
                            run_id,
                            request_id,
                            plan.request_timeout_ms / 1000,
                            check_stop,
                            events,
                            phase,
                        )
                    else:
                        response = await outbound(
                            target(binding),
                            workload.method,
                            binding.get("body"),
                            plan.request_timeout_ms / 1000,
                            extra_headers={
                                "X-Faultline-Run": run_id,
                                "X-Faultline-Request": request_id,
                            },
                        )
                    status = response["status"]
                    if workload.steps and response.get("json", {}).get("failed_step"):
                        sample_error = "Journey step acceptance failed"
                    for assertion in plan.assertions:
                        if assertion.phase in {"all", phase}:
                            try:
                                if assertion.equals_path:
                                    values[assertion.equals_path] = pick(
                                        response["json"], assertion.equals_path
                                    )
                                values[assertion.path] = pick(
                                    response["json"], assertion.path
                                )
                            except (KeyError, TypeError, IndexError, ValueError):
                                pass
                except (
                    httpx.HTTPError,
                    ValueError,
                    OSError,
                    KeyError,
                    TypeError,
                    IndexError,
                ):
                    sample_error = "Request failed or exceeded its configured deadline"
                sample = Sample(
                    phase=phase,
                    index=index,
                    service=workload.service,
                    timestamp=now(),
                    status=status,
                    elapsed_ms=round((time.perf_counter() - t) * 1000, 3),
                    error=sample_error,
                    values=values,
                    trace_id=request_id,
                )
                samples.append(sample)
                if on_progress:
                    observed = (
                        await hook(config, "GET", f"/sessions/{run_id}")
                        if opened
                        else {"spans": []}
                    )
                    await on_progress(
                        Evidence(
                            samples=samples,
                            spans=observed["spans"],
                            events=events,
                            cleanup="unknown",
                            observed_revision=revision,
                        )
                    )
                failed = (
                    sample_error
                    or status != plan.expected_status
                    or sample.elapsed_ms > plan.max_latency_ms
                    or any(
                        a.path not in values
                        or (a.equals_path is not None and a.equals_path not in values)
                        or values[a.path]
                        != (values.get(a.equals_path) if a.equals_path else a.equals)
                        for a in plan.assertions
                        if a.phase in {"all", phase}
                    )
                )
                failures += int(bool(failed))
                if failures >= plan.stop_after_failures:
                    stopped = True
                    events.append(
                        {
                            "phase": phase,
                            "timestamp": now(),
                            "message": "Stop threshold reached; fault removal requested",
                        }
                    )
                    break
                if plan.interval_ms:
                    await asyncio.sleep(plan.interval_ms / 1000)
            if phase == "baseline" and plan.baseline_required and failures:
                stopped = True
                events.append(
                    {
                        "phase": phase,
                        "timestamp": now(),
                        "message": "Baseline acceptance failed; fault was not activated",
                    }
                )
                break
            if stopped:
                break
        if native:
            events.extend(native.events)
    except asyncio.CancelledError:
        stopped = True
        events.append(
            {
                "phase": "cleanup",
                "timestamp": now(),
                "message": "Cancellation received; removing fault",
            }
        )
    except Exception as exc:
        # Do not export endpoint URLs, credentials or arbitrary backend response bodies.
        error = (
            str(exc)
            if isinstance(exc, (ValueError, RuntimeError, TimeoutError))
            else type(exc).__name__
        )
        error = error[:400]
    finally:
        if opened:
            try:
                closed = await asyncio.shield(
                    hook(config, "DELETE", f"/sessions/{run_id}")
                )
                observation = await asyncio.shield(
                    hook(config, "GET", f"/sessions/{run_id}")
                )
                spans = observation["spans"]
                cleanup = (
                    "confirmed"
                    if closed.get("closed") and not observation.get("active")
                    else "unknown"
                )
            except Exception:
                cleanup = "unknown"
        if native:
            try:
                await asyncio.shield(native.stop())
                cleanup = "confirmed"
            except Exception:
                cleanup = "unknown"
        events.append(
            {
                "phase": "cleanup",
                "timestamp": now(),
                "message": "Fault cleanup " + cleanup,
            }
        )
    return Evidence(
        samples=samples,
        spans=spans,
        events=events,
        cleanup=cleanup,
        stopped=stopped,
        error=error,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
        observed_revision=revision,
    )


def read_config(path):
    cfg = json.loads(Path(path).read_text())
    Registration(**cfg["registration"])
    for w in cfg["workloads"].values():
        parsed = urlsplit(w["url"])
        if parsed.query or parsed.fragment or parsed.username:
            raise ValueError(
                "Keep workload credentials/query data out of endpoint URLs"
            )
    return cfg


async def enroll(args, config):
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        r = await client.post(
            args.server.rstrip("/") + "/api/connected/environments",
            json=config["registration"],
            headers={
                "Authorization": "Bearer " + os.environ["FAULTLINE_WORKSPACE_TOKEN"]
            }
            if os.getenv("FAULTLINE_WORKSPACE_TOKEN")
            else {},
        )
        r.raise_for_status()
        value = r.json()
    saved = {
        "server": args.server.rstrip("/"),
        "environment_id": value["environment"]["id"],
        "token": value["connector_token"],
    }
    path = Path(args.credentials)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(saved, f)
    print(
        json.dumps(
            {
                "environment_id": saved["environment_id"],
                "credentials": str(path),
                "next": "Run the connector with the same config and credentials paths",
            }
        )
    )


async def serve(args, config):
    creds = json.loads(Path(args.credentials).read_text())
    base = creds["server"] + "/api/connected/agent/" + creds["environment_id"]
    headers = {"Authorization": "Bearer " + creds["token"]}
    if urlsplit(creds["server"]).scheme != "https" and urlsplit(
        creds["server"]
    ).hostname not in {"127.0.0.1", "localhost"}:
        raise ValueError("Use HTTPS or a loopback SSH tunnel for connector traffic")
    journal = Path(args.credentials + ".job.json")

    def save_journal(job):
        temp = journal.with_suffix(".tmp")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(job, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, journal)

    async with httpx.AsyncClient(
        timeout=15, headers=headers, trust_env=False
    ) as client:

        async def send_result(job, evidence):
            r = await client.post(
                base + "/runs/" + job["id"] + "/evidence",
                json={"lease": job["lease"], "evidence": evidence.model_dump()},
            )
            r.raise_for_status()
            result = r.json()
            if result["cleanup"] != "unknown":
                journal.unlink(missing_ok=True)
            print(
                json.dumps(
                    {
                        "run_id": job["id"],
                        "status": result["status"],
                        "passed": result["assessment"]["passed"],
                    }
                ),
                flush=True,
            )
            return result

        if journal.exists():
            job = json.loads(journal.read_text())
            status = await client.get(base + "/runs/" + job["id"])
            status.raise_for_status()
            if status.json().get("sealed"):
                journal.unlink()
                if args.once:
                    return 0 if status.json().get("passed") else 1
            else:
                saved = job.get("finished_evidence")
                if saved and saved.get("cleanup") != "unknown":
                    evidence = Evidence(**saved)
                elif job["plan"]["adapter"] == "aws-fis":
                    if os.getenv("FAULTLINE_ENABLE_AWS_EXECUTION") != "1":
                        raise RuntimeError(
                            "AWS reconciliation requires explicit AWS execution opt-in"
                        )
                    from .native import FISAdapter

                    state = job.get("native_state", {})
                    if state.get("start_requested") and not state.get("experiment_id"):
                        raise RuntimeError(
                            "Native start outcome is unknown. Inspect AWS and reconcile the journal."
                        )
                    if state.get("experiment_id"):
                        adapter = FISAdapter(config, Plan(**job["plan"]))
                        adapter.id = state["experiment_id"]
                        await adapter.stop()
                        evidence = Evidence(
                            cleanup="confirmed",
                            stopped=True,
                            events=adapter.events,
                            error="Connector restarted; recovery workload was not measured",
                        )
                    else:
                        evidence = Evidence(
                            cleanup="not-needed",
                            stopped=True,
                            error="Connector restarted before native start",
                        )
                else:
                    closed = await hook(config, "DELETE", "/sessions/" + job["id"])
                    data = await hook(config, "GET", "/sessions/" + job["id"])
                    evidence = Evidence(
                        spans=data.get("spans", []),
                        cleanup="confirmed"
                        if closed.get("closed") and data.get("active") is False
                        else "unknown",
                        stopped=True,
                        error="Connector restarted; partial experiment was stopped",
                        observed_revision=data.get("revision", "unreported"),
                    )
                result = await send_result(job, evidence)
                if result["cleanup"] == "unknown":
                    raise RuntimeError(
                        "Previous experiment cleanup could not be confirmed"
                    )
                if args.once:
                    return 0 if result["assessment"]["passed"] else 1
        while True:
            r = await client.post(base + "/poll")
            r.raise_for_status()
            job = r.json().get("job")
            if not job:
                if args.once:
                    return 2
                await asyncio.sleep(1)
                continue
            fd = os.open(journal, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(job, f)

            async def cancelled():
                r = await client.get(base + "/runs/" + job["id"])
                r.raise_for_status()
                return r.json()["stop"]

            async def report(evidence):
                r = await client.post(
                    base + "/runs/" + job["id"] + "/progress",
                    json={"lease": job["lease"], "evidence": evidence.model_dump()},
                )
                r.raise_for_status()

            def persist_native(state):
                job["native_state"] = state
                save_journal(job)

            task = asyncio.create_task(
                execute(job, config, cancelled, report, persist_native)
            )

            # Poll independently of slow workload requests; disconnect cancels the local job.
            async def watch():
                while not task.done():
                    await asyncio.sleep(0.5)
                    try:
                        stop = await cancelled()
                    except httpx.HTTPError:
                        stop = True
                    if stop:
                        task.cancel()
                        return

            watcher = asyncio.create_task(watch())
            try:
                evidence = await task
                job["finished_evidence"] = evidence.model_dump()
                save_journal(job)
                result = await send_result(job, evidence)
                if result["cleanup"] == "unknown":
                    raise RuntimeError(
                        "Fault cleanup is unconfirmed. Journal retained for recovery."
                    )
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
            if args.once:
                return 0 if result["assessment"]["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["enroll", "run"])
    parser.add_argument("--config", required=True)
    parser.add_argument("--credentials", required=True)
    parser.add_argument("--server", default="http://127.0.0.1:8000")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    try:
        config = read_config(args.config)
        code = asyncio.run(
            enroll(args, config) if args.command == "enroll" else serve(args, config)
        )
        raise SystemExit(code or 0)
    except KeyboardInterrupt:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
