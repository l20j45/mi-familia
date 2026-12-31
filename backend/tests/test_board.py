"""Tableros de foco personales y preferencias de secciones visibles."""


def _create_board(client, headers, name="Mi tablero"):
    r = client.post("/api/board/boards", headers=headers, json={"name": name})
    assert r.status_code == 200, r.text
    return r.json()


def _create_list(client, headers, name="Compra", private=False):
    r = client.post(
        "/api/lists",
        headers=headers,
        json={"name": name, "kind": "todo", "private": private},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _create_recipe(client, headers, title="Tortilla"):
    r = client.post("/api/recipes", headers=headers, json={"title": title, "ingredients": ["huevo", "patata"]})
    assert r.status_code == 200, r.text
    return r.json()


def _create_pending(client, headers, member_id, title="Preguntar dosis"):
    r = client.post(
        "/api/medical/pending",
        headers=headers,
        json={"member_id": member_id, "kind": "tema", "title": title},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _upload_diet(client, headers, member_id, name="dieta.pdf"):
    r = client.post(
        "/api/medical/diets/files",
        headers=headers,
        data={"member_id": str(member_id), "title": "Dieta"},
        files={"file": (name, b"%PDF-1.4 dieta", "application/pdf")},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_board_crud_and_multiple_boards(client, admin):
    b1 = _create_board(client, admin, "Casa")
    assert b1["name"] == "Casa" and b1["is_owner"] is True
    b2 = _create_board(client, admin, "Salud")
    assert b2["position"] > b1["position"]

    boards = client.get("/api/board/boards", headers=admin).json()
    assert [b["name"] for b in boards] == ["Casa", "Salud"]

    r = client.patch(f"/api/board/boards/{b1['id']}", headers=admin, json={"name": "Casa y compra"})
    assert r.status_code == 200 and r.json()["name"] == "Casa y compra"

    assert client.post("/api/board/boards", headers=admin, json={"name": "  "}).status_code == 422
    assert client.patch(f"/api/board/boards/{b1['id']}", headers=admin, json={"name": ""}).status_code == 422

    r = client.delete(f"/api/board/boards/{b1['id']}", headers=admin)
    assert r.status_code == 200
    assert [b["name"] for b in client.get("/api/board/boards", headers=admin).json()] == ["Salud"]
    assert client.get(f"/api/board/boards/{b1['id']}", headers=admin).status_code == 404


def test_board_pins_all_kinds_resolve_and_note_edit(client, admin, member):
    board = _create_board(client, admin)
    bid = board["id"]
    lst = _create_list(client, admin, "Pendientes casa")
    r = client.post(
        f"/api/lists/{lst['id']}/items",
        headers=admin,
        json={"text": "Pintar pasillo"},
    )
    assert r.status_code == 200, r.text
    recipe = _create_recipe(client, admin)
    pending = _create_pending(client, admin, member["id"])
    diet = _upload_diet(client, admin, member["id"])

    note = client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "note", "title": "Idea", "body": "Llamar al fontanero"},
    )
    assert note.status_code == 200, note.text
    assert note.json()["title"] == "Idea"

    refs = [
        ("list", lst["id"]),
        ("recipe", recipe["id"]),
        ("medical_pending", pending["id"]),
        ("diet", diet["id"]),
    ]
    for kind, ref_id in refs:
        r = client.post(
            f"/api/board/boards/{bid}/pins",
            headers=admin,
            json={"kind": kind, "ref_id": ref_id},
        )
        assert r.status_code == 200, r.text

    detail = client.get(f"/api/board/boards/{bid}", headers=admin).json()
    assert len(detail["pins"]) == 5
    by_kind = {p["kind"]: p for p in detail["pins"]}
    assert by_kind["list"]["available"] is True
    assert by_kind["list"]["source"]["list"]["pending"] == 1
    assert by_kind["list"]["source"]["list"]["items"][0]["text"] == "Pintar pasillo"
    assert by_kind["recipe"]["source"]["recipe"]["title"] == "Tortilla"
    assert by_kind["medical_pending"]["source"]["pending"]["title"] == "Preguntar dosis"
    assert by_kind["diet"]["source"]["diet"]["original_name"] == "dieta.pdf"
    assert by_kind["diet"]["source"]["diet"]["url"].startswith("/api/medical/diet-files/")

    note_id = by_kind["note"]["id"]
    r = client.patch(f"/api/board/pins/{note_id}", headers=admin, json={"title": "Otra idea", "body": "Texto"})
    assert r.status_code == 200 and r.json()["title"] == "Otra idea"
    assert client.patch(f"/api/board/pins/{note_id}", headers=admin, json={"title": "", "body": ""}).status_code == 422

    # Validaciones de creación.
    assert client.post(f"/api/board/boards/{bid}/pins", headers=admin, json={"kind": "raro"}).status_code == 422
    assert client.post(f"/api/board/boards/{bid}/pins", headers=admin, json={"kind": "note"}).status_code == 422
    assert client.post(f"/api/board/boards/{bid}/pins", headers=admin, json={"kind": "recipe", "ref_id": 9999}).status_code == 404

    # Al borrar la fuente el pin sigue, pero marcado como no disponible.
    r = client.delete(f"/api/recipes/{recipe['id']}", headers=admin)
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/board/boards/{bid}", headers=admin).json()
    recipe_pin = next(p for p in detail["pins"] if p["kind"] == "recipe")
    assert recipe_pin["available"] is False and recipe_pin["reason"]

    # Quitar un pin no toca la fuente original.
    r = client.delete(f"/api/board/pins/{note_id}", headers=admin)
    assert r.status_code == 200
    assert client.get(f"/api/board/boards/{bid}", headers=admin).json()["pins"].__len__() == 4


def test_board_sharing_private_list_and_readonly(client, admin, member):
    board = _create_board(client, admin, "Personal")
    bid = board["id"]
    public_list = _create_list(client, admin, "Compra familia")
    private_list = _create_list(client, admin, "Privada", private=True)
    recipe = _create_recipe(client, admin)
    for kind, ref_id in [("list", public_list["id"]), ("list", private_list["id"]), ("recipe", recipe["id"])]:
        r = client.post(
            f"/api/board/boards/{bid}/pins",
            headers=admin,
            json={"kind": kind, "ref_id": ref_id},
        )
        assert r.status_code == 200, r.text

    # Antes de compartir, Maria no lo ve ni puede tocarlo.
    assert client.get(f"/api/board/boards/{bid}", headers=member["headers"]).status_code == 404
    assert client.patch(f"/api/board/boards/{bid}", headers=member["headers"], json={"name": "x"}).status_code == 403
    mboards = client.get("/api/board/boards", headers=member["headers"]).json()
    assert all(b["id"] != bid for b in mboards)

    # Compartir con Maria: lo ve en solo lectura y respeta la lista privada.
    r = client.put(f"/api/board/boards/{bid}/shares", headers=admin, json={"member_ids": [member["id"]]})
    assert r.status_code == 200, r.text
    assert [s["member_id"] for s in r.json()["shares"]] == [member["id"]]
    mboards = client.get("/api/board/boards", headers=member["headers"]).json()
    shared = next(b for b in mboards if b["id"] == bid)
    assert shared["is_owner"] is False and shared["owner_name"] == "Admin"

    detail = client.get(f"/api/board/boards/{bid}", headers=member["headers"]).json()
    list_pins = [p for p in detail["pins"] if p["kind"] == "list"]
    assert len(list_pins) == 2
    assert sorted(p["available"] for p in list_pins) == [False, True]
    # No puede añadir pines ni cambiar el tablero.
    r = client.post(f"/api/board/boards/{bid}/pins", headers=member["headers"], json={"kind": "note", "title": "x"})
    assert r.status_code == 403
    r = client.put(f"/api/board/boards/{bid}/shares", headers=member["headers"], json={"member_ids": []})
    assert r.status_code == 403

    # Un miembro no puede fijar una lista privada ajena.
    own_board = _create_board(client, member["headers"])
    r = client.post(
        f"/api/board/boards/{own_board['id']}/pins",
        headers=member["headers"],
        json={"kind": "list", "ref_id": private_list["id"]},
    )
    assert r.status_code == 404

    # Dejar de compartir lo oculta de nuevo.
    r = client.put(f"/api/board/boards/{bid}/shares", headers=admin, json={"member_ids": []})
    assert r.status_code == 200
    assert client.get(f"/api/board/boards/{bid}", headers=member["headers"]).status_code == 404

    # Al borrar el tablero se limpian pines y comparticiones.
    assert client.put(f"/api/board/boards/{bid}/shares", headers=admin, json={"member_ids": [member["id"]]}).status_code == 200
    assert client.delete(f"/api/board/boards/{bid}", headers=admin).status_code == 200
    assert client.get(f"/api/board/boards/{bid}", headers=member["headers"]).status_code == 404


def test_view_prefs_per_member_and_validation(client, admin, member):
    r = client.get("/api/prefs/views", headers=member["headers"])
    assert r.status_code == 200 and r.json() == {"hidden": []}

    r = client.put("/api/prefs/views", headers=member["headers"], json={"view": "games", "hidden": True})
    assert r.status_code == 200 and r.json() == {"hidden": ["games"]}
    client.put("/api/prefs/views", headers=member["headers"], json={"view": "chat", "hidden": True})
    assert client.get("/api/prefs/views", headers=member["headers"]).json() == {"hidden": ["chat", "games"]}
    # Afecta solo a Maria; Admin sigue viendo todo.
    assert client.get("/api/prefs/views", headers=admin).json() == {"hidden": []}

    r = client.put("/api/prefs/views", headers=member["headers"], json={"view": "games", "hidden": False})
    assert r.json() == {"hidden": ["chat"]}
    r = client.put("/api/prefs/views", headers=member["headers"], json={"view": "dashboard", "hidden": True})
    assert r.status_code == 422
    r = client.put("/api/prefs/views", headers=member["headers"], json={"view": "nada", "hidden": True})
    assert r.status_code == 422
