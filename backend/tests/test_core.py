import asyncio
import shutil
import sys
from pathlib import Path
import pytest
from pydantic import ValidationError
from chaos.analyzer import analyze
from chaos.engine import Engine, ROOT, summarize, verify
from chaos.models import Approval, Experiment
from chaos.patcher import patch
from chaos.provider import DeterministicReasoner
from chaos.store import Store


def test_analysis_finds_real_dependency_and_routes():
    result = analyze(ROOT / "demo/app.py")
    assert {e["path"] for e in result["endpoints"]} == {"/health", "/products"}
    assert result["dependencies"][0]["explicit_timeout"] is False
    assert result["findings"][0]["id"] == "DB-TIMEOUT-001"


@pytest.mark.parametrize(
    "payload",
    [
        {"duration_seconds": 21},
        {"samples": 100},
        {"target": "production"},
        {"fault": "kill"},
        {"extra": "ignored"},
    ],
)
def test_rejects_unsafe_specs(payload):
    with pytest.raises(ValidationError):
        Experiment(**payload)


def test_explicit_approval_required():
    with pytest.raises(ValidationError):
        Approval(approved=False)


def test_patch_is_scoped_and_original_untouched(tmp_path):
    original = ROOT / "demo/app.py"
    before = original.read_text()
    destination = tmp_path / "app.py"
    diff = patch(original, destination)
    assert original.read_text() == before
    assert "+        connection = await asyncpg.connect" in diff
    assert analyze(destination)["findings"] == []
    assert "status_code=503" in destination.read_text()


def test_patch_rejects_unknown_source(tmp_path):
    source = tmp_path / "source.py"
    source.write_text('print("not the trusted fixture")')
    with pytest.raises(ValueError):
        patch(source, tmp_path / "app.py")


def test_verification_requires_all_phases_and_bounded_failures():
    ok = {"status": 200, "latency_ms": 5, "error": None}
    timeout = {"status": 0, "latency_ms": 1201, "error": "ReadTimeout"}
    bounded = {"status": 503, "latency_ms": 260, "error": None}
    measurements = {
        "baseline": [ok],
        "faulted": [timeout],
        "patched_baseline": [ok],
        "patched": [bounded],
        "recovery": [ok],
    }
    assert verify(measurements)
    measurements["patched"] = [{**bounded, "latency_ms": 900}]
    assert not verify(measurements)
    measurements["patched"] = [bounded]
    measurements["recovery"] = []
    assert not verify(measurements)


def test_transport_error_is_not_proof_of_stall():
    ok = {"status": 200, "latency_ms": 5, "error": None}
    m = {
        "baseline": [ok],
        "faulted": [{"status": 0, "latency_ms": 1, "error": "ConnectError"}],
        "patched_baseline": [ok],
        "patched": [{"status": 503, "latency_ms": 250}],
        "recovery": [ok],
    }
    assert not verify(m)


def test_metrics_do_not_count_503_as_success():
    stats = summarize(
        [
            {"status": 200, "latency_ms": 10},
            {"status": 503, "latency_ms": 260},
            {"status": 0, "latency_ms": 1201},
        ]
    )
    assert stats["success_rate"] == 33.3
    assert stats["timeouts"] == 1
    assert stats["p95_ms"] == 1201


def test_history_and_restart_interrupt(tmp_path):
    engine = Engine(tmp_path)
    run = engine.plan()
    run["state"] = "injecting"
    engine.store.save(run)
    reloaded = Engine(tmp_path).store.get(run["id"])
    assert reloaded["state"] == "interrupted"
    assert not reloaded["verified"]


async def test_provider_labels_uncertainty():
    diagnosis = await DeterministicReasoner().diagnose({})
    assert diagnosis.strategy == "bounded_database_timeout"
    assert "untested" in diagnosis.uncertainty


async def test_unhealthy_baseline_never_injects(monkeypatch, tmp_path):
    import chaos.engine as module

    engine = Engine(tmp_path)
    calls = []

    async def reset():
        calls.append("reset")

    async def fault(spec):
        calls.append("fault")

    async def sample(url, count):
        return [{"status": 500, "latency_ms": 2, "error": None}]

    async def command(*args, **kwargs):
        return "mock logs"

    monkeypatch.setattr(engine, "reset", reset)
    monkeypatch.setattr(engine, "fault", fault)

    async def validate_fixture(expected_hash):
        pass

    monkeypatch.setattr(module, "validate_fixture", validate_fixture)
    monkeypatch.setattr(module, "sample", sample)
    monkeypatch.setattr(module, "command", command)
    run = engine.plan()
    await engine.execute(run)
    assert run["state"] == "failed"
    assert "fault" not in calls
    assert calls.count("reset") == 2


async def test_cancellation_cleans_up(monkeypatch, tmp_path):
    import chaos.engine as module

    engine = Engine(tmp_path)
    reset_calls = []
    started = asyncio.Event()

    async def reset():
        reset_calls.append(True)

    async def sample(url, count):
        started.set()
        await asyncio.sleep(30)

    async def command(*args, **kwargs):
        return "mock logs"

    monkeypatch.setattr(engine, "reset", reset)

    async def validate_fixture(expected_hash):
        pass

    monkeypatch.setattr(module, "validate_fixture", validate_fixture)
    monkeypatch.setattr(module, "sample", sample)
    monkeypatch.setattr(module, "command", command)
    run = engine.plan()
    engine.launch(run)
    await started.wait()
    await engine.stop()
    assert engine.store.get(run["id"])["state"] == "stopped"
    assert len(reset_calls) >= 2
    assert engine.active is None

async def test_preflight_rejects_source_changed_after_approval():
    from chaos.engine import validate_fixture
    with pytest.raises(RuntimeError, match='changed after planning'):
        await validate_fixture('not-the-approved-source')

async def test_preflight_rejects_stale_image(monkeypatch):
    import hashlib
    import chaos.engine as module
    async def command(*args, **kwargs):
        return 'stale-image-hash'
    monkeypatch.setattr(module, 'command', command)
    expected = hashlib.sha256((ROOT / 'demo/app.py').read_bytes()).hexdigest()
    with pytest.raises(RuntimeError, match='Running image differs'):
        await module.validate_fixture(expected)

@pytest.mark.parametrize('quote', ["'", '"'])
def test_patch_accepts_equivalent_quote_styles(tmp_path, quote):
    text = (ROOT / 'demo/app.py').read_text()
    text = text.replace('os.environ["DATABASE_URL"]', 'os.environ[' + quote + 'DATABASE_URL' + quote + ']')
    source = tmp_path / 'source.py'
    source.write_text(text)
    destination = tmp_path / 'patched.py'
    patch(source, destination)
    assert analyze(destination)['findings'] == []
