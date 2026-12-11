"""ICS export: subscribe the family calendar from any phone / Google Calendar."""
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Query, Response
from sqlmodel import select

from app.database import get_session
from app.models import Event, Setting
from app.routers.events import _advance, _expand, _serialize_occurrence  # reuse expansion
from app.routers.push import require_token

router = APIRouter(tags=["ics"])


def _ics_dt(dt: datetime, all_day: bool) -> str:
    if all_day:
        return dt.strftime("%Y%m%d")
    return dt.strftime("%Y%m%dT%H%M%S")


@router.get("/api/calendar.ics")
def calendar_ics(token: str = Query("")) -> Response:
    member_id = require_token(token)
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
        f"X-WR-CALNAME:{family_name}",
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
                    f"SUMMARY:{occ['title'].replace(chr(10), ' ')}",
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
                    lines.append(f"DESCRIPTION:{occ['notes'].replace(chr(10), chr(92)+'n')}")
                lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")

    return Response(
        content="\r\n".join(lines) + "\r\n",
        media_type="text/calendar",
        headers={"Content-Disposition": 'inline; filename="mi-familia.ics"'},
    )
