from typing import Annotated
import time

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.media import media_url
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


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


class PasswordReset(BaseModel):
    new_password: str


# --- límite de intentos de login (en memoria, por IP + usuario) ---
_LOGIN_WINDOW = 15 * 60  # segundos
_LOGIN_MAX = 5
_login_attempts: dict[str, list[float]] = {}


def _rate_key(request: Request, username: str) -> str:
    ip = request.client.host if request.client else "?"
    return f"{ip}:{username.lower().strip()}"


def _check_login_rate(key: str) -> None:
    now = time.monotonic()
    recent = [t for t in _login_attempts.get(key, []) if now - t < _LOGIN_WINDOW]
    _login_attempts[key] = recent
    if len(recent) >= _LOGIN_MAX:
        retry = max(1, int(_LOGIN_WINDOW - (now - recent[0])) + 1)
        raise HTTPException(
            status_code=429,
            detail=f"Demasiados intentos. Espera {max(1, retry // 60)} min.",
            headers={"Retry-After": str(retry)},
        )


def _register_failure(key: str) -> None:
    _login_attempts.setdefault(key, []).append(time.monotonic())


def _validate_password(password: str) -> None:
    if len(password) < 8:
        raise HTTPException(
            status_code=422, detail="La contraseña debe tener al menos 8 caracteres"
        )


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
        avatar=media_url(avatar),
    )


@router.post("/register", response_model=TokenResponse)
def register(body: RegisterInput, session: SessionDep) -> TokenResponse:
    """Without members: creates the admin account (family bootstrap). Otherwise
    self-registration only if the admin enabled it in settings (regular member)."""
    _validate_password(body.password)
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
                detail="El registro está cerrado. El administrador puede abrirlo en Familia → Inscripciones.",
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
    request: Request,
    session: SessionDep,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> TokenResponse:
    key = _rate_key(request, form.username)
    _check_login_rate(key)
    member = session.exec(
        select(Member).where(Member.username == form.username.lower().strip())
    ).first()
    if member is None or not verify_password(form.password, member.password_hash):
        _register_failure(key)
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    _login_attempts.pop(key, None)
    return TokenResponse(
        access_token=create_token(member.id), token_type="bearer", member=to_public(member)
    )


@router.get("/me", response_model=MemberPublic)
def me(member: CurrentMember) -> MemberPublic:
    return to_public(member)


@router.post("/password")
def change_password(
    body: PasswordChange, session: SessionDep, member: CurrentMember
) -> dict:
    """Cada miembro cambia su propia contraseña."""
    if not verify_password(body.current_password, member.password_hash):
        raise HTTPException(status_code=403, detail="La contraseña actual no es correcta")
    _validate_password(body.new_password)
    if body.current_password == body.new_password:
        raise HTTPException(status_code=422, detail="La nueva contraseña debe ser distinta")
    member.password_hash = hash_password(body.new_password)
    session.add(member)
    session.commit()
    return {"ok": True}


@router.post("/members/{member_id}/password")
def reset_member_password(
    member_id: int, body: PasswordReset, session: SessionDep, admin: CurrentMember
) -> dict:
    """El administrador resetea la contraseña de un miembro."""
    if not admin.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede resetear contraseñas"
        )
    target = session.get(Member, member_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    _validate_password(body.new_password)
    target.password_hash = hash_password(body.new_password)
    session.add(target)
    session.commit()
    return {"ok": True}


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
async def upload_profile_photo(
    session: SessionDep, member: CurrentMember, file: UploadFile = File(...)
) -> dict:
    """Set the member's profile photo (center-cropped square thumbnail)."""
    import io
    from pathlib import Path

    from fastapi import HTTPException as _HTTPException
    from PIL import Image, ImageOps

    from app.database import DATA_DIR

    ext = Path(file.filename or "").suffix.lower()
    content_type = (file.content_type or "").lower()
    allowed_ext = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif", ".heic", ".heif")
    if (ext not in allowed_ext and content_type not in ("", "application/octet-stream")) and not content_type.startswith("image/"):
        raise _HTTPException(status_code=422, detail="Usa una imagen jpg, png o webp")

    avatars_dir = DATA_DIR / "media"
    avatars_dir.mkdir(parents=True, exist_ok=True)

    raw = file.file.read()
    if len(raw) > 25 * 1024 * 1024:
        raise _HTTPException(status_code=413, detail="Imagen demasiado grande (máx 25 MB)")
    if not raw:
        raise _HTTPException(status_code=422, detail="No se recibió ninguna imagen")

    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)  # respeta la orientación de la cámara
        img = img.convert("RGB")
    except Exception:
        raise _HTTPException(
            status_code=422,
            detail="No se pudo leer la imagen (prueba con una foto en JPG o PNG)",
        )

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
    await manager.broadcast("members.updated", {})
    return to_public(member).model_dump()


@router.delete("/profile/photo", response_model=MemberPublic)
async def delete_profile_photo(session: SessionDep, member: CurrentMember) -> MemberPublic:
    from pathlib import Path

    from app.database import DATA_DIR

    old = getattr(member, "avatar", "") or ""
    if old:
        (DATA_DIR / "media" / old).unlink(missing_ok=True)
    member.avatar = ""
    session.add(member)
    session.commit()
    session.refresh(member)
    await manager.broadcast("members.updated", {})
    return to_public(member)


@router.post("/members", response_model=MemberPublic)
async def create_member(
    body: NewMemberInput, session: SessionDep, admin: CurrentMember
) -> MemberPublic:
    """Admin creates additional family members."""
    if not admin.is_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede añadir miembros")
    _validate_password(body.password)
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
    data = to_public(member)
    await manager.broadcast("members.updated", {})
    return data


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
    from app.models import (
        Event, ListItem, ListItemNote, MealEntry, Message, Photo, TaskList,
    )

    for ev in session.exec(select(Event).where(Event.member_id == member_id)).all():
        ev.member_id = None
        session.add(ev)
    for item in session.exec(select(ListItem).where(ListItem.member_id == member_id)).all():
        item.member_id = None
        session.add(item)
    # Sus listas privadas se van con la cuenta; las compartidas pasan al admin.
    for lst in session.exec(select(TaskList)).all():
        if lst.created_by != member_id:
            continue
        if not lst.private:
            lst.created_by = admin.id
            session.add(lst)
            continue
        for item in session.exec(select(ListItem).where(ListItem.list_id == lst.id)).all():
            for note in session.exec(
                select(ListItemNote).where(ListItemNote.item_id == item.id)
            ).all():
                session.delete(note)
            session.delete(item)
        session.delete(lst)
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
