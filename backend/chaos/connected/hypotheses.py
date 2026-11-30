from fastapi import APIRouter
from . import store
from .models import Plan

router = APIRouter(prefix="/api/connected")


@router.get("/environments/{id}/hypotheses")
def suggest(id: str):
    from .api import get, validate

    with store.transaction() as db:
        env = get(db, "environments", id)
    ideas = []
    for c in env["capabilities"]:
        if c["adapter"] != "application-hook":
            continue
        for w in env["workloads"]:
            protocol = next((p for p in c["protocols"] if p in {"http", "sql"}), None)
            resource = next((r for r in c["resources"] if r != "*"), None)
            operation = next((o for o in c["operations"] if o != "*"), None)
            if (
                not protocol
                or not resource
                or not operation
                or "error" not in c["actions"]
            ):
                continue
            p = Plan(
                environment_id=id,
                workload=w["id"],
                target=c["target"],
                title=f"Test {w['id']} during {resource} errors",
                program={
                    "title": "Dependency response failure",
                    "protocol": protocol,
                    "rules": [
                        {
                            "resource": resource,
                            "operation": operation,
                            "actions": [
                                {
                                    "type": "error",
                                    "code": "503" if protocol == "http" else "57014",
                                    "message": "Experiment dependency failure",
                                }
                            ],
                        }
                    ],
                },
            )
            try:
                validate(p, env)
            except ValueError:
                continue
            ideas.append(
                {
                    "title": p.title,
                    "evidence": f"Registered {protocol} adapter supports {operation} on {resource}.",
                    "hypothesis": "The workload should preserve its configured acceptance criteria during this dependency error.",
                    "unknown": "Whether this workload reaches that call must be verified by fault coverage. Add business correctness assertions before running.",
                    "plan": p.model_dump(),
                }
            )
    return ideas[:20]
