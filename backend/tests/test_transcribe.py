"""Pruebas del dictado por voz (/api/transcribe) con un modelo Whisper simulado."""
import sys
import types
from pathlib import Path

from app.routers import transcribe as tr


class FakeInfo:
    language = "es"
    duration = 2.5


class FakeSeg:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self, segments):
        self.segments = segments
        self.kwargs = None
        self.path = None

    def transcribe(self, path, **kwargs):
        self.path = path
        assert Path(path).exists()
        self.kwargs = kwargs
        return iter(self.segments), FakeInfo()


def test_transcribe_devuelve_texto_y_borra_temporal(client, admin, monkeypatch):
    fake = FakeModel([FakeSeg(" Hola "), FakeSeg(" mundo "), FakeSeg("  ")])
    monkeypatch.setattr(tr, "_get_model", lambda: fake)

    r = client.post(
        "/api/transcribe",
        headers=admin,
        files={"file": ("nota.m4a", b"audio-bytes", "audio/mp4")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["text"] == "Hola mundo"
    assert data["language"] == "es"
    assert data["empty"] is False
    assert data["duration"] == 2.5
    assert fake.kwargs["language"] == "es"
    assert fake.kwargs["vad_filter"] is True
    assert fake.kwargs["beam_size"] == 1
    assert fake.kwargs["without_timestamps"] is True
    assert fake.kwargs["condition_on_previous_text"] is False
    prompt = fake.kwargs["initial_prompt"]
    assert "lista de compras" in prompt
    assert "cita médica" in prompt
    assert "gasté" in prompt
    assert "Admin" in prompt, "incluye los nombres de los miembros"
    assert fake.path.endswith(".m4a")
    assert not Path(fake.path).exists()


def test_transcribe_sin_voz_devuelve_vacio(client, admin, monkeypatch):
    fake = FakeModel([FakeSeg("   ")])
    monkeypatch.setattr(tr, "_get_model", lambda: fake)
    r = client.post(
        "/api/transcribe",
        headers=admin,
        files={"file": ("nota.webm", b"audio-bytes", "audio/webm")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["text"] == ""
    assert data["empty"] is True
    assert not Path(fake.path).exists()


def test_transcribe_valida_formato_y_audio_vacio(client, admin, monkeypatch):
    calls = []
    monkeypatch.setattr(tr, "_get_model", lambda: calls.append(1))

    bad = client.post(
        "/api/transcribe",
        headers=admin,
        files={"file": ("nota.exe", b"x", "application/octet-stream")},
    )
    assert bad.status_code == 422
    assert not calls

    empty = client.post(
        "/api/transcribe",
        headers=admin,
        files={"file": ("nota.webm", b"", "audio/webm")},
    )
    assert empty.status_code == 422
    assert "vacío" in empty.json()["detail"]


def test_transcribe_requiere_sesion(client):
    r = client.post(
        "/api/transcribe",
        files={"file": ("nota.webm", b"x", "audio/webm")},
    )
    assert r.status_code == 401


def test_get_model_configura_hilos_y_reutiliza_el_modelo(monkeypatch):
    calls = []

    class FakeWhisperModel:
        def __init__(self, name, **kwargs):
            calls.append((name, kwargs))

    fake_module = types.SimpleNamespace(WhisperModel=FakeWhisperModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_module)
    monkeypatch.setenv("WHISPER_MODEL", "base")
    monkeypatch.setenv("WHISPER_COMPUTE_TYPE", "int8")
    monkeypatch.setenv("WHISPER_CPU_THREADS", "4")
    monkeypatch.delenv("WHISPER_INITIAL_PROMPT", raising=False)
    monkeypatch.setattr(tr, "_model", None)
    monkeypatch.setattr(tr, "_model_name", None)

    first = tr._get_model()
    second = tr._get_model()
    assert first is second
    assert len(calls) == 1
    name, kwargs = calls[0]
    assert name == "base"
    assert kwargs["compute_type"] == "int8"
    assert kwargs["cpu_threads"] == 4
    assert kwargs["download_root"] == str(tr.WHISPER_DIR)


def test_build_initial_prompt_permite_sobrescribir_con_entorno(monkeypatch):
    monkeypatch.setenv("WHISPER_INITIAL_PROMPT", "Vocabulario propio")
    assert tr.build_initial_prompt(None) == "Vocabulario propio"
    monkeypatch.delenv("WHISPER_INITIAL_PROMPT")
    prompt = tr.build_initial_prompt(None)
    assert "Mi Familia" in prompt
    assert "despensa" in prompt
