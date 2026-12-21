"""Cliente mínimo compatible con OpenAI para funciones puntuales (botiquín y recetas).

La clave vive solo en el entorno del backend (nunca en el frontend):
  LLM_API_KEY        clave de API (también se acepta OPENAI_API_KEY)
  LLM_BASE_URL       URL base compatible con OpenAI (por defecto https://api.openai.com/v1)
  LLM_MODEL          modelo principal (por defecto gpt-4o-mini)
  LLM_FALLBACK_MODELS modelos alternativos separados por coma si el principal falla
  LLM_REASONING      opcional: "off" desactiva el razonamiento (modelos tipo reasoning en
                     OpenRouter) o minimal/low/medium/high para ajustarlo
  LLM_DAILY_LIMIT    tope de peticiones por día (por defecto 45; 0 = sin límite)

Sirve con OpenAI, OpenRouter, Groq, DeepSeek, Gemini (endpoint compatible)…
"""
import json
import os
import re
import threading
from datetime import date
from pathlib import Path

import httpx

from app.database import DATA_DIR
from app.diet import diet_info

_cache: dict[str, str] = {}
_recipe_cache: dict[tuple[str, str], dict] = {}
_usage_lock = threading.Lock()


class LLMError(RuntimeError):
    """Fallo al hablar con el servicio de IA (mensaje apto para el usuario)."""


class _RetryableLLMError(LLMError):
    """Fallo puntual del modelo: se puede intentar con el siguiente."""


def _api_key() -> str:
    return (os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()


def _base_url() -> str:
    return (
        os.environ.get("LLM_BASE_URL") or "https://api.openai.com/v1"
    ).strip().rstrip("/")


def _model() -> str:
    return (os.environ.get("LLM_MODEL") or "gpt-4o-mini").strip()


def _fallback_models() -> list[str]:
    raw = os.environ.get("LLM_FALLBACK_MODELS") or ""
    primary = _model()
    out: list[str] = []
    for name in raw.split(","):
        clean = name.strip()
        if clean and clean != primary and clean not in out:
            out.append(clean)
    return out


def _daily_limit() -> int:
    raw = (os.environ.get("LLM_DAILY_LIMIT") or "45").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        return 45


def _usage_path() -> Path:
    return DATA_DIR / "llm-usage.json"


def _read_usage(today: str) -> int:
    try:
        data = json.loads(_usage_path().read_text())
        if isinstance(data, dict) and data.get("date") == today:
            return int(data.get("count") or 0)
    except Exception:
        pass
    return 0


def usage_today() -> int:
    return _read_usage(date.today().isoformat())


def reset_usage() -> None:
    """Borra el contador diario (útil en pruebas)."""
    try:
        _usage_path().unlink(missing_ok=True)
    except OSError:
        pass


def _reserve_call() -> None:
    """Cuenta una petición del día; falla si se alcanzó el tope configurado."""
    limit = _daily_limit()
    if limit <= 0:
        return
    today = date.today().isoformat()
    with _usage_lock:
        count = _read_usage(today)
        if count >= limit:
            raise LLMError(
                f"Se alcanzó el límite diario de IA ({limit} peticiones). Inténtalo mañana."
            )
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            _usage_path().write_text(
                json.dumps({"date": today, "count": count + 1})
            )
        except OSError:
            pass


def configured() -> bool:
    return bool(_api_key())


def _reasoning() -> dict | None:
    raw = (os.environ.get("LLM_REASONING") or "").strip().lower()
    if not raw:
        return None
    if raw in ("off", "false", "0", "none", "disabled"):
        return {"enabled": False}
    if raw in ("minimal", "low", "medium", "high"):
        return {"effort": raw}
    return None


def config() -> dict:
    if not configured():
        return {"configured": False, "model": ""}
    return {
        "configured": True,
        "model": _model(),
        "fallbacks": _fallback_models(),
        "daily_limit": _daily_limit(),
        "used_today": usage_today(),
    }


async def _complete_with_model(
    model: str,
    key: str,
    system: str,
    prompt: str,
    *,
    max_tokens: int,
    temperature: float,
    timeout: float,
) -> str:
    url = f"{_base_url()}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    reasoning = _reasoning()
    if reasoning:
        payload["reasoning"] = reasoning
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            res = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise _RetryableLLMError("No se pudo conectar con el servicio de IA") from exc
    if res.status_code >= 400:
        msg = f"El servicio de IA respondió con error {res.status_code}"
        if res.status_code in (404, 408, 409, 429, 500, 502, 503, 504):
            raise _RetryableLLMError(msg)
        raise LLMError(msg)
    try:
        content = res.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise _RetryableLLMError("Respuesta inesperada del servicio de IA") from exc
    return str(content or "").strip()


async def complete(
    system: str,
    prompt: str,
    *,
    max_tokens: int = 600,
    temperature: float = 0.2,
    timeout: float = 20,
) -> str:
    """Pide una respuesta de chat; si el modelo falla prueba los alternativos."""
    key = _api_key()
    if not key:
        raise LLMError("Búsqueda con IA no configurada")
    last_err: LLMError | None = None
    for model in [_model(), *_fallback_models()]:
        try:
            return await _complete_with_model(
                model,
                key,
                system,
                prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                timeout=timeout,
            )
        except _RetryableLLMError as exc:
            last_err = exc
            continue
    raise LLMError(str(last_err) if last_err else "El servicio de IA no respondió")


def _clean_answer(text: str) -> str:
    s = " ".join(str(text or "").split()).strip().strip('"“”')
    # Quita prefijos habituales del tipo "Para qué sirve: ..." o "Usos: ...".
    s = re.sub(
        r"^(?:para\s+qu[eé]\s+sirve|sirve\s+para|usos?(?:\s+principales)?)\s*[:：-]\s*",
        "",
        s,
        flags=re.IGNORECASE,
    )
    return s.strip()[:240]


async def medicine_uses(name: str) -> str:
    """Devuelve una frase breve en español sobre para qué sirve un medicamento.

    Cadena vacía si el modelo no reconoce el nombre. Cachea en memoria por nombre.
    """
    clean_name = " ".join(str(name or "").split())[:120]
    if not clean_name:
        return ""
    key = clean_name.lower()
    if key in _cache:
        return _cache[key]
    _reserve_call()
    system = (
        "Eres un asistente de botiquín familiar. Responde en español, de forma breve y clara. "
        "No des dosis, diagnósticos ni consejos médicos."
    )
    prompt = (
        f"Para el medicamento «{clean_name}», responde SOLO con una frase corta "
        "(máximo 160 caracteres) que diga para qué sirve o sus usos principales. "
        "Empieza directamente con el uso, sin repetir el nombre del medicamento. "
        "Si no reconoces el nombre o no es un medicamento, responde exactamente: DESCONOCIDO"
    )
    answer = await complete(system, prompt)
    if not answer or "DESCONOCIDO" in answer.upper():
        _cache[key] = ""
        return ""
    cleaned = _clean_answer(answer)
    _cache[key] = cleaned
    return cleaned


def _extract_json(text: str) -> dict | None:
    """Saca el objeto JSON de la respuesta (tolera ```json y texto alrededor)."""
    s = str(text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\s*```$", "", s)
    try:
        data = json.loads(s)
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    start, end = s.find("{"), s.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(s[start : end + 1])
            if isinstance(data, dict):
                return data
        except ValueError:
            pass
    return None


def _clean_list(value, *, limit: int, max_len: int) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[\n,;]+", value)
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        t = " ".join(str(item or "").split()).strip()
        if not t:
            continue
        out.append(t[:max_len])
        if len(out) >= limit:
            break
    return out


async def recipe_suggestions(
    ingredient: str, diet_type: str = "omnivora"
) -> dict:
    """Pide a un LLM recetas en español con un ingrediente, adaptadas a la dieta.

    Devuelve {configured, recipes:[{title, summary, ingredients, steps}], note, error}.
    Cachea en memoria por (ingrediente, dieta); nunca lanza LLMError (lo devuelve).
    """
    clean = " ".join(str(ingredient or "").split())[:80]
    if not clean or not configured():
        return {
            "configured": configured(),
            "recipes": [],
            "note": "",
            "error": "",
        }
    info = diet_info(diet_type)
    key = (clean.lower(), info["key"])
    if key in _recipe_cache:
        return dict(_recipe_cache[key])
    try:
        _reserve_call()
    except LLMError as exc:
        return {"configured": True, "recipes": [], "note": "", "error": str(exc)}

    avoid = ", ".join(info.get("avoid", [])) or "ninguno"
    limit = ", ".join(info.get("limit", [])) or "ninguno"
    system = (
        "Eres un cocinero de casa que escribe en español. Cuidas las dietas con rigor "
        "y respondes SOLO con JSON válido, sin texto adicional ni markdown."
    )
    prompt = (
        f"Propón hasta 4 recetas sencillas para cocinar con «{clean}» que encajen "
        f"con la dieta {info['label']}.\n"
        f"Evitar: {avoid}.\n"
        f"Con moderación: {limit}.\n"
        "Devuelve un objeto JSON exactamente con esta forma:\n"
        '{"note": "frase breve (máximo 160 caracteres) o cadena vacía", '
        '"recipes": [{"title": "nombre de la receta", '
        '"summary": "frase corta de cómo queda", '
        '"ingredients": ["ingrediente con cantidad", "..."], '
        '"steps": ["paso breve", "..."]}]}\n'
        "Reglas:\n"
        f"- Cada receta debe usar «{clean}» y respetar la dieta.\n"
        "- 3 a 6 ingredientes por receta y 2 a 4 pasos cortos por receta.\n"
        f"- Si «{clean}» no encaja con la dieta, devuelve \"recipes\": [] y explica "
        'en "note" por qué y con qué sustituirlo.\n'
        "- No inventes marcas ni datos médicos."
    )
    try:
        raw = await complete(system, prompt, max_tokens=1600, temperature=0.4, timeout=60)
    except LLMError as exc:
        return {"configured": True, "recipes": [], "note": "", "error": str(exc)}

    data = _extract_json(raw) or {}
    items = data.get("recipes") if isinstance(data.get("recipes"), list) else []
    recipes = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = " ".join(str(item.get("title") or "").split())[:120]
        if not title:
            continue
        summary = " ".join(str(item.get("summary") or "").split())[:240]
        recipes.append(
            {
                "title": title,
                "summary": summary,
                "ingredients": _clean_list(item.get("ingredients"), limit=12, max_len=120),
                "steps": _clean_list(item.get("steps"), limit=8, max_len=240),
            }
        )
        if len(recipes) >= 5:
            break
    note = " ".join(str(data.get("note") or "").split())[:300]
    if not recipes and not note:
        return {
            "configured": True,
            "recipes": [],
            "note": "",
            "error": "La IA no devolvió recetas reconocibles",
        }
    result = {"configured": True, "recipes": recipes, "note": note, "error": ""}
    _recipe_cache[key] = result
    return dict(result)
