"""Versión publicada y descarga de la APK Android."""

import json

from app.database import DATA_DIR
from app.routers import app_update


def test_app_version_and_apk(client, admin):
    version_file = app_update.VERSION_FILE
    apk_file = app_update.APK_FILE
    version_file.write_text(
        json.dumps(
            {"versionCode": 5, "versionName": "1.4.0", "notes": "Novedades", "sha256": "ABC123"}
        )
    )
    apk_file.write_bytes(b"PK\x03\x04fake-apk")
    try:
        # La versión se puede consultar autenticado (o sin sesión no es necesaria)
        r = client.get("/api/app/version")
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["versionCode"] == 5
        assert data["versionName"] == "1.4.0"
        assert data["notes"] == "Novedades"
        assert data["sha256"] == "abc123"
        assert data["apkAvailable"] is True
        assert data["downloadUrl"] == "/api/app/apk"

        dl = client.get("/api/app/apk")
        assert dl.status_code == 200
        assert dl.content == b"PK\x03\x04fake-apk"
        assert "application/vnd.android.package-archive" in dl.headers["content-type"]
    finally:
        version_file.unlink(missing_ok=True)
        apk_file.unlink(missing_ok=True)


def test_app_version_missing(client):
    assert not app_update.VERSION_FILE.exists()
    assert client.get("/api/app/version").status_code == 404
    assert client.get("/api/app/apk").status_code == 404
