"""Seguridad: el enlace del calendario es un token propio, rotable y nunca el JWT."""
import logging

from app.main import _RedactTokens


def test_token_se_genera_y_rota(client, admin):
    first = client.get("/api/calendar/token", headers=admin).json()["token"]
    assert first
    assert client.get("/api/calendar/token", headers=admin).json()["token"] == first

    rotated = client.post("/api/calendar/token/rotate", headers=admin).json()["token"]
    assert rotated and rotated != first
    assert client.get(f"/api/calendar.ics?token={first}").status_code == 401
    assert client.get(f"/api/calendar.ics?token={rotated}").status_code == 200


def test_rotar_requiere_sesion(client):
    assert client.post("/api/calendar/token/rotate").status_code == 401


def test_filtro_oculta_tokens_en_log_de_acceso():
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/api/ws?token=abc.def-ghi&x=1", "1.1", 101),
        None,
    )
    _RedactTokens().filter(record)
    assert record.args[2] == "/api/ws?token=***&x=1"


def test_login_limita_por_ip_real_y_por_usuario(client, admin):
    from app.routers import auth as auth_router

    auth_router._login_attempts.clear()
    for i in range(5):
        r = client.post(
            "/api/auth/token",
            data={"username": "admin", "password": "mal"},
            headers={"cf-connecting-ip": "10.0.0.1"},
        )
        assert r.status_code == 401
    blocked = client.post(
        "/api/auth/token",
        data={"username": "admin", "password": "pw123456"},
        headers={"cf-connecting-ip": "10.0.0.1"},
    )
    assert blocked.status_code == 429
    otra_ip = client.post(
        "/api/auth/token",
        data={"username": "admin", "password": "pw123456"},
        headers={"cf-connecting-ip": "10.0.0.2"},
    )
    assert otra_ip.status_code == 200
