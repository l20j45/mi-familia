"""Privacidad: listas privadas, salud privada (citas, expediente, vitales, estudios),
fotos médicas en galería, actividad de ubicación y filtrado de WebSocket."""
import asyncio
import io
import json

from PIL import Image
from sqlmodel import Session

from app import database
from app.models import MedicalStudy, PushSubscription
from app.routers import push as push_utils
from app.ws import ConnectionManager


def _png_bytes(color=(200, 120, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, format="PNG")
    buf.seek(0)
    return buf


def test_private_list_hidden_and_protected(client, admin, member):
    r = client.post(
        "/api/lists",
        headers=member["headers"],
        json={"name": "Diario", "kind": "todo", "private": True},
    )
    assert r.status_code == 200, r.text
    lst = r.json()
    assert lst["private"] is True and lst["created_by"] == member["id"]
    lid = lst["id"]

    # Solo su dueña la ve; el admin no la ve en listas, búsqueda ni muro.
    assert [l["id"] for l in client.get("/api/lists", headers=member["headers"]).json()] == [lid]
    assert client.get("/api/lists", headers=admin).json() == []

    item = client.post(
        f"/api/lists/{lid}/items",
        headers=member["headers"],
        json={"text": "Secreto privado"},
    )
    assert item.status_code == 200, item.text
    iid = item.json()["id"]

    assert client.get("/api/search?q=Secreto", headers=admin).json() == []
    assert any(x["label"] == "Secreto privado" for x in client.get("/api/search?q=Secreto", headers=member["headers"]).json())

    admin_feed = client.get("/api/activity?limit=100", headers=admin).json()
    assert not any(x.get("list_id") == lid or x.get("id") == f"list-{lid}" for x in admin_feed)
    member_feed = client.get("/api/activity?limit=100", headers=member["headers"]).json()
    assert not any(x.get("list_id") == lid for x in member_feed)

    # El admin no puede leer, editar ni borrar nada de la lista privada.
    assert client.patch(f"/api/lists/{lid}", headers=admin, json={"name": "Hack"}).status_code == 404
    assert client.delete(f"/api/lists/{lid}", headers=admin).status_code == 404
    assert client.post(f"/api/lists/{lid}/items", headers=admin, json={"text": "No"}).status_code == 404
    assert client.post(f"/api/lists/{lid}/rotate", headers=admin).status_code == 404
    assert client.patch(f"/api/lists/items/{iid}", headers=admin, json={"done": True}).status_code == 404
    assert client.post(f"/api/lists/items/{iid}/notes", headers=admin, json={"text": "No"}).status_code == 404
    assert client.delete(f"/api/lists/items/{iid}", headers=admin).status_code == 404

    # Ella sí puede gestionarla y ver el seguimiento.
    note = client.post(
        f"/api/lists/items/{iid}/notes",
        headers=member["headers"],
        json={"text": "Mi nota"},
    )
    assert note.status_code == 200, note.text
    assert note.json()["notes"][0]["text"] == "Mi nota"
    assert client.patch(f"/api/lists/items/{iid}", headers=member["headers"], json={"done": True}).status_code == 200

    # Al convertirla en compartida vuelve a estar disponible para todos.
    assert client.patch(f"/api/lists/{lid}", headers=member["headers"], json={"private": False}).status_code == 200
    assert [l["id"] for l in client.get("/api/lists", headers=admin).json()] == [lid]
    assert any(x["label"] == "Secreto privado" for x in client.get("/api/search?q=Secreto", headers=admin).json())

    # Otra persona no puede volver a hacerla privada.
    r = client.patch(f"/api/lists/{lid}", headers=admin, json={"private": True})
    assert r.status_code == 403

    # La dueña sí; el admin deja de verla de inmediato.
    r = client.patch(f"/api/lists/{lid}", headers=member["headers"], json={"private": True})
    assert r.status_code == 200 and r.json()["private"] is True
    assert client.get("/api/lists", headers=admin).json() == []
    assert client.post(f"/api/lists/{lid}/items", headers=admin, json={"text": "No"}).status_code == 404


def test_private_list_shopping_does_not_notify_others(client, admin, member, monkeypatch):
    from app.routers import lists as lists_router

    calls = []
    monkeypatch.setattr(
        lists_router.push_utils,
        "notify_all_except",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    r = client.post(
        "/api/lists",
        headers=member["headers"],
        json={"name": "Compra íntima", "kind": "shopping", "private": True},
    )
    assert r.status_code == 200, r.text
    lid = r.json()["id"]
    client.post(f"/api/lists/{lid}/items", headers=member["headers"], json={"text": "Pan"})
    assert calls == []

    shared = client.post(
        "/api/lists",
        headers=admin,
        json={"name": "Compra casa", "kind": "shopping"},
    ).json()["id"]
    client.post(f"/api/lists/{shared}/items", headers=admin, json={"text": "Leche"})
    assert len(calls) == 1


def test_private_medical_appointments_entries_and_vitals(client, admin, member):
    h_admin = admin
    h_member = member["headers"]

    # Cita privada del admin sobre María: María no la ve ni la puede tocar.
    r = client.post(
        "/api/medical/appointments",
        headers=h_admin,
        json={
            "member_id": member["id"],
            "title": "Terapia privada",
            "at": "2026-12-18T10:00",
            "private": True,
        },
    )
    assert r.status_code == 200, r.text
    appt = r.json()
    assert appt["private"] is True and appt["created_by"] == 1
    aid = appt["id"]

    assert all(a["id"] != aid for a in client.get("/api/medical/appointments", headers=h_member).json())
    overview = client.get("/api/medical/overview", headers=h_member).json()
    mrow = next(x for x in overview["members"] if x["member_id"] == member["id"])
    assert mrow["next_appointment"] is None
    assert client.get("/api/search?q=Terapia", headers=h_member).json() == []
    pending = client.get("/api/reminders/pending", headers=h_member).json()
    assert all(p.get("title") != "Terapia privada" for p in pending)

    assert client.patch(
        f"/api/medical/appointments/{aid}",
        headers=h_member,
        json={
            "member_id": member["id"],
            "title": "Hack",
            "at": "2026-12-18T10:00",
            "private": False,
        },
    ).status_code == 404
    assert client.delete(f"/api/medical/appointments/{aid}", headers=h_member).status_code == 404
    assert client.post(
        f"/api/medical/appointments/{aid}/photos",
        headers=h_member,
        files={"file": ("receta.png", _png_bytes(), "image/png")},
        data={"caption": "No"},
    ).status_code == 404

    # El dueño sí la ve y puede compartirla; luego otro no puede volver a ocultarla.
    assert any(a["id"] == aid for a in client.get("/api/medical/appointments", headers=h_admin).json())
    r = client.patch(
        f"/api/medical/appointments/{aid}",
        headers=h_admin,
        json={
            "member_id": member["id"],
            "title": "Terapia privada",
            "at": "2026-12-18T10:00",
            "private": False,
        },
    )
    assert r.status_code == 200, r.text
    assert any(a["id"] == aid for a in client.get("/api/medical/appointments", headers=h_member).json())
    assert client.patch(
        f"/api/medical/appointments/{aid}",
        headers=h_member,
        json={
            "member_id": member["id"],
            "title": "Terapia privada",
            "at": "2026-12-18T10:00",
            "private": True,
        },
    ).status_code == 403

    # Entrada privada del expediente
    r = client.post(
        "/api/medical/records",
        headers=h_admin,
        json={
            "member_id": member["id"],
            "kind": "nota",
            "title": "Diagnóstico reservado",
            "private": True,
        },
    )
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert all(e["id"] != eid for e in client.get(
        f"/api/medical/records?member_id={member['id']}", headers=h_member
    ).json())
    overview = client.get("/api/medical/overview", headers=h_member).json()
    mrow = next(x for x in overview["members"] if x["member_id"] == member["id"])
    assert all(e["id"] != eid for e in mrow["entries"])
    assert client.get("/api/search?q=Diagnóstico", headers=h_member).json() == []
    assert client.patch(
        f"/api/medical/records/{eid}",
        headers=h_member,
        json={"member_id": member["id"], "kind": "nota", "title": "Hack", "private": False},
    ).status_code == 404
    assert client.delete(f"/api/medical/records/{eid}", headers=h_member).status_code == 404

    # Medición privada
    r = client.post(
        "/api/medical/vitals",
        headers=h_admin,
        json={
            "member_id": member["id"],
            "kind": "peso",
            "value": 64.5,
            "day": "2026-12-10",
            "private": True,
        },
    )
    assert r.status_code == 200, r.text
    vid = r.json()["id"]
    assert all(v["id"] != vid for v in client.get(
        f"/api/medical/vitals?member_id={member['id']}", headers=h_member
    ).json())
    overview = client.get("/api/medical/overview", headers=h_member).json()
    mrow = next(x for x in overview["members"] if x["member_id"] == member["id"])
    assert "peso" not in (mrow["latest_vitals"] or {})
    assert client.delete(f"/api/medical/vitals/{vid}", headers=h_member).status_code == 404
    assert any(v["id"] == vid for v in client.get(
        f"/api/medical/vitals?member_id={member['id']}", headers=h_admin
    ).json())


def test_private_medical_study_hidden(client, admin, member):
    with Session(database.engine) as session:
        study = MedicalStudy(
            member_id=member["id"],
            kind="analisis",
            title="Estudio confidencial",
            private=True,
            created_by=1,
            papra_id="doc_privado",
        )
        session.add(study)
        session.commit()
        session.refresh(study)
        sid = study.id

    assert all(
        s["id"] != sid
        for s in client.get(
            f"/api/medical/studies?member_id={member['id']}", headers=member["headers"]
        ).json()
    )
    overview = client.get("/api/medical/overview", headers=member["headers"]).json()
    mrow = next(x for x in overview["members"] if x["member_id"] == member["id"])
    assert all((e["id"] != sid) for e in [mrow["last_study"]] if e)
    assert mrow["studies"] == 0
    assert client.delete(
        f"/api/medical/studies/{sid}", headers=member["headers"]
    ).status_code == 404
    assert any(
        s["id"] == sid
        for s in client.get(
            f"/api/medical/studies?member_id={member['id']}", headers=admin
        ).json()
    )


def test_gallery_hides_private_appointment_photos(client, admin, member):
    def create_appt(title, private):
        return client.post(
            "/api/medical/appointments",
            headers=admin,
            json={
                "member_id": member["id"],
                "title": title,
                "at": "2026-12-20T10:00",
                "private": private,
            },
        ).json()

    priv = create_appt("Privada", True)
    pub = create_appt("Compartida", False)
    r = client.post(
        f"/api/medical/appointments/{priv['id']}/photos",
        headers=admin,
        files={"file": ("priv.png", _png_bytes(), "image/png")},
        data={"caption": "Foto privada"},
    )
    assert r.status_code == 200, r.text
    priv_photo = r.json()["photos"][0]
    r = client.post(
        f"/api/medical/appointments/{pub['id']}/photos",
        headers=admin,
        files={"file": ("pub.png", _png_bytes((20, 140, 220)), "image/png")},
        data={"caption": "Foto compartida"},
    )
    assert r.status_code == 200, r.text
    pub_photo = r.json()["photos"][0]

    member_gallery = client.get("/api/gallery", headers=member["headers"]).json()
    uids = {p["uid"] for p in member_gallery}
    assert f"cita-{priv_photo['id']}" not in uids
    assert f"cita-{pub_photo['id']}" in uids

    admin_gallery = client.get("/api/gallery", headers=admin).json()
    assert {p["uid"] for p in admin_gallery} >= {
        f"cita-{priv_photo['id']}",
        f"cita-{pub_photo['id']}",
    }


def test_location_activity_and_webpush_url(client, admin, member, monkeypatch):
    r = client.post(
        "/api/map/me",
        headers=member["headers"],
        json={"lat": 19.43, "lng": -99.13, "label": "Oficina", "notify": False},
    )
    assert r.status_code == 200, r.text

    feed = client.get("/api/activity?limit=100", headers=admin).json()
    loc = next(x for x in feed if x["type"] == "location")
    assert loc["member_id"] == member["id"]
    assert loc["member_name"] == "Maria"
    assert loc["label"] == "Oficina"
    assert loc["id"] == f"location-{member['id']}"

    # El Web Push de una ubicación abre directamente la pantalla del mapa.
    client.post(
        "/api/push/subscribe",
        headers=member["headers"],
        json={"endpoint": "https://push.example/abc", "keys": {"p256dh": "k", "auth": "a"}},
    )
    calls = []
    import pywebpush

    monkeypatch.setattr(
        pywebpush,
        "webpush",
        lambda **kwargs: calls.append(kwargs),
    )
    monkeypatch.setattr(
        push_utils,
        "_load_vapid",
        lambda: {"private_key": "priv", "public_key": "pub"},
    )
    push_utils._send_webpush([member["id"]], "Ubicación", "Maria compartió su ubicación", "map")
    assert len(calls) == 1
    payload = json.loads(calls[0]["data"])
    assert payload["url"] == "/#map"
    assert payload["route"] == "map"


def test_ws_broadcast_only_member_filters():
    class FakeWS:
        def __init__(self):
            self.sent = []

        async def accept(self):
            pass

        async def send_json(self, msg):
            self.sent.append(msg)

    async def run():
        m = ConnectionManager()
        a, b = FakeWS(), FakeWS()
        await m.connect(a, 1)
        await m.connect(b, 2)
        await m.broadcast("list.updated", {"id": 1}, only_member_id=2)
        assert a.sent == [] and len(b.sent) == 1
        await m.broadcast("list.deleted", {"id": 1}, except_member_id=2)
        assert len(a.sent) == 1 and len(b.sent) == 1
        await m.broadcast("list.created", {"id": 2})
        assert len(a.sent) == 2 and len(b.sent) == 2

    asyncio.run(run())


def test_private_appointment_photo_only_for_owner(client, admin, member):
    r = client.post(
        "/api/medical/appointments",
        headers=admin,
        json={"member_id": member["id"], "title": "Privada", "at": "2026-12-20T10:00", "private": True},
    )
    aid = r.json()["id"]
    r = client.post(
        f"/api/medical/appointments/{aid}/photos",
        headers=admin,
        files={"file": ("priv.png", _png_bytes(), "image/png")},
        data={"caption": "Secreta"},
    )
    assert r.status_code == 200, r.text
    url = r.json()["photos"][0]["url"]
    assert url.startswith("/api/medical/photos/")

    admin_token = admin["Authorization"].split()[1]
    member_token = member["headers"]["Authorization"].split()[1]
    assert client.get(f"{url}?token={admin_token}").status_code == 200
    assert client.get(f"{url}?token={member_token}").status_code == 404
    assert client.get(f"{url}?token=basura").status_code == 401
