import asyncio
import json
import hashlib
import math
import os
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
import httpx
from .analyzer import analyze
from .models import Experiment
from .patcher import patch
from .provider import get_reasoner
from .store import Store
from .report import markdown

ROOT = Path(__file__).resolve().parents[2]
PROXY = "http://127.0.0.1:18081"
APP = "http://127.0.0.1:18080"
PATCHED = "http://127.0.0.1:18082"
TERMINAL = {"verified", "failed", "stopped", "interrupted"}


def now():
    return datetime.now(timezone.utc).isoformat()


def summarize(samples):
    values = sorted(s["latency_ms"] for s in samples)
    return {
        "requests": len(samples),
        "p95_ms": values[max(0, math.ceil(len(values) * 0.95) - 1)] if values else None,
        "success_rate": round(
            sum(s["status"] == 200 for s in samples) / len(samples) * 100, 1
        )
        if samples
        else 0,
        "timeouts": sum(s["status"] == 0 for s in samples),
        "bounded_failures": sum(
            s["status"] == 503 and s["latency_ms"] < 600 for s in samples
        ),
    }


def verify(metrics):
    return (
        all(s["status"] == 200 for s in metrics["baseline"])
        and all(
            s["status"] == 0 and s["error"] == "ReadTimeout" for s in metrics["faulted"]
        )
        and all(s["status"] == 200 for s in metrics["patched_baseline"])
        and all(
            s["status"] == 503 and s["latency_ms"] < 600 for s in metrics["patched"]
        )
        and all(s["status"] == 200 for s in metrics["recovery"])
        and all(
            metrics[k]
            for k in ("baseline", "faulted", "patched_baseline", "patched", "recovery")
        )
    )


async def command(*args, env=None, timeout=60):
    process = await asyncio.create_subprocess_exec(
        *args,
        cwd=ROOT,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout)
    except BaseException:
        if process.returncode is None:
            process.kill()
        await process.wait()
        raise
    text = output.decode(errors="replace")
    if process.returncode:
        raise RuntimeError(text[-4000:])
    return text


async def sample(url, count):
    result = []
    async with httpx.AsyncClient(timeout=1.2, trust_env=False) as client:
        for i in range(count):
            start = time.perf_counter()
            try:
                response = await client.get(url + "/products")
                status, error = response.status_code, None
            except httpx.HTTPError as exc:
                status, error = 0, type(exc).__name__
            result.append(
                {
                    "index": i,
                    "timestamp": now(),
                    "status": status,
                    "error": error,
                    "latency_ms": round((time.perf_counter() - start) * 1000, 2),
                }
            )
            await asyncio.sleep(0.08)
    return result


async def validate_fixture(expected_hash):
    current_hash = hashlib.sha256((ROOT / "demo/app.py").read_bytes()).hexdigest()
    if current_hash != expected_hash:
        raise RuntimeError(
            "Fixture changed after planning. Create a new investigation."
        )
    running_hash = await command(
        "docker",
        "compose",
        "exec",
        "-T",
        "app",
        "python",
        "-c",
        "import hashlib; print(hashlib.sha256(open('/app/app.py','rb').read()).hexdigest())",
        timeout=10,
    )
    if running_hash.strip() != current_hash:
        raise RuntimeError(
            "Running image differs from analyzed source. Run make lab to rebuild it."
        )


class Engine:
    def __init__(self, artifacts=ROOT / "artifacts"):
        self.artifacts = artifacts
        self.store = Store(artifacts / "history.sqlite")
        self.task = None
        self.active = None
        for run in self.store.list():
            if run["state"] not in TERMINAL and run["state"] != "awaiting_approval":
                run.update(
                    state="interrupted",
                    error="Control plane restarted. Proxy faults expire within 20 seconds. Check the lab before running again.",
                )
                self.store.save(run)

    def plan(self):
        run = {
            "id": uuid.uuid4().hex[:12],
            "created_at": now(),
            "source_sha256": hashlib.sha256(
                (ROOT / "demo/app.py").read_bytes()
            ).hexdigest(),
            "state": "awaiting_approval",
            "spec": Experiment().model_dump(),
            "analysis": analyze(ROOT / "demo/app.py"),
            "events": [],
            "metrics": {},
            "summary": {},
            "diagnosis": None,
            "patch": None,
            "verified": False,
            "mode": get_reasoner()[1],
        }
        self.event(
            run,
            "awaiting_approval",
            "Repository inspected. Database stall experiment is ready for approval.",
        )
        return run

    def event(self, run, state, message):
        run["state"] = state
        run["events"].append({"time": now(), "state": state, "message": message})
        self.store.save(run)
        print(json.dumps({"run_id": run["id"], **run["events"][-1]}), flush=True)

    async def reset(self):
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            response = await client.post(PROXY + "/reset")
            response.raise_for_status()

    async def fault(self, spec):
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            response = await client.post(
                PROXY + "/fault", json={"duration_seconds": spec.duration_seconds}
            )
            response.raise_for_status()

    def launch(self, run):
        if self.task and not self.task.done():
            raise ValueError("An experiment is already running")
        if run["state"] != "awaiting_approval":
            raise ValueError("Only a pending experiment may be approved")
        self.active = run["id"]
        self.event(run, "preflight", "Approval recorded. Checking the fixed local lab.")
        self.task = asyncio.create_task(self.execute(run))

    async def stop(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await self.reset()

    async def execute(self, run):
        directory = self.artifacts / run["id"]
        directory.mkdir(parents=True, exist_ok=True)

        def artifact(name, value):
            (directory / name).write_text(
                value if isinstance(value, str) else json.dumps(value, indent=2)
            )

        spec = Experiment.model_validate(run["spec"])
        try:
            async with asyncio.timeout(spec.max_duration_seconds):
                await validate_fixture(run["source_sha256"])
                await self.reset()
                artifact("analysis.json", run["analysis"])
                artifact("experiment.json", spec.model_dump())

                async def measure(phase, url):
                    data = await sample(url, spec.samples)
                    run["metrics"][phase] = data
                    run["summary"][phase] = summarize(data)
                    artifact(phase + ".json", data)
                    self.store.save(run)
                    return data

                self.event(
                    run,
                    "baseline",
                    "Measuring healthy /products requests against the original application.",
                )
                baseline = await measure("baseline", APP)
                if not all(s["status"] == 200 for s in baseline):
                    raise RuntimeError(
                        "Baseline is unhealthy. No fault was injected; start the lab and retry."
                    )
                self.event(
                    run,
                    "injecting",
                    "Stalling PostgreSQL traffic. Independent proxy expiry: 15 seconds.",
                )
                await self.fault(spec)
                try:
                    faulted = await measure("faulted", APP)
                finally:
                    await self.reset()
                if not all(s["error"] == "ReadTimeout" for s in faulted):
                    raise RuntimeError(
                        "Expected connection stall was not reproduced; refusing to infer a timeout fix."
                    )
                self.event(
                    run,
                    "diagnosing",
                    "Correlating AST facts with recorded timeout evidence.",
                )
                reasoner, run["mode"] = get_reasoner()
                diagnosis = await reasoner.diagnose(
                    {"analysis": run["analysis"], "measurements": run["metrics"]}
                )
                run["diagnosis"] = diagnosis.model_dump()
                artifact("diagnosis.json", run["diagnosis"])
                self.event(
                    run,
                    "patching",
                    "Applying a constrained timeout transform in a disposable copy.",
                )
                work = directory / "working-copy"
                shutil.copytree(
                    ROOT / "demo",
                    work,
                    ignore=shutil.ignore_patterns("__pycache__"),
                    dirs_exist_ok=True,
                )
                run["patch"] = patch(ROOT / "demo/app.py", work / "app.py")
                artifact("patch.diff", run["patch"])
                test_output = await command(
                    sys.executable, "-m", "pytest", str(work / "test_app.py"), "-q"
                )
                artifact("tests.txt", test_output)
                self.event(
                    run,
                    "verifying",
                    "Candidate tests passed. Replaying the same fault against a separate container.",
                )
                env = {**os.environ, "PATCH_SOURCE": str(work.resolve())}
                await command(
                    "docker",
                    "compose",
                    "--profile",
                    "verification",
                    "up",
                    "-d",
                    "--no-deps",
                    "--force-recreate",
                    "patched",
                    env=env,
                )
                async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
                    for _ in range(30):
                        try:
                            response = await client.get(PATCHED + "/health")
                            if response.status_code == 200:
                                break
                        except httpx.HTTPError:
                            pass
                        await asyncio.sleep(0.2)
                    else:
                        raise RuntimeError(
                            "Verification container did not become healthy"
                        )
                await measure("patched_baseline", PATCHED)
                await self.fault(spec)
                try:
                    await measure("patched", PATCHED)
                finally:
                    await self.reset()
                self.event(
                    run,
                    "recovering",
                    "Fault removed. Checking recovery and acceptance criteria.",
                )
                await measure("recovery", PATCHED)
                run["acceptance_passed"] = verify(run["metrics"])
                self.event(
                    run,
                    "finalizing",
                    "Acceptance checked. Removing the candidate container and preserving evidence.",
                )
        except asyncio.CancelledError:
            self.event(
                run, "stopped", "Emergency stop requested. Cleaning up the fault."
            )
        except Exception as exc:
            run["error"] = str(exc)
            self.event(run, "failed", str(exc))
        finally:
            cleanup_errors = []
            try:
                await self.reset()
            except Exception as exc:
                cleanup_errors.append("Proxy reset failed: " + str(exc))
            try:
                artifact(
                    "containers.log",
                    await command(
                        "docker",
                        "compose",
                        "logs",
                        "--no-color",
                        "--tail",
                        "100",
                        "app",
                        "proxy",
                        "patched",
                        timeout=10,
                    ),
                )
                await command(
                    "docker",
                    "compose",
                    "--profile",
                    "verification",
                    "rm",
                    "-sf",
                    "patched",
                    timeout=15,
                )
            except Exception as exc:
                cleanup_errors.append(
                    "Container cleanup/log capture failed: " + str(exc)
                )
            run["cleanup_errors"] = cleanup_errors
            if cleanup_errors:
                run["verified"] = False
                self.event(run, "failed", "Cleanup needs attention; see report.")
            elif run["state"] == "finalizing":
                run["verified"] = run["acceptance_passed"]
                self.event(
                    run,
                    "verified" if run["verified"] else "failed",
                    "Patch verified by measured criteria; cleanup complete."
                    if run["verified"]
                    else "Acceptance criteria failed. The patch is not verified.",
                )
            run["finished_at"] = now()
            self.store.save(run)
            artifact("report.json", run)
            artifact("report.md", markdown(run))
            self.active = None
