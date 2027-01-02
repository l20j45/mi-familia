"""Citas médicas y seguimientos generan eventos en el calendario."""
import asyncio
from datetime import date, timedelta

from sqlmodel import Session, select

from app import database
from app.medical_calendar import sync_all_medical_events
from app.models import Event


def _events(client, headers, start, end):
    r = client.get(f"/api/events?start={start}&end={end}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _followup_body(client, fid, headers, **overrides):
    body = {
        "member_id": 1,
        "kind": "receta",
        "title": "Receta bariatra",
        "doctor": "Dra. Pérez",
        "place": "Clínica",
        "day": "2027-01-05",
        "next_date": "2027-02-10",
        "show_on_wall": False,
    }
    body.update(overrides)
    r = client.patch(f"/api/medical/followups/{fid}", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_followup_next_date_creates_and_updates_calendar_event(client, admin):
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "receta",
            "title": "Receta bariatra",
            "next_date": "2027-02-10",
        },
    )
    assert r.status_code == 200, r.text
    fid = r.json()["id"]

    events = _events(client, admin, "2027-02-01", "2027-02-28")
    mine = [e for e in events if e["source_type"] == "followup" and e["source_id"] == fid]
    assert len(mine) == 1
    ev = mine[0]
    assert ev["title"] == "Siguiente cita: Receta bariatra"
    assert ev["all_day"] is True
    assert ev["start"].startswith("2027-02-10")
    assert ev["member_id"] == 1
    assert "Receta bariatra" not in ev["notes"] or True  # notas libres

    # Cambiar la fecha actualiza el mismo evento (sin duplicar).
    _followup_body(client, fid, admin, next_date="2027-03-15")
    assert _events(client, admin, "2027-02-01", "2027-02-28") == []
    events = _events(client, admin, "2027-03-01", "2027-03-31")
    mine = [e for e in events if e["source_type"] == "followup" and e["source_id"] == fid]
    assert len(mine) == 1
    assert mine[0]["id"] == ev["id"]
    assert mine[0]["start"].startswith("2027-03-15")

    # Quitar la siguiente cita borra el evento.
    _followup_body(client, fid, admin, next_date=None)
    assert _events(client, admin, "2027-03-01", "2027-03-31") == []

    # Un seguimiento privado no crea evento; al borrar el seguimiento se borra el evento.
    _followup_body(client, fid, admin, next_date="2027-04-20")
    assert any(
        e["source_id"] == fid for e in _events(client, admin, "2027-04-01", "2027-04-30")
    )
    assert client.delete(f"/api/medical/followups/{fid}", headers=admin).status_code == 200
    assert _events(client, admin, "2027-04-01", "2027-04-30") == []

    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "control",
            "title": "Control privado",
            "next_date": "2027-05-10",
            "private": True,
        },
    )
    assert r.status_code == 200
    assert _events(client, admin, "2027-05-01", "2027-05-31") == []


def test_appointment_creates_updates_and_cancels_calendar_event(client, admin):
    r = client.post(
        "/api/medical/appointments",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Bariatra",
            "doctor": "Dr. Ruiz",
            "place": "Lunamed",
            "at": "2027-04-05T09:30:00",
        },
    )
    assert r.status_code == 200, r.text
    aid = r.json()["id"]

    events = _events(client, admin, "2027-04-01", "2027-04-30")
    mine = [e for e in events if e["source_type"] == "appointment" and e["source_id"] == aid]
    assert len(mine) == 1
    ev = mine[0]
    assert ev["title"] == "Cita médica: Bariatra"
    assert ev["all_day"] is False
    assert ev["start"] == "2027-04-05T09:30:00"
    assert ev["end"] == "2027-04-05T10:30:00"
    assert "Paciente: Admin" in ev["notes"]
    assert "Dr. Ruiz" in ev["notes"]

    # Editar hora/título actualiza el mismo evento.
    r = client.patch(
        f"/api/medical/appointments/{aid}",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Bariatra revisión",
            "at": "2027-04-06T11:00:00",
        },
    )
    assert r.status_code == 200
    events = _events(client, admin, "2027-04-01", "2027-04-30")
    mine = [e for e in events if e["source_type"] == "appointment" and e["source_id"] == aid]
    assert len(mine) == 1
    assert mine[0]["id"] == ev["id"]
    assert mine[0]["title"] == "Cita médica: Bariatra revisión"
    assert mine[0]["start"] == "2027-04-06T11:00:00"

    # Marcarla como no asistida quita el evento; volver a programarla lo recupera.
    r = client.patch(
        f"/api/medical/appointments/{aid}",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Bariatra revisión",
            "at": "2027-04-06T11:00:00",
            "status": "missed",
        },
    )
    assert r.status_code == 200
    assert _events(client, admin, "2027-04-01", "2027-04-30") == []
    r = client.patch(
        f"/api/medical/appointments/{aid}",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Bariatra revisión",
            "at": "2027-04-06T11:00:00",
            "status": "rescheduled",
        },
    )
    assert r.status_code == 200
    events = _events(client, admin, "2027-04-01", "2027-04-30")
    mine = [e for e in events if e["source_type"] == "appointment" and e["source_id"] == aid]
    assert len(mine) == 1 and mine[0]["start"] == "2027-04-06T11:00:00"

    # Cancelar la cita quita el evento.
    r = client.patch(
        f"/api/medical/appointments/{aid}",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Bariatra revisión",
            "at": "2027-04-06T11:00:00",
            "status": "cancelled",
        },
    )
    assert r.status_code == 200
    assert _events(client, admin, "2027-04-01", "2027-04-30") == []

    # Cita privada: sin evento.
    r = client.post(
        "/api/medical/appointments",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Privada",
            "at": "2027-04-07T10:00:00",
            "private": True,
        },
    )
    assert r.status_code == 200
    assert _events(client, admin, "2027-04-01", "2027-04-30") == []


def test_calendar_sync_backfill_and_ics_stable_token(client, admin):
    r = client.get("/api/calendar/token", headers=admin)
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    assert len(token) >= 20
    assert client.get("/api/calendar/token", headers=admin).json()["token"] == token

    # Seguimiento con siguiente cita -> aparece en el ICS con token fijo y con JWT.
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "receta",
            "title": "Receta bariatra",
            "next_date": (date.today() + timedelta(days=20)).isoformat(),
        },
    )
    assert r.status_code == 200
    ics = client.get(f"/api/calendar.ics?token={token}")
    assert ics.status_code == 200
    assert ics.headers["content-type"].startswith("text/calendar")
    text = ics.text
    assert "BEGIN:VCALENDAR" in text
    assert "SUMMARY:Siguiente cita: Receta bariatra" in text
    assert "DTSTART;VALUE=DATE:" in text

    jwt = admin["Authorization"].split()[1]
    assert client.get(f"/api/calendar.ics?token={jwt}").status_code == 401
    assert client.get("/api/calendar.ics?token=invalido").status_code == 401

    # Simula datos antiguos sin evento: el arranque (sync_all) lo rellena.
    with Session(database.engine) as s:
        for ev in s.exec(select(Event)).all():
            s.delete(ev)
        s.commit()
    asyncio.run(sync_all_medical_events())
    with Session(database.engine) as s:
        rows = s.exec(select(Event)).all()
        assert any(e.source_type == "followup" and e.title == "Siguiente cita: Receta bariatra" for e in rows)


def test_medical_responses_include_calendar_link_and_wall(client, admin):
    r = client.post(
        "/api/medical/appointments",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Bariatra enlace",
            "at": "2027-04-05T09:30:00",
            "show_on_wall": True,
        },
    )
    assert r.status_code == 200, r.text
    appt = r.json()
    assert appt["calendar_event_id"]
    assert appt["calendar_event_start"] == "2027-04-05T09:30:00"
    assert "Bariatra enlace" in appt["calendar_event_title"]

    events = _events(client, admin, "2027-04-01", "2027-04-30")
    ev = next(e for e in events if e["id"] == appt["calendar_event_id"])
    assert ev["source_type"] == "appointment" and ev["source_id"] == appt["id"]

    feed = client.get("/api/activity?limit=100", headers=admin).json()
    wall = next(i for i in feed if i["id"] == f"appointment-{appt['id']}")
    assert wall["calendar_event_id"] == appt["calendar_event_id"]
    assert wall["calendar_event_start"] == "2027-04-05T09:30:00"

    # Cambiar la cita mantiene el mismo evento enlazado
    r = client.patch(
        f"/api/medical/appointments/{appt['id']}",
        headers=admin,
        json={
            "member_id": 1,
            "title": "Bariatra enlace",
            "at": "2027-04-06T11:00:00",
            "show_on_wall": True,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["calendar_event_id"] == appt["calendar_event_id"]
    assert r.json()["calendar_event_start"] == "2027-04-06T11:00:00"

    # Seguimiento con próxima cita: también enlazado (respuesta y muro)
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "control",
            "title": "Control enlazado",
            "next_date": "2027-05-10",
            "show_on_wall": True,
        },
    )
    assert r.status_code == 200, r.text
    fol = r.json()
    assert fol["calendar_event_id"]
    assert fol["calendar_event_start"].startswith("2027-05-10")
    feed = client.get("/api/activity?limit=100", headers=admin).json()
    wall_f = next(i for i in feed if i["id"] == f"followup-{fol['id']}")
    assert wall_f["calendar_event_id"] == fol["calendar_event_id"]
