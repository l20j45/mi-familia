from typing import Annotated
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentJti, CurrentMember, SessionDep
from app.media import media_url
from app.models import AuthSession, Member, full_name, utcnow
from app.security import (
    TOKEN_EXPIRE_MINUTES,
    create_token,
    hash_password,
    verify_password,
)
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
    username: str | None = None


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


def _client_ip(request: Request) -> str:
    """IP real del visitante: la pone Cloudflare y la reenvía nginx."""
    forwarded = request.headers.get("cf-connecting-ip", "").strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "?"


def _rate_key(request: Request, username: str) -> str:
    return f"{_client_ip(request)}:{username.lower().strip()}"


def _user_rate_key(username: str) -> str:
    """Tope más alto por usuario, sin IP: frena la fuerza bruta aunque la IP cambie."""
    return f"user:{username.lower().strip()}"


_LOGIN_USER_MAX = 20


def _check_login_rate(key: str, limit: int = _LOGIN_MAX) -> None:
    now = time.monotonic()
    recent = [t for t in _login_attempts.get(key, []) if now - t < _LOGIN_WINDOW]
    _login_attempts[key] = recent
    if len(recent) >= limit:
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


USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,30}$")


def _validate_username(raw: str) -> str:
    username = (raw or "").lower().strip()
    if not USERNAME_RE.fullmatch(username):
        raise HTTPException(
            status_code=422,
            detail="El usuario debe tener entre 3 y 30 caracteres (letras, números, punto, guion o guion bajo)",
        )
    return username


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _iso(value: datetime | None) -> str:
    aware = _aware(value)
    return aware.isoformat() if aware else ""


def _device_label(request: Request) -> str:
    explicit = (request.headers.get("x-device-name") or "").strip()
    if explicit:
        return explicit[:80]
    ua = (request.headers.get("user-agent") or "")[:300]
    low = ua.lower()
    if "android" in low:
        system = "Android"
    elif "iphone" in low or "ipod" in low:
        system = "iPhone"
    elif "ipad" in low:
        system = "iPad"
    elif "macintosh" in low or "mac os x" in low:
        system = "macOS"
    elif "windows" in low:
        system = "Windows"
    elif "linux" in low:
        system = "Linux"
    else:
        system = "Dispositivo"
    if "edg/" in low:
        browser = "Edge"
    elif "firefox/" in low:
        browser = "Firefox"
    elif "chrome/" in low:
        browser = "Chrome"
    elif "safari/" in low:
        browser = "Safari"
    else:
        browser = "App"
    return f"{browser} / {system}"


def _start_session(session, member: Member, request: Request) -> str:
    jti = secrets.token_urlsafe(24)
    now = utcnow()
    row = AuthSession(
        member_id=member.id,
        jti=jti,
        device=_device_label(request),
        user_agent=(request.headers.get("user-agent") or "")[:300],
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return create_token(member.id, jti=jti)


def _active_sessions(session, member_id: int) -> list[AuthSession]:
    now = datetime.now(timezone.utc)
    rows = session.exec(
        select(AuthSession).where(AuthSession.member_id == member_id)
    ).all()
    return [
        row
        for row in rows
        if row.revoked_at is None
        and row.expires_at is not None
        and _aware(row.expires_at) > now
    ]


def _session_public(row: AuthSession, current_jti: str | None) -> dict:
    return {
        "id": row.id,
        "device": row.device or "Dispositivo",
        "created_at": _iso(row.created_at),
        "last_seen_at": _iso(row.last_seen_at or row.created_at),
        "expires_at": _iso(row.expires_at),
        "current": bool(current_jti and row.jti == current_jti),
    }


def _revoke_sessions(
    session, member_id: int, keep_jti: str | None = None, only_jti: str | None = None
) -> int:
    now = utcnow()
    closed = 0
    for row in _active_sessions(session, member_id):
        if only_jti is not None and row.jti != only_jti:
            continue
        if keep_jti is not None and row.jti == keep_jti:
            continue
        row.revoked_at = now
        session.add(row)
        closed += 1
    if closed:
        session.commit()
    return closed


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
def register(body: RegisterInput, request: Request, session: SessionDep) -> TokenResponse:
    """Without members: creates the admin account (family bootstrap). Otherwise
    self-registration only if the admin enabled it in settings (regular member)."""
    _validate_password(body.password)
    username = _validate_username(body.username)
    existing = session.exec(select(Member)).first()
    if existing is None:
        member = Member(
            name=body.name,
            username=username,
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
    token = _start_session(session, member, request)
    return TokenResponse(access_token=token, token_type="bearer", member=to_public(member))


@router.post("/token", response_model=TokenResponse)
def login(
    request: Request,
    session: SessionDep,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> TokenResponse:
    key = _rate_key(request, form.username)
    user_key = _user_rate_key(form.username)
    _check_login_rate(key)
    _check_login_rate(user_key, _LOGIN_USER_MAX)
    member = session.exec(
        select(Member).where(Member.username == form.username.lower().strip())
    ).first()
    if member is None or not verify_password(form.password, member.password_hash):
        _register_failure(key)
        _register_failure(user_key)
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    _login_attempts.pop(key, None)
    _login_attempts.pop(user_key, None)
    token = _start_session(session, member, request)
    return TokenResponse(access_token=token, token_type="bearer", member=to_public(member))


@router.get("/me", response_model=MemberPublic)
def me(member: CurrentMember) -> MemberPublic:
    return to_public(member)


@router.post("/password")
def change_password(
    body: PasswordChange, session: SessionDep, member: CurrentMember, current_jti: CurrentJti
) -> dict:
    """Cada miembro cambia su propia contraseña y se cierran las demás sesiones."""
    if not verify_password(body.current_password, member.password_hash):
        raise HTTPException(status_code=403, detail="La contraseña actual no es correcta")
    _validate_password(body.new_password)
    if body.current_password == body.new_password:
        raise HTTPException(status_code=422, detail="La nueva contraseña debe ser distinta")
    member.password_hash = hash_password(body.new_password)
    session.add(member)
    session.commit()
    closed = _revoke_sessions(session, member.id, keep_jti=current_jti)
    return {"ok": True, "closed_sessions": closed}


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
    _revoke_sessions(session, target.id)
    return {"ok": True}


@router.patch("/profile", response_model=MemberPublic)
async def update_profile(
    body: ProfilePatch, session: SessionDep, member: CurrentMember
) -> MemberPublic:
    """Cada miembro edita su nombre, apellidos y nombre de usuario."""
    if body.name is not None and body.name.strip():
        member.name = body.name.strip()
    if body.last_name is not None:
        member.last_name = body.last_name.strip()
    if body.username is not None:
        username = _validate_username(body.username)
        if username != member.username:
            taken = session.exec(
                select(Member).where(Member.username == username, Member.id != member.id)
            ).first()
            if taken is not None:
                raise HTTPException(status_code=409, detail="Ese nombre de usuario ya existe")
            member.username = username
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


@router.get("/sessions")
def list_sessions(
    session: SessionDep, member: CurrentMember, current_jti: CurrentJti
) -> list[dict]:
    rows = _active_sessions(session, member.id)
    rows.sort(
        key=lambda r: (
            r.jti != current_jti,
            -_aware(r.last_seen_at or r.created_at).timestamp(),
        )
    )
    return [_session_public(row, current_jti) for row in rows]


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    row = session.get(AuthSession, session_id)
    if row is None or row.member_id != member.id:
        raise HTTPException(status_code=404, detail="Sesión no encontrada")
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        session.add(row)
        session.commit()
    return {"ok": True}


@router.post("/sessions/close-others")
def close_other_sessions(
    session: SessionDep, member: CurrentMember, current_jti: CurrentJti
) -> dict:
    closed = _revoke_sessions(session, member.id, keep_jti=current_jti)
    return {"closed": closed}


@router.post("/logout")
def logout(
    session: SessionDep, member: CurrentMember, current_jti: CurrentJti
) -> dict:
    _revoke_sessions(session, member.id, only_jti=current_jti)
    return {"ok": True}


@router.post("/members", response_model=MemberPublic)
async def create_member(
    body: NewMemberInput, session: SessionDep, admin: CurrentMember
) -> MemberPublic:
    """Admin creates additional family members."""
    if not admin.is_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede añadir miembros")
    _validate_password(body.password)
    username = _validate_username(body.username)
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

    for row in session.exec(
        select(AuthSession).where(AuthSession.member_id == member_id)
    ).all():
        session.delete(row)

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
