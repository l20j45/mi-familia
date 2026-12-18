"""Costo y valor nuevo de cada juego de mesa."""


def test_game_cost_and_new_value(client, admin):
    r = client.post(
        "/api/games",
        headers=admin,
        json={
            "title": "Catan",
            "collection": "owned",
            "cost": 899.5,
            "new_value": 1200,
        },
    )
    assert r.status_code == 200, r.text
    game = r.json()
    assert game["cost"] == 899.5
    assert game["new_value"] == 1200

    # Editar valores y permitir vaciarlos con null
    r = client.patch(
        f"/api/games/{game['id']}",
        headers=admin,
        json={"cost": 950, "new_value": None},
    )
    assert r.status_code == 200
    changed = r.json()
    assert changed["cost"] == 950
    assert changed["new_value"] is None

    # Negativos rechazados
    bad = client.post(
        "/api/games",
        headers=admin,
        json={"title": "Azul", "cost": -5},
    )
    assert bad.status_code == 422
    bad = client.patch(
        f"/api/games/{game['id']}", headers=admin, json={"new_value": -1}
    )
    assert bad.status_code == 422

    listed = client.get("/api/games", headers=admin).json()
    saved = next(g for g in listed if g["id"] == game["id"])
    assert saved["cost"] == 950 and saved["new_value"] is None
