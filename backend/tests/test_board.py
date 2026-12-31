"""Tableros de foco personales y preferencias de secciones visibles."""
from datetime import date

from sqlmodel import Session

from app import database
from app.models import MedicalStudy, Photo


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


def test_board_medical_and_document_pins(client, admin, member):
    board = _create_board(client, admin, "Salud")
    bid = board["id"]

    recipe = client.post(
        "/api/medical/followups",
        headers=admin,
        json={"member_id": 1, "kind": "receta", "title": "Receta omeprazol", "doctor": "Dra. Pérez"},
    )
    assert recipe.status_code == 200, recipe.text
    recipe = recipe.json()
    control = client.post(
        "/api/medical/followups",
        headers=admin,
        json={"member_id": 1, "kind": "control", "title": "Control digestivo", "next_date": "2027-02-10"},
    )
    assert control.status_code == 200, control.text
    control = control.json()
    appt = client.post(
        "/api/medical/appointments",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Dermatología",
            "at": "2027-03-05T10:30:00",
            "place": "Clínica",
        },
    )
    assert appt.status_code == 200, appt.text
    appt = appt.json()
    with Session(database.engine) as s:
        study = MedicalStudy(
            member_id=1,
            kind="analisis",
            title="Analítica general",
            day=date(2027, 1, 20),
            provider="Laboratorio",
            papra_id="study-papra-1",
            filename="analitica.pdf",
            created_by=1,
        )
        s.add(study)
        s.commit()
        s.refresh(study)
        study_id = study.id

    refs = [
        ("followup", recipe["id"]),
        ("followup", control["id"]),
        ("appointment", appt["id"]),
        ("medical_study", study_id),
    ]
    for kind, ref_id in refs:
        r = client.post(
            f"/api/board/boards/{bid}/pins",
            headers=admin,
            json={"kind": kind, "ref_id": ref_id},
        )
        assert r.status_code == 200, r.text

    doc = client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "document", "ref_key": "papra-doc-1", "title": "Informe del colegio.pdf"},
    )
    assert doc.status_code == 200, doc.text
    assert doc.json()["title"] == "Informe del colegio.pdf"
    assert doc.json()["ref_key"] == "papra-doc-1"

    detail = client.get(f"/api/board/boards/{bid}", headers=admin).json()
    by_ref = {(p["kind"], p["ref_id"]): p for p in detail["pins"] if p["ref_id"]}
    rec_pin = by_ref[("followup", recipe["id"])]
    assert rec_pin["available"] is True
    assert rec_pin["source"]["followup"]["kind_label"] == "Receta"
    assert rec_pin["source"]["followup"]["doctor"] == "Dra. Pérez"
    ctrl_pin = by_ref[("followup", control["id"])]
    assert ctrl_pin["source"]["followup"]["kind_label"] == "Control"
    assert ctrl_pin["source"]["followup"]["next_date"] == "2027-02-10"
    appt_pin = by_ref[("appointment", appt["id"])]
    assert appt_pin["source"]["appointment"]["title"] == "Dermatología"
    assert appt_pin["source"]["appointment"]["status_label"] == "Programada"
    study_pin = by_ref[("medical_study", study_id)]
    assert study_pin["source"]["study"]["title"] == "Analítica general"
    assert study_pin["source"]["study"]["url"] == "/api/papra/documents/study-papra-1/file"
    doc_pin = next(p for p in detail["pins"] if p["kind"] == "document")
    assert doc_pin["available"] is True
    assert doc_pin["source"]["document"]["id"] == "papra-doc-1"
    assert doc_pin["source"]["document"]["name"] == "Informe del colegio.pdf"
    assert doc_pin["source"]["document"]["url"] == "/api/papra/documents/papra-doc-1/file"

    # Validaciones.
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "document"},
    ).status_code == 422
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "followup", "ref_id": 9999},
    ).status_code == 404
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "appointment", "ref_id": 9999},
    ).status_code == 404
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "medical_study", "ref_id": 9999},
    ).status_code == 404

    # Al borrar la fuente el pin sigue, pero no disponible.
    assert client.delete(f"/api/medical/followups/{recipe['id']}", headers=admin).status_code == 200
    detail = client.get(f"/api/board/boards/{bid}", headers=admin).json()
    rec_pin = next(p for p in detail["pins"] if p["ref_id"] == recipe["id"] and p["kind"] == "followup")
    assert rec_pin["available"] is False and rec_pin["reason"]

    # Privacidad: un seguimiento/estudio privado no lo ve el invitado, y un
    # documento que es un estudio privado tampoco.
    private_follow = client.post(
        "/api/medical/followups",
        headers=admin,
        json={"member_id": 1, "kind": "control", "title": "Privado", "private": True},
    )
    assert private_follow.status_code == 200, private_follow.text
    private_follow = private_follow.json()
    with Session(database.engine) as s:
        private_study = MedicalStudy(
            member_id=1,
            kind="analisis",
            title="Estudio privado",
            papra_id="private-papra-doc",
            filename="privado.pdf",
            private=True,
            created_by=1,
        )
        s.add(private_study)
        s.commit()
        s.refresh(private_study)
        private_study_id = private_study.id
    for payload in [
        {"kind": "followup", "ref_id": private_follow["id"]},
        {"kind": "medical_study", "ref_id": private_study_id},
        {"kind": "document", "ref_key": "private-papra-doc", "title": "Privado.pdf"},
    ]:
        r = client.post(f"/api/board/boards/{bid}/pins", headers=admin, json=payload)
        assert r.status_code == 200, r.text

    # El miembro no puede fijar directamente una fuente privada ajena.
    own = _create_board(client, member["headers"], "María")
    assert client.post(
        f"/api/board/boards/{own['id']}/pins",
        headers=member["headers"],
        json={"kind": "followup", "ref_id": private_follow["id"]},
    ).status_code == 404
    assert client.post(
        f"/api/board/boards/{own['id']}/pins",
        headers=member["headers"],
        json={"kind": "medical_study", "ref_id": private_study_id},
    ).status_code == 404

    r = client.put(f"/api/board/boards/{bid}/shares", headers=admin, json={"member_ids": [member["id"]]})
    assert r.status_code == 200, r.text
    shared = client.get(f"/api/board/boards/{bid}", headers=member["headers"]).json()
    for pin in shared["pins"]:
        if pin["kind"] == "followup" and pin["ref_id"] == private_follow["id"]:
            assert pin["available"] is False
        if pin["kind"] == "medical_study" and pin["ref_id"] == private_study_id:
            assert pin["available"] is False
        if pin["kind"] == "document" and pin["ref_key"] == "private-papra-doc":
            assert pin["available"] is False


def test_board_new_pins_and_task_due_date(client, admin, member):
    board = _create_board(client, admin, "Vida diaria")
    bid = board["id"]

    med = client.post(
        "/api/medical/records",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "medicacion",
            "title": "Omeprazol",
            "dose": "20 mg",
            "frequency": "cada 24 h",
            "end_date": "2027-12-31",
        },
    )
    assert med.status_code == 200, med.text
    med = med.json()

    contact = client.post(
        "/api/contacts",
        headers=admin,
        json={"name": "Dra. Pérez", "relation": "Médico", "phone": "555 123", "address": "Clínica"},
    )
    assert contact.status_code == 200, contact.text
    contact = contact.json()

    firstaid = client.post(
        "/api/medical/firstaid",
        headers=admin,
        json={
            "name": "Paracetamol",
            "category": "medicamento",
            "quantity": "1 caja",
            "expires_at": "2027-01-15",
        },
    )
    assert firstaid.status_code == 200, firstaid.text
    firstaid = firstaid.json()

    event = client.post(
        "/api/events",
        headers=admin,
        json={
            "title": "Reunión del colegio",
            "start": "2027-05-10T10:00:00",
            "end": "2027-05-10T11:00:00",
            "recurrence": "weekly",
        },
    )
    assert event.status_code == 200, event.text
    event = event.json()

    r = client.patch("/api/auth/members/1", headers=admin, json={"birthday": "1990-06-15"})
    assert r.status_code == 200, r.text

    with Session(database.engine) as s:
        photo = Photo(filename="playa.jpg", thumb="", caption="Playa", member_id=1)
        s.add(photo)
        s.commit()
        s.refresh(photo)
        photo_id = photo.id
    photo_uid = f"galeria-{photo_id}"

    lst = _create_list(client, admin, "Casa")
    task_res = client.post(
        f"/api/lists/{lst['id']}/items",
        headers=admin,
        json={"text": "Pagar la luz", "due_date": "2027-04-01"},
    )
    assert task_res.status_code == 200, task_res.text
    task = task_res.json()
    assert task["due_date"] == "2027-04-01"
    r = client.patch(
        f"/api/lists/items/{task['id']}",
        headers=admin,
        json={"due_date": "2027-04-03"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["due_date"] == "2027-04-03"

    refs = [
        ("medication", med["id"]),
        ("contact", contact["id"]),
        ("first_aid", firstaid["id"]),
        ("event", event["id"]),
        ("birthday", 1),
        ("task", task["id"]),
    ]
    for kind, ref_id in refs:
        r = client.post(
            f"/api/board/boards/{bid}/pins",
            headers=admin,
            json={"kind": kind, "ref_id": ref_id},
        )
        assert r.status_code == 200, f"{kind}: {r.text}"
    r = client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "photo", "ref_key": photo_uid, "title": "Playa"},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "link", "title": "Web del colegio", "body": "https://example.com"},
    )
    assert r.status_code == 200, r.text

    detail = client.get(f"/api/board/boards/{bid}", headers=admin).json()
    by_kind = {p["kind"]: p for p in detail["pins"] if p["kind"] not in ("followup", "task")}
    task_pin = next(p for p in detail["pins"] if p["kind"] == "task")
    assert by_kind["medication"]["source"]["medication"]["title"] == "Omeprazol"
    assert by_kind["medication"]["source"]["medication"]["dose"] == "20 mg"
    assert by_kind["medication"]["source"]["medication"]["frequency"] == "cada 24 h"
    assert by_kind["medication"]["source"]["medication"]["active"] is True
    assert by_kind["contact"]["source"]["contact"]["phone"] == "555 123"
    assert by_kind["first_aid"]["source"]["first_aid"]["expires_at"] == "2027-01-15"
    assert by_kind["event"]["source"]["event"]["title"] == "Reunión del colegio"
    assert by_kind["event"]["source"]["event"]["recurrence"] == "weekly"
    assert by_kind["birthday"]["source"]["birthday"]["name"] == "Admin"
    assert by_kind["birthday"]["source"]["birthday"]["birthday"] == "1990-06-15"
    assert by_kind["photo"]["source"]["photo"]["uid"] == photo_uid
    assert by_kind["photo"]["source"]["photo"]["caption"] == "Playa"
    assert by_kind["link"]["source"]["link"]["url"] == "https://example.com"
    assert task_pin["source"]["task"]["text"] == "Pagar la luz"
    assert task_pin["source"]["task"]["due_date"] == "2027-04-03"
    assert task_pin["source"]["task"]["list_name"] == "Casa"

    # Validaciones nuevas.
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "link", "body": "sin-esquema"},
    ).status_code == 422
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "link"},
    ).status_code == 422
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "photo", "ref_key": "no-existe"},
    ).status_code == 404
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "contact", "ref_id": 9999},
    ).status_code == 404
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "medication", "ref_id": 9999},
    ).status_code == 404
    assert client.post(
        f"/api/board/boards/{bid}/pins",
        headers=admin,
        json={"kind": "task", "ref_id": 9999},
    ).status_code == 404

    # Privacidad: medicación privada y tarea de lista privada no se ven al compartir.
    priv_med = client.post(
        "/api/medical/records",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "medicacion",
            "title": "Privada",
            "private": True,
        },
    )
    assert priv_med.status_code == 200, priv_med.text
    priv_med = priv_med.json()
    priv_list = _create_list(client, admin, "Privada", private=True)
    priv_task = client.post(
        f"/api/lists/{priv_list['id']}/items",
        headers=admin,
        json={"text": "Tarea privada", "due_date": "2027-06-01"},
    )
    assert priv_task.status_code == 200, priv_task.text
    priv_task = priv_task.json()
    for payload in [
        {"kind": "medication", "ref_id": priv_med["id"]},
        {"kind": "task", "ref_id": priv_task["id"]},
    ]:
        r = client.post(f"/api/board/boards/{bid}/pins", headers=admin, json=payload)
        assert r.status_code == 200, r.text

    own = _create_board(client, member["headers"], "María")
    assert client.post(
        f"/api/board/boards/{own['id']}/pins",
        headers=member["headers"],
        json={"kind": "medication", "ref_id": priv_med["id"]},
    ).status_code == 404
    assert client.post(
        f"/api/board/boards/{own['id']}/pins",
        headers=member["headers"],
        json={"kind": "task", "ref_id": priv_task["id"]},
    ).status_code == 404

    r = client.put(f"/api/board/boards/{bid}/shares", headers=admin, json={"member_ids": [member["id"]]})
    assert r.status_code == 200, r.text
    shared = client.get(f"/api/board/boards/{bid}", headers=member["headers"]).json()
    for pin in shared["pins"]:
        if pin["kind"] == "medication" and pin["ref_id"] == priv_med["id"]:
            assert pin["available"] is False
        if pin["kind"] == "task" and pin["ref_id"] == priv_task["id"]:
            assert pin["available"] is False
