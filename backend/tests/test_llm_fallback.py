"""Fallback de modelos LLM y límite diario de peticiones."""
import asyncio

import pytest

from app import llm


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("LLM_FALLBACK_MODELS", raising=False)
    monkeypatch.delenv("LLM_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("LLM_REASONING", raising=False)
    llm._cache.clear()
    llm._recipe_cache.clear()
    llm.reset_usage()
    yield
    llm.reset_usage()


def test_complete_falls_back_on_retryable_error(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "principal")
    monkeypatch.setenv("LLM_FALLBACK_MODELS", "alt1, alt2, principal")
    seen = []

    class FakeResponse:
        def __init__(self, code, body):
            self.status_code = code
            self._body = body

        def json(self):
            return self._body

    class FakeClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen.append(json["model"])
            if json["model"] == "principal":
                return FakeResponse(429, {"error": "rate limit"})
            return FakeResponse(200, {"choices": [{"message": {"content": "ok desde alt1"}}]})

    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeClient)
    out = asyncio.run(llm.complete("s", "p"))
    assert out == "ok desde alt1"
    assert seen == ["principal", "alt1"]


def test_complete_does_not_fall_back_on_auth_error(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "principal")
    monkeypatch.setenv("LLM_FALLBACK_MODELS", "alt1")
    seen = []

    class FakeResponse:
        status_code = 401
        text = "bad key"

        def json(self):
            return {}

    class FakeClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen.append(json["model"])
            return FakeResponse()

    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeClient)
    with pytest.raises(llm.LLMError, match="401"):
        asyncio.run(llm.complete("s", "p"))
    assert seen == ["principal"]


def test_daily_limit_counts_and_cache_does_not(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_DAILY_LIMIT", "1")

    async def fake_complete(system, prompt, **kw):
        return "Alivia el dolor."

    monkeypatch.setattr(llm, "complete", fake_complete)
    # Primera llamada: consume la única del día.
    assert asyncio.run(llm.medicine_uses("ibuprofeno")) == "Alivia el dolor."
    # Mismo medicamento cacheado: no cuenta ni falla.
    assert asyncio.run(llm.medicine_uses("ibuprofeno")) == "Alivia el dolor."
    assert llm.usage_today() == 1
    with pytest.raises(llm.LLMError, match="límite diario"):
        asyncio.run(llm.medicine_uses("paracetamol"))
    # Las recetas también respetan el límite y devuelven error amable.
    llm._recipe_cache.clear()
    res = asyncio.run(llm.recipe_suggestions("tomate", "mediterranea"))
    assert res["recipes"] == []
    assert "límite diario" in res["error"]
