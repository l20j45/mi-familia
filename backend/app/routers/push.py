import json
import logging
import os
import threading
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import select

from app.database import DATA_DIR, get_session
from app.deps import CurrentMember, SessionDep
from app.models import FcmToken, NotifyMute, PushSubscription
from app.security import decode_token
from app.ws import manager

router = APIRouter(prefix="/api/push", tags=["push"])
logger = logging.getLogger("app.push")

VAPID_FILE = DATA_DIR / "vapid.json"
_VAPID: dict | None = None
_CONTACT = "mailto:familywall-selfhosted@example.com"


def _load_vapid() -> dict:
    """Generate (once) and persist VAPID keys for Web Push."""
    global _VAPID
    if _VAPID:
        return _VAPID
    if VAPID_FILE.exists():
        _VAPID = json.loads(VAPID_FILE.read_text())
        return _VAPID
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    import base64

    key = ec.generate_private_key(ec.SECP256R1())
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    raw_public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    public_b64 = base64.urlsafe_b64encode(raw_public).decode().rstrip("=")
    _VAPID = {"private_key": private_pem, "public_key": public_b64}
    VAPID_FILE.write_text(json.dumps(_VAPID))
    return _VAPID


# ---------------------------------------------------------------------------
# Firebase Cloud Messaging (HTTP v1) sin SDK pesado: JWT RS256 + httpx
# ---------------------------------------------------------------------------

_FCM_CREDENTIALS: dict | None = None
_FCM_CREDENTIALS_LOADED = False
_FCM_ACCESS_TOKEN: str | None = None
_FCM_ACCESS_EXPIRES = 0.0


def _fcm_path_from_env() -> Path | None:
    raw = (os.environ.get("FIREBASE_SERVICE_ACCOUNT") or "").strip()
    if not raw:
        return None
    return Path(raw)


def _reset_fcm_cache() -> None:
    global _FCM_CREDENTIALS, _FCM_CREDENTIALS_LOADED, _FCM_ACCESS_TOKEN, _FCM_ACCESS_EXPIRES
    _FCM_CREDENTIALS = None
    _FCM_CREDENTIALS_LOADED = False
    _FCM_ACCESS_TOKEN = None
    _FCM_ACCESS_EXPIRES = 0.0


def _load_fcm_credentials() -> dict | None:
    """Lee la cuenta de servicio de Firebase (env JSON/ruta o data/firebase-service-account.json)."""
    global _FCM_CREDENTIALS, _FCM_CREDENTIALS_LOADED
    if _FCM_CREDENTIALS_LOADED:
        return _FCM_CREDENTIALS
    _FCM_CREDENTIALS_LOADED = True
    raw_env = (os.environ.get("FIREBASE_SERVICE_ACCOUNT") or "").strip()
    data: dict | None = None
    try:
        if raw_env and raw_env.startswith("{"):
            data = json.loads(raw_env)
        else:
            candidates: list[Path] = []
            if raw_env:
                candidates.append(Path(raw_env))
            candidates.append(DATA_DIR / "firebase-service-account.json")
            for path in candidates:
                if path.exists() and path.is_file():
                    data = json.loads(path.read_text())
                    break
    except Exception:
        data = None
    if not data or not data.get("client_email") or not data.get("private_key") or not data.get("project_id"):
        _FCM_CREDENTIALS = None
    else:
        _FCM_CREDENTIALS = data
    return _FCM_CREDENTIALS


def fcm_configured() -> bool:
    return _load_fcm_credentials() is not None


def _b64url(raw: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _fcm_access_token(creds: dict) -> str | None:
    global _FCM_ACCESS_TOKEN, _FCM_ACCESS_EXPIRES
    now = time.time()
    if _FCM_ACCESS_TOKEN and now < _FCM_ACCESS_EXPIRES - 60:
        return _FCM_ACCESS_TOKEN
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        key = serialization.load_pem_private_key(creds["private_key"].encode(), password=None)
        header = {"alg": "RS256", "typ": "JWT"}
        claims = {
            "iss": creds["client_email"],
            "scope": "https://www.googleapis.com/auth/firebase.messaging",
            "aud": creds.get("token_uri", "https://oauth2.googleapis.com/token"),
            "iat": int(now),
            "exp": int(now) + 3600,
        }
        signing_input = (
            _b64url(json.dumps(header, separators=(",", ":")).encode())
            + "."
            + _b64url(json.dumps(claims, separators=(",", ":")).encode())
        )
        signature = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
        assertion = signing_input + "." + _b64url(signature)
        res = httpx.post(
            creds.get("token_uri", "https://oauth2.googleapis.com/token"),
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
            timeout=8.0,
        )
        if res.status_code != 200:
            return None
        body = res.json()
        token = body.get("access_token")
        if not token:
            return None
        _FCM_ACCESS_TOKEN = token
        _FCM_ACCESS_EXPIRES = now + float(body.get("expires_in") or 3600)
        return token
    except Exception:
        return None


def _send_fcm(
    member_ids: list[int], title: str, body: str, area: str = "", route: str = "dashboard"
) -> bool:
    """Envía la notificación a los dispositivos Android registrados por FCM."""
    creds = _load_fcm_credentials()
    if not creds:
        return False
    with next(get_session()) as session:
        token_rows = session.exec(
            select(FcmToken).where(FcmToken.member_id.in_(member_ids))  # type: ignore[attr-defined]
        ).all()
        tokens = [row.token for row in token_rows]
        if not tokens:
            return True
    access = _fcm_access_token(creds)
    if not access:
        logger.warning("FCM: no se pudo obtener el token de acceso de Google")
        return False
    project_id = creds.get("project_id")
    endpoint = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    headers = {"Authorization": f"Bearer {access}"}
    dead: list[str] = []
    sent = 0
    for token in tokens:
        payload = {
            "message": {
                "token": token,
                "data": {
                    "title": str(title),
                    "body": str(body),
                    "area": str(area),
                    "route": str(route),
                },
                "android": {"priority": "HIGH"},
            }
        }
        try:
            res = httpx.post(endpoint, headers=headers, json=payload, timeout=8.0)
            if res.status_code == 200:
                sent += 1
                continue
            text = res.text or ""
            if res.status_code == 404 or "UNREGISTERED" in text or "registration-token-not-registered" in text:
                dead.append(token)
            else:
                logger.warning(
                    "FCM rechazó un envío (%s) area=%s: %s",
                    res.status_code,
                    area,
                    text[:300],
                )
        except Exception as exc:
            logger.warning("FCM error de red area=%s: %s", area, type(exc).__name__)
            continue
    if sent:
        logger.info("FCM enviados %s/%s (area=%s route=%s)", sent, len(tokens), area, route)
    if dead:
        with next(get_session()) as session:
            for row in session.exec(select(FcmToken).where(FcmToken.token.in_(dead))).all():  # type: ignore[attr-defined]
                session.delete(row)
            session.commit()
    return True


# Tipos de aviso: clave → (nombre en Ajustes, pantalla de la app a la que lleva)
AREAS: dict[str, tuple[str, str]] = {
    "chat": ("Mensajes del chat", "chat"),
    "lists": ("Listas", "lists"),
    "budget": ("Gastos", "budget"),
    "calendar": ("Eventos del calendario", "calendar"),
    "gallery": ("Fotos", "gallery"),
    "casa": ("Registro del hogar", "casa"),
    "salud": ("Citas médicas", "salud"),
    "reminders": ("Vencimientos y recordatorios", "dashboard"),
    "map": ("Ubicación compartida", "map"),
    "activity": ("Comentarios en el muro", "dashboard"),
    "points": ("Puntos, cupones y retos", "points"),
}
PRESENCE_TTL = 60  # segundos sin latido → ya no cuenta como "viendo la pantalla"
_PRESENCE: dict[int, tuple[str, float]] = {}


def _suppressed(member_id: int, area: str | None) -> bool:
    """El miembro está mirando ahora mismo esa pantalla: el cambio ya se ve en vivo."""
    if not area:
        return False
    entry = _PRESENCE.get(member_id)
    return bool(entry and entry[0] == area and time.time() - entry[1] < PRESENCE_TTL)


def _muted_members(member_ids: list[int], area: str) -> set[int]:
    with next(get_session()) as session:
        rows = session.exec(
            select(NotifyMute.member_id).where(
                NotifyMute.area == area,
                NotifyMute.member_id.in_(member_ids),  # type: ignore[attr-defined]
            )
        ).all()
    return set(rows)


def _send_webpush(
    member_ids: list[int], title: str, body: str, route: str = "dashboard"
) -> None:
    vapid = _load_vapid()
    url = "/" if route in ("", "dashboard") else f"/#{route}"
    with next(get_session()) as session:
        subs = session.exec(select(PushSubscription)).all()
        for sub in subs:
            if sub.member_id not in member_ids:
                continue
            try:
                from pywebpush import webpush

                webpush(
                    subscription_info={
                        "endpoint": sub.endpoint,
                        "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                    },
                    data=json.dumps({
                        "title": title, "body": body, "url": url, "route": route
                    }),
                    vapid_private_key=vapid["private_key"],
                    vapid_claims={"sub": _CONTACT},
                )
            except Exception as exc:  # dead subscription or offline
                code = getattr(exc, "response", None)
                status = getattr(code, "status_code", None)
                if status in (404, 410):
                    session.delete(sub)
                    session.commit()
                else:
                    logger.warning("WebPush falló (status %s): %s", status, type(exc).__name__)


def _deliver(member_ids: list[int], title: str, body: str, area: str, route: str) -> None:
    """Envío real (lento): corre en segundo plano para no bloquear la petición."""
    try:
        _send_webpush(member_ids, title, body, route)
    except Exception:
        logger.exception("Error enviando WebPush area=%s", area)
    manager.notify_members(member_ids, title, body, {"area": area, "route": route})
    try:
        _send_fcm(member_ids, title, body, area, route)
    except Exception:
        logger.exception("Error enviando FCM area=%s", area)


def notify(
    member_ids: list[int],
    title: str,
    body: str,
    area: str | None = None,
    bypass_presence: bool = False,
) -> None:
    """Avisa a los miembros indicados, respetando sus silencios y la pantalla que ven."""
    ids = list(dict.fromkeys(int(i) for i in member_ids if i is not None))
    if not ids:
        return
    if not bypass_presence:
        ids = [i for i in ids if not _suppressed(i, area)]
    if area:
        muted = _muted_members(ids, area)
        ids = [i for i in ids if i not in muted]
    if not ids:
        logger.info("Aviso omitido (area=%s): todos silenciados o viendo la pantalla", area)
        return
    route = AREAS[area][1] if area in AREAS else "dashboard"
    logger.info("Aviso area=%s route=%s miembros=%s", area, route, ids)
    threading.Thread(
        target=_deliver, args=(ids, title, body, area or "", route), daemon=True
    ).start()


def notify_all_except(
    except_member_id: int,
    title: str,
    body: str,
    area: str | None = None,
    bypass_presence: bool = False,
) -> None:
    with next(get_session()) as session:
        from app.models import Member

        ids = [m.id for m in session.exec(select(Member)).all()]
    notify(
        [i for i in ids if i != except_member_id],
        title,
        body,
        area,
        bypass_presence=bypass_presence,
    )


class SubscribeInput(BaseModel):
    endpoint: str
    keys: dict


@router.get("/public-key")
def public_key(_: CurrentMember) -> dict:
    return {"public_key": _load_vapid()["public_key"]}


@router.post("/subscribe")
def subscribe(body: SubscribeInput, session: SessionDep, member: CurrentMember) -> dict:
    existing = session.exec(
        select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)
    ).first()
    if existing:
        existing.p256dh = body.keys.get("p256dh", existing.p256dh)
        existing.auth = body.keys.get("auth", existing.auth)
        existing.member_id = member.id
    else:
        existing = PushSubscription(
            endpoint=body.endpoint,
            p256dh=body.keys.get("p256dh", ""),
            auth=body.keys.get("auth", ""),
            member_id=member.id,
        )
    session.add(existing)
    session.commit()
    return {"ok": True}


@router.delete("/subscribe")
def unsubscribe(session: SessionDep, _: CurrentMember, endpoint: str = Query(...)) -> dict:
    sub = session.exec(
        select(PushSubscription).where(PushSubscription.endpoint == endpoint)
    ).first()
    if sub:
        session.delete(sub)
        session.commit()
    return {"ok": True}


class FcmTokenInput(BaseModel):
    token: str


@router.get("/status")
def push_status(_: CurrentMember) -> dict:
    return {"fcm_configured": fcm_configured()}


@router.post("/fcm/register")
def register_fcm(
    body: FcmTokenInput, session: SessionDep, member: CurrentMember
) -> dict:
    token = (body.token or "").strip()
    if len(token) < 20 or len(token) > 4096:
        raise HTTPException(status_code=422, detail="Token de Firebase inválido")
    existing = session.exec(
        select(FcmToken).where(FcmToken.token == token)
    ).first()
    if existing:
        existing.member_id = member.id
        session.add(existing)
    else:
        session.add(FcmToken(token=token, member_id=member.id))
    session.commit()
    return {"ok": True, "fcm_configured": fcm_configured()}


@router.delete("/fcm/register")
def unregister_fcm(
    session: SessionDep, member: CurrentMember, token: str = Query(...)
) -> dict:
    row = session.exec(
        select(FcmToken).where(
            FcmToken.token == token, FcmToken.member_id == member.id
        )
    ).first()
    if row:
        session.delete(row)
        session.commit()
    return {"ok": True}


class PresenceInput(BaseModel):
    area: str = ""


class NotifyPrefInput(BaseModel):
    area: str
    enabled: bool


@router.post("/presence")
def set_presence(body: PresenceInput, member: CurrentMember) -> dict:
    area = (body.area or "").strip()
    if area and area not in AREAS:
        raise HTTPException(status_code=422, detail="Pantalla desconocida")
    _PRESENCE[member.id] = (area, time.time())
    return {"ok": True}


def _prefs_payload(session, member_id: int) -> dict:
    muted = set(
        session.exec(select(NotifyMute.area).where(NotifyMute.member_id == member_id)).all()
    )
    return {
        "areas": [
            {"key": key, "label": label, "enabled": key not in muted}
            for key, (label, _route) in AREAS.items()
        ]
    }


@router.get("/prefs")
def get_prefs(session: SessionDep, member: CurrentMember) -> dict:
    return _prefs_payload(session, member.id)


@router.put("/prefs")
def set_prefs(body: NotifyPrefInput, session: SessionDep, member: CurrentMember) -> dict:
    if body.area not in AREAS:
        raise HTTPException(status_code=422, detail="Tipo de aviso desconocido")
    rows = session.exec(
        select(NotifyMute).where(
            NotifyMute.member_id == member.id, NotifyMute.area == body.area
        )
    ).all()
    if body.enabled:
        for row in rows:
            session.delete(row)
    elif not rows:
        session.add(NotifyMute(member_id=member.id, area=body.area))
    session.commit()
    return _prefs_payload(session, member.id)


def require_token(token: str) -> int | None:
    return decode_token(token)
