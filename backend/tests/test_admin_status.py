"""Estado del servidor para administradores (tarjeta en Ajustes)."""
from datetime import datetime

from app.routers import admin as admin_router


def test_admin_status_requires_admin(client, admin, member):
    assert client.get("/api/admin/status", headers=admin).status_code == 200
    denied = client.get("/api/admin/status", headers=member["headers"])
    assert denied.status_code == 403


def test_admin_status_payload(client, admin, monkeypatch, tmp_path):
    data = client.get("/api/admin/status", headers=admin).json()
    assert data["version"] == admin_router.APP_VERSION
    assert data["uptime_seconds"] >= 0
    assert data["members"] == 1
    assert data["disk"]["total"] > 0
    assert data["disk"]["free"] <= data["disk"]["total"]
    assert 0 <= data["disk"]["percent"] <= 100
    assert data["data"]["total"] >= data["data"]["database"]
    assert data["backup"] is None and data["backup_configured"] is False
    assert data["push"] == {"web": 0, "android": 0}

    # Con carpeta de copias montada aparece la más reciente
    bdir = tmp_path / "copias"
    bdir.mkdir()
    old = bdir / "app-2026-01-01.sqlite"
    old.write_bytes(b"old")
    new = bdir / "app-2026-12-20.sqlite"
    new.write_bytes(b"sqlite-copy")
    monkeypatch.setenv("BACKUP_DIR", str(bdir))
    r2 = client.get("/api/admin/status", headers=admin).json()
    assert r2["backup_configured"] is True
    assert r2["backup"]["name"] == "app-2026-12-20.sqlite"
    assert r2["backup"]["bytes"] == len(b"sqlite-copy")
    assert r2["backup"]["minutes_ago"] >= 0
    parsed = datetime.fromisoformat(r2["backup"]["modified_at"])
    assert parsed.tzinfo is not None

    # Carpeta vacía: configurada pero sin copias
    empty = tmp_path / "vacia"
    empty.mkdir()
    monkeypatch.setenv("BACKUP_DIR", str(empty))
    r3 = client.get("/api/admin/status", headers=admin).json()
    assert r3["backup_configured"] is True
    assert r3["backup"] is None
