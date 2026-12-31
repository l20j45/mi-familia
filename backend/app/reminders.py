"""Recordatorios push: vencimientos del hogar y citas medicas.

Cada ejecucion revisa lo que vence dentro de `reminder_days` (configurable en
Ajustes) y avisa una sola vez por elemento y fecha, guardando la marca en
NotificationLog.
"""
import calendar
from datetime import date, datetime, timedelta, timezone

from sqlmodel import select

from app.database import get_session
from app.models import (
    Appointment,
    Debt,
    DebtPayment,
    FirstAidItem,
    HomeItem,
    ListItem,
    MaintenanceItem,
    Member,
    NotificationLog,
    PantryItem,
    PushSubscription,
    Setting,
    TaskList,
)
from app.routers import push as push_utils

IDLE_SHOPPING_DAYS = 5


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


def _idle_days(stamp, now: datetime) -> int:
    """Días transcurridos desde `stamp` (tolera valores nulos o sin zona)."""
    if stamp is None:
        return 0
    if isinstance(stamp, str):
        try:
            stamp = datetime.fromisoformat(stamp)
        except ValueError:
            return 0
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return max(0, (now - stamp).days)


def _add_months(day: date, months: int) -> date:
    y = day.year + (day.month - 1 + months) // 12
    m = (day.month - 1 + months) % 12 + 1
    return date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def _warranty_end(item: HomeItem) -> date | None:
    if item.category == "poliza" and item.day_start and item.warranty_months:
        return _add_months(item.day_start, int(item.warranty_months))
    return None


def _next_subscription_renewal(item: HomeItem, today: date) -> date | None:
    months = {"mensual": 1, "trimestral": 3, "anual": 12}.get(item.cycle)
    if item.category != "suscripcion" or not item.day_start or not months:
        return None
    k = 0
    while k <= 600:
        candidate = _add_months(item.day_start, months * k)
        if candidate >= today:
            return candidate
        k += 1
    return None


def _maintenance_due(item: MaintenanceItem) -> date | None:
    if not item.last_done:
        return None
    return item.last_done + timedelta(days=max(1, int(item.interval_days or 30)))


def _home_expiries(session, today: date, limit: date) -> list[dict]:
    """Vencimientos del hogar dentro de la ventana: seguros, renovaciones
    recurrentes, garantías/pólizas y fin de garantía."""
    out: list[dict] = []
    for item in session.exec(select(HomeItem)).all():
        seen: set[date] = set()
        if item.day_expires and today <= item.day_expires <= limit:
            out.append({
                "key": f"home:{item.id}:{item.day_expires.isoformat()}",
                "title": item.title,
                "day": item.day_expires,
                "verb": "Vence",
                "provider": item.provider,
            })
            seen.add(item.day_expires)
        end = _warranty_end(item)
        if end and today <= end <= limit and end not in seen:
            out.append({
                "key": f"home:{item.id}:{end.isoformat()}",
                "title": item.title,
                "day": end,
                "verb": "Garantía o póliza termina",
                "provider": item.provider,
            })
            seen.add(end)
        if item.category == "suscripcion" and not item.day_expires:
            renewal = _next_subscription_renewal(item, today)
            if renewal and today <= renewal <= limit and renewal not in seen:
                out.append({
                    "key": f"home:{item.id}:{renewal.isoformat()}",
                    "title": item.title,
                    "day": renewal,
                    "verb": "Suscripción renueva",
                    "provider": item.provider,
                })
                seen.add(renewal)
    return out


def _debt_remaining(debt_id: int, amount: float, session) -> float:
    paid = sum(
        float(p.amount or 0)
        for p in session.exec(
            select(DebtPayment).where(DebtPayment.debt_id == debt_id)
        ).all()
    )
    return max(0.0, round(float(amount or 0) - paid, 2))


def _check_idle_shopping(session, today: date) -> int:
    """Aviso de lista de la compra parada: una sola vez por día natural.

    Solo para listas de tipo "shopping" con ítems pendientes y sin cambios en
    los últimos IDLE_SHOPPING_DAYS días. La marca del día vive en
    Setting.list_reminder_day, así que un segundo chequeo no repite el aviso.
    """
    lists = session.exec(select(TaskList).where(TaskList.kind == "shopping")).all()
    if not lists:
        return 0
    setting = session.exec(select(Setting)).first()
    if setting is None or setting.list_reminder_day == today.isoformat():
        return 0
    all_recipients = sorted(
        {sub.member_id for sub in session.exec(select(PushSubscription)).all()}
    )
    now = datetime.now(timezone.utc)
    sent = 0
    for lst in lists:
        recipients = [lst.created_by] if lst.private else all_recipients
        if not recipients:
            continue
        pending = session.exec(
            select(ListItem).where(
                ListItem.list_id == lst.id,
                ListItem.done == False,  # noqa: E712
            )
        ).all()
        if not pending:
            continue
        idle = _idle_days(lst.updated_at or lst.created_at, now)
        if idle < IDLE_SHOPPING_DAYS:
            continue
        push_utils.notify(
            recipients,
            lst.name or "Lista de la compra",
            f"La lista de la compra lleva {idle} días sin moverse "
            f"({len(pending)} pendientes)",
            area="reminders",
        )
        sent += 1
    if sent:
        setting.list_reminder_day = today.isoformat()
        session.add(setting)
        session.commit()
    return sent


def check_reminders() -> dict:
    """Envia los avisos pendientes. Devuelve cuantos se enviaron."""
    today = date.today()
    sent = 0
    with next(get_session()) as session:
        days = _days_ahead(session)
        limit = today + timedelta(days=days)
        everyone = [m.id for m in session.exec(select(Member)).all()]

        for row in _home_expiries(session, today, limit):
            if _already_sent(session, row["key"]):
                continue
            left = (row["day"] - today).days
            body = f"{row['title']} — {row['day']:%d/%m/%Y}"
            if row["provider"]:
                body = f"{body} · {row['provider']}"
            push_utils.notify(
                everyone,
                f"{row['verb']} {_when_text(left)}",
                body,
                area="reminders",
            )
            _mark(session, row["key"])
            sent += 1

        # mantenimiento recurrente: siguiente vencimiento = última vez + intervalo
        for item in session.exec(select(MaintenanceItem)).all():
            due = _maintenance_due(item)
            if not due or not (today <= due <= limit):
                continue
            key = f"maintenance:{item.id}:{due.isoformat()}"
            if _already_sent(session, key):
                continue
            left = (due - today).days
            body = f"{item.title} — {due:%d/%m/%Y}"
            if item.provider:
                body = f"{body} · {item.provider}"
            push_utils.notify(
                everyone,
                f"Mantenimiento: vence {_when_text(left)}",
                body,
                area="reminders",
            )
            _mark(session, key)
            sent += 1

        # deudas con fecha de vencimiento (pendientes de saldar)
        for debt in session.exec(
            select(Debt).where(Debt.settled == False)  # noqa: E712
        ).all():
            if not debt.due_date or not (today <= debt.due_date <= limit):
                continue
            key = f"debt:{debt.id}:{debt.due_date.isoformat()}"
            if _already_sent(session, key):
                continue
            left = (debt.due_date - today).days
            remaining = _debt_remaining(debt.id, debt.amount, session)
            label = (debt.description or "").strip() or "Deuda"
            body = f"{label} — {debt.due_date:%d/%m/%Y} · quedan {remaining:.2f}"
            targets = sorted({
                mid for mid in (debt.lender_id, debt.debtor_id, debt.created_by)
                if mid is not None
            })
            if not targets:
                targets = everyone
            push_utils.notify(
                targets,
                f"Deuda: vence {_when_text(left)}",
                body,
                area="reminders",
            )
            _mark(session, key)
            sent += 1

        # botiquín: caducidad dentro de la ventana configurada
        for item in session.exec(select(FirstAidItem)).all():
            if not item.expires_at or not (today <= item.expires_at <= limit):
                continue
            key = f"firstaid:{item.id}:{item.expires_at.isoformat()}"
            if _already_sent(session, key):
                continue
            left = (item.expires_at - today).days
            body = f"{item.name} — {item.expires_at:%d/%m/%Y}"
            if item.location:
                body = f"{body} · {item.location}"
            push_utils.notify(
                everyone,
                f"Botiquín: caduca {_when_text(left)}",
                body,
                area="reminders",
            )
            _mark(session, key)
            sent += 1

        # despensa: caducidad de productos
        for item in session.exec(select(PantryItem)).all():
            if not item.expires or not (today <= item.expires <= limit):
                continue
            key = f"pantry:{item.id}:{item.expires.isoformat()}"
            if _already_sent(session, key):
                continue
            left = (item.expires - today).days
            body = f"{item.name} — {item.expires:%d/%m/%Y}"
            if item.location:
                body = f"{body} · {item.location}"
            if item.quantity:
                body = f"{body} ({item.quantity})"
            push_utils.notify(
                everyone,
                f"Despensa: caduca {_when_text(left)}",
                body,
                area="reminders",
            )
            _mark(session, key)
            sent += 1

        # citas: avisar el dia antes y el mismo dia
        for appt in session.exec(
            select(Appointment).where(Appointment.status.in_(["scheduled", "rescheduled"]))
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
            recipients = (
                [appt.created_by] if appt.private else [appt.member_id]
            )
            push_utils.notify(
                recipients, f"Cita médica {_when_text(left)}", body, area="reminders"
            )
            _mark(session, key)
            sent += 1

        # lista de la compra parada (si sigue con pendientes)
        sent += _check_idle_shopping(session, today)

    return {"sent": sent, "days_ahead": days}


def pending_reminders(member_id: int | None = None) -> list[dict]:
    """Lo que se avisaria ahora (para mostrarlo en Ajustes)."""
    today = date.today()
    out: list[dict] = []
    with next(get_session()) as session:
        days = _days_ahead(session)
        limit = today + timedelta(days=days)
        for row in _home_expiries(session, today, limit):
            out.append({
                "kind": "hogar",
                "title": row["title"],
                "detail": row["verb"],
                "day": row["day"].isoformat(),
                "days_left": (row["day"] - today).days,
            })
        for item in session.exec(select(MaintenanceItem)).all():
            due = _maintenance_due(item)
            if due and today <= due <= limit:
                out.append({
                    "kind": "mantenimiento",
                    "title": item.title,
                    "detail": item.provider or "",
                    "day": due.isoformat(),
                    "days_left": (due - today).days,
                })
        for debt in session.exec(
            select(Debt).where(Debt.settled == False)  # noqa: E712
        ).all():
            if debt.due_date and today <= debt.due_date <= limit:
                out.append({
                    "kind": "deuda",
                    "title": (debt.description or "").strip() or "Deuda",
                    "detail": "",
                    "day": debt.due_date.isoformat(),
                    "days_left": (debt.due_date - today).days,
                })
        for item in session.exec(select(FirstAidItem)).all():
            if item.expires_at and today <= item.expires_at <= limit:
                out.append({
                    "kind": "botiquín",
                    "title": item.name,
                    "day": item.expires_at.isoformat(),
                    "days_left": (item.expires_at - today).days,
                })
        for item in session.exec(select(PantryItem)).all():
            if item.expires and today <= item.expires <= limit:
                out.append({
                    "kind": "despensa",
                    "title": item.name,
                    "day": item.expires.isoformat(),
                    "days_left": (item.expires - today).days,
                })
        for appt in session.exec(
            select(Appointment).where(Appointment.status.in_(["scheduled", "rescheduled"]))
        ).all():
            if (
                appt.private
                and member_id is not None
                and appt.created_by != member_id
            ):
                continue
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
