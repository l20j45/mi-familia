"""Pendientes médicos: citas sin fecha y temas médicos por resolver + búsqueda."""


def test_pending_flow_and_search(client, admin, member):
    assert client.get("/api/medical/pending", headers=admin).json() == []

    # Cita pendiente sin fecha
    r = client.post(
        "/api/medical/pending",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "cita",
            "title": "Pedir cita con el dermatólogo",
            "doctor": "Dra. Pérez",
            "place": "Clínica",
            "notes": "Llamar el lunes",
        },
    )
    assert r.status_code == 200, r.text
    cita = r.json()
    assert cita["kind"] == "cita"
    assert cita["kind_label"] == "Cita pendiente"
    assert cita["doctor"] == "Dra. Pérez" and cita["done"] is False
    assert cita["member_name"] == "Admin"

    # Tema médico pendiente
    r = client.post(
        "/api/medical/pending",
        headers=member["headers"],
        json={
            "member_id": member["id"],
            "kind": "tema",
            "title": "¿Es normal el dolor de rodilla?",
            "notes": "Preguntar si hace falta radiografía",
        },
    )
    assert r.status_code == 200, r.text
    tema = r.json()
    assert tema["kind"] == "tema" and tema["kind_label"] == "Tema médico"
    tid = tema["id"]

    listed = client.get("/api/medical/pending", headers=admin).json()
    assert {x["id"] for x in listed} == {cita["id"], tid}
    assert len(client.get("/api/medical/pending?kind=cita", headers=admin).json()) == 1
    assert len(client.get(f"/api/medical/pending?member_id={member['id']}", headers=admin).json()) == 1

    # Editar: marcar como resuelto y cambiar notas
    r = client.patch(
        f"/api/medical/pending/{tid}",
        headers=admin,
        json={
            "member_id": member["id"],
            "kind": "tema",
            "title": "¿Es normal el dolor de rodilla?",
            "notes": "Resuelto: era sobrecarga",
            "done": True,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["done"] is True and r.json()["done_at"] is not None
    # Un tema no guarda doctor/lugar
    r = client.patch(
        f"/api/medical/pending/{tid}",
        headers=admin,
        json={
            "member_id": member["id"],
            "kind": "tema",
            "title": "¿Es normal el dolor de rodilla?",
            "doctor": "No aplica",
            "place": "No aplica",
            "done": False,
        },
    )
    assert r.json()["doctor"] == "" and r.json()["done_at"] is None

    # Búsqueda global: encuentra ambos y enlaza a Salud → Pendientes
    results = client.get("/api/search?q=dermatólogo", headers=admin).json()
    hit = next((x for x in results if x["type"] == "medical_pending"), None)
    assert hit is not None
    assert hit["view"] == "salud" and hit["tab"] == "pending"
    assert hit["label"] == "Pedir cita con el dermatólogo"
    results = client.get("/api/search?q=rodilla", headers=admin).json()
    assert any(x["type"] == "medical_pending" and x["tab"] == "pending" for x in results)

    # Validaciones
    assert client.post(
        "/api/medical/pending",
        headers=admin,
        json={"member_id": 1, "kind": "otro", "title": "x"},
    ).status_code == 422
    assert client.post(
        "/api/medical/pending",
        headers=admin,
        json={"member_id": 1, "kind": "tema", "title": "   "},
    ).status_code == 422
    assert client.post(
        "/api/medical/pending",
        headers=admin,
        json={"member_id": 999, "kind": "tema", "title": "x"},
    ).status_code == 404

    # Borrar
    assert client.delete(f"/api/medical/pending/{tid}", headers=admin).status_code == 200
    listed = client.get("/api/medical/pending", headers=admin).json()
    assert all(x["id"] != tid for x in listed)
