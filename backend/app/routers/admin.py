"""Estado del servidor para administradores (tarjeta en Ajustes)."""
from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException
from sqlmodel import select

from app.database import DATA_DIR
from app.deps import CurrentMember, SessionDep
from app.models import FcmToken, Member, PushSubscription

router = APIRouter(prefix="/api/admin", tags=["admin"])

APP_VERSION = "1.7.23"
_STARTED_AT = time.time()


def _require_admin(member: Member) -> None:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede ver el estado del servidor"
        )


def _dir_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


def _db_size() -> int:
    size = 0
    for suffix in ("", "-wal", "-shm"):
        try:
            size += (DATA_DIR / f"app.db{suffix}").stat().st_size
        except OSError:
            pass
    return size


def _last_backup() -> dict | None:
    """Copia más reciente en BACKUP_DIR (montada en /backups en Docker)."""
    folder_raw = os.environ.get("BACKUP_DIR", "").strip()
    if not folder_raw:
        return None
    folder = Path(folder_raw)
    if not folder.is_dir():
        return None
    best: tuple[float, str] | None = None
    for pattern in ("app-*.sqlite", "app-*.db", "*.sqlite", "*.db"):
        for file in folder.glob(pattern):
            try:
                mtime = file.stat().st_mtime
            except OSError:
                continue
            # Desempate por nombre (app-AAAA-MM-DD): dos copias en el mismo
            # segundo no deben devolver la más vieja de forma aleatoria.
            key = (mtime, file.name)
            if best is None or key > best:
                best = key
    if best is None:
        return None
    mtime, name = best
    file = folder / name
    try:
        size = file.stat().st_size
    except OSError:
        size = 0
    return {
        "name": file.name,
        "bytes": size,
        "modified_at": datetime.fromtimestamp(mtime, timezone.utc).isoformat(),
        "minutes_ago": max(0, int((time.time() - mtime) // 60)),
    }


def _android_update() -> dict | None:
    version_file = DATA_DIR / "app-version.json"
    if not version_file.exists():
        return None
    try:
        info = json.loads(version_file.read_text())
        return {
            "versionName": str(info.get("versionName") or ""),
            "versionCode": int(info.get("versionCode") or 0),
            "apkAvailable": (DATA_DIR / "mi-familia.apk").exists(),
        }
    except Exception:
        return None


@router.get("/status")
def admin_status(session: SessionDep, member: CurrentMember) -> dict:
    _require_admin(member)
    disk = shutil.disk_usage(DATA_DIR)
    breakdown = {
        "database": _db_size(),
        "media": _dir_size(DATA_DIR / "media"),
        "files": _dir_size(DATA_DIR / "files"),
        "whisper": _dir_size(DATA_DIR / "whisper"),
    }
    total = _dir_size(DATA_DIR)
    breakdown["other"] = max(0, total - sum(breakdown.values()))
    backup_dir = os.environ.get("BACKUP_DIR", "").strip()
    return {
        "version": APP_VERSION,
        "uptime_seconds": int(time.time() - _STARTED_AT),
        "members": len(session.exec(select(Member)).all()),
        "push": {
            "web": len(session.exec(select(PushSubscription)).all()),
            "android": len(session.exec(select(FcmToken)).all()),
        },
        "disk": {
            "total": disk.total,
            "used": disk.used,
            "free": disk.free,
            "percent": round(disk.used / disk.total * 100, 1) if disk.total else 0.0,
        },
        "data": {"total": total, **breakdown},
        "backup": _last_backup(),
        "backup_configured": bool(backup_dir),
        "android_update": _android_update(),
        "whisper_model": os.environ.get("WHISPER_MODEL", "base"),
    }
