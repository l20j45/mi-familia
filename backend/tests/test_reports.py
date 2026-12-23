"""Informe mensual en PDF y privacidad de sus datos."""
from datetime import date, timedelta

from sqlmodel import select

from app.database import get_session
from app.models import Member
from app.reports import monthly_summary


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def test_monthly_report_pdf(client, admin):
    today = date.today()
    month = _month(today)

    cat = client.post(
        "/api/budget/categories", headers=admin, json={"name": "Casa"}
    )
    assert cat.status_code == 200, cat.text
    exp = client.post(
        "/api/budget",
        headers=admin,
        json={
            "title": "Compra semanal",
            "amount": 42.5,
            "category": "Casa",
            "day": today.isoformat(),
        },
    )
    assert exp.status_code == 200, exp.text
    inc = client.post(
        "/api/finance/incomes",
        headers=admin,
        json={"title": "Nómina", "amount": 1000, "day": today.isoformat()},
    )
    assert inc.status_code == 200, inc.text

    lst = client.post(
        "/api/lists", headers=admin, json={"name": "Tareas informe", "kind": "todo"}
    )
    assert lst.status_code == 200, lst.text
    list_id = lst.json()["id"]
    item = client.post(
        f"/api/lists/{list_id}/items",
        headers=admin,
        json={"text": "Regar plantas", "points": 10},
    )
    assert item.status_code == 200, item.text
    item_id = item.json()["id"]
    done = client.patch(
        f"/api/lists/items/{item_id}", headers=admin, json={"done": True}
    )
    assert done.status_code == 200, done.text

    maint = client.post(
        "/api/maintenance",
        headers=admin,
        json={
            "title": "Cambiar filtros",
            "category": "casa",
            "interval_days": 30,
            "last_done": today.isoformat(),
            "cost": 25,
        },
    )
    assert maint.status_code == 200, maint.text

    debt = client.post(
        "/api/debts",
        headers=admin,
        json={"debtor_id": 1, "lender_person_id": None, "amount": 100, "kind": "familiar"},
    )
    # Sin prestamista falla la validación; se crea una persona externa.
    assert debt.status_code == 422
    person = client.post("/api/debts/people", headers=admin, json={"name": "Banco"})
    assert person.status_code == 200, person.text
    debt = client.post(
        "/api/debts",
        headers=admin,
        json={
            "debtor_id": 1,
            "lender_person_id": person.json()["id"],
            "amount": 100,
            "description": "Préstamo cocina",
            "kind": "prestamo",
            "due_date": (today + timedelta(days=3)).isoformat(),
        },
    )
    assert debt.status_code == 200, debt.text
    pay = client.post(
        f"/api/debts/{debt.json()['id']}/payments",
        headers=admin,
        json={"amount": 20, "day": today.isoformat()},
    )
    assert pay.status_code == 200, pay.text

    r = client.get(f"/api/reports/monthly?month={month}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/pdf")
    assert "informe-" in r.headers.get("content-disposition", "")
    body = r.content
    assert body.startswith(b"%PDF")
    assert len(body) > 1500

    # El resumen interno refleja los datos del mes.
    with next(get_session()) as session:
        viewer = session.get(Member, 1)
        data = monthly_summary(session, viewer, today.year, today.month)
    assert data["finance"]["expense"] == 42.5
    assert data["finance"]["income"] == 1000
    assert data["tasks"]["done_tasks"] >= 1
    assert data["points"]["earned"] >= 10
    assert data["home"]["maintenance_total"] == 25
    assert data["home"]["debt_paid_total"] == 20


def test_monthly_report_rejects_bad_month_and_requires_session(client, admin):
    bad = client.get("/api/reports/monthly?month=2026-13", headers=admin)
    assert bad.status_code == 422
    bad2 = client.get("/api/reports/monthly?month=abc", headers=admin)
    assert bad2.status_code == 422
    assert client.get("/api/reports/monthly").status_code == 401


def test_monthly_report_respects_private_lists(client, admin, member):
    today = date.today()
    month = _month(today)
    private_list = client.post(
        "/api/lists",
        headers=admin,
        json={"name": "Privada", "kind": "todo", "private": True},
    )
    assert private_list.status_code == 200, private_list.text
    list_id = private_list.json()["id"]
    item = client.post(
        f"/api/lists/{list_id}/items",
        headers=admin,
        json={"text": "Tarea secreta", "points": 5},
    )
    assert item.status_code == 200, item.text
    done = client.patch(
        f"/api/lists/items/{item.json()['id']}",
        headers=admin,
        json={"done": True},
    )
    assert done.status_code == 200, done.text

    with next(get_session()) as session:
        admin_member = session.get(Member, 1)
        maria = session.get(Member, member["id"])
        admin_data = monthly_summary(session, admin_member, today.year, today.month)
        maria_data = monthly_summary(session, maria, today.year, today.month)
    assert admin_data["tasks"]["by_member"] and any(
        row["count"] >= 1 for row in admin_data["tasks"]["by_member"]
    )
    assert all(
        row["name"] != "Admin" or row["count"] == 0
        for row in maria_data["tasks"]["by_member"]
    )
    assert maria_data["tasks"]["done_tasks"] == 0

    r = client.get(f"/api/reports/monthly?month={month}", headers=member["headers"])
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF")
