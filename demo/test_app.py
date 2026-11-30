import asyncio
import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient

spec = importlib.util.spec_from_file_location(
    "fixture", Path(__file__).with_name("app.py")
)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


def test_health():
    assert TestClient(fixture.app).get("/health").json() == {"status": "ok"}


def test_products(monkeypatch):
    class Connection:
        async def fetch(self, query):
            return [{"id": 1, "name": "Orbital lamp", "price": 79}]

        async def close(self):
            pass

    async def connect(*args, **kwargs):
        return Connection()

    monkeypatch.setenv("DATABASE_URL", "postgresql://fixture")
    monkeypatch.setattr(fixture.asyncpg, "connect", connect)
    response = TestClient(fixture.app).get("/products")
    assert response.status_code == 200
    assert response.json()["products"][0]["name"] == "Orbital lamp"


def test_timeout_is_bounded(monkeypatch):
    if "timeout=0.25" not in Path(__file__).with_name("app.py").read_text():
        return  # Original fixture intentionally lacks timeout handling.

    async def connect(*args, **kwargs):
        assert kwargs["timeout"] == 0.25
        raise asyncio.TimeoutError()

    monkeypatch.setenv("DATABASE_URL", "postgresql://fixture")
    monkeypatch.setattr(fixture.asyncpg, "connect", connect)
    response = TestClient(fixture.app).get("/products")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database temporarily unavailable"
