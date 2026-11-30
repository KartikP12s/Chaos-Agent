from fastapi.testclient import TestClient
from chaos.api import app
from chaos.engine import Engine
import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("chaos.api.engine", Engine(tmp_path))
    with TestClient(app) as client:
        yield client


def test_plan_does_not_execute(client):
    result = client.post("/api/runs").json()
    assert result["state"] == "awaiting_approval"
    assert result["metrics"] == {}
    assert (
        client.post(
            f"/api/runs/{result['id']}/approve", json={"approved": False}
        ).status_code
        == 422
    )


def test_cross_origin_rejected(client):
    assert (
        client.post("/api/runs", headers={"Origin": "https://evil.example"}).status_code
        == 403
    )


def test_host_rebinding_rejected(client):
    assert client.post("/api/runs", headers={"Host": "evil.example"}).status_code == 403


def test_unknown_report(client):
    assert client.get("/api/runs/unknown/report").status_code == 404


def test_history_and_export(client):
    run = client.post("/api/runs").json()
    assert client.get("/api/runs").json()[0]["id"] == run["id"]
    response = client.get(f"/api/runs/{run['id']}/report")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
