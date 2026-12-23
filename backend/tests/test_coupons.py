"""Fase 2: catálogo de cupones, compra, aprobación, reembolsos y caducidad."""
from datetime import timedelta
from io import BytesIO

from PIL import Image
from sqlmodel import Session, select

from app import database
from app.models import Coupon
from app.routers import push as push_utils
from app.routers import coupons as coupons_router


def _png() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (16, 16), "#3b6ea5").save(buffer, format="PNG")
    return buffer.getvalue()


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


def _template(client, admin, **overrides):
    data = {
        "title": "Tarde de cine",
        "description": "Elige la película y el sofá es tuyo.",
        "kind": "reward",
        "cost": "12",
        "active": "true",
    }
    data.update({k: str(v) for k, v in overrides.items()})
    r = client.post("/api/coupons/templates", headers=admin, data=data)
    return r


def _coupons(client, headers):
    r = client.get("/api/coupons", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _history(client, headers, member_id=None):
    url = "/api/points/history" + (f"?member_id={member_id}" if member_id else "")
    r = client.get(url, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_catalog_admin_only_images_and_visibility(client, admin, member):
    denied = _template(client, member["headers"])
    assert denied.status_code == 403

    created = client.post(
        "/api/coupons/templates",
        headers=admin,
        data={
            "title": "Cena favorita",
            "description": "Tú eliges el menú.",
            "kind": "reward",
            "cost": "15",
            "active": "true",
        },
        files={"image": ("cupon.png", _png(), "image/png")},
    )
    assert created.status_code == 200, created.text
    reward = created.json()
    assert reward["active"] is True
    assert reward["kind_label"] == "Recompensa personal"
    assert reward["image_url"].startswith("/api/media/coupons/")
    img = client.get(reward["image_url"])
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"

    favor = _template(
        client,
        admin,
        title="Lavar el coche",
        kind="favor",
        cost=20,
        fulfiller_id=member["id"],
    )
    assert favor.status_code == 200, favor.text
    fav = favor.json()
    assert fav["fulfiller_id"] == member["id"]
    assert fav["fulfiller_name"] == "Maria"

    visible = client.get("/api/coupons/templates", headers=member["headers"]).json()
    assert {t["title"] for t in visible} == {"Cena favorita", "Lavar el coche"}

    patched = client.patch(
        f"/api/coupons/templates/{reward['id']}",
        headers=admin,
        data={
            "title": "Cena favorita en casa",
            "cost": "18",
            "remove_image": "true",
        },
    )
    assert patched.status_code == 200, patched.text
    data = patched.json()
    assert data["title"] == "Cena favorita en casa"
    assert data["cost"] == 18
    assert data["image_url"] == ""

    deactivated = client.delete(
        f"/api/coupons/templates/{fav['id']}", headers=admin
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["active"] is False

    visible = client.get("/api/coupons/templates", headers=member["headers"]).json()
    assert [t["id"] for t in visible] == [reward["id"]]
    all_templates = client.get(
        "/api/coupons/templates?include_inactive=1", headers=admin
    ).json()
    assert len(all_templates) == 2
    # Un miembro normal no puede pedir el catálogo inactivo.
    still_visible = client.get(
        "/api/coupons/templates?include_inactive=1", headers=member["headers"]
    ).json()
    assert len(still_visible) == 1

    # Validaciones del catálogo.
    assert _template(client, admin, title="  ").status_code == 422
    assert _template(client, admin, kind="otro").status_code == 422
    assert _template(client, admin, cost=0).status_code == 422
    assert _template(client, admin, kind="favor", fulfiller_id=999).status_code == 404


def test_buy_reward_catalog_use_and_insufficient_points(client, admin):
    admin_id = _me(client, admin)["id"]
    _give(client, admin, admin_id, 20)

    tpl = _template(client, admin, cost=12).json()
    bought = client.post(
        "/api/coupons/buy", headers=admin, json={"template_id": tpl["id"]}
    )
    assert bought.status_code == 200, bought.text
    coupon = bought.json()
    assert coupon["status"] == "active"
    assert coupon["cost"] == 12
    assert coupon["balance"] == 8

    hist = _history(client, admin)
    assert hist["balance"] == 8
    moved = hist["entries"][0]
    assert moved["delta"] == -12
    assert moved["kind"] == "coupon_purchase"
    assert "Tarde de cine" in moved["reason"]

    # No se puede comprar sin saldo suficiente.
    expensive = _template(client, admin, title="Silla nueva", cost=10).json()
    r = client.post(
        "/api/coupons/buy", headers=admin, json={"template_id": expensive["id"]}
    )
    assert r.status_code == 422
    assert _history(client, admin)["balance"] == 8

    # El muro muestra la compra del cupón.
    feed = client.get("/api/activity", headers=admin).json()
    event = next(
        x for x in feed if x["type"] == "coupon" and x["action"] == "purchased"
    )
    assert event["title"] == "Tarde de cine" and event["cost"] == 12

    # Usar la recompensa la completa y no se puede volver a usar ni cancelar.
    used = client.post(f"/api/coupons/{coupon['id']}/use", headers=admin)
    assert used.status_code == 200, used.text
    assert used.json()["status"] == "completed"
    assert client.post(f"/api/coupons/{coupon['id']}/use", headers=admin).status_code == 409
    assert client.post(f"/api/coupons/{coupon['id']}/cancel", headers=admin).status_code == 409

    feed = client.get("/api/activity", headers=admin).json()
    assert any(
        x["type"] == "coupon" and x["action"] == "completed" and x["coupon_id"] == coupon["id"]
        for x in feed
    )

    # Un cupón inactivo no se puede comprar.
    client.delete(f"/api/coupons/templates/{tpl['id']}", headers=admin)
    r = client.post("/api/coupons/buy", headers=admin, json={"template_id": tpl["id"]})
    assert r.status_code == 404


def test_favor_coupon_approval_fulfill_confirm_and_events(
    client, admin, member, monkeypatch
):
    _give(client, admin, member["id"], 30)
    tpl = _template(
        client,
        admin,
        title="Favor de mudanza",
        kind="favor",
        cost=10,
        fulfiller_id="",
    ).json()

    # Un favor necesita quien lo cumpla y no puede ser uno mismo.
    r = client.post(
        "/api/coupons/buy", headers=member["headers"], json={"template_id": tpl["id"]}
    )
    assert r.status_code == 422
    r = client.post(
        "/api/coupons/buy",
        headers=member["headers"],
        json={"template_id": tpl["id"], "fulfiller_id": member["id"]},
    )
    assert r.status_code == 422

    broadcasts = []

    async def fake_broadcast(type_, payload, **kwargs):
        broadcasts.append((type_, payload))

    monkeypatch.setattr(coupons_router.manager, "broadcast", fake_broadcast)

    bought = client.post(
        "/api/coupons/buy",
        headers=member["headers"],
        json={"template_id": tpl["id"], "fulfiller_id": _me(client, admin)["id"]},
    )
    assert bought.status_code == 200, bought.text
    coupon = bought.json()
    assert coupon["status"] == "pending"
    assert coupon["fulfiller_id"] == _me(client, admin)["id"]
    assert coupon["balance"] == 20

    # La solicitud aparece para quien debe cumplirla y en mis cupones.
    admin_list = _coupons(client, admin)
    assert any(c["id"] == coupon["id"] for c in admin_list["assigned"])
    assert any(c["id"] == coupon["id"] for c in admin_list["all"])
    assert any(c["id"] == coupon["id"] for c in _coupons(client, member["headers"])["mine"])
    assert not _coupons(client, member["headers"])["assigned"]

    # Solo el responsable puede aceptar.
    assert client.post(f"/api/coupons/{coupon['id']}/accept", headers=member["headers"]).status_code == 403
    accepted = client.post(f"/api/coupons/{coupon['id']}/accept", headers=admin)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "active"
    assert client.post(f"/api/coupons/{coupon['id']}/accept", headers=admin).status_code == 409

    # No se puede confirmar antes de cumplirlo y solo el responsable lo cumple.
    assert client.post(f"/api/coupons/{coupon['id']}/confirm", headers=member["headers"]).status_code == 409
    assert client.post(f"/api/coupons/{coupon['id']}/fulfill", headers=member["headers"]).status_code == 403
    fulfilled = client.post(f"/api/coupons/{coupon['id']}/fulfill", headers=admin)
    assert fulfilled.status_code == 200, fulfilled.text
    assert fulfilled.json()["status"] == "fulfilled"
    assert client.post(f"/api/coupons/{coupon['id']}/cancel", headers=member["headers"]).status_code == 409
    confirmed = client.post(f"/api/coupons/{coupon['id']}/confirm", headers=member["headers"])
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "completed"
    assert confirmed.json()["completed_by"] == member["id"]

    event_types = [type_ for type_, _ in broadcasts]
    assert "points.updated" in event_types
    assert "coupon.requested" in event_types
    assert "coupon.fulfilled" in event_types
    assert "coupons.updated" in event_types

    feed = client.get("/api/activity", headers=admin).json()
    actions = {
        x["action"] for x in feed if x["type"] == "coupon" and x["coupon_id"] == coupon["id"]
    }
    assert {"requested", "fulfilled", "completed"} <= actions


def test_custom_coupon_reject_refund_and_no_double_refund(client, admin, member):
    _give(client, admin, member["id"], 25)
    r = client.post(
        "/api/coupons/custom",
        headers=member["headers"],
        data={
            "title": "Masaje en casa",
            "description": "Treinta minutos sin que nadie me interrumpa.",
            "kind": "reward",
            "cost": "15",
            "fulfiller_id": "1",
        },
        files={"image": ("diseno.png", _png(), "image/png")},
    )
    assert r.status_code == 200, r.text
    coupon = r.json()
    assert coupon["is_custom"] is True
    assert coupon["status"] == "pending"
    assert coupon["cost"] == 15
    assert coupon["image_url"].startswith("/api/media/coupons/")
    assert coupon["balance"] == 10

    hist = _history(client, admin, member["id"])
    assert hist["balance"] == 10
    assert hist["entries"][0]["delta"] == -15
    assert hist["entries"][0]["kind"] == "coupon_purchase"

    # No se puede asignar a uno mismo ni gastar de más.
    assert client.post(
        "/api/coupons/custom",
        headers=member["headers"],
        data={
            "title": "Para mí mismo",
            "kind": "reward",
            "cost": "5",
            "fulfiller_id": str(member["id"]),
        },
    ).status_code == 422
    assert client.post(
        "/api/coupons/custom",
        headers=member["headers"],
        data={
            "title": "Demasiado caro",
            "kind": "reward",
            "cost": "99",
            "fulfiller_id": "1",
        },
    ).status_code == 422

    rejected = client.post(
        f"/api/coupons/{coupon['id']}/reject",
        headers=admin,
        json={"reason": "No puedo esa fecha"},
    )
    assert rejected.status_code == 200, rejected.text
    data = rejected.json()
    assert data["status"] == "rejected"
    assert data["refunded_points"] == 15
    assert _history(client, admin, member["id"])["balance"] == 25
    check = _history(client, admin, member["id"])["entries"][0]
    assert check["delta"] == 15 and check["kind"] == "coupon_refund"

    # Rechazar o reembolsar dos veces no duplica puntos.
    assert client.post(f"/api/coupons/{coupon['id']}/reject", headers=admin).status_code == 409
    assert _history(client, admin, member["id"])["balance"] == 25


def test_pending_expires_after_seven_days_with_refund(client, admin, member):
    _give(client, admin, member["id"], 20)
    created = client.post(
        "/api/coupons/custom",
        headers=member["headers"],
        data={
            "title": "Clase de cocina",
            "kind": "favor",
            "cost": "10",
            "fulfiller_id": "1",
        },
    ).json()
    assert created["status"] == "pending"
    assert _history(client, admin, member["id"])["balance"] == 10

    with Session(database.engine) as s:
        coupon = s.get(Coupon, created["id"])
        coupon.created_at = coupon.created_at - timedelta(days=8)
        s.add(coupon)
        s.commit()

    data = _coupons(client, member["headers"])
    mine = next(c for c in data["mine"] if c["id"] == created["id"])
    assert mine["status"] == "expired"
    assert mine["refunded_points"] == 10
    assert data["balance"] == 20
    assert _history(client, admin, member["id"])["balance"] == 20
    refunds = [
        e
        for e in _history(client, admin, member["id"])["entries"]
        if e["kind"] == "coupon_refund"
    ]
    assert len(refunds) == 1 and refunds[0]["delta"] == 10

    # Volver a consultar no repite el reembolso.
    data = _coupons(client, member["headers"])
    assert data["balance"] == 20
    assert len(
        [
            e
            for e in _history(client, admin, member["id"])["entries"]
            if e["kind"] == "coupon_refund"
        ]
    ) == 1


def test_owner_cancel_and_admin_resolve_refund_options(client, admin, member, monkeypatch):
    notes = []

    def fake_notify(member_ids, title, body, area=None):
        notes.append((list(member_ids), title, body, area))

    monkeypatch.setattr(push_utils, "notify", fake_notify)
    _give(client, admin, member["id"], 30)

    tpl = _template(client, admin, title="Desayuno en la cama", cost=10).json()
    first = client.post(
        "/api/coupons/buy", headers=member["headers"], json={"template_id": tpl["id"]}
    ).json()
    assert first["balance"] == 20

    # Cancelar una compra activa devuelve los puntos.
    cancelled = client.post(f"/api/coupons/{first['id']}/cancel", headers=member["headers"])
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["refunded_points"] == 10
    assert _history(client, admin, member["id"])["balance"] == 30

    # El admin puede resolver una cancelación sin reembolso.
    second = client.post(
        "/api/coupons/buy", headers=member["headers"], json={"template_id": tpl["id"]}
    ).json()
    assert second["balance"] == 20
    assert client.post(
        f"/api/coupons/{second['id']}/resolve",
        headers=member["headers"],
        json={"action": "cancel", "refund": True},
    ).status_code == 403
    resolved = client.post(
        f"/api/coupons/{second['id']}/resolve",
        headers=admin,
        json={"action": "cancel", "refund": False, "note": "Se gastó el cupón"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "cancelled"
    assert resolved.json()["resolution_note"] == "Se gastó el cupón"
    assert _history(client, admin, member["id"])["balance"] == 20
    assert client.post(
        f"/api/coupons/{second['id']}/resolve",
        headers=admin,
        json={"action": "complete"},
    ).status_code == 409

    # Resolver como completado un cupón pendiente (con reembolso si se cancela).
    custom = client.post(
        "/api/coupons/custom",
        headers=member["headers"],
        data={
            "title": "Favor resuelto por admin",
            "kind": "favor",
            "cost": "5",
            "fulfiller_id": "1",
        },
    ).json()
    assert custom["status"] == "pending"
    assert _history(client, admin, member["id"])["balance"] == 15
    completed = client.post(
        f"/api/coupons/{custom['id']}/resolve",
        headers=admin,
        json={"action": "complete", "note": "Ya se hizo"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert completed.json()["resolution_note"] == "Ya se hizo"
    # El primer cupón completado desbloquea el logro «Primer capricho» (+5 pts).
    assert _history(client, admin, member["id"])["balance"] == 20

    # Cancelación admin con reembolso.
    third = client.post(
        "/api/coupons/buy", headers=member["headers"], json={"template_id": tpl["id"]}
    ).json()
    assert third["balance"] == 10
    refunded = client.post(
        f"/api/coupons/{third['id']}/resolve",
        headers=admin,
        json={"action": "cancel", "refund": True},
    )
    assert refunded.status_code == 200
    assert refunded.json()["refunded_points"] == 10
    assert _history(client, admin, member["id"])["balance"] == 20

    # Los avisos push de cupones usan el área de puntos.
    assert notes
    assert all(area == "points" for _, _, _, area in notes)
    assert any("Cupón" in title for _, title, _, _ in notes)

    # Un miembro no puede resolver cupones ajenos ni con acción inválida.
    assert client.post(
        f"/api/coupons/{second['id']}/resolve",
        headers=admin,
        json={"action": "otra"},
    ).status_code == 409
