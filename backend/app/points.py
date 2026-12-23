"""Reglas de puntos de la Fase 1: libro de movimientos y saldo calculado."""
from datetime import datetime, timezone

from sqlmodel import select

from app.models import ListItem, PointEntry, TaskList


def as_utc(value: datetime | None) -> datetime:
    """SQLite guarda fechas sin zona: se interpretan siempre como UTC."""
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def balance(session, member_id: int) -> int:
    rows = session.exec(
        select(PointEntry).where(PointEntry.member_id == member_id)
    ).all()
    return sum(int(row.delta or 0) for row in rows)


def add_entry(
    session,
    *,
    member_id: int,
    delta: int,
    reason: str,
    kind: str,
    ref_type: str = "",
    ref_id: int | None = None,
    created_by: int | None = None,
) -> PointEntry:
    entry = PointEntry(
        member_id=member_id,
        delta=int(delta),
        reason=reason,
        kind=kind,
        ref_type=ref_type,
        ref_id=ref_id,
        created_by=created_by,
    )
    session.add(entry)
    session.flush()
    return entry


def award_item_points(
    session,
    item: ListItem,
    parent: TaskList,
    *,
    actor_id: int,
) -> tuple[PointEntry | None, int | None]:
    """Abona los puntos de una tarea completada (una sola vez).

    El responsable asignado recibe los puntos; si no tiene responsable, los
    recibe quien la completó (`done_by`).
    """
    if item.awarded_points and item.awarded_points > 0:
        return None, item.awarded_to
    points = int(item.points or 0)
    if not parent.points_enabled or points <= 0:
        item.awarded_points = 0
        item.awarded_to = None
        return None, None
    target = item.member_id or item.done_by or actor_id
    entry = add_entry(
        session,
        member_id=target,
        delta=points,
        reason=f"Tarea: {item.text}",
        kind="task_done",
        ref_type="list_item",
        ref_id=item.id,
        created_by=actor_id,
    )
    item.awarded_points = points
    item.awarded_to = target
    session.add(item)
    return entry, target


def reverse_item_points(
    session,
    item: ListItem,
    *,
    actor_id: int,
) -> PointEntry | None:
    """Revierte lo abonado al reabrir una tarea, sin dejar saldo negativo."""
    awarded = int(item.awarded_points or 0)
    target = item.awarded_to
    item.awarded_points = 0
    item.awarded_to = None
    session.add(item)
    if awarded <= 0 or not target:
        return None
    available = max(0, balance(session, target))
    deduct = min(awarded, available)
    if deduct <= 0:
        return None
    return add_entry(
        session,
        member_id=target,
        delta=-deduct,
        reason=f"Reapertura: {item.text}",
        kind="task_reopen",
        ref_type="list_item",
        ref_id=item.id,
        created_by=actor_id,
    )
