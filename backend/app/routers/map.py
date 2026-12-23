"""Mapa familiar: última ubicación compartida por cada miembro."""
import os
from datetime import datetime

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.media import media_url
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


# Vacío = desactivar geocodificación (pruebas o instalación sin salida a internet)
GEOCODE_URL = os.environ.get("GEOCODE_URL", "https://nominatim.openstreetmap.org/reverse")
GEOCODE_UA = "MiFamilia/1.7 (self-hosted family organizer)"
_GEO_CACHE: dict[tuple[float, float], str] = {}


def _short_place(data: dict) -> str:
    """Nombre legible y corto del sitio: calle y número, barrio y localidad."""
    addr = data.get("address") or {}
    road = (
        addr.get("road")
        or addr.get("pedestrian")
        or addr.get("footway")
        or addr.get("cycleway")
        or addr.get("path")
        or ""
    )
    number = addr.get("house_number") or ""
    main = f"{road} {number}".strip() if road else (data.get("name") or addr.get("amenity") or "")
    parts: list[str] = []
    candidates = (
        main,
        addr.get("suburb") or addr.get("neighbourhood") or "",
        addr.get("city") or addr.get("town") or addr.get("village") or addr.get("municipality") or "",
    )
    for part in candidates:
        part = str(part).strip()
        if part and part.lower() not in {p.lower() for p in parts}:
            parts.append(part)
    if parts:
        return ", ".join(parts)[:120]
    return str(data.get("display_name") or "").strip()[:120]


async def _reverse_geocode(lat: float, lng: float) -> str:
    """Nombre del sitio para unas coordenadas (Nominatim, con caché en memoria).

    Si no hay red o el servicio falla devuelve "" y se conserva solo la etiqueta.
    """
    if not GEOCODE_URL:
        return ""
    key = (round(lat, 3), round(lng, 3))
    if key in _GEO_CACHE:
        return _GEO_CACHE[key]
    try:
        async with httpx.AsyncClient(
            timeout=3.0,
            headers={"User-Agent": GEOCODE_UA, "Accept-Language": "es"},
        ) as client:
            resp = await client.get(
                GEOCODE_URL,
                params={
                    "format": "jsonv2",
                    "lat": lat,
                    "lon": lng,
                    "zoom": 18,
                    "addressdetails": 1,
                },
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        return ""
    place = _short_place(data if isinstance(data, dict) else {})
    if len(_GEO_CACHE) >= 500:
        _GEO_CACHE.clear()
    _GEO_CACHE[key] = place
    return place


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
    avatar = (getattr(member, "avatar", "") or "") if member else ""
    return {
        "member_id": loc.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "member_avatar": media_url(avatar),
        "lat": loc.lat,
        "lng": loc.lng,
        "label": loc.label,
        "place": loc.place,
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
    place = await _reverse_geocode(body.lat, body.lng)
    loc = session.exec(
        select(MemberLocation).where(MemberLocation.member_id == member.id)
    ).first()
    if loc is None:
        loc = MemberLocation(
            member_id=member.id,
            lat=body.lat,
            lng=body.lng,
            label=body.label.strip(),
            place=place,
        )
    else:
        loc.lat = body.lat
        loc.lng = body.lng
        loc.label = body.label.strip()
        loc.place = place
        loc.updated_at = datetime.utcnow()
    session.add(loc)
    session.commit()
    session.refresh(loc)
    data = _serialize(loc, session)
    await manager.broadcast("map.updated", data)
    if body.notify:
        text = f"{full_name(member)} compartió su ubicación"
        where = data["label"] or data["place"]
        if where:
            text += f": {where}"
        notify_all_except(
            member.id,
            "Ubicación compartida",
            f"{text}.",
            area="map",
            bypass_presence=True,  # siempre avisar, aunque el otro esté mirando el mapa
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
