from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import MaintenanceItem
from app.ws import manager

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])


class MaintenanceInput(BaseModel):
    title: str
    interval_days: int = 30
    last_done: date | None = None
    notes: str = ""


def _serialize(item: MaintenanceItem, session: SessionDep) -> dict:
    next_due = None
    if item.last_done:
        next_due = (item.last_done + timedelta(days=item.interval_days)).isoformat()
    overdue = bool(next_due and next_due < date.today().isoformat())
    soon = bool(next_due and not overdue and next_due <= (date.today() + timedelta(days=7)).isoformat())
    return {
        "id": item.id,
        "title": item.title,
        "interval_days": item.interval_days,
        "last_done": item.last_done.isoformat() if item.last_done else None,
        "next_due": next_due,
        "overdue": overdue,
        "soon": soon,
        "notes": item.notes,
    }


@router.get("")
def list_items(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(MaintenanceItem).order_by(MaintenanceItem.title)).all()
    return [_serialize(i, session) for i in rows]


@router.post("")
async def create_item(
    body: MaintenanceInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if body.interval_days <= 0:
        raise HTTPException(status_code=422, detail="El intervalo debe ser mayor que cero")
    item = MaintenanceItem(
        title=body.title.strip(),
        interval_days=body.interval_days,
        last_done=body.last_done,
        notes=body.notes.strip(),
        created_by=member.id,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("maintenance.created", data)
    return data


@router.patch("/{item_id}")
async def update_item(
    item_id: int, body: MaintenanceInput, session: SessionDep, _: CurrentMember
) -> dict:
    item = session.get(MaintenanceItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    item.title = body.title.strip()
    item.interval_days = body.interval_days
    item.last_done = body.last_done
    item.notes = body.notes.strip()
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("maintenance.updated", data)
    return data


@router.post("/{item_id}/done")
async def mark_done(item_id: int, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(MaintenanceItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    item.last_done = date.today()
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("maintenance.updated", data)
    return data


@router.delete("/{item_id}")
async def delete_item(item_id: int, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(MaintenanceItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    session.delete(item)
    session.commit()
    await manager.broadcast("maintenance.deleted", {"id": item_id})
    return {"ok": True}
