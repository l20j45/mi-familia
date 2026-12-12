"""Horario semanal: bloques por día, con semanas A/B o ambas."""
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Member, ScheduleEntry, full_name
from app.ws import manager

router = APIRouter(prefix="/api/schedule", tags=["schedule"])

WEEKS = ("all", "A", "B")
DAY_NAMES = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
TIME_RE = re.compile(r"^\d{2}:\d{2}$")


class EntryInput(BaseModel):
    member_id: int | None = None
    week: str = "all"
    weekday: int
    start_time: str = "08:00"
    end_time: str = ""
    title: str
    place: str = ""
    notes: str = ""

    @field_validator("week")
    @classmethod
    def valid_week(cls, v: str) -> str:
        if v not in WEEKS:
            raise ValueError("Semana inválida")
        return v

    @field_validator("weekday")
    @classmethod
    def valid_weekday(cls, v: int) -> int:
        if not 0 <= v <= 6:
            raise ValueError("Día inválido")
        return v

    @field_validator("start_time", "end_time")
    @classmethod
    def valid_time(cls, v: str) -> str:
        v = (v or "").strip()
        if v and not TIME_RE.match(v):
            raise ValueError("Hora inválida (HH:MM)")
        return v


def _serialize(e: ScheduleEntry, session: SessionDep) -> dict:
    member = session.get(Member, e.member_id) if e.member_id else None
    return {
        "id": e.id,
        "member_id": e.member_id,
        "member_name": full_name(member) if member else None,
        "member_color": member.color if member else None,
        "week": e.week,
        "weekday": e.weekday,
        "day_name": DAY_NAMES[e.weekday],
        "start_time": e.start_time,
        "end_time": e.end_time,
        "title": e.title,
        "place": e.place,
        "notes": e.notes,
    }


@router.get("")
def list_entries(
    session: SessionDep, _: CurrentMember, week: str = "all"
) -> list[dict]:
    q = select(ScheduleEntry)
    if week in ("A", "B"):
        q = q.where(ScheduleEntry.week.in_(("all", week)))  # type: ignore[attr-defined]
    rows = session.exec(q).all()
    rows.sort(key=lambda e: (e.weekday, e.start_time, e.end_time))
    return [_serialize(e, session) for e in rows]


@router.post("")
async def create_entry(
    body: EntryInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if body.member_id is not None and session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    entry = ScheduleEntry(
        member_id=body.member_id,
        week=body.week,
        weekday=body.weekday,
        start_time=body.start_time or "08:00",
        end_time=body.end_time,
        title=body.title.strip(),
        place=body.place.strip(),
        notes=body.notes.strip(),
        created_by=member.id,
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    data = _serialize(entry, session)
    await manager.broadcast("schedule.updated", data)
    return data


@router.patch("/{entry_id}")
async def update_entry(
    entry_id: int, body: EntryInput, session: SessionDep, _: CurrentMember
) -> dict:
    entry = session.get(ScheduleEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Bloque no encontrado")
    entry.member_id = body.member_id
    entry.week = body.week
    entry.weekday = body.weekday
    entry.start_time = body.start_time or "08:00"
    entry.end_time = body.end_time
    entry.title = body.title.strip()
    entry.place = body.place.strip()
    entry.notes = body.notes.strip()
    session.add(entry)
    session.commit()
    session.refresh(entry)
    data = _serialize(entry, session)
    await manager.broadcast("schedule.updated", data)
    return data


@router.delete("/{entry_id}")
async def delete_entry(entry_id: int, session: SessionDep, _: CurrentMember) -> dict:
    entry = session.get(ScheduleEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Bloque no encontrado")
    session.delete(entry)
    session.commit()
    await manager.broadcast("schedule.updated", {"id": entry_id, "deleted": True})
    return {"ok": True}
