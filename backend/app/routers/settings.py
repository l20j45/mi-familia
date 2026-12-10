from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Setting
from app.ws import manager

router = APIRouter(prefix="/api/settings", tags=["settings"])

CURRENCIES = ["$", "€", "£", "¥", "R$", "₡", "₲", "S/", "$U"]


def get_or_create(session: SessionDep) -> Setting:
    setting = session.exec(select(Setting)).first()
    if setting is None:
        setting = Setting(id=1)
        session.add(setting)
        session.commit()
        session.refresh(setting)
    return setting


class SettingsPatch(BaseModel):
    family_name: str | None = None
    currency: str | None = None
    theme: str | None = None  # "dark" | "light"


def _serialize(s: Setting) -> dict:
    return {
        "family_name": s.family_name,
        "currency": s.currency,
        "theme": s.theme,
    }


@router.get("")
def read_settings(session: SessionDep, _: CurrentMember) -> dict:
    return _serialize(get_or_create(session))


@router.patch("")
async def update_settings(
    body: SettingsPatch, session: SessionDep, admin: CurrentMember
) -> dict:
    if not admin.is_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede cambiar los ajustes")
    setting = get_or_create(session)
    if body.family_name is not None and body.family_name.strip():
        setting.family_name = body.family_name.strip()
    if body.currency is not None:
        setting.currency = body.currency.strip() or "$"
    if body.theme is not None:
        if body.theme not in ("dark", "light"):
            raise HTTPException(status_code=422, detail="Tema inválido")
        setting.theme = body.theme
    session.add(setting)
    session.commit()
    session.refresh(setting)
    data = _serialize(setting)
    await manager.broadcast("settings.updated", data)
    return data
