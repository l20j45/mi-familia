"""Hojas de puntos y datos de desglose en partidas de juegos de mesa."""


def test_game_score_sheet_and_session_details(client, admin):
    g = client.post(
        "/api/games",
        headers=admin,
        json={"title": "7 Wonders Duel", "score_sheet": "seven-wonders-duel"},
    )
    assert g.status_code == 200, g.text
    game = g.json()
    assert game["score_sheet"] == "seven-wonders-duel"
    assert game["collection"] == "owned"

    r = client.patch(
        f"/api/games/{game['id']}",
        headers=admin,
        json={"score_sheet": ""},
    )
    assert r.status_code == 200 and r.json()["score_sheet"] == ""

    players = client.get("/api/games/players", headers=admin).json()
    admin_player = next(p for p in players if p["name"] == "Admin")

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": game["id"],
            "played_at": "2026-12-15T19:30",
            "duration_minutes": 35,
            "winner_rule": "highest",
            "sheet": "seven-wonders-duel",
            "players": [
                {
                    "player_id": admin_player["id"],
                    "score": 64,
                    "details": {
                        "sheet": "seven-wonders-duel",
                        "categories": {"civil": 20, "science": 15, "coins": 27},
                        "instant_win": "",
                    },
                },
                {
                    "player_id": admin_player["id"],
                    "score": 10,
                },
            ],
        },
    )
    # jugador repetido -> 422
    assert r.status_code == 422

    players2 = client.get("/api/games/players", headers=admin).json()
    guest = client.post("/api/games/players", headers=admin, json={"name": "Invitado"}).json()
    assert guest["id"] is not None
    assert any(p["name"] == "Admin" for p in players2)

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": game["id"],
            "played_at": "2026-12-15T19:30",
            "duration_minutes": 35,
            "winner_rule": "highest",
            "sheet": "seven-wonders-duel",
            "players": [
                {
                    "player_id": admin_player["id"],
                    "score": 64,
                    "details": {
                        "sheet": "seven-wonders-duel",
                        "categories": {"civil": 20, "science": 15, "coins": 27},
                        "instant_win": "",
                    },
                },
                {"player_id": guest["id"], "score": 50},
            ],
        },
    )
    assert r.status_code == 200, r.text
    sess = r.json()
    assert sess["sheet"] == "seven-wonders-duel"
    assert sess["winners"] == ["Admin"]
    by_name = {p["name"]: p for p in sess["players"]}
    assert by_name["Admin"]["details"]["categories"]["civil"] == 20
    assert by_name["Admin"]["won"] is True
    assert by_name["Invitado"]["details"] == {}

    # Volver a leer: los detalles persisten
    listed = client.get("/api/games/sessions", headers=admin).json()
    assert listed[0]["sheet"] == "seven-wonders-duel"
    assert listed[0]["players"][0]["details"]["categories"]["coins"] == 27


def test_instant_win_overrides_points_and_stats(client, admin):
    game = client.post(
        "/api/games",
        headers=admin,
        json={"title": "7 Wonders Duel", "collection": "owned"},
    ).json()
    players = client.get("/api/games/players", headers=admin).json()
    admin_player = next(p for p in players if p["name"] == "Admin")
    guest = client.post("/api/games/players", headers=admin, json={"name": "Rival"}).json()

    r = client.post(
        "/api/games/sessions",
        headers=admin,
        json={
            "game_id": game["id"],
            "winner_rule": "highest",
            "sheet": "seven-wonders-duel",
            "players": [
                {"player_id": admin_player["id"], "score": 99},
                {
                    "player_id": guest["id"],
                    "score": 12,
                    "details": {
                        "sheet": "seven-wonders-duel",
                        "categories": {"military": 4},
                        "instant_win": "military",
                    },
                },
            ],
        },
    )
    assert r.status_code == 200, r.text
    sess = r.json()
    assert sess["winners"] == ["Rival"]
    stats = {p["name"]: p for p in client.get("/api/games/players", headers=admin).json()}
    assert stats["Rival"]["wins"] == 1
    assert stats["Admin"]["wins"] == 0
