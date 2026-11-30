import asyncio
import json
import time
from copy import deepcopy
from pathlib import Path
import httpx
import pytest
from fastapi import FastAPI
from chaos.connected.models import (
    Inventory,
    Registration,
    Plan,
    Evidence,
    Sample,
    Launch,
)
from chaos.connected import api, store
from chaos.connected.discovery import imported, otlp_spans
from chaos.connected.hooks import FaultGate, InjectedFailure
from chaos.connected.connector import execute

ROOT = Path(__file__).resolve().parents[2]


def config():
    return json.loads((ROOT / "examples/connected-shop/original.json").read_text())


def plan(id="env", **changes):
    p = {
        "environment_id": id,
        "workload": "catalog-read",
        "target": "database",
        "program": {
            "title": "Selected reads fail",
            "protocol": "sql",
            "rules": [
                {
                    "resource": "products",
                    "operation": "SELECT",
                    "actions": [
                        {
                            "type": "error",
                            "code": "42P01",
                            "message": "missing relation",
                        }
                    ],
                }
            ],
        },
        "requests_per_phase": 3,
    }
    p.update(changes)
    return Plan(**p)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("FAULTLINE_CONNECTED_DB", str(tmp_path / "test.sqlite3"))


def enrolled():
    r = api.register(Registration(**config()["registration"]))
    id = r["environment"]["id"]
    auth = "Bearer " + r["connector_token"]
    api.poll(id, auth)
    return id, auth


def launched(id):
    p = api.create_plan(plan(id))
    return api.launch(
        Launch(
            plan_id=p["id"],
            reviewed_digest=p["digest"],
            environment_confirmation="Catalog staging — original",
        )
    )


def test_real_graph_preserves_cycles_and_import_drops_secrets():
    inv = Inventory(
        name="cycle",
        resources=[{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
        links=[
            {"source": "a", "target": "b", "kind": "async"},
            {"source": "b", "target": "a", "kind": "http"},
        ],
    )
    assert len(inv.links) == 2
    data = {
        "values": {
            "root_module": {
                "resources": [
                    {
                        "address": "aws_db_instance.orders",
                        "name": "orders",
                        "type": "aws_db_instance",
                        "values": {
                            "engine": "postgres",
                            "password": "NEVER_EXPORT",
                            "multi_az": False,
                            "availability_zone": "us-east-1a",
                            "connection_string": "SECRET",
                        },
                        "depends_on": [],
                    }
                ]
            }
        }
    }
    result = imported(data, "terraform")
    assert result.resources[0].config["multi_az"] is False
    assert (
        "NEVER_EXPORT" not in result.model_dump_json()
        and "SECRET" not in result.model_dump_json()
    )


def test_kubernetes_import_matches_namespace_and_never_reads_secrets():
    data = {
        "items": [
            {
                "kind": "Secret",
                "metadata": {"name": "secret"},
                "data": {"password": "NEVER"},
            },
            {
                "kind": "Service",
                "metadata": {"name": "api", "namespace": "shop"},
                "spec": {"selector": {"app": "api"}},
            },
            {
                "kind": "Deployment",
                "metadata": {"name": "api", "namespace": "shop"},
                "spec": {
                    "replicas": 3,
                    "template": {
                        "metadata": {"labels": {"app": "api"}},
                        "spec": {
                            "containers": [
                                {"env": [{"name": "password", "value": "SECRET"}]}
                            ]
                        },
                    },
                },
            },
            {
                "kind": "Deployment",
                "metadata": {"name": "api", "namespace": "other"},
                "spec": {"template": {"metadata": {"labels": {"app": "api"}}}},
            },
        ]
    }
    inv = imported(data, "kubernetes")
    assert len(inv.resources) == 3 and len(inv.links) == 1
    assert "SECRET" not in inv.model_dump_json()


def test_connector_auth_plan_review_and_claim_are_scoped():
    id, auth = enrolled()
    with pytest.raises(Exception) as exc:
        api.poll(id, "Bearer wrong")
    assert exc.value.status_code == 401
    p = api.create_plan(plan(id))
    with pytest.raises(Exception) as exc:
        api.launch(
            Launch(
                plan_id=p["id"],
                reviewed_digest="wrong",
                environment_confirmation="Catalog staging — original",
            )
        )
    assert exc.value.status_code == 409
    r = launched(id)
    job = api.poll(id, auth)["job"]
    assert job["id"] == r["id"] and api.poll(id, auth)["job"] is None
    other, otherauth = enrolled()
    with pytest.raises(Exception) as exc:
        api.agent_status(other, r["id"], otherauth)
    assert exc.value.status_code == 403


def test_plan_rejects_uninstrumented_operations_and_synthetic_traffic():
    id, _ = enrolled()
    p = plan(id)
    p.program.rules[0].resource = "orders"
    with pytest.raises(Exception):
        api.create_plan(p)
    p = plan(id)
    p.program.traffic = [{"resource": "products", "operation": "SELECT", "share": 1}]
    with pytest.raises(Exception):
        api.create_plan(p)


def test_production_is_not_authorized_by_changing_the_web_plan():
    cfg = config()["registration"]
    cfg["inventory"]["environment"] = "production"
    r = api.register(Registration(**cfg))
    with pytest.raises(Exception) as exc:
        api.create_plan(plan(r["environment"]["id"]))
    assert exc.value.status_code == 422


def make_evidence(p, failed=False):
    samples = [
        Sample(
            phase=phase,
            index=i,
            service="catalog",
            timestamp=store.now(),
            status=503 if failed and phase == "fault" else 200,
            elapsed_ms=15,
            values={},
        )
        for phase in ["baseline", "fault", "recovery"]
        for i in range(p.requests_per_phase)
    ]
    return Evidence(
        samples=samples,
        spans=[
            {
                "injected": True,
                "completed_fault": True,
                "rule": 1,
                "service": "database",
                "resource": "products",
                "operation": "SELECT",
                "code": "42P01",
                "outcome": "error",
            }
        ],
        cleanup="confirmed",
        observed_revision="v1",
    )


def test_evidence_is_immutable_and_comparison_requires_same_contract():
    id, auth = enrolled()
    r = launched(id)
    job = api.poll(id, auth)["job"]
    value = api.submit(
        id,
        r["id"],
        api.Submission(lease=job["lease"], evidence=make_evidence(plan(id), True)),
        auth,
    )
    assert not value["assessment"]["passed"] and value["recommendations"]
    with pytest.raises(Exception) as exc:
        api.submit(
            id,
            r["id"],
            api.Submission(lease=job["lease"], evidence=make_evidence(plan(id))),
            auth,
        )
    assert exc.value.status_code == 409
    next_run = launched(id)
    job2 = api.poll(id, auth)["job"]
    new = api.submit(
        id,
        job2["id"],
        api.Submission(lease=job2["lease"], evidence=make_evidence(plan(id))),
        auth,
    )
    assert api.comparison(r["id"], new["id"])["verified_for_this_experiment"]
    with store.transaction() as db:
        changed = deepcopy(new)
        changed["comparison_key"] = "different"
        store.put(db, "runs", "bad", changed)
    with pytest.raises(Exception):
        api.comparison(r["id"], "bad")


def test_stop_latch_and_unconfirmed_cleanup_block_new_experiments():
    id, auth = enrolled()
    r = launched(id)
    job = api.poll(id, auth)["job"]
    api.stop(id)
    assert api.agent_status(id, r["id"], auth)["stop"]
    e = make_evidence(plan(id))
    e.cleanup = "unknown"
    assert (
        api.submit(id, r["id"], api.Submission(lease=job["lease"], evidence=e), auth)[
            "status"
        ]
        == "interrupted"
    )
    with pytest.raises(Exception):
        api.resume(id)


def test_lease_expiry_does_not_claim_success_or_cleanup():
    id, auth = enrolled()
    r = launched(id)
    api.poll(id, auth)
    with store.transaction() as db:
        record = store.get(db, "runs", r["id"])
        record["deadline"] = 0
        store.put(db, "runs", r["id"], record)
    value = api.run(r["id"])
    assert value["status"] == "interrupted" and value["cleanup"] == "unknown"


def test_otlp_import_keeps_identity_and_drops_statement_headers():
    inv = Inventory(**config()["registration"]["inventory"])
    payload = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "Catalog API"}}
                    ]
                },
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": "a" * 32,
                                "spanId": "b" * 16,
                                "startTimeUnixNano": "1000000",
                                "endTimeUnixNano": "3000000",
                                "status": {"code": 2},
                                "attributes": [
                                    {
                                        "key": "db.statement",
                                        "value": {"stringValue": "SELECT SECRET"},
                                    },
                                    {
                                        "key": "http.route",
                                        "value": {"stringValue": "/products"},
                                    },
                                ],
                            }
                        ]
                    }
                ],
            }
        ]
    }
    rows = otlp_spans(payload, inv)
    assert rows[0]["service"] == "catalog" and rows[0]["elapsed_ms"] == 2
    assert "SECRET" not in json.dumps(rows)


async def test_application_hook_is_scoped_nth_call_and_expires_without_control_plane():
    gate = FaultGate(
        "test-hook-token-long-enough",
        "v1",
        "catalog",
        [
            {
                "target": "database",
                "protocol": "sql",
                "resource": "products",
                "operations": ["SELECT"],
            }
        ],
    )
    app = FastAPI()
    app.include_router(gate.router())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer test-hook-token-long-enough"},
    ) as c:
        rid = "a" * 32
        p = plan()
        p.program.rules[0].every_n = 2
        p.fault_ttl_seconds = 1
        assert (
            await c.post(
                "/__faultline/sessions", json={"run_id": rid, "plan": p.model_dump()}
            )
        ).status_code == 200

        async def actual():
            return "real value"

        assert (
            await gate.call(rid, "one", "database", "products", "SELECT", actual)
            == "real value"
        )
        await c.put("/__faultline/sessions/" + rid + "/phase", json={"phase": "fault"})
        assert (
            await gate.call(rid, "two", "database", "products", "SELECT", actual)
            == "real value"
        )
        import asyncpg

        with pytest.raises(asyncpg.UndefinedTableError):
            await gate.call(rid, "three", "database", "products", "SELECT", actual)
        assert (
            await gate.call("other", "four", "database", "products", "SELECT", actual)
            == "real value"
        )
        assert (
            await gate.call(rid, "five", "database", "products", "INSERT", actual)
            == "real value"
        )
        gate.sessions[rid]["expires"] = time.monotonic() - 1
        assert (
            await gate.call(rid, "six", "database", "products", "SELECT", actual)
            == "real value"
        )
        assert not (await c.get("/__faultline/sessions/" + rid)).json()["active"]
        assert (await c.delete("/__faultline/sessions/" + rid)).json()["closed"]


async def test_connector_measures_responses_assertions_and_cleanup(monkeypatch):
    from chaos.connected import connector

    calls = []

    async def fake_hook(config, method, path, body=None):
        calls.append((method, path, body))
        return {
            "revision": "catalog-original-v1",
            "closed": True,
            "active": False,
            "spans": [
                {
                    "service": "database",
                    "resource": "products",
                    "operation": "SELECT",
                    "injected": True,
                    "outcome": "error",
                    "code": "42P01",
                }
            ],
        }

    async def fake_outbound(*args, **kwargs):
        return {
            "status": 200,
            "json": {"checkout_enabled": False},
            "body": "should never be recorded",
        }

    monkeypatch.setattr(connector, "hook", fake_hook)
    monkeypatch.setattr(connector, "outbound", fake_outbound)
    p = plan(
        assertions=[{"phase": "fault", "path": "checkout_enabled", "equals": False}]
    )
    job = {"id": "b" * 32, "plan": p.model_dump()}
    result = await execute(job, config())
    assert len(result.samples) == 9 and result.cleanup == "confirmed"
    assert result.samples[3].values == {"checkout_enabled": False}
    assert "should never be recorded" not in result.model_dump_json()
    assert any(c[0] == "DELETE" for c in calls)


async def test_cancellation_during_request_still_removes_fault(monkeypatch):
    from chaos.connected import connector

    calls = []
    entered = asyncio.Event()

    async def hook(config, method, path, body=None):
        calls.append(method)
        return {
            "revision": "catalog-original-v1",
            "closed": True,
            "active": False,
            "spans": [],
        }

    async def request(*args, **kwargs):
        entered.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(connector, "hook", hook)
    monkeypatch.setattr(connector, "outbound", request)
    task = asyncio.create_task(
        execute({"id": "c" * 32, "plan": plan().model_dump()}, config())
    )
    await entered.wait()
    task.cancel()
    result = await task
    assert result.stopped and result.cleanup == "confirmed" and "DELETE" in calls


def test_compose_import_is_inventory_only_and_excludes_execution_secrets():
    inv = imported({"services": {
        "api": {"image": "shop", "environment": {"TOKEN": "SECRET"}, "command": "SECRET", "depends_on": {"db": {"condition": "service_healthy"}}},
        "db": {"image": "postgres:16", "volumes": ["/SECRET:/data"]},
    }}, "compose")
    assert len(inv.resources) == 2 and len(inv.links) == 1
    assert inv.links[0].kind == "deployment"
    assert "SECRET" not in inv.model_dump_json()


def test_expired_fault_or_missing_rule_cannot_pass_acceptance():
    from chaos.connected.evidence import assess
    p = plan()
    evidence = make_evidence(p)
    assert assess(p, evidence)["passed"]
    evidence.spans[0]["completed_fault"] = False
    assert not assess(p, evidence)["passed"]
    evidence.spans[0]["completed_fault"] = True
    p.program.rules.append(p.program.rules[0].model_copy(deep=True))
    assert not assess(p, evidence)["passed"]


def test_progress_is_lease_scoped_and_sealing_removes_mutable_record():
    id, auth = enrolled()
    r = launched(id)
    job = api.poll(id, auth)["job"]
    evidence = make_evidence(plan(id))
    with pytest.raises(Exception) as exc:
        api.progress(id, r["id"], api.Progress(lease="wrong", evidence=evidence), auth)
    assert exc.value.status_code == 403
    api.progress(id, r["id"], api.Progress(lease=job["lease"], evidence=evidence), auth)
    assert api.run(r["id"])["progress"]["assessment"]["passed"]
    value = api.submit(id, r["id"], api.Submission(lease=job["lease"], evidence=evidence), auth)
    assert "progress" not in value
    with pytest.raises(Exception) as exc:
        api.progress(id, r["id"], api.Progress(lease=job["lease"], evidence=evidence), auth)
    assert exc.value.status_code == 409


async def test_hook_does_not_allow_two_prepared_sessions_to_activate_together():
    gate = FaultGate("test-hook-token-long-enough", "v1", "catalog", [{"target": "database", "protocol": "sql", "resource": "products", "operations": ["SELECT"]}])
    app = FastAPI(); app.include_router(gate.router())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": "Bearer test-hook-token-long-enough"}) as c:
        for rid in ["a"*32, "b"*32]:
            assert (await c.post("/__faultline/sessions", json={"run_id":rid, "plan":plan().model_dump()})).status_code == 200
        assert (await c.put("/__faultline/sessions/"+"a"*32+"/phase", json={"phase":"fault"})).status_code == 200
        assert (await c.put("/__faultline/sessions/"+"b"*32+"/phase", json={"phase":"fault"})).status_code == 409


async def test_connector_rejects_local_policy_before_touching_application(monkeypatch):
    from chaos.connected import connector
    async def forbidden(*args, **kwargs):
        pytest.fail("No application call should occur")
    monkeypatch.setattr(connector, "hook", forbidden)
    cfg = config(); cfg["workloads"]["catalog-read"]["url"] = "http://127.0.0.1:8093/another-path"
    result = await execute({"id":"c"*32, "plan":plan().model_dump()}, cfg)
    assert result.error and not result.samples and result.cleanup == "not-needed"


async def test_connected_llm_returns_clarification_for_uninstrumented_target(monkeypatch):
    id, auth = enrolled()
    proposal = plan(id).model_dump(); proposal["program"]["rules"][0]["resource"] = "unregistered_table"
    captured = {}
    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, *args, **kwargs):
            captured.update(kwargs["json"])
            return httpx.Response(200, json={"choices":[{"message":{"content":json.dumps({"question":"Draft", "plan":proposal})}}]})
    monkeypatch.setenv("CHAOS_LLM_API_KEY", "test-not-a-real-key")
    monkeypatch.setattr(httpx, "AsyncClient", Client)
    result = await api.conversation(api.Conversation(environment_id=id, message="Break that table", draft=plan(id)))
    assert result["plan"] is None and "adjustment" in result["question"]
    assert "8093" not in json.dumps(captured) and "token" not in captured["messages"][1]["content"]


async def test_fis_requires_explicit_resources_alarm_and_bounded_duration(monkeypatch):
    from chaos.connected.native import FISAdapter
    p = plan(adapter="aws-fis", template="reviewed", program=None)
    adapter = FISAdapter({"aws_fis":{"reviewed":{"template_id":"template", "region":"us-east-1", "allowed_resource_arns":["arn:resource"], "allowed_actions":["bounded-action"]}}}, p)
    template = {"stopConditions":[{"source":"aws:cloudwatch:alarm", "value":"arn:alarm"}], "targets":{"t":{"resourceArns":["arn:resource"]}}, "actions":{"a":{"actionId":"bounded-action", "parameters":{"duration":"PT10S"}}}}
    async def cli(*args): return {"experimentTemplate":template}
    monkeypatch.setattr(adapter, "cli", cli)
    await adapter.preflight()
    template["targets"]["t"]["resourceTags"] = {"env":"prod"}
    with pytest.raises(ValueError): await adapter.preflight()
    del template["targets"]["t"]["resourceTags"]
    template["actions"]["a"]["parameters"]["duration"] = "PT"
    with pytest.raises(ValueError): await adapter.preflight()
    template["actions"]["a"]["parameters"]["duration"] = "PT10S"
    template["stopConditions"] = [{"source":"none"}]
    with pytest.raises(ValueError): await adapter.preflight()
    adapter.start_requested = True
    with pytest.raises(RuntimeError, match="unknown"): await adapter.stop()
