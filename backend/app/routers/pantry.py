import io
import uuid
from datetime import date

from fastapi import APIRouter, File, HTTPException, UploadFile
from PIL import Image
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.database import DATA_DIR
from app.deps import CurrentMember, SessionDep
from app.models import Member, PantryConsumption, PantryItem, full_name, utcnow
from app.ws import manager

router = APIRouter(prefix="/api/pantry", tags=["pantry"])

LOCATIONS = ("Despensa", "Nevera", "Congelador")

PANTRY_MEDIA_DIR = DATA_DIR / "media" / "pantry"
PANTRY_MEDIA_DIR.mkdir(parents=True, exist_ok=True)


class PantryInput(BaseModel):
    name: str
    location: str = "Despensa"
    quantity: str = ""
    expires: date | None = None

    @field_validator("location")
    @classmethod
    def valid_location(cls, v: str) -> str:
        if v not in LOCATIONS:
            raise ValueError("Ubicación inválida")
        return v


class ConsumeInput(BaseModel):
    member_id: int | None = None


def _image_url(filename: str) -> str:
    return f"/api/media/pantry/{filename}" if filename else ""


def _serialize(item: PantryItem) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "location": item.location,
        "quantity": item.quantity,
        "expires": item.expires.isoformat() if item.expires else None,
        "image": _image_url(item.image),
    }


def _serialize_consumption(record: PantryConsumption, session) -> dict:
    member = session.get(Member, record.member_id)
    return {
        "id": record.id,
        "name": record.name,
        "location": record.location,
        "quantity": record.quantity,
        "image": _image_url(record.image),
        "member_id": record.member_id,
        "member_name": full_name(member) if member else "",
        "member_color": member.color if member else None,
        "member_avatar": (
            f"/api/media/{member.avatar}" if member and member.avatar else ""
        ),
        "consumed_at": record.consumed_at.isoformat() if record.consumed_at else None,
    }


def _remove_file(filename: str) -> None:
    if not filename:
        return
    (PANTRY_MEDIA_DIR / filename).unlink(missing_ok=True)


@router.get("")
def list_pantry(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(PantryItem).order_by(PantryItem.location, PantryItem.name)).all()
    return [_serialize(i) for i in rows]


@router.get("/history")
def list_history(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(
        select(PantryConsumption).order_by(
            PantryConsumption.consumed_at.desc(), PantryConsumption.id.desc()
        )
    ).all()
    return [_serialize_consumption(r, session) for r in rows]


@router.delete("/history/{record_id}")
async def delete_history(
    record_id: int, session: SessionDep, _: CurrentMember
) -> dict:
    record = session.get(PantryConsumption, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    filename = record.image
    session.delete(record)
    session.commit()
    _remove_file(filename)
    await manager.broadcast("pantry.history", {"id": record_id, "deleted": True})
    return {"ok": True}


@router.post("")
async def create_item(
    body: PantryInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.name.strip():
        raise HTTPException(status_code=422, detail="El nombre es obligatorio")
    item = PantryItem(
        name=body.name.strip(),
        location=body.location,
        quantity=body.quantity.strip(),
        expires=body.expires,
        member_id=member.id,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item)
    await manager.broadcast("pantry.created", data)
    return data


@router.post("/{item_id}/photo")
async def upload_photo(
    item_id: int,
    session: SessionDep,
    _: CurrentMember,
    file: UploadFile = File(...),
) -> dict:
    item = session.get(PantryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    try:
        raw = await file.read()
        with Image.open(io.BytesIO(raw)) as img:
            img = img.convert("RGB")
            img.thumbnail((900, 900))
            filename = f"pantry_{item_id}_{uuid.uuid4().hex[:8]}.jpg"
            img.save(PANTRY_MEDIA_DIR / filename, "JPEG", quality=85)
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    old = item.image
    if old and old != filename:
        _remove_file(old)
    item.image = filename
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item)
    await manager.broadcast("pantry.updated", data)
    return data


@router.post("/{item_id}/consume")
async def consume_item(
    item_id: int, body: ConsumeInput, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(PantryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if body.member_id is None:
        who = member.id
    else:
        target = session.get(Member, body.member_id)
        if target is None:
            raise HTTPException(status_code=404, detail="Miembro no encontrado")
        who = target.id
    record = PantryConsumption(
        name=item.name,
        location=item.location,
        quantity=item.quantity,
        image=item.image,
        member_id=who,
        consumed_at=utcnow(),
    )
    session.add(record)
    session.delete(item)
    session.commit()
    session.refresh(record)
    await manager.broadcast("pantry.deleted", {"id": item_id})
    data = _serialize_consumption(record, session)
    await manager.broadcast("pantry.consumed", data)
    return data


@router.patch("/{item_id}")
async def update_item(
    item_id: int, body: PantryInput, session: SessionDep, _: CurrentMember
) -> dict:
    item = session.get(PantryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    item.name = body.name.strip()
    item.location = body.location
    item.quantity = body.quantity.strip()
    item.expires = body.expires
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item)
    await manager.broadcast("pantry.updated", data)
    return data


@router.delete("/{item_id}")
async def delete_item(item_id: int, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(PantryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    filename = item.image
    session.delete(item)
    session.commit()
    _remove_file(filename)
    await manager.broadcast("pantry.deleted", {"id": item_id})
    return {"ok": True}
