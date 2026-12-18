"""Comentarios en las actividades del muro de Inicio."""


def _activity_item(client, headers, key):
    feed = client.get("/api/activity?limit=100", headers=headers).json()
    return next((i for i in feed if i["id"] == key), None)


def test_activity_comments_flow(client, admin, member):
    lst = client.post(
        "/api/lists", headers=admin, json={"name": "Recordatorios", "kind": "todo"}
    ).json()
    item = client.post(
        f"/api/lists/{lst['id']}/items",
        headers=admin,
        json={"text": "Pagar la luz"},
    ).json()
    key = f"listitem-{item['id']}"

    entry = _activity_item(client, admin, key)
    assert entry is not None and entry["comments"] == []

    r = client.post(
        f"/api/activity/{key}/comments",
        headers=admin,
        json={"text": "Yo lo pago mañana"},
    )
    assert r.status_code == 200
    first = r.json()
    assert first["activity_key"] == key
    assert first["text"] == "Yo lo pago mañana"
    assert first["member_name"] == "Admin"
    assert first["id"]

    # El comentario aparece en el feed de la actividad
    entry = _activity_item(client, admin, key)
    assert [c["text"] for c in entry["comments"]] == ["Yo lo pago mañana"]

    # Otro miembro comenta; el autor original del comentario no puede borrar el suyo
    r2 = client.post(
        f"/api/activity/{key}/comments",
        headers=member["headers"],
        json={"text": "Gracias"},
    )
    assert r2.status_code == 200
    second = r2.json()
    entry = _activity_item(client, member["headers"], key)
    assert len(entry["comments"]) == 2

    denied = client.delete(
        f"/api/activity/comments/{first['id']}", headers=member["headers"]
    )
    assert denied.status_code == 403

    own = client.delete(
        f"/api/activity/comments/{second['id']}", headers=member["headers"]
    )
    assert own.status_code == 200
    entry = _activity_item(client, admin, key)
    assert [c["text"] for c in entry["comments"]] == ["Yo lo pago mañana"]

    # El administrador puede borrar cualquier comentario
    assert (
        client.delete(
            f"/api/activity/comments/{first['id']}", headers=admin
        ).status_code
        == 200
    )
    entry = _activity_item(client, admin, key)
    assert entry["comments"] == []

    # Texto vacío y borrado inexistente
    empty = client.post(
        f"/api/activity/{key}/comments", headers=admin, json={"text": "   "}
    )
    assert empty.status_code == 422
    missing = client.delete("/api/activity/comments/999999", headers=admin)
    assert missing.status_code == 404


def test_activity_event_has_member_id(client, admin):
    r = client.post(
        "/api/events",
        headers=admin,
        json={
            "title": "Cita con la familia",
            "all_day": True,
            "start": "2026-12-20T00:00",
            "end": "2026-12-20T00:00",
            "member_id": 1,
            "recurrence": "",
        },
    )
    assert r.status_code == 200, r.text
    entry = _activity_item(client, admin, f"event-{r.json()['id']}")
    assert entry is not None
    assert entry["member_id"] == 1
    assert entry["comments"] == []
