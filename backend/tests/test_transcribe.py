"""Pruebas del dictado por voz (/api/transcribe) con un modelo Whisper simulado."""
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
