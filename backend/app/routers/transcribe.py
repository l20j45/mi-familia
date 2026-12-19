"""Voice note transcription using local Whisper (faster-whisper).

The model is lazy-loaded on first use and cached on disk; on a Raspberry Pi
use a small model via the WHISPER_MODEL env var (e.g. "base" or "small").
"""
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.database import DATA_DIR
from app.deps import CurrentMember

router = APIRouter(prefix="/api/transcribe", tags=["transcribe"])

_model = None
_model_name = None
WHISPER_DIR = DATA_DIR / "whisper"

ALLOWED = {".webm", ".mp3", ".m4a", ".wav", ".ogg", ".mp4", ".mpeg", ".mpga"}
MAX_SIZE = 15 * 1024 * 1024


def _get_model():
    global _model, _model_name
    name = os.environ.get("WHISPER_MODEL", "base")
    if _model is None or _model_name != name:
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            raise HTTPException(
                status_code=501,
                detail="Transcripción no disponible: instala faster-whisper (pip install faster-whisper)",
            )
        _model = WhisperModel(
            name,
            device="auto",
            compute_type="auto",
            download_root=str(WHISPER_DIR),
        )
        _model_name = name
    return _model


@router.post("")
def transcribe(
    file: UploadFile = File(...),
    _: CurrentMember = ...,
    language: str = "es",
) -> dict:
    ext = Path(file.filename or "").suffix.lower()
    if ext and ext not in ALLOWED:
        raise HTTPException(status_code=422, detail=f"Formato de audio no soportado: {ext}")

    model = _get_model()

    tmp_dir = Path(tempfile.gettempdir())
    tmp_path = tmp_dir / f"fw_audio_{os.getpid()}_{file.filename or 'nota.webm'}"
    size = 0
    try:
        with tmp_path.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_SIZE:
                    raise HTTPException(status_code=413, detail="Audio demasiado largo (máx 15 MB)")
                out.write(chunk)

        segments, info = model.transcribe(
            str(tmp_path),
            language=None if language in ("auto", "") else language,
            vad_filter=True,
        )
        text = " ".join(seg.text.strip() for seg in segments).strip()
        return {"text": text, "language": info.language}
    finally:
        tmp_path.unlink(missing_ok=True)
