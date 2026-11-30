import pytest
from pydantic import ValidationError
from chaos.cloud import CATALOG, Scenario, simulate, PlanRequest, plan


def scenario(**overrides):
    data = dict(
        nodes=[
            dict(id="api", service="AWS:ecs", capacity=1000, rate=0.08),
            dict(id="db", service="AWS:rds", capacity=1000, rate=0.12),
        ],
        edges=[dict(source="api", target="db")],
        target="db",
        fault="outage",
        intensity=1,
        duration=10,
    )
    data.update(overrides)
    return Scenario(**data)


def test_catalog_has_twenty_services_per_provider():
    assert len({s["id"] for s in CATALOG}) == 60
    for p in ("AWS", "Azure", "GCP"):
        assert sum(s["provider"] == p for s in CATALOG) == 20
    assert all(
        s["pricing_source"].startswith("https://") and s["behavior"] for s in CATALOG
    )


def test_failure_propagates_one_hop_per_tick_and_recovers():
    r = simulate(scenario())
    at = lambda t, id: next(n for n in r["frames"][t]["nodes"] if n["id"] == id)
    assert at(2, "api")["error"] == 0
    assert at(3, "db")["error"] == 1
    assert at(3, "api")["error"] == 0
    assert at(4, "api")["error"] == 1
    assert at(14, "api")["error"] == 0
    assert r["affected"] == 2


def test_circuit_breaker_contains_failure():
    spec = scenario()
    spec.nodes[0].breaker = True
    r = simulate(spec)
    assert r["frames"][5]["error"] == 0
    assert (
        "fallback"
        in next(n for n in r["frames"][5]["nodes"] if n["id"] == "api")["reason"]
    )


def test_queue_buffers_then_applies_backpressure():
    spec = scenario()
    spec.nodes[0].service = "AWS:sqs"
    spec.nodes[0].buffer_seconds = 4
    r = simulate(spec)
    assert r["frames"][5]["error"] == 0
    assert r["frames"][8]["error"] == 1


def test_disconnected_service_unaffected():
    spec = scenario()
    spec.nodes.append(spec.nodes[0].model_copy(update={"id": "other"}))
    assert all(
        next(n for n in f["nodes"] if n["id"] == "other")["error"] == 0
        for f in simulate(spec)["frames"]
    )


def test_cycles_and_unknown_services_rejected():
    with pytest.raises(ValidationError):
        scenario(
            edges=[dict(source="api", target="db"), dict(source="db", target="api")]
        )
    with pytest.raises(ValidationError):
        scenario(target="missing")
    with pytest.raises(ValidationError):
        scenario(nodes=[dict(id="bad", service="unknown")])


def test_retries_raise_request_meter_cost():
    spec = scenario()
    spec.nodes[1].service = "AWS:lambda"
    spec.nodes[1].retries = 3
    r = simulate(spec)
    assert r["frames"][4]["monthly"] > r["baseline_monthly"]


def test_capacity_limits_and_replicas():
    spec = scenario(rps=2000, intensity=0.05)
    first = simulate(spec)["frames"][0]["error"]
    for n in spec.nodes:
        n.replicas = 5
    assert simulate(spec)["frames"][0]["error"] < first


def test_results_are_deterministic():
    assert simulate(scenario()) == simulate(scenario())


async def test_planner_names_target_and_fault_without_execution():
    spec = scenario()
    spec.nodes[1].label = "orders"
    result = await plan(PlanRequest(scenario=spec, instruction="slow orders down"))
    assert result["target"] == "db" and result["fault"] == "latency"
    assert result["mode"] == "deterministic-planner"


async def test_llm_missing_key_is_explicit(monkeypatch):
    from fastapi import HTTPException

    monkeypatch.delenv("CHAOS_LLM_API_KEY", raising=False)
    with pytest.raises(HTTPException) as exc:
        await plan(PlanRequest(scenario=scenario(), use_llm=True))
    assert exc.value.status_code == 400


def test_cache_fallback_and_storage_meter():
    spec = scenario()
    spec.nodes[1].service = "AWS:elasticache"
    assert simulate(spec)["frames"][5]["error"] == 0
    from chaos.cloud import monthly

    node = spec.nodes[1].model_copy(
        update={"service": "AWS:s3", "rate": 0.023, "storage_gb": 100}
    )
    assert monthly(node, 100) == pytest.approx(2.3)


async def test_generic_database_instruction_selects_database():
    result = await plan(
        PlanRequest(scenario=scenario(), instruction="make the database slow")
    )
    assert result["target"] == "db"
    assert result["fault"] == "latency"


def test_autoscaling_delays_capacity_and_increases_hourly_cost():
    spec = scenario(target="api", fault="overload", rps=500, duration=20)
    spec.nodes[0].autoscale = True
    spec.nodes[0].scale_delay = 3
    spec.nodes[0].cooldown = 10
    r = simulate(spec)
    node = lambda t: next(n for n in r["frames"][t]["nodes"] if n["id"] == "api")
    assert node(3)["replicas"] == 1
    assert node(3)["pending_replicas"] > 1
    assert node(6)["replicas"] > 1
    assert node(6)["hourly"] > node(2)["hourly"]
    assert node(6)["error"] <= node(3)["error"]
    assert node(24)["replicas"] > 1  # charged while scale-in starts
    assert any(e["state"] == "scaling" for e in r["events"])
    assert all(
        node(t)["accrued"] >= node(t - 1)["accrued"] for t in range(1, len(r["frames"]))
    )


def test_fixed_compute_does_not_get_fictional_surge_price():
    spec = scenario(target="api", fault="overload", rps=500)
    r = simulate(spec)
    values = [
        next(n for n in f["nodes"] if n["id"] == "api")["hourly"] for f in r["frames"]
    ]
    assert len(set(values)) == 1
    assert r["frames"][0]["accrued"] == 0


def test_forward_load_reaches_downstream_services():
    spec = scenario(target="api", fault="overload", rps=100)
    spec.nodes[0].capacity = 10000
    r = simulate(spec)
    db = lambda t: next(n for n in r["frames"][t]["nodes"] if n["id"] == "db")
    assert db(3)["rps"] == 100
    assert db(4)["rps"] > 100


def test_invalid_autoscaling_bounds_rejected():
    from chaos.cloud import Component

    with pytest.raises(ValidationError):
        Component(
            id="x", service="AWS:ec2", autoscale=True, min_replicas=4, max_replicas=2
        )
