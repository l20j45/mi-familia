"""Actualizaciones de la app Android: versión publicada y descarga de la APK.

El deploy copia `app-version.json` y `mi-familia.apk` al volumen de datos
(`/app/data`). La app consulta la versión y descarga la APK si hay una nueva.
"""
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.database import DATA_DIR

router = APIRouter(prefix="/api/app", tags=["app"])

VERSION_FILE = DATA_DIR / "app-version.json"
APK_FILE = DATA_DIR / "mi-familia.apk"


@router.get("/version")
def app_version() -> dict:
    if not VERSION_FILE.exists():
        raise HTTPException(
            status_code=404,
            detail="No hay actualización publicada en el servidor",
        )
    try:
        data = json.loads(VERSION_FILE.read_text())
    except Exception:
        raise HTTPException(status_code=500, detail="Archivo de versión inválido")
    return {
        "versionCode": int(data.get("versionCode") or 0),
        "versionName": str(data.get("versionName") or ""),
        "notes": str(data.get("notes") or ""),
        "sha256": str(data.get("sha256") or "").lower(),
        "apkAvailable": APK_FILE.exists(),
        "downloadUrl": "/api/app/apk",
    }


@router.get("/apk")
def app_apk() -> FileResponse:
    if not APK_FILE.exists():
        raise HTTPException(status_code=404, detail="APK no disponible")
    return FileResponse(
        APK_FILE,
        media_type="application/vnd.android.package-archive",
        filename="mi-familia.apk",
    )
