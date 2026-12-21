"""Cliente mínimo compatible con OpenAI para funciones puntuales (botiquín).

La clave vive solo en el entorno del backend (nunca en el frontend):
  LLM_API_KEY   clave de API (también se acepta OPENAI_API_KEY)
  LLM_BASE_URL  URL base compatible con OpenAI (por defecto https://api.openai.com/v1)
  LLM_MODEL     modelo a usar (por defecto gpt-4o-mini)

Sirve con OpenAI, OpenRouter, Groq, DeepSeek, Gemini (endpoint compatible)…
"""
import os
import re

import httpx

_cache: dict[str, str] = {}


class LLMError(RuntimeError):
    """Fallo al hablar con el servicio de IA (mensaje apto para el usuario)."""


def _api_key() -> str:
    return (os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()


def _base_url() -> str:
    return (
        os.environ.get("LLM_BASE_URL") or "https://api.openai.com/v1"
    ).strip().rstrip("/")


def _model() -> str:
    return (os.environ.get("LLM_MODEL") or "gpt-4o-mini").strip()


def configured() -> bool:
    return bool(_api_key())


def config() -> dict:
    return {"configured": configured(), "model": _model() if configured() else ""}


async def complete(
    system: str,
    prompt: str,
    *,
    max_tokens: int = 120,
    temperature: float = 0.2,
) -> str:
    """Pide una respuesta de chat al proveedor configurado."""
    key = _api_key()
    if not key:
        raise LLMError("Búsqueda con IA no configurada")
    url = f"{_base_url()}/chat/completions"
    payload = {
        "model": _model(),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            res = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise LLMError("No se pudo conectar con el servicio de IA") from exc
    if res.status_code >= 400:
        raise LLMError(f"El servicio de IA respondió con error {res.status_code}")
    try:
        content = res.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError("Respuesta inesperada del servicio de IA") from exc
    return str(content or "").strip()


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
