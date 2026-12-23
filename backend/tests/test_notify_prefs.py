"""Silencios por tipo de aviso, pantalla actual y ruta de destino."""

from app.routers import push as push_utils


def _capture(monkeypatch):
    calls = []
    monkeypatch.setattr(push_utils, "_deliver", lambda *args: calls.append(args))
    return calls


def test_prefs_mute_and_unmute(client, member):
    r = client.get("/api/push/prefs", headers=member["headers"])
    assert r.status_code == 200, r.text
    areas = {a["key"]: a for a in r.json()["areas"]}
    assert areas["chat"]["enabled"] is True
    assert areas["chat"]["label"]

    r = client.put(
        "/api/push/prefs", headers=member["headers"], json={"area": "chat", "enabled": False}
    )
    assert r.status_code == 200, r.text
    assert {a["key"]: a for a in r.json()["areas"]}["chat"]["enabled"] is False

    r = client.put(
        "/api/push/prefs", headers=member["headers"], json={"area": "chat", "enabled": True}
    )
    assert {a["key"]: a for a in r.json()["areas"]}["chat"]["enabled"] is True

    bad = client.put(
        "/api/push/prefs", headers=member["headers"], json={"area": "nada", "enabled": False}
    )
    assert bad.status_code == 422


def test_muted_area_is_not_delivered(client, member, monkeypatch):
    calls = _capture(monkeypatch)
    client.put(
        "/api/push/prefs", headers=member["headers"], json={"area": "lists", "enabled": False}
    )
    push_utils.notify([member["id"]], "Lista", "x", area="lists")
    assert calls == []
    push_utils.notify([member["id"]], "Chat", "x", area="chat")
    assert len(calls) == 1
    ids, _title, _body, area, route = calls[0]
    assert ids == [member["id"]]
    assert area == "chat" and route == "chat"


def test_presence_suppresses_only_the_viewed_area(client, member, monkeypatch):
    calls = _capture(monkeypatch)
    r = client.post("/api/push/presence", headers=member["headers"], json={"area": "chat"})
    assert r.status_code == 200, r.text

    push_utils.notify([member["id"]], "Chat", "x", area="chat")
    assert calls == []

    push_utils.notify([member["id"]], "Gasto", "x", area="budget")
    assert len(calls) == 1

    client.post("/api/push/presence", headers=member["headers"], json={"area": ""})
    push_utils.notify([member["id"]], "Chat", "x", area="chat")
    assert len(calls) == 2


def test_presence_rejects_unknown_area(client, member):
    r = client.post("/api/push/presence", headers=member["headers"], json={"area": "xx"})
    assert r.status_code == 422


def test_notify_without_area_is_never_suppressed(client, member, monkeypatch):
    calls = _capture(monkeypatch)
    client.post("/api/push/presence", headers=member["headers"], json={"area": "chat"})
    push_utils.notify([member["id"]], "Recordatorio", "x")
    assert len(calls) == 1


def test_map_share_notifies_family_and_opens_map(client, admin, member, monkeypatch):
    from app.routers import map as map_router

    assert push_utils.AREAS["map"][1] == "map"

    calls = []
    monkeypatch.setattr(
        map_router,
        "notify_all_except",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    r = client.post(
        "/api/map/me",
        headers=member["headers"],
        json={"lat": 19.43, "lng": -99.13, "label": "Casa"},
    )
    assert r.status_code == 200, r.text
    assert len(calls) == 1
    member_id, title, text = calls[0][0]
    assert member_id == member["id"]
    assert "Maria" in text and "Casa" in text
    assert calls[0][1]["area"] == "map"
    assert calls[0][1]["bypass_presence"] is True
    assert "Ubicación" in title

    # Las actualizaciones periódicas no repiten el aviso.
    r = client.post(
        "/api/map/me",
        headers=member["headers"],
        json={"lat": 19.44, "lng": -99.14, "notify": False},
    )
    assert r.status_code == 200, r.text
    assert len(calls) == 1

    # El aviso de ubicación se puede silenciar como los demás.
    prefs = client.get("/api/push/prefs", headers=admin).json()
    assert {a["key"]: a for a in prefs["areas"]}["map"]["enabled"] is True


def test_location_notification_ignores_current_screen(client, admin, member, monkeypatch):
    """Aunque el otro miembro esté mirando el mapa, el aviso de ubicación llega."""
    calls = _capture(monkeypatch)
    r = client.post(
        "/api/push/presence", headers=member["headers"], json={"area": "map"}
    )
    assert r.status_code == 200
    # Un aviso normal de mapa sí se suprime por presencia...
    push_utils.notify([member["id"]], "Mapa", "x", area="map")
    assert calls == []
    # ...pero compartir ubicación lo fuerza para no perder el aviso.
    r = client.post(
        "/api/map/me",
        headers=admin,
        json={"lat": 19.43, "lng": -99.13, "label": "Casa"},
    )
    assert r.status_code == 200, r.text
    assert len(calls) == 1
    ids, title, body, area, route = calls[0]
    assert ids == [member["id"]]
    assert title == "Ubicación compartida"
    assert "Admin" in body and "Casa" in body
    assert area == "map" and route == "map"
