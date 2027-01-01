"""Preferencias personales por miembro (secciones ocultas del menú)."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import HiddenView
from app.ws import manager

router = APIRouter(prefix="/api/prefs", tags=["prefs"])

# Secciones que cada miembro puede ocultar en su menú. Inicio y Ajustes quedan siempre.
VIEW_KEYS = {
    "calendar",
    "schedule",
    "map",
    "lists",
    "board",
    "meals",
    "games",
    "chat",
    "gallery",
    "budget",
    "debts",
    "pantry",
    "casa",
    "maintenance",
    "salud",
    "seguimiento",
    "botiquin",
    "documents",
    "contacts",
    "family",
    "points",
    "kiosk",
    "ayudas",
    "changelog",
}


class ViewPrefInput(BaseModel):
    view: str
    hidden: bool = True


def _payload(session: SessionDep, member_id: int) -> dict:
    rows = session.exec(
        select(HiddenView.view).where(HiddenView.member_id == member_id)
    ).all()
    return {"hidden": sorted({str(v) for v in rows if v in VIEW_KEYS})}


@router.get("/views")
def get_view_prefs(session: SessionDep, member: CurrentMember) -> dict:
    return _payload(session, member.id)


@router.put("/views")
async def set_view_pref(
    body: ViewPrefInput, session: SessionDep, member: CurrentMember
) -> dict:
    view = (body.view or "").strip()
    if view not in VIEW_KEYS:
        raise HTTPException(status_code=422, detail="Sección desconocida")
    rows = session.exec(
        select(HiddenView).where(
            HiddenView.member_id == member.id, HiddenView.view == view
        )
    ).all()
    if body.hidden:
        if not rows:
            session.add(HiddenView(member_id=member.id, view=view))
    else:
        for row in rows:
            session.delete(row)
    session.commit()
    data = _payload(session, member.id)
    await manager.broadcast(
        "views.updated",
        {"view": view, "hidden": bool(body.hidden), "member_id": member.id, "hidden_views": data["hidden"]},
        only_member_id=member.id,
    )
    return data
