import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt

_DATA_DIR = Path(
    os.environ.get("FAMILYWALL_DATA_DIR", Path(__file__).resolve().parent.parent / "data")
)


def _load_secret() -> str:
    """Stable secret across restarts: env var > persisted file > generated once."""
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    key_file = _DATA_DIR / "secret.key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        return key_file.read_text().strip()
    key = secrets.token_hex(32)
    key_file.write_text(key)
    return key


SECRET_KEY = _load_secret()
ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = 60 * 24 * 30  # 30 days

PBKDF2_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), PBKDF2_ITERATIONS
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), PBKDF2_ITERATIONS
    ).hex()
    return hmac.compare_digest(candidate, digest)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def create_token(member_id: int, jti: str | None = None) -> str:
    payload = {
        "sub": str(member_id),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
    }
    if jti:
        payload["jti"] = jti
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token_payload(token: str) -> dict | None:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


def decode_token(token: str) -> int | None:
    payload = decode_token_payload(token)
    if not payload:
        return None
    try:
        return int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None


def _legacy_jti(token: str) -> str:
    """Identificador estable para tokens emitidos antes de existir jti."""
    return "legacy-" + hashlib.sha256(token.encode()).hexdigest()[:32]


def token_jti(token: str) -> str | None:
    payload = decode_token_payload(token)
    if not payload:
        return None
    jti = payload.get("jti")
    return str(jti) if jti else _legacy_jti(token)


def validate_token(session, token: str, touch: bool = True):
    """Devuelve el Member si el token es válido y su sesión sigue activa."""
    from sqlmodel import select

    from app.models import AuthSession, Member

    payload = decode_token_payload(token)
    if not payload:
        return None
    try:
        member_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None
    raw_jti = payload.get("jti")
    jti = str(raw_jti) if raw_jti else _legacy_jti(token)
    row = session.exec(select(AuthSession).where(AuthSession.jti == jti)).first()
    now = datetime.now(timezone.utc)
    if row is None:
        # Token anterior a las sesiones: se adopta para poder verlo y cerrarlo.
        if raw_jti:
            return None
        exp = payload.get("exp")
        try:
            expires = datetime.fromtimestamp(int(exp), timezone.utc)
        except (TypeError, ValueError, OSError):
            expires = now + timedelta(minutes=TOKEN_EXPIRE_MINUTES)
        row = AuthSession(
            member_id=member_id,
            jti=jti,
            device="Sesión anterior",
            created_at=now,
            last_seen_at=now,
            expires_at=expires,
        )
        session.add(row)
        session.commit()
    if row.member_id != member_id:
        return None
    if row.revoked_at is not None:
        return None
    if _aware(row.expires_at) <= now:
        return None
    if touch and (now - _aware(row.last_seen_at)).total_seconds() > 300:
        row.last_seen_at = now
        session.add(row)
        session.commit()
    return session.get(Member, member_id)
