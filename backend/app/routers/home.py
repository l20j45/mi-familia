"""Home registry: vehicles, assets, subscriptions, policies and pets."""
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import HomeItem, Member, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/home", tags=["home"])

CATEGORIES = {
    "vehiculo": {"label": "Vehículos", "icon": "🚗", "expires": "vence el seguro"},
    "electrodomestico": {"label": "Inventario", "icon": "🔌", "expires": "fin de garantía"},
    "mueble": {"label": "Inventario", "icon": "🛋️", "expires": None},
    "suscripcion": {"label": "Suscripciones", "icon": "💳", "expires": "próxima renovación"},
    "poliza": {"label": "Pólizas", "icon": "🛡️", "expires": "vence la póliza"},
    "mascota": {"label": "Mascotas", "icon": "🐾", "expires": None},
}


class HomeInput(BaseModel):
    category: str
    title: str
    provider: str = ""
    detail: str = ""
    cost: float | None = None
    day_start: date | None = None
    day_expires: date | None = None
    member_id: int | None = None

    @field_validator("category")
    @classmethod
    def valid_category(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError("Categoría inválida")
        return v


def _serialize(item: HomeItem, session: SessionDep) -> dict:
    member = session.get(Member, item.member_id) if item.member_id else None
    cat = CATEGORIES[item.category]
    expires_soon = None
    expired = None
    if item.day_expires:
        days = (item.day_expires - date.today()).days
        expired = days < 0
        expires_soon = 0 <= days <= 30
    return {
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
        "expires_soon": expires_soon,
        "expired": expired,
        "member_id": item.member_id,
        "member_name": full_name(member) if member else None,
        "member_color": member.color if member else None,
    }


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
    item = HomeItem(
        category=body.category,
        title=body.title.strip(),
        provider=body.provider.strip(),
        detail=body.detail.strip(),
        cost=body.cost,
        day_start=body.day_start,
        day_expires=body.day_expires,
        member_id=body.member_id,
        created_by=member.id,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("home.created", data)
    push_utils.notify_all_except(member.id, "🏠 Registro del hogar", item.title)
    return data


@router.patch("/{item_id}")
async def update_item(item_id: int, body: HomeInput, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(HomeItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    item.category = body.category
    item.title = body.title.strip()
    item.provider = body.provider.strip()
    item.detail = body.detail.strip()
    item.cost = body.cost
    item.day_start = body.day_start
    item.day_expires = body.day_expires
    item.member_id = body.member_id
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item, session)
    await manager.broadcast("home.updated", data)
    return data


@router.delete("/{item_id}")
async def delete_item(item_id: int, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(HomeItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    session.delete(item)
    session.commit()
    await manager.broadcast("home.deleted", {"id": item_id})
    return {"ok": True}
