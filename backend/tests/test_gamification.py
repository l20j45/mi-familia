"""Fase 3: logros automáticos, retos familiares y regalos de puntos."""
from datetime import datetime, timedelta, timezone

from app.routers import gamification as gamification_router
from app.routers import push as push_utils


def _me(client, headers):
    r = client.get("/api/auth/me", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _give(client, admin, member_id, amount, reason="Puntos de prueba"):
    r = client.post(
        "/api/points/adjust",
        headers=admin,
        json={"member_id": member_id, "delta": amount, "reason": reason},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _history(client, headers, member_id):
    r = client.get(f"/api/points/history?member_id={member_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _task_list(client, admin, name="Tareas Fase 3"):
    r = client.post("/api/lists", headers=admin, json={"name": name, "kind": "todo"})
    assert r.status_code == 200, r.text
    return r.json()


def _add_and_complete(client, admin, headers, list_id, text, member_id=None, points=5):
    payload = {"text": text, "points": points}
    if member_id:
        payload["member_id"] = member_id
    r = client.post(f"/api/lists/{list_id}/items", headers=admin, json=payload)
    assert r.status_code == 200, r.text
    item = r.json()
    r = client.patch(
        f"/api/lists/items/{item['id']}", headers=headers, json={"done": True}
    )
    assert r.status_code == 200, r.text
    return r.json()


def _today():
    return datetime.now(timezone.utc).date()


def _challenge(client, admin, **overrides):
    payload = {
        "title": "Reto de la semana",
        "description": "Completar tareas en familia.",
        "metric": "tasks",
        "target": 2,
        "reward_points": 7,
        "starts_at": _today().isoformat(),
        "ends_at": (_today() + timedelta(days=3)).isoformat(),
    }
    payload.update(overrides)
    return client.post("/api/challenges", headers=admin, json=payload)


def test_achievements_unlock_once_with_bonus_and_appear_on_wall(
    client, admin, member, monkeypatch
):
    lst = _task_list(client, admin)

    # Completar la primera tarea da 5 pts de tarea + 5 del logro «Primer paso».
    _add_and_complete(client, admin, member["headers"], lst["id"], "Tarea 1")
    hist = _history(client, admin, member["id"])
    assert hist["balance"] == 10
    assert any(
        e["kind"] == "achievement" and e["delta"] == 5 and "Primer paso" in e["reason"]
        for e in hist["entries"]
    )
    r = client.get("/api/achievements", headers=member["headers"])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["member"]["id"] == member["id"]
    assert data["unlocked_count"] == 1
    first = next(a for a in data["achievements"] if a["key"] == "first_task")
    assert first["unlocked"] is True and first["awarded_points"] == 5
    assert first["progress_capped"] == 1 and first["percent"] == 100

    # Volver a consultar no duplica el bonus.
    again = client.get("/api/achievements", headers=member["headers"]).json()
    assert again["unlocked_count"] == 1
    assert _history(client, admin, member["id"])["balance"] == 10

    # Cuatro tareas más desbloquean «Manos a la obra» (5 tareas, +10).
    for i in range(2, 6):
        _add_and_complete(client, admin, member["headers"], lst["id"], f"Tarea {i}")
    hist = _history(client, admin, member["id"])
    # 5 tareas x 5 = 25, logros: 5 + 10 = 15.
    assert hist["balance"] == 40
    data = client.get("/api/achievements", headers=member["headers"]).json()
    assert data["unlocked_count"] == 2
    five = next(a for a in data["achievements"] if a["key"] == "tasks_5")
    assert five["unlocked"] is True and five["awarded_points"] == 10
    locked = next(a for a in data["achievements"] if a["key"] == "tasks_25")
    assert locked["unlocked"] is False and locked["progress_capped"] == 5
    assert locked["target"] == 25

    # El muro muestra los logros y la lista de miembros incluye el recuento.
    feed = client.get("/api/activity", headers=admin).json()
    items = [x for x in feed if x["type"] == "achievement"]
    assert {x["key"] for x in items} >= {"first_task", "tasks_5"}
    assert any(x["title"] == "Primer paso" and x["points"] == 5 for x in items)
    assert any(x["member_id"] == member["id"] for x in data["by_member"])

    # Un miembro normal no puede espiar logros ajenos; el admin sí.
    as_member = client.get(
        f"/api/achievements?member_id={_me(client, admin)['id']}",
        headers=member["headers"],
    ).json()
    assert as_member["member"]["id"] == member["id"]
    assert client.get("/api/achievements?member_id=999", headers=admin).status_code == 404


def test_challenges_progress_award_once_and_admin_crud(client, admin, member, monkeypatch):
    notifications = []

    def fake_notify(member_ids, title, body, area=None):
        notifications.append((list(member_ids), title, body, area))

    monkeypatch.setattr(push_utils, "notify", fake_notify)

    # Solo el admin puede crear y validar.
    assert client.post(
        "/api/challenges",
        headers=member["headers"],
        json={"title": "No", "target": 1, "reward_points": 1},
    ).status_code == 403
    assert _challenge(client, admin, title="   ").status_code == 422
    assert _challenge(client, admin, metric="otro").status_code == 422
    assert _challenge(client, admin, target=0).status_code == 422
    assert _challenge(client, admin, reward_points=0).status_code == 422
    assert _challenge(
        client,
        admin,
        starts_at=_today().isoformat(),
        ends_at=(_today() - timedelta(days=1)).isoformat(),
    ).status_code == 422

    created = _challenge(client, admin)
    assert created.status_code == 200, created.text
    challenge = created.json()
    assert challenge["metric_label"] == "Tareas completadas"
    assert challenge["status"] == "active" and challenge["progress"] == 0
    assert challenge["completed"] is False and challenge["reward_points"] == 7

    # Un reto que empieza mañana no se gana aunque ya haya tareas hechas.
    upcoming = _challenge(
        client,
        admin,
        title="Reto futuro",
        starts_at=(_today() + timedelta(days=1)).isoformat(),
        ends_at=(_today() + timedelta(days=5)).isoformat(),
    )
    assert upcoming.status_code == 200, upcoming.text
    upcoming_id = upcoming.json()["id"]

    lst = _task_list(client, admin)
    _add_and_complete(client, admin, member["headers"], lst["id"], "Primera")
    listing = client.get("/api/challenges", headers=member["headers"]).json()
    mine = next(c for c in listing["challenges"] if c["id"] == challenge["id"])
    assert mine["progress"] == 1 and mine["percent"] == 50 and mine["completed"] is False
    future = next(c for c in listing["challenges"] if c["id"] == upcoming_id)
    assert future["status"] == "upcoming" and future["completed"] is False

    _add_and_complete(client, admin, member["headers"], lst["id"], "Segunda")
    listing = client.get("/api/challenges", headers=member["headers"]).json()
    mine = next(c for c in listing["challenges"] if c["id"] == challenge["id"])
    assert mine["completed"] is True and mine["percent"] == 100
    assert mine["awarded_points"] == 7 and mine["completed_count"] == 1
    assert mine["completed_members"][0]["name"] == "Maria"
    # Balance: 2 tareas (10) + logro primer paso (5) + logro 5 tareas? no +
    # logro de 3 días? no + reto (7).
    hist = _history(client, admin, member["id"])
    assert hist["balance"] == 22
    rewards = [e for e in hist["entries"] if e["kind"] == "challenge"]
    assert len(rewards) == 1 and rewards[0]["delta"] == 7
    assert "Reto de la semana" in rewards[0]["reason"]

    # Volver a evaluar no repite la recompensa.
    client.get("/api/challenges", headers=admin)
    assert _history(client, admin, member["id"])["balance"] == 22
    assert len([e for e in _history(client, admin, member["id"])["entries"] if e["kind"] == "challenge"]) == 1

    # Aviso push del reto superado en el área de puntos y evento en el muro.
    assert any(title == "Reto superado" and area == "points" for _, title, _, area in notifications)
    feed = client.get("/api/activity", headers=admin).json()
    event = next(
        x for x in feed if x["type"] == "challenge" and x["challenge_id"] == challenge["id"]
    )
    assert event["member_name"] == "Maria" and event["points"] == 7

    # Editar y desactivar: solo admin; los retos inactivos solo los ve el admin.
    assert client.patch(
        f"/api/challenges/{challenge['id']}",
        headers=member["headers"],
        json={"title": "Otro"},
    ).status_code == 403
    patched = client.patch(
        f"/api/challenges/{challenge['id']}",
        headers=admin,
        json={"title": "Reto editado", "target": 3, "reward_points": 9},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "Reto editado"
    assert patched.json()["target"] == 3
    # Ya estaba premiado (por María): cambiar la meta no quita el premio.
    assert patched.json()["completed_count"] == 1
    assert patched.json()["awarded_points"] == 0  # el admin no lo tiene

    assert client.delete(
        f"/api/challenges/{challenge['id']}", headers=member["headers"]
    ).status_code == 403
    off = client.delete(f"/api/challenges/{challenge['id']}", headers=admin)
    assert off.status_code == 200 and off.json()["active"] is False
    member_list = client.get("/api/challenges", headers=member["headers"]).json()
    assert all(c["id"] != challenge["id"] for c in member_list["challenges"])
    admin_list = client.get(
        "/api/challenges?include_inactive=1", headers=admin
    ).json()
    archived = next(c for c in admin_list["challenges"] if c["id"] == challenge["id"])
    assert archived["status"] == "inactive"
    assert client.patch(
        "/api/challenges/999", headers=admin, json={"title": "Nada"}
    ).status_code == 404


def test_gifts_transfer_points_unlock_achievements_and_notify(
    client, admin, member, monkeypatch
):
    notifications = []

    def fake_notify(member_ids, title, body, area=None):
        notifications.append((list(member_ids), title, body, area))

    monkeypatch.setattr(push_utils, "notify", fake_notify)
    admin_id = _me(client, admin)["id"]
    _give(client, admin, member["id"], 60)

    # Validaciones del regalo.
    assert client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": member["id"], "amount": 5},
    ).status_code == 422
    assert client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": admin_id, "amount": 0},
    ).status_code == 422
    assert client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": admin_id, "amount": 501},
    ).status_code == 422
    assert client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": admin_id, "amount": 5, "message": "x" * 201},
    ).status_code == 422
    assert client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": admin_id, "amount": 61},
    ).status_code == 422
    assert client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": 999, "amount": 5},
    ).status_code == 404

    first = client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": admin_id, "amount": 10, "message": "Gracias por todo"},
    )
    assert first.status_code == 200, first.text
    gift = first.json()
    assert gift["amount"] == 10 and gift["message"] == "Gracias por todo"
    assert gift["sender_name"] == "Maria" and gift["recipient_name"] == "Admin"
    # 60 - 10 + 5 del logro «Detalle».
    assert gift["balance"] == 55
    assert _history(client, admin, member["id"])["balance"] == 55
    assert _history(client, admin, admin_id)["balance"] == 10
    assert any(
        e["kind"] == "gift_sent" and e["delta"] == -10
        for e in _history(client, admin, member["id"])["entries"]
    )
    assert any(
        e["kind"] == "gift_received" and e["delta"] == 10
        for e in _history(client, admin, admin_id)["entries"]
    )

    # Un segundo regalo cruza los 25 pts regalados: desbloquea «Corazón generoso».
    second = client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": admin_id, "amount": 20},
    ).json()
    assert second["balance"] == 45
    achievements = client.get("/api/achievements", headers=member["headers"]).json()
    unlocked = {a["key"] for a in achievements["achievements"] if a["unlocked"]}
    assert {"first_gift", "generous_25"} <= unlocked

    # Listados de enviados/recibidos.
    sent = client.get("/api/gifts", headers=member["headers"]).json()["sent"]
    assert [g["amount"] for g in sent] == [20, 10]
    received = client.get("/api/gifts", headers=admin).json()["received"]
    assert [g["amount"] for g in received] == [20, 10]
    assert received[1]["message"] == "Gracias por todo"

    # Avisos push al receptor (admin) con área de puntos.
    mine_notices = [n for n in notifications if admin_id in n[0] and n[1] == "Te regalaron puntos"]
    assert len(mine_notices) == 2 and all(n[3] == "points" for n in mine_notices)
    assert notifications and all(area == "points" for _, _, _, area in notifications)

    # El muro publica el regalo.
    feed = client.get("/api/activity", headers=admin).json()
    gifts = [x for x in feed if x["type"] == "gift"]
    assert gifts and gifts[0]["amount"] == 20 and gifts[0]["recipient_name"] == "Admin"
    assert any(x["message"] == "Gracias por todo" for x in gifts)


def test_gift_challenge_and_coupon_challenge_awards(client, admin, member):
    admin_id = _me(client, admin)["id"]
    _give(client, admin, member["id"], 30)

    gifts_challenge = _challenge(
        client,
        admin,
        title="Detalle en puntos",
        metric="gift_points",
        target=25,
        reward_points=9,
    )
    assert gifts_challenge.status_code == 200, gifts_challenge.text
    r = client.post(
        "/api/gifts",
        headers=member["headers"],
        json={"recipient_id": admin_id, "amount": 30},
    )
    assert r.status_code == 200, r.text
    # 30 - 30 + logro detalle (5) + logro generoso (10) + reto (9).
    assert r.json()["balance"] == 24
    listing = client.get("/api/challenges", headers=member["headers"]).json()
    gift_ch = next(c for c in listing["challenges"] if c["id"] == gifts_challenge.json()["id"])
    assert gift_ch["completed"] is True and gift_ch["awarded_points"] == 9

    # Reto de cupones completados.
    coupon_challenge = _challenge(
        client,
        admin,
        title="Un capricho",
        metric="coupons",
        target=1,
        reward_points=3,
    ).json()
    tpl = client.post(
        "/api/coupons/templates",
        headers=admin,
        data={
            "title": "Café preparado",
            "kind": "reward",
            "cost": "5",
            "active": "true",
        },
    ).json()
    bought = client.post(
        "/api/coupons/buy",
        headers=member["headers"],
        json={"template_id": tpl["id"]},
    )
    assert bought.status_code == 200, bought.text
    used = client.post(
        f"/api/coupons/{bought.json()['id']}/use", headers=member["headers"]
    )
    assert used.status_code == 200, used.text
    # 24 - 5 + logro primer cupón (5) + reto cupones (3).
    assert _history(client, admin, member["id"])["balance"] == 27
    listing = client.get("/api/challenges", headers=member["headers"]).json()
    coupon_ch = next(c for c in listing["challenges"] if c["id"] == coupon_challenge["id"])
    assert coupon_ch["completed"] is True
    achievements = client.get("/api/achievements", headers=member["headers"]).json()
    assert any(
        a["key"] == "first_coupon" and a["unlocked"] for a in achievements["achievements"]
    )
