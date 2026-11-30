import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse
import httpx
from .engine import Engine, PROXY, ROOT
from .models import Approval

engine = Engine()


@asynccontextmanager
async def lifespan(app):
    from .experiments.api import recover_interrupted
    await recover_interrupted()
    yield
    from .experiments.api import TASKS
    import asyncio
    from .experiments.candidates import JOBS
    from .experiments.sweeps import TASKS as SWEEPS
    tasks=list(TASKS.values())+list(JOBS.values())+list(SWEEPS.values())
    for task in tasks: task.cancel()
    if tasks: await asyncio.gather(*tasks,return_exceptions=True)
    if engine.task and not engine.task.done():
        await engine.stop()


app = FastAPI(title="CHAOS / local reliability agent", lifespan=lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    # Reject browser cross-origin mutation and DNS rebinding against the local API.
    host = request.headers.get("host", "").split(":")[0]
    if host not in {"127.0.0.1", "localhost", "testserver"}:
        return JSONResponse({"detail": "Local host required"}, status_code=403)
    origin = request.headers.get("origin")
    if origin and origin not in {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        os.getenv("CHAOS_FRONTEND_ORIGIN", "http://127.0.0.1:5173"),
    }:
        return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
    return await call_next(request)


@app.get("/api/status")
async def status():
    try:
        async with httpx.AsyncClient(timeout=1, trust_env=False) as client:
            response = await client.get(PROXY + "/health")
            response.raise_for_status()
            lab = response.json()
    except (httpx.HTTPError, ValueError):
        lab = {"status": "offline", "fault_active": False}
    return {"lab": lab, "active_run": engine.active, "scope": "trusted-local-demo"}


@app.get("/api/runs")
async def runs():
    return engine.store.list()


@app.post("/api/runs", status_code=201)
async def plan():
    return engine.plan()


def get_run(id):
    run = engine.store.get(id)
    if not run:
        raise HTTPException(404, "Run not found")
    return run


@app.get("/api/runs/{id}")
async def get(id: str):
    return get_run(id)


@app.post("/api/runs/{id}/approve")
async def approve(id: str, approval: Approval):
    run = get_run(id)
    try:
        engine.launch(run)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    return run


@app.post("/api/stop")
async def stop():
    try:
        await engine.stop()
    except httpx.HTTPError:
        raise HTTPException(
            503,
            "Run stopped, but proxy is unreachable; its fault expires independently within 20 seconds.",
        )
    return {"status": "stopped"}


@app.get("/api/runs/{id}/report")
async def report(id: str):
    run = get_run(id)
    return JSONResponse(
        run,
        headers={
            "Content-Disposition": f'attachment; filename="chaos-{run["id"]}.json"'
        },
    )


@app.get("/api/runs/{id}/artifacts/{name}")
async def artifact(id: str, name: str):
    run = get_run(id)
    allowed = {
        "analysis.json",
        "experiment.json",
        "baseline.json",
        "faulted.json",
        "patched_baseline.json",
        "patched.json",
        "recovery.json",
        "diagnosis.json",
        "patch.diff",
        "tests.txt",
        "containers.log",
        "report.json",
        "report.md",
    }
    path = ROOT / "artifacts" / run["id"] / name
    if name not in allowed or not path.is_file():
        raise HTTPException(404, "Artifact not found")
    return FileResponse(path, filename=name)


from .cloud import router as cloud_router

app.include_router(cloud_router)

from .code_lab import router as code_router
app.include_router(code_router)

from .investigation import router as investigation_router
app.include_router(investigation_router)

from .experiments.api import router as experiments_router
app.include_router(experiments_router)

from .scenario_chat import router as scenario_chat_router
app.include_router(scenario_chat_router)

from .connected.api import router as connected_router
app.include_router(connected_router)

from .project_import import router as project_import_router
app.include_router(project_import_router)

from .connected.telemetry import router as telemetry_router
app.include_router(telemetry_router)

from .connected.hypotheses import router as hypothesis_router
app.include_router(hypothesis_router)

from .access import router as access_router, enforce as enforce_access
app.include_router(access_router)
app.middleware('http')(enforce_access)

from .experiments.candidates import router as candidates_router
app.include_router(candidates_router)

from .connected.signals import router as signals_router
app.include_router(signals_router)

from .connected.explanations import router as explanation_router
app.include_router(explanation_router)

from .experiments.sweeps import router as sweep_router
app.include_router(sweep_router)

from .connected.readiness import router as readiness_router
app.include_router(readiness_router)

from .connected.approvals import router as approvals_router
app.include_router(approvals_router)
