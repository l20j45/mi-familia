"""Pruebas del muro de actividad: listas, recetas, despensa, horario y gastos."""
import time
from datetime import date

from sqlmodel import Session

from app import database
from app.models import Expense


def test_lists_activity_added_and_done(client, admin, member):
    lst = client.post(
        "/api/lists", headers=admin, json={"name": "Compra", "kind": "shopping"}
    )
    assert lst.status_code == 200, lst.text
    lid = lst.json()["id"]

    first = client.post(
        f"/api/lists/{lid}/items", headers=admin, json={"text": "Pan"}
    )
    assert first.status_code == 200, first.text

    # Elemento asignado a María: al marcarlo hecho, el actor es María
    second = client.post(
        f"/api/lists/{lid}/items",
        headers=admin,
        json={"text": "Leche", "member_id": member["id"]},
    )
    assert second.status_code == 200, second.text

    r = client.patch(
        f"/api/lists/items/{second.json()['id']}",
        headers=admin,
        json={"status": "done"},
    )
    assert r.status_code == 200 and r.json()["done"] is True

    time.sleep(0.02)
    third = client.post(
        f"/api/lists/{lid}/items", headers=member["headers"], json={"text": "Huevos"}
    )
    assert third.status_code == 200, third.text

    feed = client.get("/api/activity", headers=admin).json()

    # Orden descendente por fecha
    dates = [x["created_at"] for x in feed]
    assert dates == sorted(dates, reverse=True)

    added = {
        (x["id"], x["action"]): x
        for x in feed
        if x["type"] == "list_item" and x["action"] == "added"
    }
    done = [x for x in feed if x["type"] == "list_item" and x["action"] == "done"]

    pan = added[(f"listitem-{first.json()['id']}", "added")]
    assert pan["list_name"] == "Compra"
    assert pan["list_kind"] == "shopping"
    assert pan["text"] == "Pan"
    assert pan["member_name"] == "Admin"

    huevos = added[(f"listitem-{third.json()['id']}", "added")]
    assert huevos["member_name"] == "Maria"

    # El elemento más reciente va primero entre los "added"
    added_items = [x for x in feed if x["type"] == "list_item" and x["action"] == "added"]
    assert added_items[0]["text"] == "Huevos"

    # Un único evento "done" para "Leche", con María como actriz
    assert len(done) == 1
    assert done[0]["text"] == "Leche"
    assert done[0]["list_name"] == "Compra"
    assert done[0]["member_name"] == "Maria"
    assert done[0]["member_id"] == member["id"]


def test_activity_recipe_pantry_schedule_and_expense(client, admin, member):
    assert client.post(
        "/api/recipes", headers=admin, json={"title": "Paella", "ingredients": ["Arroz"]}
    ).status_code == 200
    assert client.post(
        "/api/pantry",
        headers=admin,
        json={"name": "Leche", "location": "Nevera"},
    ).status_code == 200
    assert client.post(
        "/api/schedule",
        headers=admin,
        json={"weekday": 0, "start_time": "08:00", "title": "Colegio"},
    ).status_code == 200

    with Session(database.engine) as s:
        exp = Expense(
            title="Cena",
            amount=12.5,
            category="General",
            day=date.today(),
            member_id=member["id"],
            created_by=1,
        )
        s.add(exp)
        s.commit()

    feed = client.get("/api/activity", headers=admin).json()
    dates = [x["created_at"] for x in feed]
    assert dates == sorted(dates, reverse=True)

    recipe = next(x for x in feed if x["type"] == "recipe")
    assert recipe["title"] == "Paella"
    assert recipe["member_name"] == "Admin"
    assert recipe["recipe_id"]

    pantry = next(x for x in feed if x["type"] == "pantry")
    assert pantry["name"] == "Leche"
    assert pantry["location"] == "Nevera"
    assert pantry["member_name"] == "Admin"
    assert pantry["pantry_id"]

    schedule = next(x for x in feed if x["type"] == "schedule")
    assert schedule["title"] == "Colegio"
    assert schedule["weekday"] == 0
    assert schedule["start_time"] == "08:00"
    assert schedule["member_name"] == "Admin"

    expense = next(x for x in feed if x["type"] == "expense" and x["title"] == "Cena")
    assert expense["member_name"] == "Maria"
    assert expense["member_color"]
    assert "spent_by_name" not in expense
    assert "spent_by_color" not in expense


def test_activity_limit(client, admin):
    lst = client.post(
        "/api/lists", headers=admin, json={"name": "Tareas", "kind": "todo"}
    )
    lid = lst.json()["id"]
    for i in range(4):
        assert client.post(
            f"/api/lists/{lid}/items", headers=admin, json={"text": f"Tarea {i}"}
        ).status_code == 200
    feed = client.get("/api/activity?limit=3", headers=admin).json()
    assert len(feed) <= 3


def test_activity_feed_excludes_chat_messages(client, admin, member):
    assert client.post(
        "/api/chat", headers=admin, json={"text": "Hola familia"}
    ).status_code == 200
    assert client.post(
        "/api/chat",
        headers=admin,
        json={"text": "Mensaje privado", "to_id": member["id"]},
    ).status_code == 200
    feed = client.get("/api/activity?limit=100", headers=admin).json()
    assert all(x["type"] != "message" for x in feed)


def test_activity_debts_and_payments(client, admin):
    person = client.post(
        "/api/debts/people", headers=admin, json={"name": "Juan Pérez"}
    ).json()
    debt = client.post(
        "/api/debts",
        headers=admin,
        json={
            "lender_id": 1,
            "debtor_person_id": person["id"],
            "amount": 500,
            "description": "Préstamo moto",
            "kind": "prestamo",
        },
    ).json()
    assert client.post(
        f"/api/debts/{debt['id']}/payments",
        headers=admin,
        json={"amount": 100},
    ).status_code == 200

    feed = client.get("/api/activity?limit=100", headers=admin).json()
    debt_item = next(x for x in feed if x["id"] == f"debt-{debt['id']}")
    assert debt_item["type"] == "debt"
    assert debt_item["title"] == "Préstamo moto"
    assert debt_item["debtor_name"] == "Juan Pérez"
    assert debt_item["remaining"] == 400
    assert debt_item["member_name"] == "Admin"

    payment = next(
        x
        for x in feed
        if x["type"] == "debt_payment" and x["debt_id"] == debt["id"]
    )
    assert payment["amount"] == 100
    assert payment["debtor_name"] == "Juan Pérez"
    assert payment["member_name"] == "Admin"


def test_activity_pagination_offset(client, admin):
    lst = client.post(
        "/api/lists", headers=admin, json={"name": "Paginada", "kind": "todo"}
    )
    assert lst.status_code == 200, lst.text
    lid = lst.json()["id"]
    for i in range(5):
        r = client.post(
            f"/api/lists/{lid}/items", headers=admin, json={"text": f"Tarea {i}"}
        )
        assert r.status_code == 200, r.text

    full = client.get("/api/activity?limit=10", headers=admin).json()
    assert len(full) >= 6
    p1 = client.get("/api/activity?limit=3&offset=0", headers=admin).json()
    p2 = client.get("/api/activity?limit=3&offset=3", headers=admin).json()
    assert len(p1) == 3 and len(p2) == 3
    assert {x["id"] for x in p1}.isdisjoint({x["id"] for x in p2})
    assert [x["id"] for x in p1 + p2] == [x["id"] for x in full[:6]]
    # Las fechas siguen en orden descendente en cada página
    dates = [x["created_at"] for x in p2]
    assert dates == sorted(dates, reverse=True)
    p3 = client.get("/api/activity?limit=3&offset=600", headers=admin).json()
    assert p3 == []
