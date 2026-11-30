"""Bounded local fault exploration. Reports observed failures, never a universal limit."""

import asyncio
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from . import api, store
from .candidates import exercised
from .models import Experiment

router = APIRouter(prefix="/api/experiments")
TASKS = {}


class Sweep(BaseModel):
    experiment: Experiment
    delays_ms: list[int] = Field(
        default_factory=lambda: [100, 250, 500, 1000], min_length=1, max_length=6
    )


@router.post("/sweeps", status_code=202)
async def start(body: Sweep):
    if body.experiment.mode != "fixture" or body.experiment.target_ids:
        raise HTTPException(422, "Exploration is limited to isolated fixture tests")
    if any(not 1 <= n <= 5000 for n in body.delays_ms):
        raise HTTPException(422, "Delay must be 1–5000 ms")
    if TASKS:
        raise HTTPException(409, "Another exploration is active")
    project = api.get("projects", body.experiment.project_id)
    if project.get("install_dependencies"):
        raise HTTPException(
            422, "Bounded exploration requires an offline fixture project"
        )
    from .models import Project

    snapshot = api.create_project(Project(**project))
    job = store.write(
        "sweeps",
        {
            "status": "running",
            "runs": [],
            "first_observed_failure_ms": None,
            "revision": project["revision"],
            "limits": "A bounded search over selected delays. Timing noise and untested workloads prevent a universal threshold claim.",
        },
    )

    async def execute():
        try:
            for delay in sorted(set(body.delays_ms)):
                spec = body.experiment.model_copy(deep=True)
                spec.project_id = snapshot["id"]
                spec.fault.kind = "latency"
                spec.fault.latency_ms = delay
                r = await api.create_run(spec)
                await api.TASKS[r["id"]]
                record = api.get("runs", r["id"])
                job["runs"].append(
                    {
                        "run_id": r["id"],
                        "delay_ms": delay,
                        "passed": record.get("passed", False),
                    }
                )
                if record["status"] != "complete":
                    raise RuntimeError()
                if not exercised(record):
                    job.update(
                        status="inconclusive",
                        reason="The workload did not exercise the fault",
                    )
                    break
                rows = record["invocations"]
                if any(not s["passed"] for s in rows if s["phase"] != "fault"):
                    job.update(
                        status="inconclusive",
                        reason="Baseline or recovery failed; fault threshold cannot be inferred",
                    )
                    break
                if any(not s["passed"] for s in rows if s["phase"] == "fault"):
                    job["first_observed_failure_ms"] = delay
                    break
            if job["status"] == "running":
                job["status"] = "complete"
        except asyncio.CancelledError:
            job["status"] = "interrupted"
        except Exception:
            job.update(status="failed", reason="Inspect the recorded run evidence")
        finally:
            store.write("sweeps", job, job["id"])
            TASKS.pop(job["id"], None)

    TASKS[job["id"]] = asyncio.create_task(execute())
    return job


@router.get("/sweeps/{id}")
def result(id: str):
    job = api.get("sweeps", id)
    if job["status"] == "running" and id not in TASKS:
        return store.write("sweeps", {**job, "status": "interrupted"}, id)
    return job
