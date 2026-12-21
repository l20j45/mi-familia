from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Member, Setting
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
    allow_registration: bool | None = None
    reminder_days: int | None = None
    list_archive_days: int | None = None


def _serialize(s: Setting) -> dict:
    return {
        "family_name": s.family_name,
        "currency": s.currency,
        "theme": s.theme,
        "allow_registration": bool(s.allow_registration),
        "reminder_days": s.reminder_days,
        "list_archive_days": s.list_archive_days,
    }


@router.get("")
def read_settings(session: SessionDep, _: CurrentMember) -> dict:
    return _serialize(get_or_create(session))


@router.get("/public", include_in_schema=False)
def public_settings(session: SessionDep) -> dict:
    """Unauthenticated: the login screen needs to know if self-registration is open."""
    s = get_or_create(session)
    has_members = session.exec(select(Member)).first() is not None
    return {
        "family_name": s.family_name,
        "has_members": has_members,
        "allow_registration": bool(s.allow_registration),
    }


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
    if body.allow_registration is not None:
        setting.allow_registration = body.allow_registration
    if body.reminder_days is not None:
        if not 1 <= body.reminder_days <= 60:
            raise HTTPException(
                status_code=422, detail="La antelación debe estar entre 1 y 60 días"
            )
        setting.reminder_days = body.reminder_days
    if body.list_archive_days is not None:
        if not 1 <= body.list_archive_days <= 365:
            raise HTTPException(
                status_code=422,
                detail="El archivo de listas debe estar entre 1 y 365 días",
            )
        setting.list_archive_days = body.list_archive_days
    session.add(setting)
    session.commit()
    session.refresh(setting)
    data = _serialize(setting)
    await manager.broadcast("settings.updated", data)
    return data
