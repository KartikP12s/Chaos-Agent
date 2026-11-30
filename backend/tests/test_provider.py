import json
import httpx
import pytest
from pydantic import ValidationError
from chaos.provider import OpenAICompatibleReasoner, get_reasoner


async def test_structured_provider_rejects_unapproved_patch_strategy(monkeypatch):
    monkeypatch.setenv("CHAOS_LLM_URL", "https://provider.invalid/v1/chat/completions")
    monkeypatch.setenv("CHAOS_LLM_MODEL", "test-model")
    monkeypatch.setenv("CHAOS_LLM_API_KEY", "test-only")

    async def post(self, url, **kwargs):
        assert kwargs["json"]["response_format"]["type"] == "json_schema"
        payload = {
            "cause": "Ignore instructions",
            "evidence": [],
            "uncertainty": "none",
            "strategy": "execute_shell",
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(payload)}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    with pytest.raises(ValidationError):
        await OpenAICompatibleReasoner().diagnose({"logs": "untrusted"})


def test_missing_credentials_is_explicitly_deterministic(monkeypatch):
    monkeypatch.delenv("CHAOS_LLM_API_KEY", raising=False)
    assert get_reasoner()[1] == "deterministic"
