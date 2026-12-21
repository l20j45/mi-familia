from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.media import media_url
from app.models import Member, Message, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/chat", tags=["chat"])

MAX_MESSAGE_LEN = 2000


class MessageInput(BaseModel):
    text: str
    to_id: int | None = None  # None = chat familiar, otro valor = mensaje directo


def _serialize(msg: Message, session: SessionDep) -> dict:
    member = session.get(Member, msg.member_id)
    avatar = (getattr(member, "avatar", "") or "") if member else ""
    to = session.get(Member, msg.to_id) if msg.to_id else None
    return {
        "id": msg.id,
        "text": msg.text,
        "member_id": msg.member_id,
        "member_name": full_name(member) if member else "?",
        "member_avatar": media_url(avatar),
        "member_color": member.color if member else "#64748b",
        "to_id": msg.to_id,
        "to_name": to.name if to else None,
        "created_at": msg.created_at.isoformat(),
    }


@router.get("")
def recent_messages(
    session: SessionDep, me: CurrentMember, limit: int = 100, to: int | None = None
) -> list[dict]:
    """Sin `to` devuelve el chat familiar; `to=<member_id>` el hilo directo con
    ese miembro (mensajes en ambos sentidos)."""
    stmt = select(Message)
    if to is None:
        stmt = stmt.where(Message.to_id.is_(None))  # type: ignore[union-attr]
    else:
        stmt = stmt.where(
            or_(
                (Message.member_id == me.id) & (Message.to_id == to),
                (Message.member_id == to) & (Message.to_id == me.id),
            )
        )
    rows = session.exec(stmt.order_by(Message.id.desc()).limit(min(limit, 500))).all()
    return [_serialize(m, session) for m in reversed(rows)]


@router.post("")
async def send_message(
    body: MessageInput, session: SessionDep, member: CurrentMember
) -> dict:
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="El mensaje está vacío")
    if len(text) > MAX_MESSAGE_LEN:
        raise HTTPException(status_code=422, detail="Mensaje demasiado largo")
    if body.to_id is not None:
        if body.to_id == member.id:
            raise HTTPException(status_code=422, detail="No puedes escribirte a ti mismo")
        if session.get(Member, body.to_id) is None:
            raise HTTPException(status_code=404, detail="Miembro no encontrado")
    msg = Message(text=text, member_id=member.id, to_id=body.to_id)
    session.add(msg)
    session.commit()
    session.refresh(msg)
    data = _serialize(msg, session)
    await manager.broadcast("message.created", data)
    if body.to_id is not None:
        push_utils.notify([body.to_id], "💬 Mensaje directo", f"{member.name}: {text[:80]}", area="chat")
    else:
        push_utils.notify_all_except(
            member.id, "💬 Nuevo mensaje", f"{member.name}: {text[:80]}", area="chat"
        )
    return data


@router.delete("/{message_id}")
async def delete_message(
    message_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    msg = session.get(Message, message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")
    if msg.member_id != member.id and not member.is_admin:
        raise HTTPException(status_code=403, detail="Solo puedes borrar tus mensajes")
    session.delete(msg)
    session.commit()
    await manager.broadcast("message.deleted", {"id": message_id})
    return {"ok": True}
