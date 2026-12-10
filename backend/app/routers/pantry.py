from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import PantryItem
from app.ws import manager

router = APIRouter(prefix="/api/pantry", tags=["pantry"])

LOCATIONS = ("Despensa", "Nevera", "Congelador")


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


def _serialize(item: PantryItem) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "location": item.location,
        "quantity": item.quantity,
        "expires": item.expires.isoformat() if item.expires else None,
    }


@router.get("")
def list_pantry(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(PantryItem).order_by(PantryItem.location, PantryItem.name)).all()
    return [_serialize(i) for i in rows]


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
    session.delete(item)
    session.commit()
    await manager.broadcast("pantry.deleted", {"id": item_id})
    return {"ok": True}
