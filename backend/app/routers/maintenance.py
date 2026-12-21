"""Recurring home/car maintenance with history, costs, provider and photos."""
import uuid
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.database import DATA_DIR
from app.media import media_url
from app.deps import CurrentMember, SessionDep
from app.models import MaintenanceItem, MaintenanceLog, Member, full_name
from app.ws import manager

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])

MAINT_DIR = DATA_DIR / "media" / "maintenance"
MAINT_DIR.mkdir(parents=True, exist_ok=True)

CATEGORIES = {
    "casa": {"label": "Casa", "icon": "house"},
    "coche": {"label": "Coche", "icon": "car"},
    "jardin": {"label": "Jardín", "icon": "sprout"},
    "clima": {"label": "Clima", "icon": "snowflake"},
    "otro": {"label": "Otro", "icon": "wrench"},
}


class MaintenanceInput(BaseModel):
    title: str
    category: str = "casa"
    interval_days: int = 30
    last_done: date | None = None
    notes: str = ""
    provider: str = ""
    cost: float | None = None
    member_id: int | None = None

    @field_validator("category")
    @classmethod
    def valid_category(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError("Categoría inválida")
        return v


class DoneInput(BaseModel):
    day: date | None = None
    cost: float | None = None
    notes: str = ""


def _logs(item_id: int, session: SessionDep) -> list[dict]:
    rows = session.exec(
        select(MaintenanceLog)
        .where(MaintenanceLog.item_id == item_id)
        .order_by(MaintenanceLog.day.desc(), MaintenanceLog.id.desc())
    ).all()
    return [
        {"id": l.id, "day": l.day.isoformat(), "cost": l.cost, "notes": l.notes}
        for l in rows
    ]


def _serialize(item: MaintenanceItem, session: SessionDep) -> dict:
    cat = CATEGORIES.get(item.category, CATEGORIES["otro"])
    next_due = None
    days_left = None
    overdue = soon = False
    if item.last_done:
        due = item.last_done + timedelta(days=item.interval_days)
        next_due = due.isoformat()
        days_left = (due - date.today()).days
        overdue = days_left < 0
        soon = 0 <= days_left <= 7
    logs = _logs(item.id, session)
    member = session.get(Member, item.member_id) if item.member_id else None
    return {
        "id": item.id,
        "title": item.title,
        "category": item.category,
        "category_label": cat["label"],
        "icon": cat["icon"],
        "interval_days": item.interval_days,
        "last_done": item.last_done.isoformat() if item.last_done else None,
        "next_due": next_due,
        "days_left": days_left,
        "overdue": overdue,
        "soon": soon,
        "notes": item.notes,
        "provider": item.provider,
        "cost": item.cost,
        "image": f"/api/media/maintenance/{item.image}" if item.image else "",
        "member_id": item.member_id,
        "member_name": full_name(member) if member else None,
        "member_color": member.color if member else None,
        "logs": logs,
        "total_cost": round(sum(l["cost"] or 0 for l in logs), 2),
    }


@router.get("")
def list_items(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(MaintenanceItem).order_by(MaintenanceItem.title)).all()
    out = [_serialize(i, session) for i in rows]
    out.sort(key=lambda x: (x["next_due"] or "9999-12-31", x["title"].lower()))
    return out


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
        category=body.category,
        interval_days=body.interval_days,
        last_done=body.last_done,
        notes=body.notes.strip(),
        provider=body.provider.strip(),
        cost=body.cost,
        member_id=body.member_id,
        created_by=member.id,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    # la fecha inicial cuenta como primera realización del historial
    if body.last_done:
        session.add(
            MaintenanceLog(
                item_id=item.id,
                day=body.last_done,
                cost=body.cost,
                notes="Registro inicial",
                created_by=member.id,
            )
        )
        session.commit()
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
    item.category = body.category
    item.interval_days = body.interval_days
    item.last_done = body.last_done
    item.notes = body.notes.strip()
    item.provider = body.provider.strip()
    item.cost = body.cost
    item.member_id = body.member_id
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("maintenance.updated", data)
    return data


@router.post("/{item_id}/done")
async def mark_done(
    item_id: int,
    session: SessionDep,
    member: CurrentMember,
    body: DoneInput | None = None,
) -> dict:
    """Registra una realización (historial) y actualiza la próxima fecha."""
    item = session.get(MaintenanceItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    done = body or DoneInput()
    day = done.day or date.today()
    log = MaintenanceLog(
        item_id=item_id,
        day=day,
        cost=done.cost,
        notes=done.notes.strip(),
        created_by=member.id,
    )
    session.add(log)
    item.last_done = day
    if done.cost is not None:
        item.cost = done.cost
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("maintenance.updated", data)
    return data


@router.delete("/logs/{log_id}")
async def delete_log(log_id: int, session: SessionDep, _: CurrentMember) -> dict:
    log = session.get(MaintenanceLog, log_id)
    if log is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    item = session.get(MaintenanceItem, log.item_id)
    session.delete(log)
    session.commit()
    if item is not None:
        # la última realización pasa a ser la más reciente que quede
        remaining = session.exec(
            select(MaintenanceLog)
            .where(MaintenanceLog.item_id == item.id)
            .order_by(MaintenanceLog.day.desc(), MaintenanceLog.id.desc())
        ).all()
        item.last_done = remaining[0].day if remaining else None
        session.add(item)
        session.commit()
        session.refresh(item)
        data = _serialize(item, session)
        await manager.broadcast("maintenance.updated", data)
        return data
    return {"ok": True}


@router.post("/{item_id}/photo")
async def upload_photo(
    item_id: int, session: SessionDep, member: CurrentMember, file: UploadFile = File(...)
) -> dict:
    item = session.get(MaintenanceItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    try:
        from PIL import Image

        with Image.open(file.file) as img:
            img = img.convert("RGB")
            img.thumbnail((1200, 1200))
            filename = f"maint_{item_id}_{uuid.uuid4().hex[:8]}.jpg"
            img.save(MAINT_DIR / filename, "JPEG", quality=85)
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    if item.image and item.image != filename:
        (MAINT_DIR / item.image).unlink(missing_ok=True)
    item.image = filename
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
    for log in session.exec(select(MaintenanceLog).where(MaintenanceLog.item_id == item_id)).all():
        session.delete(log)
    if item.image:
        (MAINT_DIR / item.image).unlink(missing_ok=True)
    session.delete(item)
    session.commit()
    await manager.broadcast("maintenance.deleted", {"id": item_id})
    return {"ok": True}
