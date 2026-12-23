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


def test_home_maintenance_and_debt_reminders(client, admin, member, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "app.routers.push.notify",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    today = date.today()
    soon = (today + timedelta(days=2)).isoformat()

    # Suscripción sin day_expires: se calcula la próxima renovación desde el ciclo.
    start = (today - timedelta(days=28)).isoformat()
    sub = client.post(
        "/api/home",
        headers=admin,
        json={
            "category": "suscripcion",
            "title": "Revista mensual",
            "day_start": start,
            "cycle": "mensual",
        },
    )
    assert sub.status_code == 200, sub.text

    # Garantía/póliza calculada desde la fecha de compra + meses.
    warranty = client.post(
        "/api/home",
        headers=admin,
        json={
            "category": "poliza",
            "title": "Seguro móvil",
            "day_start": (today - timedelta(days=360)).isoformat(),
            "warranty_months": 12,
        },
    )
    assert warranty.status_code == 200, warranty.text

    # Mantenimiento que vence dentro de la ventana.
    maint = client.post(
        "/api/maintenance",
        headers=admin,
        json={
            "title": "Revisar caldera",
            "category": "casa",
            "interval_days": 30,
            "last_done": (today - timedelta(days=28)).isoformat(),
        },
    )
    assert maint.status_code == 200, maint.text

    # Deuda con vencimiento próximo.
    person = client.post("/api/debts/people", headers=admin, json={"name": "Taller"})
    assert person.status_code == 200, person.text
    debt = client.post(
        "/api/debts",
        headers=admin,
        json={
            "debtor_id": 1,
            "lender_person_id": person.json()["id"],
            "amount": 120,
            "description": "Arreglo coche",
            "kind": "prestamo",
            "due_date": soon,
        },
    )
    assert debt.status_code == 200, debt.text

    first = client.post("/api/reminders/check", headers=admin).json()
    assert first["sent"] >= 4
    titles = [args[1] for args, _ in calls]
    bodies = [args[2] for args, _ in calls]
    assert any("Suscripción renueva" in t for t in titles)
    assert any("Garantía o póliza termina" in t for t in titles)
    assert any("Mantenimiento" in t for t in titles)
    assert any("Deuda" in t for t in titles)
    assert any("Revista mensual" in b for b in bodies)
    assert any("Seguro móvil" in b for b in bodies)
    assert any("Revisar caldera" in b for b in bodies)
    assert any("Arreglo coche" in b and "120" in b for b in bodies)

    # El vencimiento de deuda avisa a los miembros implicados, no a todos.
    debt_calls = [
        args for args, _ in calls if "Deuda" in args[1]
    ]
    assert debt_calls and set(debt_calls[0][0]) == {1}

    pending = client.get("/api/reminders/pending", headers=admin).json()
    kinds = {p["kind"] for p in pending}
    assert {"hogar", "mantenimiento", "deuda"} <= kinds
    assert any(p["title"] == "Revisar caldera" for p in pending)
    assert any(p["title"] == "Arreglo coche" for p in pending)

    second = client.post("/api/reminders/check", headers=admin).json()
    assert second["sent"] == 0
