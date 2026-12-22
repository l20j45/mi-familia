from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Event, Member, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/events", tags=["events"])


class EventInput(BaseModel):
    title: str
    notes: str = ""
    # ISO datetime or date string ("YYYY-MM-DD" => all day)
    start: datetime | date
    end: datetime | date | None = None
    all_day: bool = False
    member_id: int | None = None  # None = whole family
    recurrence: str = ""  # "" | "daily" | "weekly" | "biweekly" | "monthly" | "yearly"

    @field_validator("recurrence")
    @classmethod
    def valid_recurrence(cls, v: str) -> str:
        allowed = ("", "daily", "weekly", "biweekly", "monthly", "yearly")
        if v not in allowed:
            raise ValueError("Repetición inválida")
        return v


def _as_datetime(value: datetime | date) -> datetime:
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min)
    return value


def _advance(d: datetime, recurrence: str) -> datetime:
    if recurrence == "daily":
        return d + timedelta(days=1)
    if recurrence == "weekly":
        return d + timedelta(days=7)
    if recurrence == "biweekly":
        return d + timedelta(days=14)
    if recurrence == "monthly":
        month_index = d.month % 12 + 1
        year = d.year + (d.month == 12)
        day = min(d.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
                          31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month_index - 1])
        return d.replace(year=year, month=month_index, day=day)
    if recurrence == "yearly":
        try:
            return d.replace(year=d.year + 1)
        except ValueError:  # Feb 29
            return d.replace(year=d.year + 1, day=28)
    return d


def _serialize_occurrence(event: Event, start: datetime, session: SessionDep) -> dict:
    member = session.get(Member, event.member_id) if event.member_id else None
    is_base = start == event.start_at
    data = {
        "id": event.id if is_base else f"{event.id}o{start.isoformat()}",
        "base_id": event.id,
        "recurring": not is_base,
        "recurrence": event.recurrence,
        "title": event.title,
        "notes": event.notes,
        "start": start.isoformat(),
        "end": (start + (event.end_at - event.start_at)).isoformat(),
        "all_day": event.all_day,
        "member_id": event.member_id,
        "member_name": full_name(member) if member else None,
        "member_color": member.color if member else "#475569",  # family events: slate
        "source_type": event.source_type,
        "source_id": event.source_id,
    }
    return data


def _expand(event: Event, range_start: datetime, range_end: datetime, session: SessionDep) -> list[dict]:
    if not event.recurrence:
        if event.start_at < range_start or event.start_at > range_end:
            return []
        return [_serialize_occurrence(event, event.start_at, session)]

    out = []
    cur = event.start_at
    for _ in range(500):
        if cur > range_end:
            break
        if cur >= range_start:
            out.append(_serialize_occurrence(event, cur, session))
        cur = _advance(cur, event.recurrence)
    return out


@router.get("")
def list_events(
    session: SessionDep, _: CurrentMember, start: date, end: date
) -> list[dict]:
    start_dt = datetime.combine(start, time.min)
    end_dt = datetime.combine(end, time.max)
    rows = session.exec(select(Event).order_by(Event.start_at)).all()
    out: list[dict] = []
    for e in rows:
        out.extend(_expand(e, start_dt, end_dt, session))
    out.sort(key=lambda x: x["start"])
    return out


@router.post("")
async def create_event(
    body: EventInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    event = Event(
        title=body.title.strip(),
        notes=body.notes,
        start_at=_as_datetime(body.start),
        end_at=_as_datetime(body.end or body.start),
        all_day=body.all_day,
        member_id=body.member_id,
        recurrence=body.recurrence,
        created_by=member.id,
    )
    session.add(event)
    session.commit()
    session.refresh(event)
    data = _serialize_occurrence(event, event.start_at, session)
    await manager.broadcast("event.created", data)
    push_utils.notify_all_except(
        member.id, "📅 Nuevo evento", f"{member.name}: {event.title}", area="calendar"
    )
    return data


@router.patch("/{event_id}")
async def update_event(
    event_id: int, body: EventInput, session: SessionDep, _: CurrentMember
) -> dict:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    event.title = body.title.strip()
    event.notes = body.notes
    event.start_at = _as_datetime(body.start)
    event.end_at = _as_datetime(body.end or body.start)
    event.all_day = body.all_day
    event.member_id = body.member_id
    event.recurrence = body.recurrence
    session.add(event)
    session.commit()
    session.refresh(event)
    data = _serialize_occurrence(event, event.start_at, session)
    await manager.broadcast("event.updated", data)
    return data


@router.delete("/{event_id}")
async def delete_event(event_id: int, session: SessionDep, _: CurrentMember) -> dict:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Evento no encontrado")
    session.delete(event)
    session.commit()
    await manager.broadcast("event.deleted", {"id": event_id})
    return {"ok": True}
