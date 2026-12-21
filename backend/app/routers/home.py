"""Home registry: vehicles, assets, subscriptions, policies and pets.

Per-category detail: photos, loans, last service, warranty auto-end,
subscription auto-renewal and child records (vehicle services/fines/payments,
pet vaccinations and follow-ups).
"""
import calendar
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.database import DATA_DIR
from app.media import media_url
from app.deps import CurrentMember, SessionDep
from app.models import HomeItem, HomeRecord, Member, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/home", tags=["home"])

HOME_DIR = DATA_DIR / "media" / "home"
HOME_DIR.mkdir(parents=True, exist_ok=True)

CATEGORIES = {
    "vehiculo": {"label": "Vehículos", "icon": "car", "expires": "vence el seguro"},
    "electrodomestico": {"label": "Inventario", "icon": "plug", "expires": "fin de garantía"},
    "mueble": {"label": "Inventario", "icon": "house", "expires": None},
    "suscripcion": {"label": "Suscripciones", "icon": "credit-card", "expires": "próxima renovación"},
    "poliza": {"label": "Pólizas", "icon": "shield", "expires": "vence la póliza"},
    "mascota": {"label": "Mascotas", "icon": "paw-print", "expires": None},
}

RECORD_KINDS = {
    "vehiculo": {"servicio", "multa", "pago", "seguro", "otro"},
    "mascota": {"vacuna", "seguimiento", "desparasitación", "visita", "otro"},
}


def add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


class HomeInput(BaseModel):
    category: str
    title: str
    provider: str = ""
    detail: str = ""
    cost: float | None = None
    day_start: date | None = None
    day_expires: date | None = None
    location: str = ""
    loaned_to: str = ""
    loaned_at: date | None = None
    last_service_at: date | None = None
    last_service_note: str = ""
    warranty_months: int = 0
    cycle: str = ""
    member_id: int | None = None

    @field_validator("category")
    @classmethod
    def valid_category(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError("Categoría inválida")
        return v

    @field_validator("cycle")
    @classmethod
    def valid_cycle(cls, v: str) -> str:
        if v not in ("", "mensual", "trimestral", "anual"):
            raise ValueError("Ciclo inválido")
        return v


def _apply(item: HomeItem, body: HomeInput) -> None:
    item.category = body.category
    item.title = body.title.strip()
    item.provider = body.provider.strip()
    item.detail = body.detail.strip()
    item.cost = body.cost
    item.day_start = body.day_start
    item.day_expires = body.day_expires
    item.location = body.location.strip()
    item.loaned_to = body.loaned_to.strip()
    item.loaned_at = body.loaned_at
    item.last_service_at = body.last_service_at
    item.last_service_note = body.last_service_note.strip()
    item.warranty_months = max(0, body.warranty_months)
    item.cycle = body.cycle
    item.member_id = body.member_id


def _computed(item: HomeItem) -> dict:
    """Auto-calculated dates: subscription renewal end, warranty end."""
    out = {}
    if item.category == "suscripcion" and item.day_start and item.cycle:
        months = {"mensual": 1, "trimestral": 3, "anual": 12}.get(item.cycle, 0)
        if months:
            out["cycle_end"] = add_months(item.day_start, months).isoformat()
    if item.category == "poliza" and item.day_start and item.warranty_months:
        out["warranty_end"] = add_months(item.day_start, item.warranty_months).isoformat()
    return out


def _records(item_id: int, session: SessionDep) -> list[dict]:
    rows = session.exec(
        select(HomeRecord)
        .where(HomeRecord.home_item_id == item_id)
        .order_by(HomeRecord.day.desc().nullslast(), HomeRecord.id.desc())
    ).all()
    return [
        {
            "id": r.id,
            "kind": r.kind,
            "title": r.title,
            "day": r.day.isoformat() if r.day else None,
            "amount": r.amount,
            "notes": r.notes,
        }
        for r in rows
    ]


def _serialize(item: HomeItem, session: SessionDep, with_records: bool = True) -> dict:
    member = session.get(Member, item.member_id) if item.member_id else None
    cat = CATEGORIES[item.category]
    expires_soon = None
    expired = None
    if item.day_expires:
        days = (item.day_expires - date.today()).days
        expired = days < 0
        expires_soon = 0 <= days <= 30
    out = {
        "id": item.id,
        "category": item.category,
        "category_label": cat["label"],
        "icon": cat["icon"],
        "title": item.title,
        "provider": item.provider,
        "detail": item.detail,
        "cost": item.cost,
        "day_start": item.day_start.isoformat() if item.day_start else None,
        "day_expires": item.day_expires.isoformat() if item.day_expires else None,
        "image": f"/api/media/home/{item.image}" if item.image else "",
        "location": item.location,
        "loaned_to": item.loaned_to,
        "loaned_at": item.loaned_at.isoformat() if item.loaned_at else None,
        "last_service_at": item.last_service_at.isoformat() if item.last_service_at else None,
        "last_service_note": item.last_service_note,
        "warranty_months": item.warranty_months,
        "cycle": item.cycle,
        "expires_soon": expires_soon,
        "expired": expired,
        "member_id": item.member_id,
        "member_name": full_name(member) if member else None,
        "member_color": member.color if member else None,
    }
    out.update(_computed(item))
    if with_records:
        out["records"] = _records(item.id, session)
    return out


@router.get("")
def list_items(
    session: SessionDep, _: CurrentMember, category: str | None = None
) -> list[dict]:
    q = select(HomeItem)
    if category:
        q = q.where(HomeItem.category == category)
    rows = session.exec(q).all()
    out = [_serialize(i, session) for i in rows]
    # expiring first, then by category/title
    out.sort(key=lambda x: (x["day_expires"] or "9999-12-31", x["category"], x["title"].lower()))
    return out


@router.post("")
async def create_item(body: HomeInput, session: SessionDep, member: CurrentMember) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    item = HomeItem(created_by=member.id)
    _apply(item, body)
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("home.created", data)
    push_utils.notify_all_except(member.id, "🏠 Registro del hogar", item.title, area="casa")
    return data


@router.patch("/{item_id}")
async def update_item(item_id: int, body: HomeInput, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(HomeItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    _apply(item, body)
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("home.updated", data)
    return data


@router.post("/{item_id}/photo")
async def upload_photo(
    item_id: int, session: SessionDep, member: CurrentMember, file: UploadFile = File(...)
) -> dict:
    item = session.get(HomeItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    try:
        from PIL import Image

        with Image.open(file.file) as img:
            img = img.convert("RGB")
            # center-cropped square, like the profile photos
            w, h = img.size
            side = min(w, h)
            img = img.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
            img.thumbnail((640, 640))
            filename = f"home_{item_id}_{uuid.uuid4().hex[:8]}.jpg"
            img.save(HOME_DIR / filename, "JPEG", quality=85)
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    if item.image and item.image != filename:
        (HOME_DIR / item.image).unlink(missing_ok=True)
    item.image = filename
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("home.updated", data)
    return data


class RecordInput(BaseModel):
    kind: str
    title: str
    day: date | None = None
    amount: float | None = None
    notes: str = ""


@router.post("/{item_id}/records")
async def add_record(
    item_id: int, body: RecordInput, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(HomeItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    allowed = RECORD_KINDS.get(item.category, {"otro"})
    if body.kind not in allowed:
        raise HTTPException(status_code=422, detail="Tipo de registro inválido")
    rec = HomeRecord(
        home_item_id=item_id,
        kind=body.kind,
        title=body.title.strip(),
        day=body.day,
        amount=body.amount,
        notes=body.notes.strip(),
        created_by=member.id,
    )
    session.add(rec)
    # vehicle: a service updates the last-service fields automatically
    if item.category == "vehiculo" and body.kind == "servicio":
        item.last_service_at = body.day or date.today()
        if body.notes.strip():
            item.last_service_note = body.notes.strip()
        session.add(item)
    session.add(rec)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("home.updated", data)
    return data


@router.delete("/records/{record_id}")
async def delete_record(record_id: int, session: SessionDep, _: CurrentMember) -> dict:
    rec = session.get(HomeRecord, record_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    session.delete(rec)
    session.commit()
    item = session.get(HomeItem, rec.home_item_id)
    if item:
        data = _serialize(item, session)
        await manager.broadcast("home.updated", data)
    return {"ok": True}


@router.delete("/{item_id}")
async def delete_item(item_id: int, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(HomeItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    for rec in session.exec(select(HomeRecord).where(HomeRecord.home_item_id == item_id)).all():
        session.delete(rec)
    if item.image:
        (HOME_DIR / item.image).unlink(missing_ok=True)
    session.delete(item)
    session.commit()
    await manager.broadcast("home.deleted", {"id": item_id})
    return {"ok": True}
