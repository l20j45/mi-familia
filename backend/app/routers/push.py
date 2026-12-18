import json

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import select

from app.database import DATA_DIR, get_session
from app.deps import CurrentMember, SessionDep
from app.models import PushSubscription
from app.security import decode_token
from app.ws import manager

router = APIRouter(prefix="/api/push", tags=["push"])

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


def notify(member_ids: list[int], title: str, body: str) -> None:
    """Best-effort Web Push to the given members' devices."""
    if not member_ids:
        return
    vapid = _load_vapid()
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
                    data=json.dumps({"title": title, "body": body, "url": "/"}),
                    vapid_private_key=vapid["private_key"],
                    vapid_claims={"sub": _CONTACT},
                )
            except Exception as exc:  # dead subscription or offline
                code = getattr(exc, "response", None)
                status = getattr(code, "status_code", None)
                if status in (404, 410):
                    session.delete(sub)
                    session.commit()
    # Aviso para la app Android nativa (conexión WebSocket en primer plano)
    manager.notify_members(member_ids, title, body)


def notify_all_except(except_member_id: int, title: str, body: str) -> None:
    with next(get_session()) as session:
        from app.models import Member

        ids = [m.id for m in session.exec(select(Member)).all()]
    notify([i for i in ids if i != except_member_id], title, body)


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


def require_token(token: str) -> int | None:
    return decode_token(token)
