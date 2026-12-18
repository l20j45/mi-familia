"""Tokens de Firebase Cloud Messaging para las notificaciones Android."""

from sqlmodel import Session, select

from app import database
from app.models import FcmToken
from app.routers import push as push_utils


class FakeResponse:
    def __init__(self, status_code=200, text="{}"):
        self.status_code = status_code
        self.text = text

    def json(self):
        return {"name": "projects/x/messages/1"}


def test_fcm_register_and_unregister(client, admin):
    token = "f" * 120
    r = client.post("/api/push/fcm/register", headers=admin, json={"token": token})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    assert r.json()["fcm_configured"] is False

    with Session(database.engine) as session:
        rows = session.exec(select(FcmToken).where(FcmToken.token == token)).all()
        assert len(rows) == 1 and rows[0].member_id == 1

    # Registrar de nuevo no duplica
    r = client.post("/api/push/fcm/register", headers=admin, json={"token": token})
    assert r.status_code == 200
    with Session(database.engine) as session:
        assert len(session.exec(select(FcmToken)).all()) == 1

    # Token inválido
    assert client.post(
        "/api/push/fcm/register", headers=admin, json={"token": "corto"}
    ).status_code == 422

    r = client.delete(
        "/api/push/fcm/register", headers=admin, params={"token": token}
    )
    assert r.status_code == 200
    with Session(database.engine) as session:
        assert session.exec(select(FcmToken)).all() == []


def test_send_fcm_payload_and_invalid_token_cleanup(client, admin, monkeypatch):
    with Session(database.engine) as session:
        session.add(FcmToken(member_id=1, token="good-token-" + "x" * 30))
        session.add(FcmToken(member_id=1, token="dead-token-" + "y" * 30))
        session.commit()

    monkeypatch.setattr(
        push_utils,
        "_load_fcm_credentials",
        lambda: {"project_id": "proyecto", "client_email": "x@y", "private_key": "k"},
    )
    monkeypatch.setattr(push_utils, "_fcm_access_token", lambda creds: "access-123")

    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json})
        if json["message"]["token"].startswith("dead-"):
            return FakeResponse(404, '{"error":{"status":"NOT_FOUND"}}')
        return FakeResponse(200)

    monkeypatch.setattr(push_utils.httpx, "post", fake_post)
    assert push_utils._send_fcm([1], "Nuevo mensaje", "Hola familia") is True
    assert len(calls) == 2
    assert calls[0]["url"] == "https://fcm.googleapis.com/v1/projects/proyecto/messages:send"
    assert calls[0]["headers"]["Authorization"] == "Bearer access-123"
    sent = calls[0]["json"]["message"]
    assert sent["data"]["title"] == "Nuevo mensaje"
    assert sent["data"]["body"] == "Hola familia"
    assert sent["data"]["route"] == "dashboard"
    assert sent["android"]["priority"] == "HIGH"

    with Session(database.engine) as session:
        remaining = [t.token for t in session.exec(select(FcmToken)).all()]
        assert len(remaining) == 1 and remaining[0].startswith("good-token-")
