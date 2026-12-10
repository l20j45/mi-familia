from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Member, Message, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/chat", tags=["chat"])

MAX_MESSAGE_LEN = 2000


class MessageInput(BaseModel):
    text: str


def _serialize(msg: Message, session: SessionDep) -> dict:
    member = session.get(Member, msg.member_id)
    avatar = (getattr(member, "avatar", "") or "") if member else ""
    return {
        "id": msg.id,
        "text": msg.text,
        "member_id": msg.member_id,
        "member_name": full_name(member) if member else "?",
        "member_avatar": f"/api/media/{avatar}" if avatar else "",
        "member_color": member.color if member else "#64748b",
        "created_at": msg.created_at.isoformat(),
    }


@router.get("")
def recent_messages(session: SessionDep, _: CurrentMember, limit: int = 100) -> list[dict]:
    rows = session.exec(
        select(Message).order_by(Message.id.desc()).limit(min(limit, 500))
    ).all()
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
    msg = Message(text=text, member_id=member.id)
    session.add(msg)
    session.commit()
    session.refresh(msg)
    data = _serialize(msg, session)
    await manager.broadcast("message.created", data)
    push_utils.notify_all_except(
        member.id, "💬 Nuevo mensaje", f"{member.name}: {text[:80]}"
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
