"""Cuenta: nombre de usuario editable, sesiones activas y cierre remoto."""
from app.security import create_token


def _login(client, username="admin", password="pw123456", device=None):
    headers = {"X-Device-Name": device} if device else None
    r = client.post("/api/auth/token", headers=headers, data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _me(client, headers):
    return client.get("/api/auth/me", headers=headers)


def test_change_own_username_and_validation(client, admin, member):
    r = client.patch("/api/auth/profile", headers=admin, json={"username": "Admin.Nuevo"})
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "admin.nuevo"
    assert _me(client, admin).json()["username"] == "admin.nuevo"
    # El usuario anterior ya no entra; el nuevo sí.
    assert client.post("/api/auth/token", data={"username": "admin", "password": "pw123456"}).status_code == 401
    new_admin = _login(client, "admin.nuevo")
    assert _me(client, new_admin).status_code == 200

    # Usuario ocupado por otro miembro
    r = client.patch("/api/auth/profile", headers=admin, json={"username": "maria"})
    assert r.status_code == 409
    # Formato inválido
    for bad in ("ab", "con espacio", "ñandú", "a" * 31):
        r = client.patch("/api/auth/profile", headers=admin, json={"username": bad})
        assert r.status_code == 422, bad
    # Un miembro normal también puede cambiar el suyo
    r = client.patch("/api/auth/profile", headers=member["headers"], json={"username": "mari_2"})
    assert r.status_code == 200 and r.json()["username"] == "mari_2"


def test_list_and_revoke_sessions(client, admin, member):
    mobile = _login(client, device="Movil de prueba")
    sessions = client.get("/api/auth/sessions", headers=admin)
    assert sessions.status_code == 200, sessions.text
    rows = sessions.json()
    assert len(rows) == 2
    current = next(row for row in rows if row["current"])
    other = next(row for row in rows if not row["current"])
    assert other["device"] == "Movil de prueba"
    assert current["created_at"] and current["expires_at"] and current["last_seen_at"]
    # Para el móvil la sesión actual es la suya
    mobile_rows = client.get("/api/auth/sessions", headers=mobile).json()
    assert next(row for row in mobile_rows if row["current"])["id"] == other["id"]

    # No se puede cerrar una sesión de otro miembro
    member_session = client.get("/api/auth/sessions", headers=member["headers"]).json()[0]
    r = client.delete(f"/api/auth/sessions/{member_session['id']}", headers=admin)
    assert r.status_code == 404
    assert _me(client, member["headers"]).status_code == 200

    # Cerrar la sesión del móvil invalida su token
    r = client.delete(f"/api/auth/sessions/{other['id']}", headers=admin)
    assert r.status_code == 200
    assert _me(client, mobile).status_code == 401
    assert _me(client, admin).status_code == 200
    assert len(client.get("/api/auth/sessions", headers=admin).json()) == 1


def test_close_others_and_logout(client, admin):
    second = _login(client, device="Tablet")
    third = _login(client, device="Portatil")
    r = client.post("/api/auth/sessions/close-others", headers=third)
    assert r.status_code == 200 and r.json()["closed"] >= 2
    assert _me(client, admin).status_code == 401
    assert _me(client, second).status_code == 401
    assert _me(client, third).status_code == 200
    rows = client.get("/api/auth/sessions", headers=third).json()
    assert len(rows) == 1 and rows[0]["current"]

    r = client.post("/api/auth/logout", headers=third)
    assert r.status_code == 200
    assert _me(client, third).status_code == 401
    fresh = _login(client, device="Portatil")
    assert len(client.get("/api/auth/sessions", headers=fresh).json()) == 1


def test_password_change_and_reset_revoke_other_sessions(client, admin, member):
    second = _login(client, device="Otra sesion")
    r = client.post(
        "/api/auth/password",
        headers=second,
        json={"current_password": "pw123456", "new_password": "nueva1234"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["closed_sessions"] >= 1
    assert _me(client, admin).status_code == 401
    assert _me(client, second).status_code == 200
    assert client.post("/api/auth/token", data={"username": "admin", "password": "pw123456"}).status_code == 401

    # Reset del admin cierra todas las sesiones del miembro
    assert _me(client, member["headers"]).status_code == 200
    r = client.post(
        "/api/auth/members/2/password", headers=second, json={"new_password": "reset1234"}
    )
    assert r.status_code == 200
    assert _me(client, member["headers"]).status_code == 401
    assert _login(client, "maria", "reset1234")


def test_legacy_token_without_jti_is_adopted_and_revocable(client, admin):
    legacy = create_token(1)
    headers = {"Authorization": f"Bearer {legacy}"}
    assert _me(client, headers).status_code == 200
    rows = client.get("/api/auth/sessions", headers=headers).json()
    legacy_row = next(row for row in rows if row["current"])
    assert legacy_row["device"] == "Sesión anterior"
    r = client.delete(f"/api/auth/sessions/{legacy_row['id']}", headers=headers)
    assert r.status_code == 200
    assert _me(client, headers).status_code == 401
    assert _me(client, admin).status_code == 200
