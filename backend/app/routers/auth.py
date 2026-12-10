from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Member, full_name
from app.security import create_token, hash_password, verify_password
from app.ws import manager

router = APIRouter(prefix="/api/auth", tags=["auth"])

PALETTE = [
    "#e11d48", "#0ea5e9", "#10b981", "#f59e0b",
    "#8b5cf6", "#14b8a6", "#f97316", "#6366f1",
]


class MemberPublic(BaseModel):
    id: int
    name: str
    last_name: str = ""
    username: str
    color: str
    is_admin: bool
    birthday: str | None = None
    avatar: str = ""  # URL of the profile photo, "" = show the initial


class NewMemberInput(BaseModel):
    name: str
    username: str
    password: str


class MemberPatch(BaseModel):
    name: str | None = None
    birthday: str | None = None  # ISO date, "" to clear


class ProfilePatch(BaseModel):
    name: str | None = None
    last_name: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    member: MemberPublic


class RegisterInput(BaseModel):
    name: str
    username: str
    password: str


def to_public(member: Member) -> MemberPublic:
    birthday = getattr(member, "birthday", None)
    avatar = getattr(member, "avatar", "") or ""
    return MemberPublic(
        id=member.id,
        name=member.name,
        last_name=getattr(member, "last_name", "") or "",
        username=member.username,
        color=member.color,
        is_admin=member.is_admin,
        birthday=birthday.isoformat() if birthday else None,
        avatar=f"/api/media/{avatar}" if avatar else "",
    )


@router.post("/register", response_model=TokenResponse)
def register(body: RegisterInput, session: SessionDep) -> TokenResponse:
    """Without members: creates the admin account (family bootstrap). Otherwise
    self-registration only if the admin enabled it in settings (regular member)."""
    existing = session.exec(select(Member)).first()
    if existing is None:
        member = Member(
            name=body.name,
            username=body.username.lower().strip(),
            password_hash=hash_password(body.password),
            color=PALETTE[0],
            is_admin=True,
        )
    else:
        from app.routers.settings import get_or_create

        if not get_or_create(session).allow_registration:
            raise HTTPException(
                status_code=403,
                detail="El registro está cerrado. Pide al administrador que añada miembros.",
            )
        username = body.username.lower().strip()
        if session.exec(select(Member).where(Member.username == username)).first():
            raise HTTPException(status_code=409, detail="Ese nombre de usuario ya existe")
        count = len(session.exec(select(Member)).all())
        member = Member(
            name=body.name,
            username=username,
            password_hash=hash_password(body.password),
            color=PALETTE[count % len(PALETTE)],
            is_admin=False,
        )
    session.add(member)
    session.commit()
    session.refresh(member)
    return TokenResponse(
        access_token=create_token(member.id), token_type="bearer", member=to_public(member)
    )


@router.post("/token", response_model=TokenResponse)
def login(
    session: SessionDep,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> TokenResponse:
    member = session.exec(
        select(Member).where(Member.username == form.username.lower().strip())
    ).first()
    if member is None or not verify_password(form.password, member.password_hash):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    return TokenResponse(
        access_token=create_token(member.id), token_type="bearer", member=to_public(member)
    )


@router.get("/me", response_model=MemberPublic)
def me(member: CurrentMember) -> MemberPublic:
    return to_public(member)


@router.patch("/profile", response_model=MemberPublic)
async def update_profile(
    body: ProfilePatch, session: SessionDep, member: CurrentMember
) -> MemberPublic:
    """Every member edits their own name / last name."""
    if body.name is not None and body.name.strip():
        member.name = body.name.strip()
    if body.last_name is not None:
        member.last_name = body.last_name.strip()
    session.add(member)
    session.commit()
    session.refresh(member)
    data = to_public(member)
    await manager.broadcast("members.updated", {})
    return data


@router.post("/profile/photo")
def upload_profile_photo(
    session: SessionDep, member: CurrentMember, file: UploadFile = File(...)
) -> dict:
    """Set the member's profile photo (center-cropped square thumbnail)."""
    from pathlib import Path

    from fastapi import HTTPException as _HTTPException

    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        raise _HTTPException(status_code=422, detail="Usa una imagen jpg, png o webp")

    from PIL import Image

    from app.database import DATA_DIR

    avatars_dir = DATA_DIR / "media"
    avatars_dir.mkdir(parents=True, exist_ok=True)

    raw = file.file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise _HTTPException(status_code=413, detail="Imagen demasiado grande (máx 10 MB)")
    import io

    try:
        img = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception:
        raise _HTTPException(status_code=422, detail="Imagen inválida")

    # center-crop to square and resize
    w, h = img.size
    side = min(w, h)
    left, top = (w - side) // 2, (h - side) // 2
    img = img.crop((left, top, left + side, top + side)).resize((256, 256), Image.LANCZOS)

    old = getattr(member, "avatar", "") or ""
    filename = f"avatar_{member.id}.jpg"
    img.save(avatars_dir / filename, "JPEG", quality=85)
    member.avatar = filename
    session.add(member)
    session.commit()
    session.refresh(member)
    if old and old != filename:
        (avatars_dir / old).unlink(missing_ok=True)
    return to_public(member).model_dump()


@router.delete("/profile/photo", response_model=MemberPublic)
def delete_profile_photo(session: SessionDep, member: CurrentMember) -> MemberPublic:
    from pathlib import Path

    from app.database import DATA_DIR

    old = getattr(member, "avatar", "") or ""
    if old:
        (DATA_DIR / "media" / old).unlink(missing_ok=True)
    member.avatar = ""
    session.add(member)
    session.commit()
    session.refresh(member)
    return to_public(member)


@router.post("/members", response_model=MemberPublic)
def create_member(
    body: NewMemberInput, session: SessionDep, admin: CurrentMember
) -> MemberPublic:
    """Admin creates additional family members."""
    if not admin.is_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede añadir miembros")
    username = body.username.lower().strip()
    if session.exec(select(Member).where(Member.username == username)).first():
        raise HTTPException(status_code=409, detail="Ese nombre de usuario ya existe")
    count = len(session.exec(select(Member)).all())
    member = Member(
        name=body.name.strip(),
        username=username,
        password_hash=hash_password(body.password),
        color=PALETTE[count % len(PALETTE)],
    )
    session.add(member)
    session.commit()
    session.refresh(member)
    return to_public(member)


@router.get("/members", response_model=list[MemberPublic])
def list_members(session: SessionDep, _: CurrentMember) -> list[MemberPublic]:
    return [to_public(m) for m in session.exec(select(Member)).all()]


@router.patch("/members/{member_id}", response_model=MemberPublic)
async def patch_member(
    member_id: int, body: MemberPatch, session: SessionDep, admin: CurrentMember
) -> MemberPublic:
    """Admin-only: rename a member or set/clear their birthday."""
    if not admin.is_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede editar miembros")
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    if body.name is not None and body.name.strip():
        member.name = body.name.strip()
    if body.birthday is not None:
        from datetime import date as _date

        if body.birthday:
            try:
                member.birthday = _date.fromisoformat(body.birthday)
            except ValueError:
                raise HTTPException(status_code=422, detail="Fecha inválida")
        else:
            member.birthday = None
    session.add(member)
    session.commit()
    session.refresh(member)
    data = to_public(member)
    await manager.broadcast("members.updated", {})
    return data


@router.delete("/members/{member_id}", response_model=MemberPublic)
async def delete_member(
    member_id: int, session: SessionDep, admin: CurrentMember
) -> MemberPublic:
    if not admin.is_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede quitar miembros")
    if member_id == admin.id:
        raise HTTPException(status_code=400, detail="No puedes eliminar tu propia cuenta")
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")

    # Keep their shared content: events become family events, items unassigned.
    from app.models import Event, ListItem, MealEntry, Message, Photo

    for ev in session.exec(select(Event).where(Event.member_id == member_id)).all():
        ev.member_id = None
        session.add(ev)
    for item in session.exec(select(ListItem).where(ListItem.member_id == member_id)).all():
        item.member_id = None
        session.add(item)
    for entry in session.exec(select(MealEntry).where(MealEntry.created_by == member_id)).all():
        entry.created_by = admin.id
        session.add(entry)
    for msg in session.exec(select(Message).where(Message.member_id == member_id)).all():
        session.delete(msg)
    for photo in session.exec(select(Photo).where(Photo.member_id == member_id)).all():
        session.delete(photo)
    session.delete(member)
    session.commit()
    await manager.broadcast("members.updated", {})
    return to_public(member)
