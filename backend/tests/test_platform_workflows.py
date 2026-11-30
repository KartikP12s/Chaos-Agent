import asyncio
import hashlib
import json
from pathlib import Path
import httpx
import pytest
from fastapi import FastAPI
from chaos.connected.models import Workload
from chaos.connected.journeys import run_journey
from chaos.connected.signals import parse
from chaos.repository_insights import inspect_sources
from chaos import access


async def test_journey_captures_stay_local_and_failed_step_stops_sequence(monkeypatch):
    from chaos.experiments import broker

    w = Workload(
        id="checkout",
        service="api",
        path="/login",
        steps=[
            {
                "id": "login",
                "service": "api",
                "method": "POST",
                "path": "/login",
                "captures": {"session": "session"},
            },
            {"id": "buy", "service": "api", "method": "POST", "path": "/buy"},
            {"id": "verify", "service": "api", "path": "/order"},
        ],
    )
    binding = {
        "steps": {
            "login": {"url": "http://localhost/login", "method": "POST"},
            "buy": {
                "url": "http://localhost/buy",
                "method": "POST",
                "body": {"session": "${login.session}"},
            },
            "verify": {"url": "http://localhost/order"},
        }
    }
    calls = []

    async def outbound(target, method, body, timeout, **kwargs):
        calls.append(body)
        return (
            {"status": 200, "json": {"session": "PRIVATE"}}
            if len(calls) == 1
            else {"status": 503, "json": {}}
        )

    async def stop():
        pass

    monkeypatch.setattr(broker, "outbound", outbound)
    events = []
    response = await run_journey(w, binding, "run", "request", 1, stop, events, "fault")
    assert (
        calls == [None, {"session": "PRIVATE"}]
        and response["json"]["failed_step"] == "buy"
    )
    assert "PRIVATE" not in json.dumps(events)
    binding["steps"]["verify"]["url"] = "http://localhost/wrong"
    with pytest.raises(ValueError):
        await run_journey(w, binding, "run", "request", 1, stop, events, "fault")
    assert len(calls) == 2


def test_source_facts_do_not_claim_runtime_failure():
    v = inspect_sources(
        {
            "app.py": 'import requests\n@app.get("/orders")\ndef orders():\n    return requests.get("https://example.org")\n'
        }
    )
    assert v["facts"][0]["path"] == "/orders"
    assert v["hypotheses"][0]["line"] == 4 and "limitation" in v["hypotheses"][0]
    assert not inspect_sources(
        {"app.py": 'import requests\nrequests.get("x", timeout=3)'}
    )["hypotheses"]


def test_signal_redaction_keeps_metadata_and_rejects_nonfinite_metrics():
    inv = {"resources": [{"id": "api", "name": "API"}]}
    logs = {
        "resourceLogs": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "API"}}
                    ]
                },
                "scopeLogs": [
                    {
                        "logRecords": [
                            {
                                "timeUnixNano": "10",
                                "severityNumber": 17,
                                "body": {"stringValue": "SECRET"},
                            }
                        ]
                    }
                ],
            }
        ]
    }
    rows = parse(logs, "logs", inv)
    assert rows[0]["service"] == "api" and "SECRET" not in json.dumps(rows)
    metrics = {
        "resourceMetrics": [
            {
                "scopeMetrics": [
                    {
                        "metrics": [
                            {
                                "name": "pool",
                                "gauge": {"dataPoints": [{"asDouble": "NaN"}]},
                            }
                        ]
                    }
                ]
            }
        ]
    }
    with pytest.raises(ValueError):
        parse(metrics, "metrics", inv)


async def test_access_roles_cookies_revocation_and_fail_closed(tmp_path, monkeypatch):
    token = "a" * 32
    path = tmp_path / "access.json"
    path.write_text(
        json.dumps(
            [
                {
                    "name": "reader",
                    "role": "viewer",
                    "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                }
            ]
        )
    )
    monkeypatch.setenv("FAULTLINE_ACCESS_FILE", str(path))
    app = FastAPI()
    app.include_router(access.router)
    app.middleware("http")(access.enforce)

    @app.get("/api/data")
    def read():
        return {"ok": True}

    @app.post("/api/data")
    def write():
        return {"ok": True}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as c:
        assert (await c.get("/api/data")).status_code == 401
        r = await c.post("/api/access/session", json={"token": token})
        assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
        assert (await c.get("/api/data")).status_code == 200
        assert (await c.post("/api/data")).status_code == 403
        path.write_text("invalid json")
        assert (await c.get("/api/data")).status_code == 503


def test_candidate_snapshot_does_not_mutate_original(tmp_path, monkeypatch):
    from chaos.experiments import candidates, api, store
    from chaos.experiments.models import Project

    monkeypatch.setattr(store, "ROOT_DIR", tmp_path)
    p = api.create_project(
        Project(name="test", files={"app.py": "def handler(e,c): return 1"})
    )
    c = candidates.propose(
        candidates.Candidate(
            project_id=p["id"],
            expected_revision=p["revision"],
            replacements={"app.py": "def handler(e,c): return 2"},
            rationale="Change response",
        )
    )
    assert "-def handler" in c["diff"] and c["status"] == "unverified"
    assert api.get("projects", p["id"])["files"]["app.py"].endswith("1")
    with pytest.raises(Exception):
        candidates.propose(
            candidates.Candidate(
                project_id=p["id"],
                expected_revision="stale",
                replacements={},
                rationale="stale",
            )
        )


async def test_github_installation_requests_only_selected_repository(
    monkeypatch, tmp_path
):
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        PrivateFormat,
        NoEncryption,
    )
    from chaos.github_installation import repository_token
    import jwt

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "app.pem"
    path.write_bytes(
        key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    )
    monkeypatch.setenv("FAULTLINE_GITHUB_APP_ID", "123")
    monkeypatch.setenv("FAULTLINE_GITHUB_INSTALLATION_ID", "456")
    monkeypatch.setenv("FAULTLINE_GITHUB_KEY_FILE", str(path))
    monkeypatch.setenv("FAULTLINE_GITHUB_REPOSITORIES", "owner/private")

    def handler(request):
        assert request.url.path == "/app/installations/456/access_tokens"
        claims = jwt.decode(
            request.headers["Authorization"].split()[-1],
            key.public_key(),
            algorithms=["RS256"],
        )
        assert claims["iss"] == "123"
        assert json.loads(request.content) == {
            "repositories": ["private"],
            "permissions": {"contents": "read"},
        }
        return httpx.Response(201, json={"token": "test-installation-token"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert (
            await repository_token(client, "owner/private") == "test-installation-token"
        )
        with pytest.raises(ValueError):
            await repository_token(client, "owner/other")


def test_improvement_requires_fault_coverage_in_both_trials():
    from chaos.experiments.candidates import improved

    before = {
        "passed": False,
        "invocations": [
            {"phase": "baseline", "passed": True},
            {"phase": "fault", "passed": False, "calls": [{"injected": True}]},
            {"phase": "recovery", "passed": True},
        ],
    }
    after = {
        "passed": True,
        "invocations": [
            {"phase": "fault", "passed": True, "calls": [{"injected": True}]}
        ],
    }
    assert improved(before, after)
    after["invocations"][0]["calls"] = []
    assert not improved(before, after)


def test_correlate_requires_matching_run_and_measured_request(tmp_path, monkeypatch):
    from chaos.connected import store
    from chaos.connected.signals import correlate
    from types import SimpleNamespace

    monkeypatch.setenv("FAULTLINE_CONNECTED_DB", str(tmp_path / "signals.db"))
    with store.transaction() as db:
        store.put(
            db,
            "telemetry",
            "env",
            {
                "spans": [
                    {"run_id": "run", "request_id": "known", "trace_id": "matched"},
                    {
                        "run_id": "run",
                        "request_id": "unmeasured",
                        "trace_id": "unmatched",
                    },
                ]
            },
        )
        store.put(
            db,
            "signals",
            "env:logs",
            {
                "rows": [
                    {"trace_id": "matched", "severity": 17},
                    {"trace_id": "unmatched", "severity": 13},
                ]
            },
        )
        store.put(
            db,
            "signals",
            "env:metrics",
            {
                "rows": [
                    {"trace_ids": ["matched"], "name": "pool"},
                    {"trace_ids": [], "name": "unrelated"},
                ]
            },
        )
        joined = correlate(db, "env", "run", [SimpleNamespace(trace_id="known")])
    assert len(joined["traces"]) == len(joined["logs"]) == len(joined["metrics"]) == 1
    assert joined["metrics"][0]["name"] == "pool"


def test_production_approval_is_independent_and_consumed(tmp_path, monkeypatch):
    from starlette.requests import Request
    from chaos.connected import api
    from chaos.connected.approvals import Approval, approve
    from chaos.connected.models import Launch, Plan, Registration
    from fastapi import HTTPException

    monkeypatch.setenv("FAULTLINE_CONNECTED_DB", str(tmp_path / "approvals.db"))
    config = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "examples/connected-shop/original.json"
        ).read_text()
    )["registration"]
    config["inventory"]["environment"] = "production"
    config["allow_production"] = True
    registration = api.register(Registration(**config))
    environment = registration["environment"]
    api.poll(environment["id"], "Bearer " + registration["connector_token"])
    plan = Plan(
        environment_id=environment["id"],
        workload="catalog-read",
        target="database",
        program={
            "title": "Products SELECT",
            "protocol": "sql",
            "rules": [
                {
                    "resource": "products",
                    "operation": "SELECT",
                    "actions": [
                        {"type": "error", "code": "57014", "message": "Cancelled"}
                    ],
                }
            ],
        },
    )
    author = Request({"type": "http", "state": {"actor": "author", "role": "admin"}})
    reviewer = Request(
        {"type": "http", "state": {"actor": "reviewer", "role": "admin"}}
    )
    saved = api.create_plan(plan, author)
    approval = Approval(reviewed_digest=saved["digest"])
    request = Launch(
        plan_id=saved["id"],
        reviewed_digest=saved["digest"],
        environment_confirmation=environment["inventory"]["name"],
    )
    with pytest.raises(HTTPException, match="independent"):
        api.launch(request, reviewer)
    with pytest.raises(HTTPException, match="other than"):
        approve(saved["id"], approval, author)
    approve(saved["id"], approval, reviewer)
    with pytest.raises(HTTPException, match="independent"):
        api.launch(request, author)
    assert api.launch(request, reviewer)["status"] == "queued"
    with pytest.raises(HTTPException, match="already used"):
        api.launch(request, reviewer)
