import io, json, zipfile
import pytest
from pydantic import ValidationError
from chaos.experiments.models import Project, Target, Experiment, RequestSpec
from chaos.experiments.api import unpack_zip, event_for, normalize, check, compare
from chaos.experiments.broker import Broker, resolve_target
from chaos.experiments import store


def zip_of(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, source in files.items():
            z.writestr(name, source)
    return buf.getvalue()


@pytest.mark.parametrize(
    "name",
    [
        "../app.py",
        "/app.py",
        "a/../app.py",
        "a\\app.py",
        "./app.py",
        ".",
        "vendor/app.py",
        "nested/faultline_backend.py",
        ".env.local",
    ],
)
def test_project_rejects_unsafe_paths(name):
    with pytest.raises(ValidationError):
        Project(name="test", files={name: "x"})


@pytest.mark.parametrize(
    "name", ["../app.py", "/repo/app.py", "repo/../app.py", "repo\\app.py"]
)
def test_zip_checks_original_path_before_stripping(name):
    with pytest.raises(ValueError):
        unpack_zip(zip_of({name: "bad"}))


def test_import_strips_repo_and_excludes_credentials():
    files, skipped = unpack_zip(
        zip_of(
            {
                "repo/app.py": "pass",
                "repo/.env": "SECRET",
                "repo/node_modules/pkg/a.js": "x",
            }
        )
    )
    assert files == {"app.py": "pass"}
    assert ".env" in skipped


def test_gateway_contract_and_response_validation():
    event = event_for(
        RequestSpec(
            method="POST", path="/checkout", query={"q": "a b"}, body={"sku": "tee"}
        ),
        "request",
    )
    assert (
        event["version"] == "2.0"
        and event["requestContext"]["http"]["method"] == "POST"
    )
    assert event["rawQueryString"] == "q=a+b" and json.loads(event["body"]) == {
        "sku": "tee"
    }
    assert normalize({"statusCode": 201, "body": '{"ok":true}'})["json"] == {"ok": True}
    with pytest.raises(ValueError):
        normalize({"statusCode": "200", "body": {}})


def test_business_assertion_catches_success_status_with_wrong_semantics():
    exp = Experiment(
        project_id="p", expected_json_path="checkout_enabled", expected_json_value=False
    )
    row = {
        "elapsed_ms": 5,
        "response": {"status": 200, "json": {"checkout_enabled": True}},
    }
    assert check(row, exp)[-1]["passed"] is False


async def test_nth_call_injection_and_recovery():
    exp = Experiment(
        project_id="p",
        fault={"kind": "status", "target": "inventory", "status": 429, "every_n": 2},
    )
    b = Broker(exp, {}, "fault")
    assert (await b.call({"target": "inventory"}))["status"] == 200
    assert (await b.call({"target": "inventory"}))["status"] == 429
    assert b.calls[1]["transport"] == "injected-response"
    assert (await Broker(exp, {}, "recovery").call({"target": "inventory"}))[
        "status"
    ] == 200


async def test_timeout_records_failure_at_call_site():
    b = Broker(Experiment(project_id="p", fault={"kind": "timeout"}), {}, "fault")
    with pytest.raises(TimeoutError):
        await b.call({"target": "inventory", "source": {"file": "app.py", "line": 3}})
    assert b.calls[0]["source"]["line"] == 3 and b.calls[0]["injected"]


async def test_http_method_scope_applies_even_to_injected_calls():
    target = Target(name="inventory", url="https://example.com/api", authorized=True)
    b = Broker(
        Experiment(project_id="p", mode="connected"), {"inventory": target}, "fault"
    )
    with pytest.raises(ValueError, match="method"):
        await b.call({"target": "inventory", "method": "DELETE"})


async def test_private_target_requires_explicit_access():
    with pytest.raises(ValueError, match="private"):
        await resolve_target(
            Target(
                name="inventory",
                url="http://127.0.0.1:8091/api/products",
                authorized=True,
            )
        )
    url, host, _ = await resolve_target(
        Target(
            name="inventory",
            url="http://127.0.0.1:8091/api/products",
            authorized=True,
            allow_private=True,
        )
    )
    assert url == "http://127.0.0.1:8091/api/products" and host == "127.0.0.1:8091"


async def test_metadata_blocked_even_with_private_access():
    with pytest.raises(ValueError):
        await resolve_target(
            Target(
                name="inventory",
                url="http://169.254.169.254/latest",
                authorized=True,
                allow_private=True,
            )
        )


def test_comparison_rejects_changed_fault_or_workload(tmp_path, monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setattr(store, "ROOT_DIR", tmp_path)
    a = store.write("runs", {"status": "complete", "comparison_key": "a"})
    b = store.write("runs", {"status": "complete", "comparison_key": "b"})
    with pytest.raises(HTTPException) as err:
        compare(a["id"], b["id"])
    assert err.value.status_code == 422


def test_zip_api_persists_multi_file_project_and_openapi_extracts_route(
    tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient
    from chaos.api import app

    monkeypatch.setattr(store, "ROOT_DIR", tmp_path)
    client = TestClient(app)
    archive = zip_of(
        {
            "repo/faultline.json": json.dumps(
                {"name": "Shop", "runtime": "node", "handler": "src/index.mjs.handler"}
            ),
            "repo/src/index.mjs": "export async function handler(e){return e}",
            "repo/lib.js": "export const version=1",
        }
    )
    result = client.post("/api/experiments/import/zip", content=archive)
    assert result.status_code == 200, result.text
    project = result.json()["project"]
    assert project["handler"] == "src/index.mjs.handler" and len(project["files"]) == 3
    assert (
        client.get("/api/experiments/projects/" + project["id"]).json()["revision"]
        == project["revision"]
    )
    spec = {
        "openapi": "3.0.3",
        "paths": {
            "/checkout": {
                "post": {
                    "requestBody": {
                        "content": {"application/json": {"example": {"sku": "tee-m"}}}
                    }
                }
            }
        },
    }
    imported = client.post("/api/experiments/import/openapi", json=spec)
    assert imported.json()["routes"][0]["body"] == {"sku": "tee-m"}
    bad = client.post(
        "/api/experiments/import/zip", content=zip_of({"../app.py": "pass"})
    )
    assert bad.status_code == 422
