"""Visibilidad opcional de elementos médicos en el muro."""


def _feed(client, headers):
    r = client.get("/api/activity?limit=100", headers=headers)
    assert r.status_code == 200, r.text
    return {item["id"]: item for item in r.json()}


def test_followup_appears_on_wall_only_when_enabled(client, admin, member):
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "receta",
            "title": "Receta bariatra",
            "show_on_wall": False,
        },
    )
    assert r.status_code == 200, r.text
    fid = r.json()["id"]
    assert r.json()["show_on_wall"] is False
    assert f"followup-{fid}" not in _feed(client, admin)

    # Activar «Mostrar en el muro» desde la edición.
    r = client.patch(
        f"/api/medical/followups/{fid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "receta",
            "title": "Receta bariatra",
            "show_on_wall": True,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["show_on_wall"] is True
    feed = _feed(client, member["headers"])
    assert f"followup-{fid}" in feed
    item = feed[f"followup-{fid}"]
    assert item["type"] == "medical"
    assert item["medical_kind"] == "followup"
    assert item["kind"] == "receta"
    assert item["title"] == "Receta bariatra"

    # Un elemento privado nunca sale en el muro aunque tenga la marca.
    r = client.patch(
        f"/api/medical/followups/{fid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "receta",
            "title": "Receta bariatra",
            "private": True,
            "show_on_wall": True,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["show_on_wall"] is False
    assert f"followup-{fid}" not in _feed(client, admin)
    assert f"followup-{fid}" not in _feed(client, member["headers"])

    # Desmarcarla de nuevo la saca del muro (también al desmarcar privacidad).
    client.patch(
        f"/api/medical/followups/{fid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "receta",
            "title": "Receta bariatra",
            "private": False,
            "show_on_wall": True,
        },
    )
    assert f"followup-{fid}" in _feed(client, admin)
    client.patch(
        f"/api/medical/followups/{fid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "receta",
            "title": "Receta bariatra",
            "show_on_wall": False,
        },
    )
    assert f"followup-{fid}" not in _feed(client, admin)


def test_appointment_entry_and_comments_on_wall(client, admin, member):
    # Cita médica: por defecto no sale; con la marca sí.
    r = client.post(
        "/api/medical/appointments",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Dentista",
            "at": "2027-01-10T10:00:00",
            "show_on_wall": True,
        },
    )
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    item = _feed(client, admin).get(f"appointment-{aid}")
    assert item and item["medical_kind"] == "appointment" and item["status"] == "scheduled"

    # Entrada del expediente compartida en el muro.
    r = client.post(
        "/api/medical/records",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "vacuna",
            "title": "Vacuna gripe",
            "show_on_wall": True,
        },
    )
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    item = _feed(client, admin).get(f"medicalentry-{eid}")
    assert item and item["medical_kind"] == "entry" and item["kind"] == "vacuna"

    # Comentarios en una publicación médica del muro.
    r = client.post(
        f"/api/activity/appointment-{aid}/comments",
        headers=member["headers"],
        json={"text": "Yo llevo a la niña"},
    )
    assert r.status_code == 200, r.text
    # Al desactivar la marca desaparece del muro.
    r = client.patch(
        f"/api/medical/records/{eid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "vacuna",
            "title": "Vacuna gripe",
            "show_on_wall": False,
        },
    )
    assert r.status_code == 200
    assert f"medicalentry-{eid}" not in _feed(client, admin)


def test_followup_status(client, admin):
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={"member_id": 1, "kind": "consulta", "title": "Revisión"},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "pending" and data["status_label"] == "Pendiente"
    fid = data["id"]

    r = client.patch(
        f"/api/medical/followups/{fid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "consulta",
            "title": "Revisión",
            "status": "done",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "done" and r.json()["status_label"] == "Asistido"

    r = client.patch(
        f"/api/medical/followups/{fid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "consulta",
            "title": "Revisión",
            "status": "inventado",
        },
    )
    assert r.status_code == 422


def test_followup_new_statuses(client, admin):
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={"member_id": 1, "kind": "consulta", "title": "Control con estados"},
    )
    assert r.status_code == 200, r.text
    fid = r.json()["id"]
    expected = {
        "missed": "No asistido",
        "rescheduled": "Reagendado",
        "cancelled": "Cancelado",
        "pending": "Pendiente",
    }
    for status, label in expected.items():
        r = client.patch(
            f"/api/medical/followups/{fid}",
            headers=admin,
            json={
                "member_id": 1,
                "kind": "consulta",
                "title": "Control con estados",
                "status": status,
                "next_date": "2027-08-10" if status == "rescheduled" else None,
            },
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["status"] == status
        assert data["status_label"] == label


def test_appointment_new_statuses(client, admin):
    r = client.post(
        "/api/medical/appointments",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Cita con estados",
            "at": "2027-09-05T09:30:00",
        },
    )
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    assert r.json()["status_label"] == "Programada"
    expected = {
        "done": "Asistida",
        "missed": "No asistida",
        "rescheduled": "Reagendada",
        "cancelled": "Cancelada",
        "scheduled": "Programada",
    }
    for status, label in expected.items():
        r = client.patch(
            f"/api/medical/appointments/{aid}",
            headers=admin,
            json={
                "member_id": 1,
                "title": "Cita con estados",
                "at": "2027-09-05T09:30:00",
                "status": status,
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == status
        assert r.json()["status_label"] == label

    r = client.patch(
        f"/api/medical/appointments/{aid}",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Cita con estados",
            "at": "2027-09-05T09:30:00",
            "status": "inventado",
        },
    )
    assert r.status_code == 422
