"""Independent, short-lived approval of an exact production plan."""

import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import store

router = APIRouter(prefix="/api/connected")


class Approval(BaseModel):
    reviewed_digest: str


@router.post("/plans/{id}/approve")
def approve(id: str, body: Approval, request: Request):
    from .api import get

    actor = getattr(request.state, "actor", None)
    if not actor or getattr(request.state, "role", None) != "admin":
        raise HTTPException(403, "Workspace administrator required")
    with store.transaction() as db:
        plan = get(db, "plans", id)
        env = get(db, "environments", plan["plan"]["environment_id"])
        if env["inventory"]["environment"] != "production":
            raise HTTPException(422, "Independent approval applies to production plans")
        if actor == plan.get("reviewed_by") or not plan.get("reviewed_by"):
            raise HTTPException(
                403, "An administrator other than the plan author must approve"
            )
        if (
            plan["digest"] != body.reviewed_digest
            or plan["environment_revision"] != env["revision"]
        ):
            raise HTTPException(409, "Plan or inventory changed")
        plan["approval"] = {
            "actor": actor,
            "at": store.now(),
            "expires": time.time() + 600,
        }
        store.put(db, "plans", id, plan)
        store.audit(db, env["id"], "plan-approved:" + actor, id)
        return plan


@router.get("/plans/{id}")
def review(id: str):
    from .api import get

    with store.transaction() as db:
        return get(db, "plans", id)
