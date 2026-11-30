import json
import pytest
import httpx
from pydantic import ValidationError
from chaos.behavior_program import Action, Behavior, evaluate, schema_resources
from chaos.cloud import Scenario, simulate
from chaos.scenario_chat import Chat, chat


def program(**changes):
    value = dict(
        title="Orders read failure",
        protocol="sql",
        rules=[
            dict(
                resource="orders",
                operation="SELECT",
                actions=[
                    dict(
                        type="error",
                        code="42P01",
                        message='relation "orders" does not exist',
                    )
                ],
            )
        ],
        traffic=[
            dict(resource="orders", operation="SELECT", share=0.5),
            dict(resource="orders", operation="INSERT", share=0.25),
            dict(resource="products", operation="SELECT", share=0.25),
        ],
    )
    value.update(changes)
    return Behavior(**value)


def board(p=None, **extra):
    value = dict(
        nodes=[
            dict(id="checkout", service="AWS:ec2", capacity=10000),
            dict(id="reports", service="AWS:lambda", capacity=10000),
            dict(id="db", service="AWS:rds", label="Store database", capacity=10000),
        ],
        edges=[
            dict(source="checkout", target="db"),
            dict(source="reports", target="db"),
        ],
        target="db",
        rps=12,
        duration=8,
    )
    if p:
        value["injections"] = [
            dict(
                kind="behavior",
                target="db",
                program=p.model_dump(),
                strength=1,
                duration=8,
            )
        ]
    value.update(extra)
    return Scenario(**value)


def at(result, t, node):
    return next(n for n in result["frames"][t]["nodes"] if n["id"] == node)


def test_selectors_preserve_writes_other_tables_and_other_callers():
    p = program()
    p.rules[0].caller = "checkout"
    r = evaluate(p, {"checkout": 12, "reports": 12}, {}, True)
    assert r["error"] == 0.25
    assert r["by_caller"] == {"checkout": 0.5, "reports": 0}
    assert [
        (t["operation"], t["resource"], t["caller"], t["code"]) for t in r["traces"]
    ] == [("SELECT", "orders", "checkout", "42P01")]


def test_nth_gate_and_after_threshold_are_counted_across_ticks():
    p = program(traffic=[dict(resource="orders", operation="SELECT")])
    p.rules[0].every_n = 3
    p.rules[0].after_calls = 4
    counters = {}
    assert evaluate(p, {"external": 4}, counters, False)["error"] == 0
    assert evaluate(p, {"external": 4}, counters, True)["affected_calls"] == 0
    assert (
        evaluate(p, {"external": 4}, counters, True)["affected_calls"] == 1
    )  # sixth call
    assert (
        evaluate(p, {"external": 4}, counters, True)["affected_calls"] == 2
    )  # ninth, twelfth
    assert evaluate(p, {"external": 4}, counters, False)["error"] == 0


def test_custom_effects_reach_only_selected_caller_then_recover():
    p = program()
    p.rules[0].caller = "checkout"
    r = simulate(board(p))
    assert at(r, 2, "db")["error"] == 0
    assert at(r, 3, "db")["error"] == 0.25
    assert at(r, 4, "checkout")["error"] == 0.5
    assert at(r, 4, "reports")["error"] == 0
    assert "SELECT orders" in at(r, 3, "db")["mechanism_story"]
    assert "migration creating orders" in at(r, 3, "db")["mechanism_advice"]
    assert "42P01" in at(r, 4, "checkout")["mechanism_story"]
    assert "affected" not in at(r, 4, "reports")["mechanism_story"]
    assert at(r, 12, "checkout")["error"] == 0
    assert at(r, 12, "db")["behavior_trace"] == []


def test_delay_plus_error_is_scoped_and_uses_actual_delay():
    p = program(traffic=[dict(resource="orders", operation="SELECT")])
    p.rules[0].caller = "checkout"
    p.rules[0].actions.insert(0, Action(type="delay", delay_ms=1200))
    p = Behavior.model_validate(p.model_dump())
    r = simulate(board(p))
    assert at(r, 3, "db")["behavior_delay"] == 600
    assert at(r, 4, "checkout")["latency"] - at(r, 2, "checkout")["latency"] == 1200
    assert at(r, 4, "reports")["latency"] == at(r, 2, "reports")["latency"]
    assert at(r, 3, "db")["behavior_trace"][0]["delay_ms"] == 1200


@pytest.mark.parametrize(
    "mutation",
    [
        "cdn",
        "missingcaller",
        "badcode",
        "overlap",
        "duplicatetraffic",
        "shares",
        "emptytimeout",
    ],
)
def test_invalid_programs_cannot_enter_simulator(mutation):
    p = program()
    values = board().model_dump()
    if mutation == "cdn":
        values["nodes"][2]["service"] = "AWS:cloudfront"
    if mutation == "missingcaller":
        p.rules[0].caller = "ghost"
    if mutation == "badcode":
        p.rules[0].actions[0].code = "00000"
    if mutation == "overlap":
        p.rules.append(p.rules[0].model_copy())
    if mutation == "duplicatetraffic":
        p.traffic.append(p.traffic[0].model_copy())
    if mutation == "shares":
        p.traffic[0].share = 1
    if mutation == "emptytimeout":
        p.rules[0].actions[0].type = "timeout"
    values["injections"] = [dict(kind="behavior", target="db", program=p.model_dump())]
    with pytest.raises(ValidationError):
        Scenario(**values)


async def test_exact_reported_rds_request_clarifies_table_then_custom_error():
    schema = {
        "db": {
            "schema.sql": "CREATE TABLE orders(id int); CREATE TABLE products(id int);"
        }
    }
    a = await chat(
        Chat(
            scenario=board(),
            message="actually make the rds table return an error when called on",
            schema_files=schema,
        )
    )
    assert a["status"] == "clarify" and a["question"]["field"] == "resource"
    assert a["draft"][0]["target"] == "db" and a["draft"][0]["kind"] == "behavior"
    assert [o["value"] for o in a["question"]["options"]] == ["orders", "products"]
    b = await chat(
        Chat(
            scenario=board(),
            draft=a["draft"],
            schema_files=schema,
            choice=dict(step=0, field="resource", value="orders"),
        )
    )
    assert b["question"]["field"] == "error"
    c = await chat(
        Chat(
            scenario=board(),
            draft=b["draft"],
            choice=dict(
                step=0,
                field="error",
                value="P1001|custom inventory transaction rejected",
            ),
        )
    )
    assert c["status"] == "ready"
    assert (
        c["scenario"]["injections"][0]["program"]["rules"][0]["actions"][0]["code"]
        == "P1001"
    )
    assert "Declared synthetic workload" in " ".join(c["assumptions"])
    assert at(simulate(Scenario(**c["scenario"])), 3, "db")["error"] == 1


async def test_rds_intent_does_not_inherit_old_cache_target():
    r = await chat(
        Chat(
            scenario=board(),
            draft=[dict(kind="outage", target="checkout")],
            message="make the rds table return an error when called on",
        )
    )
    assert r["draft"][0]["target"] == "db" and r["question"]["field"] == "resource"


async def test_llm_authors_novel_call_program_and_service_alias_is_resolved(
    monkeypatch,
):
    original = httpx.AsyncClient
    p = program(title="Delay a checkout read, then reject each fourth call")
    p.rules[0].caller = "checkout"
    p.rules[0].every_n = 4
    p.rules[0].after_calls = 2
    from chaos.behavior_program import Action

    p.rules[0].actions.insert(0, Action(type="delay", delay_ms=1750))

    def provider(request):
        payload = json.loads(request.content)
        assert "not merely classify" in payload["messages"][0]["content"]
        inventory = json.loads(payload["messages"][1]["content"])["architecture"]
        db = next(n for n in inventory if n["id"] == "db")
        assert db["tables_from_uploaded_schema"] == [
            {"name": "orders", "source": "schema.sql"}
        ]
        assert "PRIVATE-SOURCE-TOKEN" not in request.content.decode()
        result = dict(
            explanation="A targeted response program.",
            steps=[
                dict(kind="behavior", target="RDS", strength=1, program=p.model_dump())
            ],
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(result)}}]}
        )

    monkeypatch.setenv("CHAOS_LLM_API_KEY", "test-only")
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(provider), **kw),
    )
    r = await chat(
        Chat(
            scenario=board(),
            use_llm=True,
            message="Reject every fourth orders read from checkout after a 1750ms wait; keep inserts and reports working.",
            schema_files={
                "db": {
                    "schema.sql": "-- PRIVATE-SOURCE-TOKEN\nCREATE TABLE orders(id int);"
                }
            },
        )
    )
    assert r["status"] == "ready", r
    assert r["draft"][0]["target"] == "db"
    assert r["draft"][0]["program"]["rules"][0]["every_n"] == 4
    result = simulate(Scenario(**r["scenario"]))
    trace = at(result, 3, "db")["behavior_trace"][0]
    assert trace["delay_ms"] == 1750 and trace["affected_calls"] == 1
    assert at(result, 4, "reports")["error"] == 0


def test_http_program_does_not_require_a_new_fault_enum():
    p = Behavior(
        title="Reject checkout POST after login",
        protocol="http",
        rules=[
            dict(
                resource="/checkout",
                operation="POST",
                every_n=2,
                actions=[
                    dict(
                        type="error",
                        code="409",
                        message="Inventory reservation conflict",
                    )
                ],
            )
        ],
        traffic=[
            dict(resource="/checkout", operation="POST", share=0.5),
            dict(resource="/login", operation="POST", share=0.5),
        ],
    )
    spec = Scenario(
        nodes=[
            dict(id="gateway", service="AWS:apigateway", capacity=10000),
            dict(id="handler", service="AWS:lambda", capacity=10000),
        ],
        edges=[dict(source="gateway", target="handler")],
        target="handler",
        rps=100,
        injections=[
            dict(kind="behavior", target="handler", strength=1, program=p.model_dump())
        ],
    )
    r = simulate(spec)
    assert at(r, 3, "handler")["error"] == 0.25
    assert at(r, 3, "handler")["behavior_trace"][0]["code"] == "409"
    assert at(r, 4, "gateway")["error"] == 0.25


def test_schema_names_are_read_not_executed_and_comments_excluded():
    assert schema_resources(
        {
            "seed.sql": "-- CREATE TABLE fake(id int);\nCREATE TABLE IF NOT EXISTS public.orders(id int); /* CREATE TABLE nope(x int); */",
            "source.py": "CREATE TABLE wrong(id int)",
        }
    ) == [dict(name="public.orders", source="seed.sql")]


def test_fractional_request_mass_is_not_lost_at_nth_call_boundary():
    p = program(traffic=[dict(resource="orders", operation="SELECT")])
    p.rules[0].every_n = 3
    counters = {}
    affected = sum(
        evaluate(p, {"external": 0.5}, counters, True)["affected_calls"]
        for _ in range(6)
    )
    assert affected == 1


@pytest.mark.parametrize(
    "service,protocol,operation",
    [
        ("AWS:ebs", "storage", "GET"),
        ("AWS:sns", "queue", "RECEIVE"),
        ("AWS:s3", "storage", "QUERY"),
    ],
)
def test_family_names_do_not_imply_unsupported_service_operations(
    service, protocol, operation
):
    p = Behavior(
        protocol=protocol,
        rules=[
            dict(
                resource="example",
                operation=operation,
                actions=[dict(type="timeout", delay_ms=1500)],
            )
        ],
        traffic=[dict(resource="example", operation=operation)],
    )
    with pytest.raises(ValidationError):
        Scenario(
            nodes=[dict(id="target", service=service)],
            edges=[],
            target="target",
            injections=[dict(kind="behavior", target="target", program=p.model_dump())],
        )


def test_timeout_is_a_terminal_failure_with_a_specific_wait():
    p = program(traffic=[dict(resource="orders", operation="SELECT")])
    p.rules[0].actions = [Action(type="timeout", delay_ms=1250)]
    r = evaluate(p, {"external": 12}, {}, True)
    assert r["error"] == 1 and r["delay_ms"] == 1250
    assert r["traces"][0]["outcome"] == "timeout"


async def test_ambiguous_rds_alias_offers_real_database_nodes():
    values = board().model_dump()
    values["nodes"].append(dict(id="archive", service="AWS:rds", label="Archive"))
    r = await chat(
        Chat(scenario=Scenario(**values), message="make the rds table return an error")
    )
    assert r["question"]["field"] == "target"
    assert {v["value"] for v in r["question"]["options"]} == {"db", "archive"}


async def test_label_is_not_confused_with_generic_cache_word():
    spec = Scenario(
        nodes=[
            dict(id="app", label="Web", service="AWS:ec2"),
            dict(id="cache", label="Catalog cache", service="AWS:elasticache"),
        ],
        edges=[],
        target="app",
    )
    r = await chat(Chat(scenario=spec, message="make Web cache entries expire early"))
    assert "not compatible" in r["message"]


async def test_oversized_detail_is_a_validation_error_not_server_failure():
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        await chat(
            Chat(
                scenario=board(),
                draft=[
                    dict(kind="behavior", target="db", program=program().model_dump())
                ],
                choice=dict(step=0, field="resource", value="x" * 170),
            )
        )
    assert error.value.status_code == 422
