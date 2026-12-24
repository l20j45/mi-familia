"""Fixtures: base de datos temporal aislada y cliente de pruebas."""
import os
import tempfile
from pathlib import Path

# Debe fijarse ANTES de importar app (el engine se crea al importar).
_TMP = Path(tempfile.mkdtemp(prefix="fw_test_"))
os.environ["FAMILYWALL_DATA_DIR"] = str(_TMP)
os.environ["FAMILYWALL_DB"] = f"sqlite:///{_TMP / 'test.db'}"
# Sin Papra en las pruebas: los endpoints del proxy devuelven 503.
os.environ["PAPRA_API_KEY"] = ""
# Sin geocodificación inversa en las pruebas (no depender de Nominatim).
os.environ["GEOCODE_URL"] = ""
# Sin precargar Whisper en las pruebas (no descargar el modelo en cada ejecución).
os.environ["WHISPER_PRELOAD"] = "0"

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel

from app import database
from app.main import app


@pytest.fixture(autouse=True)
def clean_db():
    SQLModel.metadata.drop_all(database.engine)
    SQLModel.metadata.create_all(database.engine)
    from app.routers import auth as auth_router

    auth_router._login_attempts.clear()
    yield


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def admin(client):
    """Registra al admin (primer usuario) y devuelve sus cabeceras."""
    r = client.post(
        "/api/auth/register",
        json={"name": "Admin", "username": "admin", "password": "pw123456"},
    )
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def member(client, admin):
    """Admin + un miembro normal (id 2) con sus cabeceras."""
    client.post(
        "/api/auth/members",
        headers=admin,
        json={"name": "Maria", "username": "maria", "password": "maria1234"},
    )
    r = client.post(
        "/api/auth/token", data={"username": "maria", "password": "maria1234"}
    )
    assert r.status_code == 200, r.text
    return {
        "headers": {"Authorization": f"Bearer {r.json()['access_token']}"},
        "id": 2,
    }
