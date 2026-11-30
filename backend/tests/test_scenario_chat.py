import pytest
from pydantic import ValidationError
from chaos.cloud import Scenario, simulate
from chaos.scenario_chat import Chat, chat


def board(**extra):
    values = dict(
        nodes=[
            dict(
                id="app",
                service="AWS:ec2",
                label="Web",
                autoscale=True,
                max_replicas=8,
                capacity=1000,
            ),
            dict(id="cache", service="AWS:elasticache", label="Catalog cache"),
            dict(id="db", service="AWS:rds", label="Orders", capacity=60),
            dict(id="cdn", service="AWS:cloudfront", label="Edge"),
            dict(id="queue", service="AWS:sqs", label="Jobs"),
            dict(id="worker", service="AWS:lambda", label="Consumer"),
        ],
        edges=[
            dict(source="app", target="cache"),
            dict(source="app", target="db"),
            dict(source="cdn", target="app"),
            dict(source="queue", target="worker"),
        ],
        target="cache",
        rps=100,
        duration=10,
    )
    values.update(extra)
    return Scenario(**values)


def at(result, t, id):
    return next(n for n in result["frames"][t]["nodes"] if n["id"] == id)


async def test_cache_conversation_clarifies_meaning_service_and_origin():
    spec = board()
    a = await chat(Chat(scenario=spec, message="break the caching time limit"))
    assert a["question"]["field"] == "kind" and a["scenario"] is None
    b = await chat(
        Chat(
            scenario=spec,
            draft=a["draft"],
            choice=dict(step=0, field="kind", value="cache_expiry"),
        )
    )
    assert {x["value"] for x in b["question"]["options"]} == {"cache", "cdn"}
    c = await chat(Chat(scenario=spec, draft=b["draft"], message="Catalog cache"))
    assert c["question"]["field"] == "origin" and [
        o["value"] for o in c["question"]["options"]
    ] == ["db"]
    d = await chat(Chat(scenario=spec, draft=c["draft"], message="Orders"))
    assert d["status"] == "ready" and d["scenario"]["injections"][0]["origin"] == "db"


async def test_invalid_target_never_applies_even_if_llm_or_client_proposes_it():
    r = await chat(
        Chat(
            scenario=board(),
            draft=[dict(kind="cache_expiry", target="app")],
            choice=dict(step=0, field="target", value="app"),
        )
    )
    assert r["status"] == "clarify" and r["scenario"] is None
    assert all(o["value"] != "app" for o in r["question"]["options"])
    with pytest.raises(ValidationError):
        board(injections=[dict(kind="cache_expiry", target="app", origin="db")])


async def test_no_eligible_service_and_unsupported_request_do_not_fall_back():
    spec = Scenario(nodes=[dict(id="n", service="AWS:ec2")], edges=[], target="n")
    a = await chat(Chat(scenario=spec, message="make cache entries expire early"))
    assert a["status"] == "incompatible" and a["scenario"] is None
    b = await chat(
        Chat(scenario=board(), message="break consensus and charge customers twice")
    )
    assert b["status"] == "unsupported" and b["scenario"] is None


def test_expiration_miss_demand_overloads_origin_and_recovers():
    r = simulate(
        board(
            injections=[
                dict(
                    kind="cache_expiry",
                    target="cache",
                    origin="db",
                    strength=1,
                    duration=10,
                )
            ]
        )
    )
    assert at(r, 2, "db")["rps"] == pytest.approx(10)
    assert at(r, 4, "db")["rps"] == pytest.approx(100)
    assert at(r, 4, "db")["error"] > 0
    assert at(r, 2, "db")["error"] == 0
    assert at(r, 5, "app")["error"] > 0
    assert at(r, 20, "cache")["cache_hit_rate"] == pytest.approx(0.9)
    assert at(r, 20, "db")["rps"] == pytest.approx(10)
    assert "expire too early" in at(r, 3, "cache")["mechanism_story"]
    assert (
        at(r, 4, "db")["monthly"] == at(r, 2, "db")["monthly"]
    )  # fixed instance: traffic alone is not billed as more machines


def test_stale_cache_is_data_quality_not_fabricated_http_error():
    spec = board(
        injections=[dict(kind="cache_stale", target="cache", strength=0.5, duration=10)]
    )
    spec.nodes[2].capacity = 1000
    r = simulate(spec)
    assert at(r, 3, "cache")["stale_fraction"] == 0.5
    assert at(r, 3, "cache")["error"] == 0
    assert at(r, 4, "app")["quality"] == 0.5 and at(r, 4, "app")["state"] == "degraded"
    assert at(r, 20, "app")["quality"] == 0


def test_queue_pause_drains_backlog_after_recovery():
    r = simulate(
        board(
            injections=[
                dict(kind="queue_pause", target="queue", strength=1, duration=5)
            ]
        )
    )
    assert at(r, 5, "queue")["queue_backlog"] > at(r, 3, "queue")["queue_backlog"]
    assert at(r, 4, "worker")["rps"] == 0
    assert at(r, 8, "queue")["delivery_rps"] > 100
    assert at(r, 12, "queue")["queue_backlog"] == 0


def test_duplicate_delivery_amplifies_work_without_claiming_duplicate_charges():
    r = simulate(
        board(
            injections=[
                dict(kind="queue_redelivery", target="queue", strength=1, duration=5)
            ]
        )
    )
    assert at(r, 4, "worker")["rps"] == 200
    assert "require application evidence" in at(r, 3, "queue")["mechanism_story"]


async def test_composition_and_parameter_followup():
    r = await chat(
        Chat(
            scenario=board(),
            message="freeze autoscaling on Web during a traffic surge on Web",
        )
    )
    assert r["status"] == "ready"
    assert [s["kind"] for s in r["draft"]] == ["scaling_freeze", "overload"]
    assert {s["start"] for s in r["draft"]} == {3}
    r = await chat(
        Chat(
            scenario=board(),
            message="slow Orders for 10 seconds then outage on Web for 5 seconds",
        )
    )
    assert r["status"] == "ready" and r["draft"][1]["start"] == 13
    r = await chat(Chat(scenario=board(), message="slow Orders"))
    updated = await chat(
        Chat(scenario=board(), draft=r["draft"], message="make it 12 seconds")
    )
    assert updated["draft"][0]["duration"] == 12


def test_scaling_freeze_blocks_pending_capacity_and_returns_after_fault():
    spec = board(
        rps=1000,
        injections=[
            dict(kind="scaling_freeze", target="app", duration=10),
            dict(kind="overload", target="app", strength=1, duration=10),
        ],
    )
    spec.nodes[0].replicas = 1
    spec.nodes[0].capacity = 1000
    r = simulate(spec)
    assert at(r, 10, "app")["replicas"] == 1 and at(r, 10, "app")["error"] > 0
    with pytest.raises(ValidationError):
        board(injections=[dict(kind="scaling_freeze", target="worker")])


async def test_llm_output_is_still_capability_validated(monkeypatch):
    import json, httpx
    from chaos.scenario_chat import Draft

    original = httpx.AsyncClient
    monkeypatch.setenv("CHAOS_LLM_API_KEY", "test-only")

    def provider(request):
        payload = json.loads(request.content)
        assert payload["response_format"]["json_schema"]["strict"] is True
        result = {
            "explanation": "Incorrect model choice",
            "steps": [Draft(kind="pool_exhaustion", target="cdn").model_dump()],
        }
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(result)}}]}
        )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(provider)),
    )
    r = await chat(Chat(scenario=board(), message="exhaust connections", use_llm=True))
    assert r["status"] == "clarify" and r["scenario"] is None
    assert [o["value"] for o in r["question"]["options"]] == ["db"]


async def test_provider_failure_is_explicit_without_silent_fallback(monkeypatch):
    import httpx
    from fastapi import HTTPException

    original = httpx.AsyncClient
    monkeypatch.setenv("CHAOS_LLM_API_KEY", "test-only")
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(
            transport=httpx.MockTransport(lambda r: httpx.Response(429))
        ),
    )
    with pytest.raises(HTTPException) as exc:
        await chat(Chat(scenario=board(), message="slow Orders", use_llm=True))
    assert (
        exc.value.status_code == 502 and "No scenario was applied" in exc.value.detail
    )


def test_delayed_fault_waits_for_its_configured_start():
    r = simulate(
        board(
            injections=[
                dict(
                    kind="cache_expiry",
                    target="cache",
                    origin="db",
                    start=10,
                    duration=5,
                    strength=1,
                )
            ]
        )
    )
    assert (
        at(r, 9, "cache")["phase"] == "baseline"
        and at(r, 9, "cache")["cache_hit_rate"] == 0.9
    )
    assert (
        at(r, 10, "cache")["phase"] == "injection"
        and at(r, 10, "cache")["cache_hit_rate"] == 0
    )
    assert at(r, 15, "cache")["phase"] == "recovery"


def test_telemetry_loss_does_not_fabricate_application_downtime():
    spec = Scenario(
        nodes=[
            dict(id="app", service="AWS:ec2"),
            dict(id="monitor", service="AWS:cloudwatch"),
        ],
        edges=[dict(source="app", target="monitor")],
        target="monitor",
        injections=[dict(kind="telemetry_loss", target="monitor", strength=1)],
    )
    r = simulate(spec)
    assert at(r, 5, "monitor")["telemetry_loss_fraction"] == 1
    assert at(r, 5, "app")["error"] == 0 and at(r, 5, "app")["state"] == "healthy"


def test_pool_exhaustion_and_index_regression_have_distinct_effects():
    spec = board(injections=[dict(kind="pool_exhaustion", target="db", strength=0.95)])
    spec.nodes[2].capacity = 1000
    r = simulate(spec)
    assert at(r, 5, "db")["capacity_total"] == pytest.approx(50)
    assert at(r, 5, "db")["error"] > 0
    spec = board(injections=[dict(kind="index_slowdown", target="db", strength=1)])
    spec.nodes[2].capacity = 1000
    r = simulate(spec)
    assert at(r, 5, "db")["latency"] > at(r, 2, "db")["latency"]
    assert at(r, 5, "db")["error"] == 0


def test_duplicate_cache_path_rejected_instead_of_inventing_joint_hit_rate():
    values = board().model_dump()
    values["nodes"].append(dict(id="second", service="AWS:elasticache"))
    values["edges"].append(dict(source="app", target="second"))
    values["injections"] = [
        dict(kind="cache_expiry", target="cache", origin="db"),
        dict(kind="cache_expiry", target="second", origin="db"),
    ]
    with pytest.raises(ValidationError, match="same origin edge"):
        Scenario(**values)


async def test_dns_ttl_is_not_silently_reinterpreted_as_an_object_cache():
    r = await chat(Chat(scenario=board(), message="break DNS TTL caching"))
    assert r["status"] == "unsupported" and r["scenario"] is None


def test_breaker_fallback_does_not_report_using_failed_stale_cache_responses():
    spec = board(
        injections=[
            dict(kind="cache_stale", target="cache", strength=1),
            dict(kind="outage", target="cache", strength=1),
        ]
    )
    spec.nodes[0].breaker = True
    spec.nodes[2].capacity = 1000
    r = simulate(spec)
    assert at(r, 6, "cache")["quality"] == 1
    assert at(r, 6, "app")["quality"] == 0
