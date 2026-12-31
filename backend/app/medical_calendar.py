"""Sincroniza citas médicas y seguimientos (siguiente cita) con el calendario.

Cada cita médica compartida genera un evento en el calendario y cada seguimiento
con «siguiente cita» genera un evento de todo el día. Los eventos guardan su
origen (`source_type` / `source_id`) para actualizarse o borrarse sin duplicar.
"""
from datetime import datetime, time, timedelta

from sqlmodel import select

from app.database import get_session
from app.models import Appointment, Event, FollowUp, Member, full_name
from app.routers.events import _serialize_occurrence
from app.ws import manager


def _appointment_event(appt: Appointment) -> dict | None:
    if appt.private or appt.status in ("cancelled", "missed"):
        return None
    patient = None
    return {
        "title": f"Cita médica: {appt.title}",
        "notes": "\n".join(
            p for p in [
                f"Paciente: {appt.member_id}" if appt.member_id else "",
                f"Doctor/a: {appt.doctor}" if appt.doctor else "",
                f"Lugar: {appt.place}" if appt.place else "",
                appt.notes,
            ] if p
        ),
        "start_at": appt.at,
        "end_at": appt.at + timedelta(hours=1),
        "all_day": False,
        "member_id": appt.member_id,
    }


def _followup_event(fol: FollowUp) -> dict | None:
    if fol.private or not fol.next_date or fol.status in ("cancelled", "missed"):
        return None
    start = datetime.combine(fol.next_date, time.min)
    return {
        "title": f"Siguiente cita: {fol.title}",
        "notes": "\n".join(
            p for p in [
                "Seguimiento médico",
                f"Doctor/a: {fol.doctor}" if fol.doctor else "",
                f"Lugar: {fol.place}" if fol.place else "",
                fol.notes,
            ] if p
        ),
        "start_at": start,
        "end_at": start,
        "all_day": True,
        "member_id": fol.member_id,
    }


def _clean_notes(data: dict, session) -> dict:
    """Sustituye el id del paciente por su nombre en las notas de la cita."""
    member_id = data.get("member_id")
    if member_id:
        patient = session.get(Member, member_id)
        if patient is not None:
            data["notes"] = data["notes"].replace(
                f"Paciente: {member_id}", f"Paciente: {full_name(patient)}"
            )
    return data


async def _sync_source(
    session, source_type: str, source_id: int, data: dict | None, created_by: int
) -> Event | None:
    event = session.exec(
        select(Event).where(
            Event.source_type == source_type,
            Event.source_id == source_id,
        )
    ).first()

    if data is None:
        if event is not None:
            event_id = event.id
            session.delete(event)
            session.commit()
            await manager.broadcast("event.deleted", {"id": event_id})
        return None

    data = _clean_notes(dict(data), session)
    is_new = event is None
    if event is None:
        event = Event(
            source_type=source_type,
            source_id=source_id,
            created_by=created_by,
        )
    event.title = data["title"]
    event.notes = data.get("notes", "")
    event.start_at = data["start_at"]
    event.end_at = data.get("end_at") or data["start_at"]
    event.all_day = bool(data.get("all_day"))
    event.member_id = data.get("member_id")
    event.recurrence = ""
    session.add(event)
    session.commit()
    session.refresh(event)
    payload = _serialize_occurrence(event, event.start_at, session)
    await manager.broadcast("event.created" if is_new else "event.updated", payload)
    return event


async def sync_appointment_event(session, appt: Appointment) -> Event | None:
    return await _sync_source(
        session,
        "appointment",
        appt.id,
        _appointment_event(appt),
        appt.created_by,
    )


async def sync_followup_event(session, followup: FollowUp) -> Event | None:
    return await _sync_source(
        session,
        "followup",
        followup.id,
        _followup_event(followup),
        followup.created_by,
    )


async def remove_source_event(session, source_type: str, source_id: int) -> None:
    await _sync_source(session, source_type, source_id, None, 0)


async def sync_all_medical_events() -> None:
    """Crea/actualiza los eventos de calendario de citas y seguimientos existentes."""
    with next(get_session()) as session:
        for appt in session.exec(select(Appointment)).all():
            await sync_appointment_event(session, appt)
        for fol in session.exec(select(FollowUp)).all():
            await sync_followup_event(session, fol)
