"""Mapa familiar: última ubicación compartida por cada miembro."""
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Member, MemberLocation, full_name, utcnow
from app.routers.push import notify_all_except
from app.ws import manager

router = APIRouter(prefix="/api/map", tags=["map"])


class LocationInput(BaseModel):
    lat: float
    lng: float
    label: str = ""
    notify: bool = True

    @field_validator("lat")
    @classmethod
    def valid_lat(cls, v: float) -> float:
        if not -90 <= v <= 90:
            raise ValueError("Latitud inválida")
        return v

    @field_validator("lng")
    @classmethod
    def valid_lng(cls, v: float) -> float:
        if not -180 <= v <= 180:
            raise ValueError("Longitud inválida")
        return v


def _serialize(loc: MemberLocation, session: SessionDep) -> dict:
    member = session.get(Member, loc.member_id)
    now = utcnow()
    updated = loc.updated_at
    # SQLite devuelve datetimes sin zona: igualar antes de restar
    if now.tzinfo is not None and updated.tzinfo is None:
        now = now.replace(tzinfo=None)
    if updated.tzinfo is not None and now.tzinfo is None:
        updated = updated.replace(tzinfo=None)
    minutes = max(0, int((now - updated).total_seconds() // 60))
    return {
        "member_id": loc.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "lat": loc.lat,
        "lng": loc.lng,
        "label": loc.label,
        "updated_at": loc.updated_at.isoformat(),
        "minutes_ago": minutes,
    }


@router.get("")
def list_locations(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(MemberLocation)).all()
    out = [_serialize(l, session) for l in rows]
    out.sort(key=lambda x: x["updated_at"], reverse=True)
    return out


@router.post("/me")
async def share_location(
    body: LocationInput, session: SessionDep, member: CurrentMember
) -> dict:
    loc = session.exec(
        select(MemberLocation).where(MemberLocation.member_id == member.id)
    ).first()
    if loc is None:
        loc = MemberLocation(
            member_id=member.id, lat=body.lat, lng=body.lng, label=body.label.strip()
        )
    else:
        loc.lat = body.lat
        loc.lng = body.lng
        loc.label = body.label.strip()
        loc.updated_at = datetime.utcnow()
    session.add(loc)
    session.commit()
    session.refresh(loc)
    data = _serialize(loc, session)
    await manager.broadcast("map.updated", data)
    if body.notify:
        text = f"{full_name(member)} compartió su ubicación"
        if data["label"]:
            text += f": {data['label']}"
        notify_all_except(
            member.id, "Ubicación compartida", f"{text}.", area="map"
        )
    return data


@router.delete("/me")
async def stop_sharing(session: SessionDep, member: CurrentMember) -> dict:
    loc = session.exec(
        select(MemberLocation).where(MemberLocation.member_id == member.id)
    ).first()
    if loc is None:
        raise HTTPException(status_code=404, detail="No compartes ubicación")
    session.delete(loc)
    session.commit()
    await manager.broadcast("map.updated", {"member_id": member.id, "deleted": True})
    return {"ok": True}
