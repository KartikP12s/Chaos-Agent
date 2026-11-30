"""Optional single-workspace access control. Local-only network boundary remains required."""

import hashlib
import json
import os
import secrets
from pathlib import Path
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/access")
LEVEL = {"viewer": 0, "editor": 1, "operator": 2, "admin": 3}


def users():
    path = os.getenv("FAULTLINE_ACCESS_FILE")
    if not path:
        return None
    value = json.loads(Path(path).read_text())
    if (
        not isinstance(value, list)
        or not value
        or any(
            not isinstance(u, dict)
            or not isinstance(u.get("name"), str)
            or not u["name"]
            or u.get("role") not in LEVEL
            or not isinstance(u.get("token_sha256"), str)
            or len(u["token_sha256"]) != 64
            for u in value
        )
    ):
        raise ValueError("Invalid access configuration")
    return value


def identity(token, accounts):
    digest = hashlib.sha256((token or "").encode()).hexdigest()
    return next(
        (u for u in accounts if secrets.compare_digest(u["token_sha256"], digest)), None
    )


@router.get("/session")
def session(request: Request):
    accounts = users()
    if accounts is None:
        return {"enabled": False, "user": None}
    u = identity(request.cookies.get("faultline_session"), accounts)
    return {
        "enabled": True,
        "user": {"name": u["name"], "role": u["role"]} if u else None,
    }


class Login(BaseModel):
    token: str = Field(min_length=24, max_length=256)


@router.post("/session")
def login(body: Login):
    accounts = users()
    if accounts is None:
        raise HTTPException(409, "Access control is not configured")
    u = identity(body.token, accounts)
    if not u:
        raise HTTPException(401, "Invalid workspace credential")
    r = JSONResponse({"name": u["name"], "role": u["role"]})
    r.set_cookie(
        "faultline_session",
        body.token,
        httponly=True,
        samesite="strict",
        max_age=28800,
        path="/api",
    )
    return r


@router.delete("/session")
def logout():
    r = JSONResponse({"signed_out": True})
    r.delete_cookie("faultline_session", path="/api")
    return r


async def enforce(request, call_next):
    path = request.url.path
    if (
        not path.startswith("/api/")
        or path.startswith("/api/access/")
        or path.startswith("/api/connected/agent/")
    ):
        return await call_next(request)
    try:
        accounts = users()
    except (ValueError, OSError):
        return JSONResponse(
            {"detail": "Access configuration unavailable"}, status_code=503
        )
    if accounts is None:
        return await call_next(request)
    u = identity(
        request.headers.get("authorization", "").removeprefix("Bearer ")
        or request.cookies.get("faultline_session"),
        accounts,
    )
    if not u:
        return JSONResponse({"detail": "Workspace sign-in required"}, status_code=401)
    required = 0 if request.method in {"GET", "HEAD", "OPTIONS"} else 2
    if request.method == "POST" and (
        path.endswith(
            (
                "/plans",
                "/chat",
                "/archive",
                "/github",
                "/import",
                "/candidates",
                "/candidates/suggest",
                "/reconcile",
            )
        )
    ):
        required = 1
    if path == "/api/connected/environments" and request.method == "POST":
        required = 3
    if LEVEL[u["role"]] < required:
        return JSONResponse(
            {"detail": "Workspace role does not permit this action"}, status_code=403
        )
    # Production launching additionally requires an administrator, even with connector opt-in.
    if (
        path == "/api/connected/runs"
        and request.method == "POST"
        and u["role"] != "admin"
    ):
        from .connected import store

        try:
            body = await request.json()
            with store.transaction() as db:
                p = store.get(db, "plans", body["plan_id"])
                env = store.get(db, "environments", p["plan"]["environment_id"])
            if env["inventory"]["environment"] == "production":
                return JSONResponse(
                    {"detail": "Administrator required for production launch"},
                    status_code=403,
                )
        except (ValueError, KeyError):
            return JSONResponse({"detail": "Invalid reviewed plan"}, status_code=422)
    request.state.actor = u["name"]
    request.state.role = u["role"]
    result = await call_next(request)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        from .connected import store

        with store.transaction() as db:
            store.audit(
                db,
                "workspace",
                f"{u['name']}:{request.method}:{result.status_code}",
                path,
            )
    return result
