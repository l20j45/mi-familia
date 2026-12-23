"""Fase 1 de puntos: tareas, reversión, resumen, historial y ajustes admin."""
from datetime import datetime, timedelta, timezone

from sqlmodel import Session

from app import database
from app.models import PointEntry


def _list(client, headers, name="Tareas", kind="todo", **extra):
    r = client.post("/api/lists", headers=headers, json={"name": name, "kind": kind, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _item(client, headers, list_id, text, **extra):
    r = client.post(f"/api/lists/{list_id}/items", headers=headers, json={"text": text, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _summary(client, headers):
    r = client.get("/api/points/summary", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _history(client, headers, member_id=None):
    url = "/api/points/history" + (f"?member_id={member_id}" if member_id else "")
    r = client.get(url, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_task_points_flow_reopen_and_unassigned(client, admin, member):
    lst = _list(client, admin)
    assert lst["points_enabled"] is True

    first = _item(client, admin, lst["id"], "Regar plantas")
    assert first["points"] == 5

    second = _item(client, admin, lst["id"], "Sacar basura", member_id=member["id"], points=8)
    assert second["points"] == 8

    zero = _item(client, admin, lst["id"], "Sin puntos", points=0)
    assert zero["points"] == 0

    # Al completar una tarea asignada, los puntos van al responsable.
    r = client.patch(
        f"/api/lists/items/{second['id']}", headers=admin, json={"done": True}
    )
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["awarded_points"] == 8
    assert done["done_by"]

    summary = _summary(client, admin)
    maria = next(m for m in summary["members"] if m["member_id"] == member["id"])
    # 8 pts de la tarea + 5 del logro «Primer paso».
    assert maria["total"] == 13 and maria["week"] == 13 and maria["month"] == 13
    assert summary["family"]["week"] == 13

    # Completar de nuevo la misma tarea no duplica el abono.
    r = client.patch(
        f"/api/lists/items/{second['id']}", headers=admin, json={"done": True}
    )
    assert r.status_code == 200
    assert _history(client, admin, member["id"])["balance"] == 13

    hist = _history(client, admin, member["id"])
    task_entry = next(e for e in hist["entries"] if e["kind"] == "task_done")
    assert task_entry["delta"] == 8
    assert "Sacar basura" in task_entry["reason"]
    achievement_entry = next(e for e in hist["entries"] if e["kind"] == "achievement")
    assert achievement_entry["delta"] == 5
    assert len(hist["entries"]) == 2

    # Cambiar los puntos de una tarea ya hecha no altera lo abonado.
    r = client.patch(
        f"/api/lists/items/{second['id']}", headers=admin, json={"points": 12}
    )
    assert r.status_code == 200
    changed = r.json()
    assert changed["points"] == 12 and changed["awarded_points"] == 8
    assert _history(client, admin, member["id"])["balance"] == 13

    # Al reabrir se revierte lo abonado; el logro ya desbloqueado permanece.
    r = client.patch(
        f"/api/lists/items/{second['id']}", headers=admin, json={"done": False}
    )
    assert r.status_code == 200
    assert r.json()["awarded_points"] == 0
    hist = _history(client, admin, member["id"])
    assert hist["balance"] == 5
    assert hist["entries"][0]["delta"] == -8
    assert hist["entries"][0]["kind"] == "task_reopen"

    r = client.patch(
        f"/api/lists/items/{second['id']}", headers=admin, json={"done": True}
    )
    assert r.json()["awarded_points"] == 12
    assert _history(client, admin, member["id"])["balance"] == 17

    # Tarea sin responsable: completada por María, los puntos van a María.
    r = client.patch(
        f"/api/lists/items/{first['id']}", headers=member["headers"], json={"done": True}
    )
    assert r.status_code == 200
    assert r.json()["awarded_points"] == 5
    assert _history(client, admin, member["id"])["balance"] == 22
    assert _history(client, admin)["balance"] == 0

    # Tarea con 0 puntos no genera movimiento de tarea (sí desbloquea logro).
    r = client.patch(
        f"/api/lists/items/{zero['id']}", headers=admin, json={"done": True}
    )
    assert r.json()["awarded_points"] == 0
    admin_hist = _history(client, admin)
    assert not any(e["kind"] == "task_done" for e in admin_hist["entries"])
    assert admin_hist["balance"] == 5

    # El muro muestra la tarea completada con sus puntos y el actor real.
    feed = client.get("/api/activity", headers=admin).json()
    done_events = [x for x in feed if x["type"] == "list_item" and x["action"] == "done"]
    regar = next(x for x in done_events if x["text"] == "Regar plantas")
    assert regar["points"] == 5
    assert regar["member_id"] == member["id"]
    assert regar["member_name"] == "Maria"


def test_shopping_list_points_disabled_until_enabled(client, admin):
    shop = _list(client, admin, name="Compra", kind="shopping")
    assert shop["points_enabled"] is False
    item = _item(client, admin, shop["id"], "Leche")
    assert item["points"] == 0
    r = client.patch(f"/api/lists/items/{item['id']}", headers=admin, json={"done": True})
    assert r.json()["awarded_points"] == 0
    # El primer logro se desbloquea al completar la primera tarea (aunque valga 0).
    assert _history(client, admin)["balance"] == 5

    # Se puede activar expresamente; las nuevas tareas valen 5 por defecto.
    r = client.patch(f"/api/lists/{shop['id']}", headers=admin, json={"points_enabled": True})
    assert r.status_code == 200 and r.json()["points_enabled"] is True
    item2 = _item(client, admin, shop["id"], "Pan")
    assert item2["points"] == 5
    r = client.patch(f"/api/lists/items/{item2['id']}", headers=admin, json={"status": "done"})
    assert r.json()["awarded_points"] == 5
    assert _history(client, admin)["balance"] == 10

    # Validaciones de puntos.
    assert client.post(
        f"/api/lists/{shop['id']}/items", headers=admin, json={"text": "X", "points": -1}
    ).status_code == 422
    assert client.patch(
        f"/api/lists/items/{item2['id']}", headers=admin, json={"points": 501}
    ).status_code == 422


def test_admin_adjustments_balance_guard_and_activity(client, admin, member):
    payload = {"member_id": member["id"], "delta": 10, "reason": "Ayuda extra"}
    assert client.post("/api/points/adjust", headers=member["headers"], json=payload).status_code == 403
    assert client.post(
        "/api/points/adjust", headers=admin, json={**payload, "reason": "   "}
    ).status_code == 422
    assert client.post(
        "/api/points/adjust", headers=admin, json={**payload, "delta": 0}
    ).status_code == 422
    assert client.post(
        "/api/points/adjust", headers=admin, json={**payload, "member_id": 999}
    ).status_code == 404

    r = client.post("/api/points/adjust", headers=admin, json=payload)
    assert r.status_code == 200, r.text
    entry = r.json()
    assert entry["delta"] == 10 and entry["balance"] == 10 and entry["kind"] == "adjustment"

    # No se permite dejar saldo negativo.
    assert client.post(
        "/api/points/adjust",
        headers=admin,
        json={"member_id": member["id"], "delta": -11, "reason": "Demasiado"},
    ).status_code == 422
    assert _history(client, admin, member["id"])["balance"] == 10

    r = client.post(
        "/api/points/adjust",
        headers=admin,
        json={"member_id": member["id"], "delta": -4, "reason": "Corrección"},
    )
    assert r.status_code == 200 and r.json()["balance"] == 6
    hist = _history(client, admin, member["id"])
    assert hist["balance"] == 6 and hist["week"] == 6 and hist["month"] == 6
    assert hist["entries"][0]["delta"] == -4
    assert hist["entries"][0]["reason"] == "Corrección"
    assert hist["entries"][0]["created_by_name"] == "Admin"

    summary = _summary(client, admin)
    maria = next(m for m in summary["members"] if m["member_id"] == member["id"])
    assert maria["total"] == 6 and maria["week"] == 6 and summary["family"]["total"] == 6

    # El ajuste es visible en el muro.
    feed = client.get("/api/activity", headers=admin).json()
    adj = next(x for x in feed if x["type"] == "points" and x["delta"] == -4)
    assert adj["target_name"] == "Maria"
    assert adj["reason"] == "Corrección"
    assert adj["member_name"] == "Admin"

    # Reabrir una tarea nunca deja saldo negativo: se descuenta solo lo disponible.
    lst = _list(client, admin)
    item = _item(client, admin, lst["id"], "Pintar", points=5)
    client.patch(f"/api/lists/items/{item['id']}", headers=member["headers"], json={"done": True})
    assert _history(client, admin, member["id"])["balance"] == 16
    client.post(
        "/api/points/adjust",
        headers=admin,
        json={"member_id": member["id"], "delta": -16, "reason": "Dejar a cero"},
    )
    assert _history(client, admin, member["id"])["balance"] == 0
    r = client.patch(f"/api/lists/items/{item['id']}", headers=member["headers"], json={"done": False})
    assert r.status_code == 200
    assert _history(client, admin, member["id"])["balance"] == 0


def test_summary_periods_and_restore_reversal(client, admin, member):
    # Movimiento antiguo: cuenta en el total, no en semana ni mes.
    old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=45)
    with Session(database.engine) as s:
        s.add(PointEntry(member_id=member["id"], delta=7, reason="Antiguo", kind="adjustment"))
        s.commit()
        from sqlmodel import select

        entry = s.exec(select(PointEntry)).first()
        entry.created_at = old
        s.add(entry)
        s.commit()

    summary = _summary(client, admin)
    maria = next(m for m in summary["members"] if m["member_id"] == member["id"])
    assert maria["total"] == 7 and maria["week"] == 0 and maria["month"] == 0
    assert summary["family"]["total"] == 7 and summary["family"]["week"] == 0

    # Restaurar una tarea hecha desde el archivo revierte los puntos.
    lst = _list(client, admin)
    item = _item(client, admin, lst["id"], "Lavar coche", points=5)
    client.patch(f"/api/lists/items/{item['id']}", headers=member["headers"], json={"done": True})
    assert _history(client, admin, member["id"])["balance"] == 17
    r = client.post(f"/api/lists/{lst['id']}/archive-done", headers=admin)
    assert r.json()["archived"] == 1
    r = client.post(f"/api/lists/items/{item['id']}/restore", headers=admin)
    assert r.status_code == 200
    restored = r.json()
    assert restored["done"] is False and restored["awarded_points"] == 0
    assert _history(client, admin, member["id"])["balance"] == 12
