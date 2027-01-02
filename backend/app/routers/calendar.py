"""ICS export: subscribe the family calendar from any phone / Google Calendar."""
import secrets
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Query, Response
from sqlmodel import select

from app.database import get_session
from app.deps import CurrentMember, SessionDep
from app.models import Event, Member, Setting
from app.routers.events import _expand  # reuse expansion

router = APIRouter(tags=["ics"])


def _ics_dt(dt: datetime, all_day: bool) -> str:
    if all_day:
        return dt.strftime("%Y%m%d")
    return dt.strftime("%Y%m%dT%H%M%S")


def _ics_escape(value: str) -> str:
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace("\r", "")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def _new_calendar_token(session: SessionDep, member: Member) -> str:
    member.calendar_token = secrets.token_urlsafe(32)
    session.add(member)
    session.commit()
    session.refresh(member)
    return member.calendar_token


@router.get("/api/calendar/token")
def calendar_token(session: SessionDep, member: CurrentMember) -> dict:
    """Token fijo del miembro para suscribir el calendario (no caduca)."""
    if not member.calendar_token:
        return {"token": _new_calendar_token(session, member)}
    return {"token": member.calendar_token}


@router.post("/api/calendar/token/rotate")
def rotate_calendar_token(session: SessionDep, member: CurrentMember) -> dict:
    """Invalida la suscripción anterior y genera un enlace nuevo."""
    return {"token": _new_calendar_token(session, member)}


@router.get("/api/calendar.ics")
def calendar_ics(token: str = Query("")) -> Response:
    member_id = None
    if token:
        with next(get_session()) as session:
            found = session.exec(
                select(Member).where(Member.calendar_token == token)
            ).first()
            if found is not None:
                member_id = found.id
    if member_id is None:
        return Response("Sesión inválida", status_code=401)

    today = date.today()
    start = datetime.combine(today - timedelta(days=60), time.min)
    end = datetime.combine(today + timedelta(days=370), time.max)

    with next(get_session()) as session:
        rows = session.exec(select(Event)).all()
        s = session.exec(select(Setting)).first()
        family_name = s.family_name if s else "Mi Familia"

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Mi Familia//Self-hosted//ES",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_ics_escape(family_name)}",
        "X-WR-TIMEZONE:local",
    ]
    with next(get_session()) as session:
        for event in rows:
            for occ in _expand(event, start, end, session):
                dt_start = datetime.fromisoformat(occ["start"])
                dt_end = datetime.fromisoformat(occ["end"])
                uid = f"{occ['id']}@mi-familia"
                lines += [
                    "BEGIN:VEVENT",
                    f"UID:{uid}",
                    f"DTSTAMP:{datetime.now().strftime('%Y%m%dT%H%M%S')}",
                    f"SUMMARY:{_ics_escape(occ['title'].replace(chr(10), ' '))}",
                ]
                if occ["all_day"]:
                    lines.append(f"DTSTART;VALUE=DATE:{_ics_dt(dt_start, True)}")
                    end_exclusive = dt_end + timedelta(days=1)
                    lines.append(f"DTEND;VALUE=DATE:{_ics_dt(end_exclusive, True)}")
                else:
                    lines.append(f"DTSTART:{_ics_dt(dt_start, False)}")
                    lines.append(f"DTEND:{_ics_dt(dt_end, False)}")
                if occ.get("recurrence"):
                    mapping = {
                        "daily": "FREQ=DAILY",
                        "weekly": "FREQ=WEEKLY",
                        "biweekly": "FREQ=WEEKLY;INTERVAL=2",
                        "monthly": "FREQ=MONTHLY",
                        "yearly": "FREQ=YEARLY",
                    }
                    lines.append(f"RRULE:{mapping[occ['recurrence']]}")
                if occ.get("notes"):
                    lines.append(f"DESCRIPTION:{_ics_escape(occ['notes'])}")
                lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")

    return Response(
        content="\r\n".join(lines) + "\r\n",
        media_type="text/calendar",
        headers={"Content-Disposition": 'inline; filename="mi-familia.ics"'},
    )
