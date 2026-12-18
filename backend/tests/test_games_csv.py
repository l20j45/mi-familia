"""Importar la colección de juegos desde el CSV de BoardGameGeek (sin token)."""

CSV_OK = (
    "objectname,objectid,yearpublished,image,thumbnail,minplayers,maxplayers,"
    "playingtime,own,prevowned,wishlist\n"
    "Catan,13,1995,https://example.com/catan.jpg,https://example.com/catan_t.jpg,3,4,90,1,0,0\n"
    "Azul,2308023,2017,https://example.com/azul.jpg,https://example.com/azul_t.jpg,2,4,30,1,0,0\n"
    "Wingspan,266192,2019,https://example.com/wingspan.jpg,,1,5,70,1,0,0\n"
)


def test_import_csv_creates_games_and_skips_duplicates(client, admin):
    # ya existe Catan: no debe duplicarse
    client.post("/api/games", headers=admin, json={"title": "Catan", "collection": "owned"})

    r = client.post(
        "/api/games/import-csv",
        headers=admin,
        files={"file": ("coleccion.csv", CSV_OK.encode("utf-8"), "text/csv")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["added"] == 2
    assert data["skipped"] == 1
    titles = [g["title"] for g in data["games"]]
    assert titles == ["Azul", "Wingspan"]

    games = {g["title"]: g for g in client.get("/api/games", headers=admin).json()}
    azul = games["Azul"]
    assert azul["bgg_id"] == 2308023
    assert azul["year"] == 2017
    assert azul["min_players"] == 2 and azul["max_players"] == 4
    assert azul["playing_time"] == 30
    assert azul["collection"] == "owned"
    assert azul["image"] == "https://example.com/azul.jpg"
    assert azul["thumbnail"] == "https://example.com/azul_t.jpg"

    # segunda importación: todo omitido
    r2 = client.post(
        "/api/games/import-csv",
        headers=admin,
        files={"file": ("coleccion.csv", CSV_OK.encode("utf-8"), "text/csv")},
    )
    assert r2.status_code == 200
    assert r2.json()["added"] == 0 and r2.json()["skipped"] == 3


def test_import_csv_collection_states_and_bom(client, admin):
    csv_text = (
        "\ufeffobjectname,objectid,own,wishlist,prevowned,yearpublished\n"
        "Deseado,111,0,1,0,2020\n"
        "Antiguo,222,0,0,1,2001\n"
        "Mio,333,1,0,0,2010\n"
    )
    r = client.post(
        "/api/games/import-csv",
        headers=admin,
        files={"file": ("c.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert r.status_code == 200, r.text
    by_title = {g["title"]: g for g in r.json()["games"]}
    assert by_title["Deseado"]["collection"] == "wishlist"
    assert by_title["Antiguo"]["collection"] == "other"
    assert by_title["Mio"]["collection"] == "owned"


def test_import_csv_invalid(client, admin):
    r = client.post(
        "/api/games/import-csv",
        headers=admin,
        files={"file": ("vacio.csv", b"", "text/csv")},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/games/import-csv",
        headers=admin,
        files={"file": ("sintitulo.csv", b"objectname,objectid\n,123\n", "text/csv")},
    )
    assert r.status_code == 422
