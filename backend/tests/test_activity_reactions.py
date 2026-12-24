"""Reacciones (emojis) en las actividades del muro."""


def _entry(client, headers, key):
    feed = client.get("/api/activity?limit=100", headers=headers).json()
    return next((i for i in feed if i["id"] == key), None)


def test_reactions_toggle_and_feed(client, admin, member):
    lst = client.post(
        "/api/lists", headers=admin, json={"name": "Compra", "kind": "shopping"}
    ).json()
    item = client.post(
        f"/api/lists/{lst['id']}/items", headers=admin, json={"text": "Pan"}
    ).json()
    key = f"listitem-{item['id']}"

    entry = _entry(client, admin, key)
    assert entry is not None and entry["reactions"] == []

    r = client.post(
        f"/api/activity/{key}/reactions", headers=admin, json={"emoji": "❤️"}
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["action"] == "created"
    assert data["reaction"]["emoji"] == "❤️"
    assert data["reaction"]["member_name"] == "Admin"

    # Dos miembros pueden reaccionar con el mismo emoji
    r2 = client.post(
        f"/api/activity/{key}/reactions", headers=member["headers"], json={"emoji": "❤️"}
    )
    assert r2.status_code == 200, r2.text
    entry = _entry(client, admin, key)
    assert [(x["member_name"], x["emoji"]) for x in entry["reactions"]] == [
        ("Admin", "❤️"),
        ("Maria", "❤️"),
    ]

    # Repetir el mismo emoji del mismo miembro lo quita (toggle)
    r3 = client.post(
        f"/api/activity/{key}/reactions", headers=admin, json={"emoji": "❤️"}
    )
    assert r3.status_code == 200, r3.text
    assert r3.json()["action"] == "deleted"
    entry = _entry(client, admin, key)
    assert [(x["member_name"], x["emoji"]) for x in entry["reactions"]] == [
        ("Maria", "❤️")
    ]

    # Emoji vacío o actividad inválida
    assert (
        client.post(
            f"/api/activity/{key}/reactions", headers=admin, json={"emoji": "  "}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/activity//reactions", headers=admin, json={"emoji": "👍"}
        ).status_code
        in (404, 422)
    )
