"""Puntos familiares: resumen semanal/mensual, historial y ajustes del admin."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.media import media_url
from app.models import Member, PointEntry, full_name
from app.points import add_entry, as_utc, balance
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/points", tags=["points"])

MAX_ADJUST = 1000


class AdjustInput(BaseModel):
    member_id: int
    delta: int
    reason: str


def _period_starts(now: datetime) -> tuple[datetime, datetime]:
    """Inicio de la semana (lunes 00:00 UTC) y del mes actual."""
    week_start = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return week_start, month_start


def _totals(entries: list[PointEntry], week_start: datetime, month_start: datetime) -> dict:
    total = week = month = 0
    for e in entries:
        delta = int(e.delta or 0)
        total += delta
        when = as_utc(e.created_at)
        if when >= week_start:
            week += delta
        if when >= month_start:
            month += delta
    return {"total": total, "week": week, "month": month}


def _member_dict(member: Member) -> dict:
    return {
        "member_id": member.id,
        "name": full_name(member),
        "color": member.color,
        "avatar": media_url(member.avatar),
    }


def _entry_dict(entry: PointEntry, members: dict[int, Member]) -> dict:
    creator = members.get(entry.created_by) if entry.created_by else None
    return {
        "id": entry.id,
        "member_id": entry.member_id,
        "delta": int(entry.delta or 0),
        "reason": entry.reason or "",
        "kind": entry.kind or "",
        "ref_type": entry.ref_type or "",
        "ref_id": entry.ref_id,
        "created_by": entry.created_by,
        "created_by_name": full_name(creator) if creator else "",
        "created_at": entry.created_at.isoformat() if entry.created_at else "",
    }


@router.get("/summary")
def points_summary(session: SessionDep, _: CurrentMember) -> dict:
    now = datetime.now(timezone.utc)
    week_start, month_start = _period_starts(now)
    members = session.exec(select(Member).order_by(Member.id)).all()
    entries = session.exec(select(PointEntry)).all()
    by_member: dict[int, list[PointEntry]] = {}
    for entry in entries:
        by_member.setdefault(entry.member_id, []).append(entry)
    rows = []
    family = {"total": 0, "week": 0, "month": 0}
    for member in members:
        totals = _totals(by_member.get(member.id, []), week_start, month_start)
        for key in family:
            family[key] += totals[key]
        rows.append({**_member_dict(member), **totals})
    return {
        "family": family,
        "members": rows,
        "week_start": week_start.isoformat(),
        "month_start": month_start.isoformat(),
    }


@router.get("/history")
def points_history(
    session: SessionDep,
    member: CurrentMember,
    member_id: int | None = None,
    limit: int = 100,
) -> dict:
    target_id = member_id or member.id
    target = session.get(Member, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    limit = max(1, min(int(limit), 500))
    all_entries = session.exec(
        select(PointEntry)
        .where(PointEntry.member_id == target_id)
        .order_by(PointEntry.created_at, PointEntry.id)
    ).all()
    now = datetime.now(timezone.utc)
    week_start, month_start = _period_starts(now)
    totals = _totals(all_entries, week_start, month_start)
    members = {m.id: m for m in session.exec(select(Member)).all()}
    recent = list(reversed(all_entries))[:limit]
    return {
        "member": _member_dict(target),
        "balance": totals["total"],
        "week": totals["week"],
        "month": totals["month"],
        "entries": [_entry_dict(entry, members) for entry in recent],
    }


@router.post("/adjust")
async def adjust_points(
    body: AdjustInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede ajustar puntos"
        )
    target = session.get(Member, body.member_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="Escribe el motivo del ajuste")
    if len(reason) > 300:
        raise HTTPException(status_code=422, detail="El motivo es demasiado largo")
    delta = int(body.delta)
    if delta == 0:
        raise HTTPException(status_code=422, detail="El ajuste no puede ser 0")
    if abs(delta) > MAX_ADJUST:
        raise HTTPException(
            status_code=422, detail=f"El ajuste máximo es de {MAX_ADJUST} puntos"
        )
    if balance(session, target.id) + delta < 0:
        raise HTTPException(status_code=422, detail="El saldo no puede quedar negativo")
    entry = add_entry(
        session,
        member_id=target.id,
        delta=delta,
        reason=reason,
        kind="adjustment",
        created_by=member.id,
    )
    session.commit()
    session.refresh(entry)
    new_balance = balance(session, target.id)
    payload = {"member_id": target.id, "delta": delta, "reason": reason, "balance": new_balance}
    await manager.broadcast("points.updated", payload)
    if target.id != member.id:
        sign = "+" if delta > 0 else ""
        snippet = reason if len(reason) <= 140 else f"{reason[:139]}…"
        try:
            push_utils.notify(
                [target.id],
                "Puntos ajustados",
                f"{full_name(member)}: {sign}{delta} pts · {snippet}",
                area="points",
            )
        except Exception:
            pass
    members = {m.id: m for m in session.exec(select(Member)).all()}
    return {**_entry_dict(entry, members), "balance": new_balance}
