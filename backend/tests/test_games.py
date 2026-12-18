"""Juegos de mesa: inventario, BGG, jugadores, partidas e imágenes."""
import asyncio
import io

from PIL import Image

from app.database import DATA_DIR
from app.routers import games as games_module


def _png_bytes(color=(200, 120, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, format="PNG")
    buf.seek(0)
    return buf


def _create_game(client, headers, **kwargs):
    payload = {"title": "Catan"}
    payload.update(kwargs)
    r = client.post("/api/games", headers=headers, json=payload)
    assert r.status_code == 200, r.text
    return r.json()


def test_games_crud_validation_and_duplicate_bgg(client, admin):
    # Título obligatorio
    r = client.post("/api/games", headers=admin, json={"title": "   "})
    assert r.status_code == 422
    assert r.json()["detail"] == "El título es obligatorio"

    # Colección inválida
    r = client.post(
        "/api/games",
        headers=admin,
        json={"title": "Azul", "collection": "prestado"},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "Colección inválida"

    # Números negativos
    r = client.post(
        "/api/games",
        headers=admin,
        json={"title": "Azul", "min_players": -1},
    )
    assert r.status_code == 422

    # Crear con datos BGG
    game = _create_game(
        client,
        admin,
        title="Gloomhaven",
        bgg_id=174430,
        year=2017,
        image="https://example.com/gloomhaven.jpg",
        thumbnail="https://example.com/gloomhaven_t.jpg",
        min_players=1,
        max_players=4,
        playing_time=120,
        notes="Campaña larga",
    )
    assert game["title"] == "Gloomhaven"
    assert game["bgg_id"] == 174430
    assert game["year"] == 2017
    assert game["collection"] == "owned"
    assert game["collection_label"] == "En propiedad"
    assert game["sessions_count"] == 0
    assert game["last_played"] is None
    assert game["is_local_image"] is False
    assert game["created_at"]

    # bgg_id duplicado
    r = client.post(
        "/api/games",
        headers=admin,
        json={"title": "Otro", "bgg_id": 174430},
    )
    assert r.status_code == 409
    assert r.json()["detail"] == "Ese juego ya está en la colección"

    # Listado ordenado por título (casefold)
    g2 = _create_game(client, admin, title="azul", collection="wishlist")
    g3 = _create_game(client, admin, title="Brass", collection="other")
    assert g2["collection_label"] == "Lista de deseos"
    assert g3["collection_label"] == "No propio"
    listed = client.get("/api/games", headers=admin).json()
    assert [g["title"] for g in listed] == ["azul", "Brass", "Gloomhaven"]

    # PATCH parcial
    r = client.patch(
        f"/api/games/{g2['id']}",
        headers=admin,
        json={"title": "Azul Original", "collection": "owned", "notes": "Regalo"},
    )
    assert r.status_code == 200, r.text
    patched = r.json()
    assert patched["title"] == "Azul Original"
    assert patched["collection_label"] == "En propiedad"
    assert patched["notes"] == "Regalo"
    assert patched["min_players"] == 0

    # PATCH bgg_id duplicado
    r = client.patch(
        f"/api/games/{g2['id']}",
        headers=admin,
        json={"bgg_id": 174430},
    )
    assert r.status_code == 409
    assert r.json()["detail"] == "Ese juego ya está en la colección"

    # PATCH vacío de título / colección inválida
    r = client.patch(
        f"/api/games/{g2['id']}",
        headers=admin,
        json={"title": " "},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "El título es obligatorio"
    r = client.patch(
        f"/api/games/{g2['id']}",
        headers=admin,
        json={"collection": "otra"},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "Colección inválida"

    # 404
    r = client.patch("/api/games/9999", headers=admin, json={"title": "Nope"})
    assert r.status_code == 404
    assert r.json()["detail"] == "Juego no encontrado"
    r = client.delete("/api/games/9999", headers=admin)
    assert r.status_code == 404

    # DELETE
    r = client.delete(f"/api/games/{game['id']}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}
    assert client.delete(f"/api/games/{game['id']}", headers=admin).status_code == 404
    assert len(client.get("/api/games", headers=admin).json()) == 2


def test_players_created_and_guest_validation(client, admin, member):
    headers = admin
    # GET crea un GamePlayer por cada miembro
    players = client.get("/api/games/players", headers=headers).json()
    names = {p["name"]: p for p in players}
    assert set(names) == {"Admin", "Maria"}
    admin_player = names["Admin"]
    maria_player = names["Maria"]
    assert admin_player["is_member"] is True
    assert admin_player["member_id"] == 1
    assert maria_player["member_id"] == member["id"]
    assert maria_player["plays"] == 0
    assert maria_player["wins"] == 0
    assert maria_player["last_played"] is None
    assert maria_player["member_color"]
    assert maria_player["member_avatar"] == ""

    # Invitado
    r = client.post("/api/games/players", headers=headers, json={"name": "  Luis "})
    assert r.status_code == 200, r.text
    luis = r.json()
    assert luis["name"] == "Luis"
    assert luis["member_id"] is None
    assert luis["is_member"] is False
    assert luis["member_color"] == "#64748b"
    assert luis["member_avatar"] == ""
    assert luis["plays"] == 0

    # Duplicado case-insensitive (invitado y miembro)
    r = client.post("/api/games/players", headers=headers, json={"name": "luis"})
    assert r.status_code == 409
    assert r.json()["detail"] == "Ese jugador ya existe"
    r = client.post("/api/games/players", headers=headers, json={"name": "maria"})
    assert r.status_code == 409
    assert r.json()["detail"] == "Ese jugador ya existe"

    # Validaciones de nombre
    r = client.post("/api/games/players", headers=headers, json={"name": "   "})
    assert r.status_code == 422
    assert r.json()["detail"] == "El nombre es obligatorio"
    r = client.post("/api/games/players", headers=headers, json={"name": "x" * 61})
    assert r.status_code == 422
    assert r.json()["detail"] == "El nombre es demasiado largo"

    # GET no duplica los jugadores de miembros
    again = client.get("/api/games/players", headers=headers).json()
    assert len(again) == 3


def test_sessions_stats_winners_and_filters(client, admin, member):
    game1 = _create_game(client, admin, title="Catan")
    game2 = _create_game(client, admin, title="Sushi Go")

    luis = client.post(
        "/api/games/players", headers=admin, json={"name": "Luis"}
    ).json()
    players = client.get("/api/games/players", headers=admin).json()
    by_name = {p["name"]: p for p in players}
    maria = by_name["Maria"]

    # Partida con miembro + invitado, fecha YYYY-MM-DD -> mediodía
    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": game1["id"],
            "played_at": "2026-05-01",
            "location": "Salón",
            "duration_minutes": 45,
            "notes": "Primera",
            "winner_rule": "highest",
            "players": [
                {"member_id": member["id"], "score": 10},
                {"player_id": luis["id"], "score": 15},
            ],
        },
    )
    assert r.status_code == 200, r.text
    s1 = r.json()
    assert s1["game_title"] == "Catan"
    assert s1["played_at"].startswith("2026-05-01T12:00:00")
    assert s1["location"] == "Salón"
    assert s1["duration_minutes"] == 45
    assert s1["image"] == ""
    assert s1["winners"] == ["Luis"]
    by_player = {p["name"]: p for p in s1["players"]}
    assert by_player["Maria"]["won"] is False
    assert by_player["Maria"]["member_id"] == member["id"]
    assert by_player["Luis"]["won"] is True
    assert by_player["Luis"]["member_color"] == "#64748b"
    assert by_player["Maria"]["score"] == 10.0

    # Empate en highest: ganan ambos
    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": game1["id"],
            "played_at": "2026-05-02T18:30:00",
            "winner_rule": "highest",
            "players": [
                {"player_id": maria["id"], "score": 20},
                {"name": "Luis", "score": 20},
            ],
        },
    )
    assert r.status_code == 200, r.text
    s2 = r.json()
    assert set(s2["winners"]) == {"Maria", "Luis"}
    assert all(p["won"] for p in s2["players"])
    # el invitado se resolvió por nombre al mismo jugador
    assert {p["player_id"] for p in s2["players"]} == {maria["id"], luis["id"]}

    # Lowest: gana la puntuación menor
    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": game2["id"],
            "played_at": "2026-05-03",
            "winner_rule": "lowest",
            "players": [
                {"member_id": member["id"], "score": 5},
                {"player_id": luis["id"], "score": 15},
            ],
        },
    )
    assert r.status_code == 200, r.text
    s3 = r.json()
    assert s3["winners"] == ["Maria"]

    # Una partida solo con invitado (para filtros)
    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": game2["id"],
            "played_at": "2026-05-04",
            "winner_rule": "highest",
            "players": [{"player_id": luis["id"], "score": 7}],
        },
    )
    assert r.status_code == 200, r.text

    # Listado ordenado por played_at desc, id desc
    sessions = client.get("/api/games/sessions", headers=admin).json()
    assert [s["id"] for s in sessions] == [sessions[0]["id"], s3["id"], s2["id"], s1["id"]]

    # Filtros
    only_g1 = client.get(
        f"/api/games/sessions?game_id={game1['id']}", headers=admin
    ).json()
    assert [s["id"] for s in only_g1] == [s2["id"], s1["id"]]
    only_luis = client.get(
        f"/api/games/sessions?player_id={luis['id']}", headers=admin
    ).json()
    assert len(only_luis) == 4
    only_maria = client.get(
        f"/api/games/sessions?player_id={maria['id']}", headers=admin
    ).json()
    assert len(only_maria) == 3

    # Stats de jugadores: victorias desc, partidas desc, nombre
    stats = client.get("/api/games/players", headers=admin).json()
    st = {p["name"]: p for p in stats}
    assert st["Luis"]["plays"] == 4
    assert st["Luis"]["wins"] == 3  # s1 + empate s2 + solo s4
    assert st["Maria"]["plays"] == 3
    assert st["Maria"]["wins"] == 2  # empate s2 + lowest s3
    assert st["Admin"]["plays"] == 0
    assert st["Luis"]["last_played"].startswith("2026-05-04T12:00:00")
    assert stats[0]["wins"] == 3  # los de arriba tienen victorias
    assert [p["name"] for p in stats[:2]] == ["Luis", "Maria"]

    # Resumen en el listado de juegos
    games = {g["id"]: g for g in client.get("/api/games", headers=admin).json()}
    assert games[game1["id"]]["sessions_count"] == 2
    assert games[game2["id"]]["sessions_count"] == 2
    assert games[game1["id"]]["last_played"].startswith("2026-05-02T18:30:00")

    # PATCH: reemplaza jugadores y puntuaciones
    r = client.patch(
        f"/api/games/sessions/{s1['id']}",
        headers=admin,
        json={
            "game_id": game1["id"],
            "played_at": "2026-05-01",
            "location": "Cocina",
            "duration_minutes": 50,
            "notes": "Corregida",
            "winner_rule": "highest",
            "players": [
                {"member_id": member["id"], "score": 50},
                {"player_id": luis["id"], "score": 10},
            ],
        },
    )
    assert r.status_code == 200, r.text
    updated = r.json()
    assert updated["id"] == s1["id"]
    assert updated["winners"] == ["Maria"]
    assert updated["location"] == "Cocina"
    assert updated["notes"] == "Corregida"
    assert updated["duration_minutes"] == 50
    assert len(updated["players"]) == 2
    # sin played_at mantiene el de la partida
    st = {p["name"]: p for p in client.get("/api/games/players", headers=admin).json()}
    assert st["Maria"]["wins"] == 3
    assert st["Luis"]["wins"] == 2
    assert st["Luis"]["plays"] == 4

    # DELETE: borra partida y actualiza stats
    r = client.delete(f"/api/games/sessions/{s2['id']}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}
    assert client.delete(f"/api/games/sessions/{s2['id']}", headers=admin).status_code == 404
    st = {p["name"]: p for p in client.get("/api/games/players", headers=admin).json()}
    assert st["Maria"]["plays"] == 2
    assert st["Maria"]["wins"] == 2
    assert st["Luis"]["plays"] == 3
    assert st["Luis"]["wins"] == 1


def test_session_validations(client, admin, member):
    game = _create_game(client, admin, title="Catan")
    base = {
        "game_id": game["id"],
        "winner_rule": "highest",
        "players": [{"name": "Luis", "score": 1}],
    }

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={**base, "game_id": 9999},
    )
    assert r.status_code == 404
    assert r.json()["detail"] == "Juego no encontrado"

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={**base, "winner_rule": "media"},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "Regla de ganador inválida"

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={**base, "duration_minutes": -5},
    )
    assert r.status_code == 422

    r = client.post("/api/games/sessions", headers=admin, json={**base, "players": []})
    assert r.status_code == 422
    assert r.json()["detail"] == "Añade al menos un jugador"

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={**base, "players": [{"player_id": 9999, "score": 1}]},
    )
    assert r.status_code == 404
    assert r.json()["detail"] == "Jugador no encontrado"

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={**base, "players": [{"member_id": 9999, "score": 1}]},
    )
    assert r.status_code == 404
    assert r.json()["detail"] == "Miembro no encontrado"

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={**base, "players": [{"name": "  ", "score": 1}]},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "Nombre de jugador inválido"

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={**base, "players": [{"score": 1}]},
    )
    assert r.status_code == 422

    # Jugador repetido por player_id / por nombre
    p = client.post("/api/games/players", headers=admin, json={"name": "Luis"}).json()
    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            **base,
            "players": [
                {"player_id": p["id"], "score": 1},
                {"player_id": p["id"], "score": 2},
            ],
        },
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "Jugador repetido"

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            **base,
            "players": [
                {"member_id": member["id"], "score": 1},
                {"name": "Maria", "score": 2},
            ],
        },
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "Jugador repetido"

    # Fecha inválida
    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={**base, "played_at": "no-es-fecha"},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "Fecha de partida inválida"

    # PATCH / DELETE inexistentes
    r = client.patch("/api/games/sessions/9999", headers=admin, json=base)
    assert r.status_code == 404
    assert r.json()["detail"] == "Partida no encontrada"
    r = client.delete("/api/games/sessions/9999", headers=admin)
    assert r.status_code == 404
    assert r.json()["detail"] == "Partida no encontrada"


def test_game_and_session_images_and_cleanup(client, admin):
    game = _create_game(client, admin, title="Catan")
    gid = game["id"]

    r = client.post(
        f"/api/games/{gid}/image",
        headers=admin,
        files={"file": ("foto.png", _png_bytes(), "image/png")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["image"].startswith(f"/api/media/games/game_{gid}_")
    assert data["image"].endswith(".jpg")
    assert data["thumbnail"] == data["image"]
    assert data["is_local_image"] is True
    first_name = data["image"].rsplit("/", 1)[1]
    first_path = DATA_DIR / "media" / "games" / first_name
    assert first_path.exists()
    served = client.get(data["image"])
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/jpeg")

    # Reemplazar borra el anterior
    r = client.post(
        f"/api/games/{gid}/image",
        headers=admin,
        files={"file": ("foto2.png", _png_bytes((20, 140, 220)), "image/png")},
    )
    assert r.status_code == 200, r.text
    second = r.json()
    assert second["image"] != data["image"]
    second_name = second["image"].rsplit("/", 1)[1]
    second_path = DATA_DIR / "media" / "games" / second_name
    assert second_path.exists()
    assert not first_path.exists()

    # Errores de imagen de juego
    r = client.post(
        f"/api/games/{gid}/image",
        headers=admin,
        files={"file": ("malo.png", b"no soy imagen", "image/png")},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "No se pudo procesar la imagen"
    r = client.post(
        "/api/games/9999/image",
        headers=admin,
        files={"file": ("foto.png", _png_bytes(), "image/png")},
    )
    assert r.status_code == 404
    assert r.json()["detail"] == "Juego no encontrado"

    # Sesión con imagen
    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": gid,
            "played_at": "2026-05-01",
            "players": [{"name": "Luis", "score": 10}],
        },
    )
    assert r.status_code == 200, r.text
    sess = r.json()
    sid = sess["id"]

    r = client.post(
        f"/api/games/sessions/{sid}/image",
        headers=admin,
        files={"file": ("partida.png", _png_bytes(), "image/png")},
    )
    assert r.status_code == 200, r.text
    sdata = r.json()
    assert sdata["image"].startswith(f"/api/media/games/session_{sid}_")
    assert sdata["image"].endswith(".jpg")
    sfile = DATA_DIR / "media" / "games" / sdata["image"].rsplit("/", 1)[1]
    assert sfile.exists()
    assert client.get(sdata["image"]).status_code == 200

    # Reemplazar foto de sesión borra la anterior
    r = client.post(
        f"/api/games/sessions/{sid}/image",
        headers=admin,
        files={"file": ("partida2.png", _png_bytes((10, 10, 10)), "image/png")},
    )
    assert r.status_code == 200, r.text
    sdata2 = r.json()
    assert sdata2["image"] != sdata["image"]
    sfile2 = DATA_DIR / "media" / "games" / sdata2["image"].rsplit("/", 1)[1]
    assert sfile2.exists()
    assert not sfile.exists()

    # Errores de imagen de sesión
    r = client.post(
        f"/api/games/sessions/{sid}/image",
        headers=admin,
        files={"file": ("malo.png", b"oops", "image/png")},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "No se pudo procesar la imagen"
    r = client.post(
        "/api/games/sessions/9999/image",
        headers=admin,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    assert r.status_code == 404
    assert r.json()["detail"] == "Partida no encontrada"

    # DELETE sesión borra su archivo
    r = client.delete(f"/api/games/sessions/{sid}", headers=admin)
    assert r.status_code == 200, r.text
    assert not sfile2.exists()
    assert client.get("/api/games/sessions", headers=admin).json() == []
    st = {p["name"]: p for p in client.get("/api/games/players", headers=admin).json()}
    assert st["Luis"]["plays"] == 0

    # DELETE juego borra sesiones, puntuaciones y ambos archivos locales
    sess2 = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": gid,
            "played_at": "2026-05-02",
            "players": [{"name": "Luis", "score": 10}],
        },
    ).json()
    up = client.post(
        f"/api/games/sessions/{sess2['id']}/image",
        headers=admin,
        files={"file": ("partida.png", _png_bytes(), "image/png")},
    ).json()
    sess_file = DATA_DIR / "media" / "games" / up["image"].rsplit("/", 1)[1]
    assert sess_file.exists()
    assert second_path.exists()

    r = client.delete(f"/api/games/{gid}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}
    assert not second_path.exists()
    assert not sess_file.exists()
    assert client.get("/api/games/sessions", headers=admin).json() == []
    assert client.get("/api/games", headers=admin).json() == []
    st = {p["name"]: p for p in client.get("/api/games/players", headers=admin).json()}
    assert st["Luis"]["plays"] == 0
    assert st["Luis"]["wins"] == 0


def test_bgg_endpoints_and_parsers(client, admin, monkeypatch):
    # búsqueda vacía no llama a la red
    async def fail_search(q):
        raise AssertionError("no debe consultar BGG")

    monkeypatch.setattr(games_module, "search_bgg", fail_search)
    r = client.get("/api/games/bgg/search?q=  ", headers=admin)
    assert r.status_code == 200
    assert r.json() == []

    async def fake_search(q):
        return [
            {"bgg_id": 13, "title": "CATAN", "year": 1995},
            {"bgg_id": 42, "title": "Catan Card Game", "year": None},
        ]

    monkeypatch.setattr(games_module, "search_bgg", fake_search)
    r = client.get("/api/games/bgg/search?q=catan", headers=admin)
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 2
    assert body[0]["bgg_id"] == 13
    assert body[0]["title"] == "CATAN"
    assert body[1]["year"] is None

    async def fake_thing(bgg_id):
        return {
            "bgg_id": bgg_id,
            "title": "CATAN",
            "year": 1995,
            "image": "https://example.com/catan.jpg",
            "thumbnail": "https://example.com/catan_t.jpg",
            "min_players": 3,
            "max_players": 4,
            "playing_time": 90,
            "description": "Comercio y construcción",
        }

    monkeypatch.setattr(games_module, "thing_bgg", fake_thing)
    r = client.get("/api/games/bgg/thing?id=13", headers=admin)
    assert r.status_code == 200, r.text
    thing = r.json()
    assert thing["bgg_id"] == 13
    assert thing["title"] == "CATAN"
    assert thing["min_players"] == 3
    assert thing["playing_time"] == 90
    assert thing["description"] == "Comercio y construcción"

    # Parseo de XML de búsqueda (primary y fallback)
    search_xml = """
    <items total="2">
      <item type="boardgame" id="13">
        <name type="alternate" value="Alt"/>
        <name type="primary" value="CATAN"/>
        <yearpublished value="1995"/>
      </item>
      <item type="boardgame" id="42">
        <name type="primary" value="Sin año"/>
      </item>
    </items>
    """
    parsed = games_module._parse_search_xml(search_xml)
    assert parsed == [
        {"bgg_id": 13, "title": "CATAN", "year": 1995},
        {"bgg_id": 42, "title": "Sin año", "year": None},
    ]

    fallback_xml = """
    <items><item id="7"><name type="alternate" value="Solo alt"/></item></items>
    """
    parsed = games_module._parse_search_xml(fallback_xml)
    assert parsed == [{"bgg_id": 7, "title": "Solo alt", "year": None}]

    # Parseo de ficha (HTML limpiado, enteros seguros)
    thing_xml = """
    <items>
      <item type="boardgame" id="13">
        <name type="primary" value="CATAN"/>
        <yearpublished value="1995"/>
        <minplayers value="3"/>
        <maxplayers value="4"/>
        <playingtime value="90"/>
        <image>https://example.com/catan.jpg</image>
        <thumbnail>https://example.com/catan_t.jpg</thumbnail>
        <description>&lt;p&gt;Comercio &amp;amp; construcci&amp;oacute;n&lt;/p&gt; &lt;b&gt;libre&lt;/b&gt;</description>
      </item>
    </items>
    """
    thing_parsed = games_module._parse_thing_xml(thing_xml, 13)
    assert thing_parsed["bgg_id"] == 13
    assert thing_parsed["title"] == "CATAN"
    assert thing_parsed["year"] == 1995
    assert thing_parsed["min_players"] == 3
    assert thing_parsed["max_players"] == 4
    assert thing_parsed["playing_time"] == 90
    assert thing_parsed["image"] == "https://example.com/catan.jpg"
    assert thing_parsed["thumbnail"] == "https://example.com/catan_t.jpg"
    assert "<" not in thing_parsed["description"]
    assert "Comercio" in thing_parsed["description"]

    # search_bgg/thing_bgg con XML simulado mediante _fetch_bgg_xml
    async def fake_fetch(path, params):
        if path == "search":
            return search_xml
        return thing_xml

    monkeypatch.undo()
    monkeypatch.setattr(games_module, "_fetch_bgg_xml", fake_fetch)
    assert asyncio.run(games_module.search_bgg("catan")) == [
        {"bgg_id": 13, "title": "CATAN", "year": 1995},
        {"bgg_id": 42, "title": "Sin año", "year": None},
    ]
    result = asyncio.run(games_module.thing_bgg(13))
    assert result["title"] == "CATAN"

    # Error 502 real de thing_bgg si la ficha no trae item
    monkeypatch.undo()

    async def empty_fetch(path, params):
        return "<items></items>"

    monkeypatch.setattr(games_module, "_fetch_bgg_xml", empty_fetch)
    try:
        asyncio.run(games_module.thing_bgg(999))
        assert False, "debía lanzar HTTPException"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 502
        assert getattr(exc, "detail", None) == "No se pudo consultar BoardGameGeek"
