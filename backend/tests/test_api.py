"""Pruebas de la API: auth, listas, eventos, hogar, finanzas, deudas,
salud, mantenimiento, ajustes y proxy de Papra sin configurar."""


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_register_login_and_me(client):
    r = client.post(
        "/api/auth/register",
        json={"name": "Admin", "username": "admin", "password": "pw123456"},
    )
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["username"] == "admin"


def test_register_rejects_short_password(client):
    r = client.post(
        "/api/auth/register",
        json={"name": "X", "username": "x", "password": "123"},
    )
    assert r.status_code == 422


def test_registration_closed_after_first_member(client, admin):
    r = client.post(
        "/api/auth/register",
        json={"name": "Otro", "username": "otro", "password": "pw123456"},
    )
    assert r.status_code == 403


def test_change_password(client, admin):
    ok = client.post(
        "/api/auth/password",
        headers=admin,
        json={"current_password": "pw123456", "new_password": "nueva1234"},
    )
    assert ok.status_code == 200
    assert client.post(
        "/api/auth/token", data={"username": "admin", "password": "pw123456"}
    ).status_code == 401
    assert client.post(
        "/api/auth/token", data={"username": "admin", "password": "nueva1234"}
    ).status_code == 200


def test_change_password_wrong_current(client, admin):
    r = client.post(
        "/api/auth/password",
        headers=admin,
        json={"current_password": "mala", "new_password": "otra1234"},
    )
    assert r.status_code == 403


def test_admin_resets_member_password(client, admin, member):
    r = client.post(
        "/api/auth/members/2/password",
        headers=admin,
        json={"new_password": "reset1234"},
    )
    assert r.status_code == 200
    assert client.post(
        "/api/auth/token", data={"username": "maria", "password": "reset1234"}
    ).status_code == 200


def test_member_cannot_reset_others(client, member):
    r = client.post(
        "/api/auth/members/1/password",
        headers=member["headers"],
        json={"new_password": "hack1234"},
    )
    assert r.status_code == 403


def test_login_rate_limit(client, admin):
    for _ in range(5):
        assert client.post(
            "/api/auth/token", data={"username": "admin", "password": "mala"}
        ).status_code == 401
    r = client.post("/api/auth/token", data={"username": "admin", "password": "mala"})
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_lists_flow(client, admin):
    lst = client.post("/api/lists", headers=admin, json={"name": "Compra", "kind": "shopping"})
    assert lst.status_code == 200
    lid = lst.json()["id"]
    item = client.post(f"/api/lists/{lid}/items", headers=admin, json={"text": "Pan"})
    assert item.status_code == 200 and item.json()["text"] == "Pan"
    lists = client.get("/api/lists", headers=admin).json()
    assert any(l["id"] == lid and l["items"] for l in lists)
    assert client.delete(f"/api/lists/items/{item.json()['id']}", headers=admin).status_code == 200


def test_lists_edit_status_and_rename(client, admin):
    lst = client.post(
        "/api/lists", headers=admin, json={"name": "Compra", "kind": "shopping"}
    )
    lid = lst.json()["id"]
    item = client.post(f"/api/lists/{lid}/items", headers=admin, json={"text": "Pan"}).json()
    assert item["status"] == "todo"

    r = client.patch(
        f"/api/lists/items/{item['id']}", headers=admin, json={"text": "Pan integral"}
    )
    assert r.status_code == 200 and r.json()["text"] == "Pan integral"

    r = client.patch(f"/api/lists/items/{item['id']}", headers=admin, json={"status": "doing"})
    assert r.status_code == 200
    assert r.json()["status"] == "doing" and r.json()["done"] is False

    r = client.patch(f"/api/lists/items/{item['id']}", headers=admin, json={"status": "done"})
    assert r.json()["status"] == "done" and r.json()["done"] is True

    # marcar pendiente desde el checkbox vuelve a 'todo'
    r = client.patch(f"/api/lists/items/{item['id']}", headers=admin, json={"done": False})
    assert r.json()["status"] == "todo" and r.json()["done"] is False

    bad = client.patch(f"/api/lists/items/{item['id']}", headers=admin, json={"status": "raro"})
    assert bad.status_code == 422

    r = client.patch(f"/api/lists/{lid}", headers=admin, json={"name": "Súper"})
    assert r.status_code == 200 and r.json()["name"] == "Súper"
    assert r.json()["items"][0]["text"] == "Pan integral"


def test_lists_creator_and_followups(client, admin, member):
    lst = client.post(
        "/api/lists", headers=admin, json={"name": "Mudanza", "kind": "todo"}
    ).json()
    item = client.post(
        f"/api/lists/{lst['id']}/items", headers=admin, json={"text": "Cotizar flete"}
    ).json()
    # Quién lo añadió viaja en la respuesta
    assert item["created_by"] == 1
    assert item["created_by_name"] == "Admin"
    assert item["notes"] == []

    # Seguimiento firmado
    r = client.post(
        f"/api/lists/items/{item['id']}/notes",
        headers=admin,
        json={"text": "Pedí 3 cotizaciones"},
    )
    assert r.status_code == 200
    notes = r.json()["notes"]
    assert len(notes) == 1
    assert notes[0]["text"] == "Pedí 3 cotizaciones"
    assert notes[0]["member_name"] == "Admin"

    # Otro miembro añade el suyo y no puede borrar el del admin
    r = client.post(
        f"/api/lists/items/{item['id']}/notes",
        headers=member["headers"],
        json={"text": "La más barata es la de Luis"},
    )
    assert r.status_code == 200 and len(r.json()["notes"]) == 2
    del_admin = r.json()["notes"][0]["id"]
    denied = client.delete(f"/api/lists/notes/{del_admin}", headers=member["headers"])
    assert denied.status_code == 403

    # El admin sí puede borrar cualquiera
    assert client.delete(f"/api/lists/notes/{del_admin}", headers=admin).status_code == 200
    lists = client.get("/api/lists", headers=admin).json()
    saved = [i for l in lists if l["id"] == lst["id"] for i in l["items"]][0]
    assert len(saved["notes"]) == 1

    # Texto vacío no crea seguimientos
    empty = client.post(
        f"/api/lists/items/{item['id']}/notes", headers=admin, json={"text": "   "}
    )
    assert empty.status_code == 422


def test_lists_reorder_and_position(client, admin):
    ids = []
    for name in ("Compra", "Tareas", "Viaje"):
        r = client.post("/api/lists", headers=admin, json={"name": name, "kind": "todo"})
        assert r.status_code == 200
        ids.append(r.json()["id"])
        assert r.json()["position"] >= 0
    lists = client.get("/api/lists", headers=admin).json()
    assert [l["id"] for l in lists] == ids  # las nuevas van al final
    assert [l["position"] for l in lists] == sorted(l["position"] for l in lists)

    nuevo = list(reversed(ids))
    r = client.patch("/api/lists/order", headers=admin, json={"ids": nuevo})
    assert r.status_code == 200 and r.json() == {"ok": True}
    lists = client.get("/api/lists", headers=admin).json()
    assert [l["id"] for l in lists] == nuevo
    assert [l["position"] for l in lists] == [0, 1, 2]


def test_lists_reorder_unknown_or_bad_ids(client, admin):
    lid = client.post(
        "/api/lists", headers=admin, json={"name": "Compra", "kind": "shopping"}
    ).json()["id"]
    missing = client.patch("/api/lists/order", headers=admin, json={"ids": [lid, 9999]})
    assert missing.status_code == 404
    bad = client.patch("/api/lists/order", headers=admin, json={"ids": "no"})
    assert bad.status_code == 422
    dup = client.patch("/api/lists/order", headers=admin, json={"ids": [lid, lid]})
    assert dup.status_code == 422
    # el orden no cambió tras los intentos inválidos
    assert [l["id"] for l in client.get("/api/lists", headers=admin).json()] == [lid]


def test_events_create(client, admin):
    r = client.post(
        "/api/events",
        headers=admin,
        json={"title": "Cumple", "all_day": True, "start": "2026-12-20", "end": "2026-12-20"},
    )
    assert r.status_code == 200 and r.json()["title"] == "Cumple"


def test_home_vehicle_and_records(client, admin):
    v = client.post(
        "/api/home",
        headers=admin,
        json={
            "category": "vehiculo",
            "title": "Coche",
            "provider": "Seguros",
            "last_service_at": "2026-10-01",
        },
    )
    assert v.status_code == 200
    vid = v.json()["id"]
    rec = client.post(
        f"/api/home/{vid}/records",
        headers=admin,
        json={"kind": "servicio", "title": "Aceite", "day": "2026-12-01", "amount": 900},
    )
    assert rec.status_code == 200
    body = rec.json()
    assert body["last_service_at"] == "2026-12-01"
    assert body["records"][0]["title"] == "Aceite"


def test_home_subscription_auto_end(client, admin):
    r = client.post(
        "/api/home",
        headers=admin,
        json={
            "category": "suscripcion",
            "title": "Netflix",
            "day_start": "2026-12-01",
            "cycle": "mensual",
        },
    )
    assert r.status_code == 200 and r.json()["cycle_end"] == "2027-01-01"


def test_finance_income_limits_and_summary(client, admin):
    client.post(
        "/api/finance/incomes",
        headers=admin,
        json={"title": "Sueldo", "amount": 2000, "day": "2026-12-01"},
    )
    client.post(
        "/api/budget/categories", headers=admin, json={"name": "Supermercado"}
    )
    client.post(
        "/api/budget",
        headers=admin,
        json={"title": "Super", "amount": 500, "category": "Supermercado", "day": "2026-12-02"},
    )
    client.put(
        "/api/finance/limits",
        headers=admin,
        json={"category": "Supermercado", "monthly_amount": 400},
    )
    s = client.get("/api/finance/summary?year=2026&month=12", headers=admin).json()
    assert s["income"] == 2000 and s["expense"] == 500 and s["balance"] == 1500
    assert s["limits"][0]["over"] is True


def test_debts_partial_payment_settles(client, admin, member):
    d = client.post(
        "/api/debts",
        headers=admin,
        json={"lender_id": 2, "debtor_id": 1, "amount": 1000, "description": "Cena"},
    )
    assert d.status_code == 200
    did = d.json()["id"]
    p = client.post(
        f"/api/debts/{did}/payments", headers=admin, json={"amount": 400}
    )
    assert p.json()["paid"] == 400 and p.json()["remaining"] == 600
    full = client.post(f"/api/debts/{did}/payments", headers=admin, json={"amount": 600})
    assert full.json()["settled"] is True and full.json()["remaining"] == 0


def test_debt_payment_over_remaining_rejected(client, admin, member):
    d = client.post(
        "/api/debts",
        headers=admin,
        json={"lender_id": 2, "debtor_id": 1, "amount": 100},
    ).json()
    r = client.post(
        f"/api/debts/{d['id']}/payments", headers=admin, json={"amount": 500}
    )
    assert r.status_code == 422


def test_medical_record_vital_and_overview(client, admin, member):
    client.post(
        "/api/medical/records",
        headers=admin,
        json={
            "member_id": 2,
            "kind": "medicacion",
            "title": "Amoxicilina",
            "dose": "500 mg",
            "end_date": "2027-01-01",
        },
    )
    client.post(
        "/api/medical/vitals",
        headers=admin,
        json={"member_id": 2, "kind": "peso", "value": 50, "day": "2026-12-01"},
    )
    o = client.get("/api/medical/overview", headers=admin).json()
    m = next(x for x in o["members"] if x["member_id"] == 2)
    assert m["active_meds"] == 1
    assert m["latest_vitals"]["peso"]["value"] == 50


def test_medical_pressure_requires_diastolic(client, admin, member):
    r = client.post(
        "/api/medical/vitals",
        headers=admin,
        json={"member_id": 2, "kind": "presion", "value": 120},
    )
    assert r.status_code == 422


def test_maintenance_done_reschedules(client, admin):
    m = client.post(
        "/api/maintenance",
        headers=admin,
        json={"title": "Aceite", "category": "coche", "interval_days": 30,
              "last_done": "2026-10-31", "cost": 1200},
    )
    assert m.status_code == 200
    mid = m.json()["id"]
    assert m.json()["overdue"] is True
    done = client.post(f"/api/maintenance/{mid}/done", headers=admin, json={"cost": 900})
    assert done.json()["overdue"] is False
    assert done.json()["total_cost"] == 2100


def test_settings_public_and_patch(client, admin):
    pub = client.get("/api/settings/public").json()
    assert pub["has_members"] is True and pub["allow_registration"] is False
    r = client.patch(
        "/api/settings", headers=admin, json={"family_name": "Mi casa"}
    )
    assert r.status_code == 200 and r.json()["family_name"] == "Mi casa"


def test_papra_without_key_returns_503(client, admin):
    assert client.get("/api/papra/status", headers=admin).json()["connected"] is False
    assert client.get("/api/papra/documents", headers=admin).status_code == 503


def test_schedule_weeks(client, admin, member):
    client.post(
        "/api/schedule",
        headers=admin,
        json={"weekday": 0, "start_time": "08:00", "title": "Matematicas", "week": "all"},
    )
    client.post(
        "/api/schedule",
        headers=admin,
        json={"weekday": 0, "start_time": "10:00", "title": "Fisica", "week": "A"},
    )
    assert len(client.get("/api/schedule?week=A", headers=admin).json()) == 2
    assert len(client.get("/api/schedule?week=B", headers=admin).json()) == 1
    bad = client.post("/api/schedule", headers=admin, json={"weekday": 9, "title": "X"})
    assert bad.status_code == 422


def test_map_share_and_stop(client, admin):
    r = client.post("/api/map/me", headers=admin, json={"lat": 19.43, "lng": -99.13})
    assert r.status_code == 200 and r.json()["member_name"]
    assert len(client.get("/api/map", headers=admin).json()) == 1
    bad = client.post("/api/map/me", headers=admin, json={"lat": 100, "lng": 0})
    assert bad.status_code == 422
    assert client.delete("/api/map/me", headers=admin).status_code == 200
    assert client.get("/api/map", headers=admin).json() == []


def test_map_place_geocoded(client, admin, monkeypatch):
    from app.routers import map as map_router

    async def fake_reverse(lat, lng):
        return "Calle Mayor 1, Centro, Madrid"

    monkeypatch.setattr(map_router, "_reverse_geocode", fake_reverse)
    r = client.post("/api/map/me", headers=admin, json={"lat": 40.4168, "lng": -3.7038})
    data = r.json()
    assert data["place"] == "Calle Mayor 1, Centro, Madrid"
    assert data["updated_at"] and "member_avatar" in data
    listed = client.get("/api/map", headers=admin).json()
    assert listed[0]["place"] == "Calle Mayor 1, Centro, Madrid"
    assert listed[0]["updated_at"] == data["updated_at"]
    # al dejar de compartir desaparece también el lugar
    client.delete("/api/map/me", headers=admin)
    assert client.get("/api/map", headers=admin).json() == []


def test_short_place_prefers_road_and_city():
    from app.routers.map import _short_place

    assert (
        _short_place(
            {
                "display_name": "Calle Mayor 1, Centro, Madrid, Comunidad de Madrid, España",
                "address": {
                    "road": "Calle Mayor",
                    "house_number": "1",
                    "suburb": "Centro",
                    "city": "Madrid",
                    "country": "España",
                },
            }
        )
        == "Calle Mayor 1, Centro, Madrid"
    )
    assert _short_place({"display_name": "Parque del Retiro"}) == "Parque del Retiro"
    assert _short_place({}) == ""


def test_reminders_check_and_no_duplicates(client, admin):
    # un vencimiento dentro de la ventana
    from datetime import date, timedelta
    soon = (date.today() + timedelta(days=3)).isoformat()
    client.post(
        "/api/home",
        headers=admin,
        json={"category": "poliza", "title": "Seguro hogar", "day_expires": soon},
    )
    first = client.post("/api/reminders/check", headers=admin).json()
    assert first["sent"] >= 1
    second = client.post("/api/reminders/check", headers=admin).json()
    assert second["sent"] == 0  # no se repite
    pending = client.get("/api/reminders/pending", headers=admin).json()
    assert any(p["title"] == "Seguro hogar" for p in pending)


def test_reminders_only_admin(client, member):
    assert client.post("/api/reminders/check", headers=member["headers"]).status_code == 403


def test_settings_reminder_days(client, admin):
    r = client.patch("/api/settings", headers=admin, json={"reminder_days": 15})
    assert r.status_code == 200 and r.json()["reminder_days"] == 15
    bad = client.patch("/api/settings", headers=admin, json={"reminder_days": 0})
    assert bad.status_code == 422
