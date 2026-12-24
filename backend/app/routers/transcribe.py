"""Voice note transcription using local Whisper (faster-whisper).

The model is lazy-loaded on first use and cached on disk; it is also preloaded
in a background thread at startup so the first dictation does not wait ~50 s.
On a Raspberry Pi use a small model via the WHISPER_MODEL env var (e.g. "base"
or "small") and WHISPER_COMPUTE_TYPE (default "int8" for CPU).
"""
import logging
import os
import tempfile
import threading
import time
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.database import DATA_DIR
from app.deps import CurrentMember

logger = logging.getLogger("app.transcribe")

router = APIRouter(prefix="/api/transcribe", tags=["transcribe"])

_model = None
_model_name = None
_model_lock = threading.Lock()
WHISPER_DIR = DATA_DIR / "whisper"

ALLOWED = {".webm", ".mp3", ".m4a", ".wav", ".ogg", ".mp4", ".mpeg", ".mpga"}
DEFAULT_EXT = ".webm"
MAX_SIZE = 15 * 1024 * 1024


def _wanted_model() -> str:
    return os.environ.get("WHISPER_MODEL", "base")


def _get_model():
    """Devuelve el modelo cargado una sola vez (aunque lleguen peticiones a la vez)."""
    global _model, _model_name
    name = _wanted_model()
    if _model is not None and _model_name == name:
        return _model
    with _model_lock:
        if _model is not None and _model_name == name:
            return _model
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            raise HTTPException(
                status_code=501,
                detail="Transcripción no disponible: instala faster-whisper (pip install faster-whisper)",
            )
        compute_type = os.environ.get("WHISPER_COMPUTE_TYPE", "int8") or "auto"
        started = time.monotonic()
        try:
            model = WhisperModel(
                name,
                device="auto",
                compute_type=compute_type,
                download_root=str(WHISPER_DIR),
            )
        except Exception:
            logger.exception("No se pudo cargar Whisper (%s, %s)", name, compute_type)
            raise HTTPException(
                status_code=503,
                detail="No se pudo cargar el modelo de voz. Revisa los logs del servidor.",
            )
        _model = model
        _model_name = name
        logger.info(
            "Whisper %s cargado en %.1fs (compute_type=%s)",
            name,
            time.monotonic() - started,
            compute_type,
        )
        return _model


def preload_model() -> None:
    """Precarga el modelo en segundo plano al arrancar el backend."""
    if os.environ.get("WHISPER_PRELOAD", "1") == "0":
        return
    try:
        _get_model()
    except Exception as exc:  # nunca debe tumbar el arranque
        logger.info("Whisper no precargado: %s", exc)


@router.post("")
def transcribe(
    file: UploadFile = File(...),
    _: CurrentMember = ...,
    language: str = "es",
) -> dict:
    ext = Path(file.filename or "").suffix.lower()
    if ext and ext not in ALLOWED:
        raise HTTPException(status_code=422, detail=f"Formato de audio no soportado: {ext}")
    if not ext:
        ext = DEFAULT_EXT

    model = _get_model()
    started = time.monotonic()
    fd, tmp_name = tempfile.mkstemp(prefix="fw_audio_", suffix=ext)
    tmp_path = Path(tmp_name)
    size = 0
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_SIZE:
                    raise HTTPException(status_code=413, detail="Audio demasiado largo (máx 15 MB)")
                out.write(chunk)
        if size == 0:
            raise HTTPException(status_code=422, detail="El audio está vacío")

        segments, info = model.transcribe(
            str(tmp_path),
            language=None if language in ("auto", "") else language,
            vad_filter=True,
            beam_size=1,
        )
        text = " ".join(
            seg.text.strip() for seg in segments if getattr(seg, "text", None) and seg.text.strip()
        ).strip()
        elapsed = time.monotonic() - started
        duration = float(getattr(info, "duration", 0) or 0)
        detected = getattr(info, "language", language)
        logger.info(
            "transcribe: %.2fs audio=%.1fs bytes=%d chars=%d lang=%s",
            elapsed,
            duration,
            size,
            len(text),
            detected,
        )
        return {
            "text": text,
            "language": detected,
            "duration": round(duration, 2),
            "empty": not text,
        }
    finally:
        tmp_path.unlink(missing_ok=True)
