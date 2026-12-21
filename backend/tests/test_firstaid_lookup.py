"""Autocompletado de «para qué sirve» del botiquín con un LLM configurable."""
import asyncio

import pytest

from app import llm


@pytest.fixture(autouse=True)
def clean_llm(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    llm._cache.clear()
    yield
    llm._cache.clear()


def test_lookup_requires_auth_and_key(client, admin, monkeypatch):
    assert client.get("/api/medical/firstaid/lookup?name=ibuprofeno").status_code == 401

    status = client.get("/api/medical/firstaid/lookup/status", headers=admin).json()
    assert status["configured"] is False

    r = client.get("/api/medical/firstaid/lookup?name=ibuprofeno", headers=admin)
    assert r.status_code == 503
    assert "LLM_API_KEY" in r.json()["detail"]

    assert client.get(
        "/api/medical/firstaid/lookup?name=x", headers=admin
    ).status_code == 422


def test_lookup_uses_llm_and_caches(client, admin, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    calls = []

    async def fake_complete(system, prompt, **_):
        calls.append(prompt)
        return "Para qué sirve: Alivia el dolor y baja la fiebre."

    monkeypatch.setattr(llm, "complete", fake_complete)

    status = client.get("/api/medical/firstaid/lookup/status", headers=admin).json()
    assert status["configured"] is True

    r = client.get(
        "/api/medical/firstaid/lookup?name=  Ibuprofeno 400 mg ",
        headers=admin,
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["uses"] == "Alivia el dolor y baja la fiebre."
    assert len(calls) == 1
    assert "Ibuprofeno 400 mg" in calls[0]

    # Segunda consulta del mismo nombre: sale de la caché, no vuelve a llamar.
    r2 = client.get(
        "/api/medical/firstaid/lookup?name=ibuprofeno 400 mg", headers=admin
    )
    assert r2.status_code == 200
    assert r2.json()["uses"] == data["uses"]
    assert len(calls) == 1


def test_lookup_unknown_and_errors(client, admin, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    async def unknown(system, prompt, **_):
        return "DESCONOCIDO"

    monkeypatch.setattr(llm, "complete", unknown)
    r = client.get("/api/medical/firstaid/lookup?name=xyz", headers=admin)
    assert r.status_code == 200
    assert r.json()["uses"] == ""

    async def boom(system, prompt, **_):
        raise llm.LLMError("El servicio de IA respondió con error 401")

    llm._cache.clear()
    monkeypatch.setattr(llm, "complete", boom)
    r = client.get("/api/medical/firstaid/lookup?name=paracetamol", headers=admin)
    assert r.status_code == 502
    assert "401" in r.json()["detail"]


def test_complete_against_openai_compatible_endpoint(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("LLM_MODEL", "modelo-prueba")
    monkeypatch.setenv("LLM_REASONING", "off")
    seen = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "  Alivia el dolor  "}}]}

    class FakeClient:
        def __init__(self, timeout):
            seen["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen.update(url=url, headers=headers, payload=json)
            return FakeResponse()

    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeClient)
    out = asyncio.run(llm.complete("sistema", "hola"))
    assert out == "Alivia el dolor"
    assert seen["url"] == "https://example.test/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer k"
    assert seen["payload"]["model"] == "modelo-prueba"
    assert seen["payload"]["reasoning"] == {"enabled": False}
