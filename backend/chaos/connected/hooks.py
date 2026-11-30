"""Opt-in application adapter. Faults expire locally and apply only to an experiment cohort.

Wrap supported dependency operations with gate.call(...). This tests response handling;
it does not alter database state, stop a cloud service or claim a native database outage.
"""

import asyncio
import inspect
import secrets
import threading
import time
import uuid
from pathlib import Path
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from .models import Plan
from .store import now


class InjectedFailure(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class SessionInput(BaseModel):
    run_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    plan: Plan


class PhaseInput(BaseModel):
    phase: str = Field(pattern=r"^(baseline|fault|recovery)$")


class FaultGate:
    def __init__(self, token, revision, service, bindings):
        if len(token) < 16:
            raise ValueError("A hook token of at least 16 characters is required")
        self.token = token
        self.revision = revision
        self.service = service
        self.bindings = bindings
        self.sessions = {}
        self.observation_lock = threading.Lock()
        self.sql_exception_factory = None

    def auth(self, value):
        if not secrets.compare_digest(
            (value or "").removeprefix("Bearer "), self.token
        ):
            raise HTTPException(401, "Hook credential required")

    def alive(self, s):
        return s["phase"] == "fault" and time.monotonic() < s["expires"]

    def router(self):
        router = APIRouter(prefix="/__faultline")

        @router.post("/sessions")
        async def begin(
            body: SessionInput, authorization: str | None = Header(default=None)
        ):
            self.auth(authorization)
            # The application owns this final selector boundary, independently of the planner.
            p = body.plan
            if p.adapter != "application-hook" or not p.program:
                raise HTTPException(422, "Application response program required")
            if any(self.alive(v) for v in self.sessions.values()):
                raise HTTPException(409, "Another fault lease is active")
            for r in p.program.rules:
                if not any(
                    b["target"] == p.target
                    and p.program.protocol == b["protocol"]
                    and (r.resource == b["resource"] or b["resource"] == "*")
                    and (r.operation in b["operations"] or "*" in b["operations"])
                    for b in self.bindings
                ):
                    raise HTTPException(
                        422, "Call selector is not instrumented by this application"
                    )
            if body.run_id in self.sessions:
                raise HTTPException(409, "This run already has a session")
            if len(self.sessions) >= 20:
                removable = [k for k, s in self.sessions.items() if not self.alive(s)]
                if not removable:
                    raise HTTPException(429, "Hook session limit reached")
                del self.sessions[removable[0]]
            self.sessions[body.run_id] = {
                "plan": p,
                "phase": "baseline",
                "expires": 0,
                "counters": {},
                "spans": [],
                "closed": False,
            }
            return {"revision": self.revision, "service": self.service, "active": False}

        @router.put("/sessions/{rid}/phase")
        async def phase(
            rid: str, body: PhaseInput, authorization: str | None = Header(default=None)
        ):
            self.auth(authorization)
            s = self.sessions.get(rid)
            if not s or s["closed"]:
                raise HTTPException(404, "Session unavailable")
            transitions = {
                "baseline": {"fault", "recovery"},
                "fault": {"recovery"},
                "recovery": set(),
            }
            if body.phase not in transitions[s["phase"]]:
                raise HTTPException(409, "Invalid phase transition")
            if body.phase == "fault" and any(
                self.alive(other) for key, other in self.sessions.items() if key != rid
            ):
                raise HTTPException(409, "Another fault lease is active")
            s["phase"] = body.phase
            if body.phase == "fault":
                s["expires"] = time.monotonic() + s["plan"].fault_ttl_seconds
            else:
                s["expires"] = 0
            return {"active": self.alive(s), "phase": s["phase"]}

        @router.delete("/sessions/{rid}")
        async def close(rid: str, authorization: str | None = Header(default=None)):
            self.auth(authorization)
            s = self.sessions.get(rid)
            if s:
                s.update(closed=True, phase="recovery", expires=0)
            return {"active": False, "closed": True}

        @router.get("/sessions/{rid}")
        async def evidence(rid: str, authorization: str | None = Header(default=None)):
            self.auth(authorization)
            s = self.sessions.get(rid)
            return {
                "active": self.alive(s) if s else False,
                "spans": s["spans"] if s else [],
                "revision": self.revision,
            }

        return router

    async def call(
        self,
        run_id,
        request_id,
        target,
        resource,
        operation,
        fn,
        caller=None,
        on_span=None,
    ):
        """fn is the application's real async operation; no statement text or arguments are recorded."""
        session = self.sessions.get(run_id)
        if not session or session["closed"]:
            return await fn()
        plan = session["plan"]
        caller = caller or self.service
        started = time.perf_counter()
        frame = inspect.currentframe().f_back
        span = {
            "span_id": uuid.uuid4().hex[:16],
            "trace_id": request_id,
            "request_id": request_id,
            "service": target,
            "caller": caller,
            "resource": resource,
            "operation": operation,
            "timestamp": now(),
            "phase": session["phase"],
            "revision": self.revision,
            "source": {
                "file": Path(frame.f_code.co_filename).name,
                "line": frame.f_lineno,
            },
            "injected": False,
            "completed_fault": False,
            "outcome": "success",
            "code": None,
        }
        del frame
        try:
            if self.alive(session) and target == plan.target:
                for i, rule in enumerate(plan.program.rules):
                    if (
                        rule.resource not in {"*", resource}
                        or rule.operation not in {"*", operation}
                        or (rule.caller and rule.caller != caller)
                    ):
                        continue
                    key = (i, caller, resource, operation)
                    with self.observation_lock:
                        count = session["counters"].get(key, 0) + 1
                        session["counters"][key] = count
                    if count <= rule.after_calls or count % rule.every_n:
                        continue
                    span["injected"] = True
                    span["rule"] = i + 1
                    wait = sum(a.delay_ms for a in rule.actions) / 1000
                    deadline = time.monotonic() + wait
                    while time.monotonic() < deadline and self.alive(session):
                        await asyncio.sleep(
                            min(0.05, max(0, deadline - time.monotonic()))
                        )
                    terminal = next(
                        (a for a in rule.actions if a.type in {"error", "timeout"}),
                        None,
                    )
                    if terminal and self.alive(session):
                        span.update(
                            code=terminal.code,
                            outcome=terminal.type,
                            completed_fault=True,
                        )
                        if terminal.type == "timeout":
                            raise TimeoutError(
                                terminal.message or "Injected dependency timeout"
                            )
                        if plan.program.protocol == "sql":
                            # Raise native client exception types where supported. No SQL mutation occurs.
                            if self.sql_exception_factory:
                                exception = self.sql_exception_factory(
                                    terminal.code, terminal.message
                                )
                                if exception:
                                    raise exception
                            try:
                                import asyncpg
                            except ImportError:
                                asyncpg = None
                            if asyncpg is not None:
                                types = {
                                    "42P01": asyncpg.UndefinedTableError,
                                    "42501": asyncpg.InsufficientPrivilegeError,
                                    "40P01": asyncpg.DeadlockDetectedError,
                                    "57014": asyncpg.QueryCanceledError,
                                }
                                if terminal.code in types:
                                    raise types[terminal.code](terminal.message)
                        raise InjectedFailure(terminal.code, terminal.message)
                    span["completed_fault"] = (
                        not terminal and time.monotonic() >= deadline
                    )
                    span["outcome"] = (
                        "delayed" if span["completed_fault"] else "lease-expired"
                    )
            return await fn()
        except BaseException as exc:
            if not span["injected"]:
                span["outcome"] = "operation-error"
            span["error_type"] = type(exc).__name__
            raise
        finally:
            span["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
            if on_span:
                on_span(span)
            with self.observation_lock:
                if len(session["spans"]) < 2000:
                    session["spans"].append(span)
