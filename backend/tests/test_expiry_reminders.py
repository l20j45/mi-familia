"""Recordatorios push de caducidad del botiquín y de la despensa."""
from datetime import date, timedelta

from app.routers import push as push_utils


def test_expiry_reminders_firstaid_and_pantry(client, admin, monkeypatch):
    calls = []
    monkeypatch.setattr(
        push_utils,
        "notify",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    soon = (date.today() + timedelta(days=2)).isoformat()

    r = client.post(
        "/api/medical/firstaid",
        headers=admin,
        json={
            "name": "Ibuprofeno",
            "category": "medicamento",
            "location": "Baño",
            "expires_at": soon,
        },
    )
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/pantry",
        headers=admin,
        json={"name": "Leche", "location": "Nevera", "expires": soon},
    )
    assert r.status_code == 200, r.text

    first = client.post("/api/reminders/check", headers=admin).json()
    assert first["sent"] >= 2
    titles = [args[1] for args, _ in calls]
    assert any("Botiquín" in t for t in titles)
    assert any("Despensa" in t for t in titles)
    bodies = [args[2] for args, _ in calls]
    assert any("Ibuprofeno" in b and "Baño" in b for b in bodies)
    assert any("Leche" in b and "Nevera" in b for b in bodies)

    pending = client.get("/api/reminders/pending", headers=admin).json()
    kinds = {p["kind"] for p in pending}
    assert "botiquín" in kinds and "despensa" in kinds
    assert any(p["title"] == "Ibuprofeno" for p in pending)
    assert any(p["title"] == "Leche" for p in pending)

    # No se repite el mismo aviso.
    second = client.post("/api/reminders/check", headers=admin).json()
    assert second["sent"] == 0
