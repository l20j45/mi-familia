"""Recordatorios push: vencimientos del hogar y citas medicas.

Cada ejecucion revisa lo que vence dentro de `reminder_days` (configurable en
Ajustes) y avisa una sola vez por elemento y fecha, guardando la marca en
NotificationLog.
"""
from datetime import date, timedelta

from sqlmodel import select

from app.database import get_session
from app.models import Appointment, HomeItem, Member, NotificationLog, Setting
from app.routers import push as push_utils


def _days_ahead(session) -> int:
    s = session.exec(select(Setting)).first()
    days = s.reminder_days if s else 7
    return max(1, min(60, int(days or 7)))


def _already_sent(session, key: str) -> bool:
    return (
        session.exec(select(NotificationLog).where(NotificationLog.key == key)).first()
        is not None
    )


def _mark(session, key: str) -> None:
    session.add(NotificationLog(key=key))
    session.commit()


def _when_text(days: int) -> str:
    if days == 0:
        return "hoy"
    if days == 1:
        return "mañana"
    return f"en {days} días"


def check_reminders() -> dict:
    """Envia los avisos pendientes. Devuelve cuantos se enviaron."""
    today = date.today()
    sent = 0
    with next(get_session()) as session:
        days = _days_ahead(session)
        limit = today + timedelta(days=days)
        everyone = [m.id for m in session.exec(select(Member)).all()]

        for item in session.exec(select(HomeItem)).all():
            if not item.day_expires:
                continue
            if not (today <= item.day_expires <= limit):
                continue
            key = f"home:{item.id}:{item.day_expires.isoformat()}"
            if _already_sent(session, key):
                continue
            left = (item.day_expires - today).days
            body = f"{item.title} — {item.day_expires:%d/%m/%Y}"
            if item.provider:
                body = f"{body} · {item.provider}"
            push_utils.notify(
                everyone, f"Vence {_when_text(left)}", body
            )
            _mark(session, key)
            sent += 1

        # citas: avisar el dia antes y el mismo dia
        for appt in session.exec(
            select(Appointment).where(Appointment.status == "scheduled")
        ).all():
            when = appt.at.date()
            if when < today or when > today + timedelta(days=1):
                continue
            key = f"appt:{appt.id}:{when.isoformat()}"
            if _already_sent(session, key):
                continue
            left = (when - today).days
            body = f"{appt.title} — {appt.at:%d/%m %H:%M}"
            if appt.place:
                body = f"{body} · {appt.place}"
            push_utils.notify(
                [appt.member_id], f"Cita médica {_when_text(left)}", body
            )
            _mark(session, key)
            sent += 1

    return {"sent": sent, "days_ahead": days}


def pending_reminders() -> list[dict]:
    """Lo que se avisaria ahora (para mostrarlo en Ajustes)."""
    today = date.today()
    out: list[dict] = []
    with next(get_session()) as session:
        days = _days_ahead(session)
        limit = today + timedelta(days=days)
        for item in session.exec(select(HomeItem)).all():
            if item.day_expires and today <= item.day_expires <= limit:
                out.append({
                    "kind": "hogar",
                    "title": item.title,
                    "day": item.day_expires.isoformat(),
                    "days_left": (item.day_expires - today).days,
                })
        for appt in session.exec(
            select(Appointment).where(Appointment.status == "scheduled")
        ).all():
            when = appt.at.date()
            if today <= when <= today + timedelta(days=1):
                out.append({
                    "kind": "cita",
                    "title": appt.title,
                    "day": when.isoformat(),
                    "days_left": (when - today).days,
                })
    out.sort(key=lambda x: (x["day"], x["title"]))
    return out
