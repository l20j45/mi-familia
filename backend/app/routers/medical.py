"""Medical module: appointments + per-member medical record (expediente)."""
from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Appointment, Member, MedicalEntry, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/medical", tags=["medical"])

APPOINTMENT_STATUS = ("scheduled", "done", "cancelled")
ENTRY_KINDS = ("alergia", "condicion", "medicacion", "vacuna", "nota")
KIND_LABELS = {
    "alergia": "🚨 Alergias",
    "condicion": "🩺 Condiciones",
    "medicacion": "💊 Medicación",
    "vacuna": "💉 Vacunas",
    "nota": "📝 Notas",
}


class AppointmentInput(BaseModel):
    member_id: int
    title: str
    doctor: str = ""
    place: str = ""
    at: datetime
    status: str = "scheduled"
    notes: str = ""

    @field_validator("status")
    @classmethod
    def valid_status(cls, v: str) -> str:
        if v not in APPOINTMENT_STATUS:
            raise ValueError("Estado inválido")
        return v


class MedicalEntryInput(BaseModel):
    member_id: int
    kind: str = "nota"
    title: str
    detail: str = ""
    day: date | None = None

    @field_validator("kind")
    @classmethod
    def valid_kind(cls, v: str) -> str:
        if v not in ENTRY_KINDS:
            raise ValueError("Tipo inválido")
        return v


def _serialize_appt(a: Appointment, session: SessionDep) -> dict:
    member = session.get(Member, a.member_id)
    return {
        "id": a.id,
        "member_id": a.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "title": a.title,
        "doctor": a.doctor,
        "place": a.place,
        "at": a.at.isoformat(),
        "status": a.status,
        "notes": a.notes,
    }


def _serialize_entry(e: MedicalEntry, session: SessionDep) -> dict:
    member = session.get(Member, e.member_id)
    return {
        "id": e.id,
        "member_id": e.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "kind": e.kind,
        "kind_label": KIND_LABELS[e.kind],
        "title": e.title,
        "detail": e.detail,
        "day": e.day.isoformat() if e.day else None,
    }


# ---------- Appointments ----------
@router.get("/appointments")
def list_appointments(
    session: SessionDep, _: CurrentMember, member_id: int | None = None
) -> list[dict]:
    q = select(Appointment)
    if member_id:
        q = q.where(Appointment.member_id == member_id)
    rows = session.exec(q).all()
    return [_serialize_appt(a, session) for a in rows]


@router.post("/appointments")
async def create_appointment(
    body: AppointmentInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El motivo es obligatorio")
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    appt = Appointment(
        member_id=body.member_id,
        title=body.title.strip(),
        doctor=body.doctor.strip(),
        place=body.place.strip(),
        at=body.at,
        status=body.status,
        notes=body.notes.strip(),
        created_by=member.id,
    )
    session.add(appt)
    session.commit()
    session.refresh(appt)
    data = _serialize_appt(appt, session)
    await manager.broadcast("appointment.created", data)
    push_utils.notify_all_except(
        member.id, "🩺 Nueva cita médica",
        f"{data['member_name']}: {appt.title} — {appt.at:%d/%m %H:%M}",
    )
    return data


@router.patch("/appointments/{appt_id}")
async def update_appointment(
    appt_id: int, body: AppointmentInput, session: SessionDep, _: CurrentMember
) -> dict:
    appt = session.get(Appointment, appt_id)
    if appt is None:
        raise HTTPException(status_code=404, detail="Cita no encontrada")
    appt.member_id = body.member_id
    appt.title = body.title.strip()
    appt.doctor = body.doctor.strip()
    appt.place = body.place.strip()
    appt.at = body.at
    appt.status = body.status
    appt.notes = body.notes.strip()
    session.add(appt)
    session.commit()
    session.refresh(appt)
    data = _serialize_appt(appt, session)
    await manager.broadcast("appointment.updated", data)
    return data


@router.delete("/appointments/{appt_id}")
async def delete_appointment(appt_id: int, session: SessionDep, _: CurrentMember) -> dict:
    appt = session.get(Appointment, appt_id)
    if appt is None:
        raise HTTPException(status_code=404, detail="Cita no encontrada")
    session.delete(appt)
    session.commit()
    await manager.broadcast("appointment.deleted", {"id": appt_id})
    return {"ok": True}


# ---------- Medical record ----------
@router.get("/records")
def list_records(
    session: SessionDep, _: CurrentMember, member_id: int
) -> list[dict]:
    rows = session.exec(
        select(MedicalEntry)
        .where(MedicalEntry.member_id == member_id)
        .order_by(MedicalEntry.kind, MedicalEntry.day.desc().nullslast(), MedicalEntry.id.desc())
    ).all()
    return [_serialize_entry(e, session) for e in rows]


@router.post("/records")
async def create_record(
    body: MedicalEntryInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    entry = MedicalEntry(
        member_id=body.member_id,
        kind=body.kind,
        title=body.title.strip(),
        detail=body.detail.strip(),
        day=body.day,
        created_by=member.id,
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    data = _serialize_entry(entry, session)
    await manager.broadcast("medical.created", data)
    return data


@router.patch("/records/{entry_id}")
async def update_record(
    entry_id: int, body: MedicalEntryInput, session: SessionDep, _: CurrentMember
) -> dict:
    entry = session.get(MedicalEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entrada no encontrada")
    entry.member_id = body.member_id
    entry.kind = body.kind
    entry.title = body.title.strip()
    entry.detail = body.detail.strip()
    entry.day = body.day
    session.add(entry)
    session.commit()
    session.refresh(entry)
    data = _serialize_entry(entry, session)
    await manager.broadcast("medical.updated", data)
    return data


@router.delete("/records/{entry_id}")
async def delete_record(entry_id: int, session: SessionDep, _: CurrentMember) -> dict:
    entry = session.get(MedicalEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entrada no encontrada")
    session.delete(entry)
    session.commit()
    await manager.broadcast("medical.deleted", {"id": entry_id})
    return {"ok": True}
