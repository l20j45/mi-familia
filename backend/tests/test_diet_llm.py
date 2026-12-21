"""Recetas sugeridas por LLM en la pestaña Dieta."""
import asyncio

import pytest

from app import llm


@pytest.fixture(autouse=True)
def clean_llm(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    llm._cache.clear()
    llm._recipe_cache.clear()
    yield
    llm._recipe_cache.clear()


def _url(member_id, ingredient):
    return f"/api/medical/diets/suggestions?ingredient={ingredient}&member_id={member_id}"


def test_recipe_suggestions_llm_json_and_cache(client, admin, member, monkeypatch):
    # Sin clave configurada: las sugerencias locales funcionan y llm va vacío.
    data = client.get(_url(member["id"], "tomate"), headers=admin).json()
    assert data["ideas"]
    assert data["llm"]["configured"] is False
    assert data["llm"]["recipes"] == []

    monkeypatch.setenv("LLM_API_KEY", "k")
    calls = []

    async def fake_complete(system, prompt, **kw):
        calls.append(prompt)
        return (
            "```json\n"
            '{"note": "", "recipes": [{"title": "Ensalada de tomate", '
            '"summary": "Fresca y rápida", '
            '"ingredients": ["2 tomates", "aceite de oliva"], '
            '"steps": ["Cortar el tomate.", "Aliñar."]}]}\n'
            "```"
        )

    monkeypatch.setattr(llm, "complete", fake_complete)

    r = client.get(_url(member["id"], "tomate"), headers=admin)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ideas"]
    part = data["llm"]
    assert part["configured"] is True
    assert part["error"] == ""
    assert part["recipes"][0]["title"] == "Ensalada de tomate"
    assert part["recipes"][0]["steps"] == ["Cortar el tomate.", "Aliñar."]
    assert len(calls) == 1
    assert "Sin restricciones" in calls[0]
    assert "tomate" in calls[0]

    # Segunda consulta: se sirve de la caché sin volver a llamar al LLM.
    data2 = client.get(_url(member["id"], "tomate"), headers=admin).json()
    assert len(calls) == 1
    assert data2["llm"]["recipes"][0]["title"] == "Ensalada de tomate"


def test_recipe_suggestions_incompatible_and_error(client, admin, member, monkeypatch):
    client.put(
        f"/api/medical/diets/{member['id']}",
        headers=admin,
        json={"diet_type": "vegana", "notes": ""},
    )
    monkeypatch.setenv("LLM_API_KEY", "k")

    async def fake_note(system, prompt, **kw):
        assert "Vegana" in prompt
        return '{"note": "El pollo no encaja en una dieta vegana; prueba con tofu.", "recipes": []}'

    monkeypatch.setattr(llm, "complete", fake_note)
    data = client.get(_url(member["id"], "pollo"), headers=admin).json()
    assert data["llm"]["recipes"] == []
    assert "tofu" in data["llm"]["note"]

    async def boom(system, prompt, **kw):
        raise llm.LLMError("El servicio de IA respondió con error 401")

    monkeypatch.setattr(llm, "complete", boom)
    llm._recipe_cache.clear()
    data = client.get(_url(member["id"], "lentejas"), headers=admin).json()
    assert data["llm"]["error"].startswith("El servicio")
    # Las ideas locales siguen llegando aunque falle la IA.
    assert data["ideas"]


def test_recipe_suggestions_garbage_uses_diet_info(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")

    async def garbage(system, prompt, **kw):
        return "Lo siento, no puedo ayudar con eso."

    monkeypatch.setattr(llm, "complete", garbage)
    res = asyncio.run(llm.recipe_suggestions("tomate", "mediterranea"))
    assert res["recipes"] == []
    assert res["error"] == "La IA no devolvió recetas reconocibles"
    # No se cachea una respuesta inválida.
    assert llm._recipe_cache == {}
