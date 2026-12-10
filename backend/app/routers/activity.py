from fastapi import APIRouter
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Event, Expense, Member, Message, Photo, full_name

router = APIRouter(prefix="/api/activity", tags=["activity"])


def _member(session: SessionDep, member_id: int) -> Member | None:
    return session.get(Member, member_id) if member_id else None


def _member_fields(session: SessionDep, member_id: int) -> dict:
    member = _member(session, member_id)
    avatar = (getattr(member, "avatar", "") or "") if member else ""
    return {
        "member_name": full_name(member) if member else "?",
        "member_avatar": f"/api/media/{avatar}" if avatar else "",
        "member_color": member.color if member else "#64748b",
    }


@router.get("")
def activity_feed(session: SessionDep, _: CurrentMember, limit: int = 50) -> list[dict]:
    """Unified chronological wall: messages, photos, events and expenses."""
    items: list[dict] = []
    limit = min(limit, 200)

    for m in session.exec(select(Message).order_by(Message.id.desc()).limit(limit)).all():
        items.append({
            "type": "message",
            "id": f"msg-{m.id}",
            "text": m.text,
            "member_id": m.member_id,
            **_member_fields(session, m.member_id),
            "created_at": m.created_at.isoformat(),
        })

    for p in session.exec(select(Photo).order_by(Photo.id.desc()).limit(limit)).all():
        ext = p.filename.rsplit(".", 1)[-1].lower()
        items.append({
            "type": "photo",
            "id": f"photo-{p.id}",
            "url": f"/api/media/{p.filename}",
            "thumb": (f"/api/media/{p.thumb}" if p.thumb else f"/api/media/{p.filename}"),
            "is_video": ext in ("mp4", "webm", "mov", "m4v"),
            "caption": p.caption,
            "member_id": p.member_id,
            **_member_fields(session, p.member_id),
            "created_at": p.created_at.isoformat(),
        })

    for e in session.exec(select(Event).order_by(Event.id.desc()).limit(limit)).all():
        member = _member(session, e.member_id)
        items.append({
            "type": "event",
            "id": f"event-{e.id}",
            "title": e.title,
            "start": e.start_at.isoformat(),
            "member_name": full_name(member) if member else "Toda la familia",
            "member_color": member.color if member else "#475569",
            "created_at": e.created_at.isoformat(),
        })

    for x in session.exec(select(Expense).order_by(Expense.id.desc()).limit(limit)).all():
        member = _member(session, x.member_id)
        items.append({
            "type": "expense",
            "id": f"expense-{x.id}",
            "title": x.title,
            "amount": x.amount,
            "category": x.category,
            "member_name": full_name(member) if member else None,
            "member_color": member.color if member else "#94a3b8",
            "created_at": x.created_at.isoformat(),
        })

    items.sort(key=lambda x: x["created_at"], reverse=True)
    return items[:limit]
