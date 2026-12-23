"""Logros, retos y regalos de puntos (Fase 3 de gamificación)."""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.gamification import (
    ACHIEVEMENTS,
    ACHIEVEMENTS_BY_KEY,
    CHALLENGE_METRICS,
    challenge_window,
    evaluate_gamification,
    member_stats,
    metric_value,
    utcnow,
)
from app.media import media_url
from app.models import (
    AchievementUnlock,
    Challenge,
    ChallengeAward,
    Gift,
    Member,
    full_name,
)
from app.points import add_entry, balance
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(tags=["gamification"])

MAX_TITLE = 120
MAX_DESCRIPTION = 500
MAX_MESSAGE = 200
MAX_TARGET = 100000
MAX_REWARD = 500
MAX_GIFT = 500


class ChallengeInput(BaseModel):
    title: str
    description: str = ""
    metric: str = "tasks"
    target: int = 5
    reward_points: int = 10
    starts_at: date | None = None
    ends_at: date | None = None
    active: bool = True


class ChallengePatch(BaseModel):
    title: str | None = None
    description: str | None = None
    metric: str | None = None
    target: int | None = None
    reward_points: int | None = None
    starts_at: date | None = None
    ends_at: date | None = None
    active: bool | None = None


class GiftInput(BaseModel):
    recipient_id: int
    amount: int
    message: str = ""


def _members(session: SessionDep) -> dict[int, Member]:
    return {m.id: m for m in session.exec(select(Member)).all()}


def _member_brief(member: Member | None) -> dict:
    return {
        "id": member.id if member else None,
        "name": full_name(member) if member else "?",
        "color": member.color if member else "#64748b",
        "avatar": media_url(member.avatar) if member else "",
    }


def _notify(member_ids: list[int], title: str, body: str) -> None:
    ids = [i for i in dict.fromkeys(member_ids) if i]
    if not ids:
        return
    try:
        push_utils.notify(ids, title, body, area="points")
    except Exception:
        pass


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value else ""


def _clean_title(raw: str) -> str:
    title = (raw or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="Escribe un título para el reto")
    if len(title) > MAX_TITLE:
        raise HTTPException(
            status_code=422, detail=f"El título no puede pasar de {MAX_TITLE} caracteres"
        )
    return title


def _clean_description(raw: str | None) -> str:
    text = (raw or "").strip()
    if len(text) > MAX_DESCRIPTION:
        raise HTTPException(
            status_code=422,
            detail=f"La descripción no puede pasar de {MAX_DESCRIPTION} caracteres",
        )
    return text


def _clean_metric(raw: str) -> str:
    metric = (raw or "").strip()
    if metric not in CHALLENGE_METRICS:
        raise HTTPException(status_code=422, detail="Tipo de reto inválido")
    return metric


def _clean_int(raw, lo: int, hi: int, message: str) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=message)
    if value < lo or value > hi:
        raise HTTPException(status_code=422, detail=message)
    return value


def _clean_dates(start: date | None, end: date | None) -> tuple[date, date]:
    today = datetime.now(timezone.utc).date()
    starts = start or today
    ends = end or starts + timedelta(days=13)
    if ends < starts:
        raise HTTPException(
            status_code=422, detail="La fecha de fin no puede ser anterior al inicio"
        )
    if (ends - starts).days > 366:
        raise HTTPException(
            status_code=422, detail="El reto no puede durar más de un año"
        )
    return starts, ends


def _challenge_dict(
    session: SessionDep,
    challenge: Challenge,
    member: Member,
    members: dict[int, Member],
) -> dict:
    today = datetime.now(timezone.utc).date()
    start, end = challenge_window(challenge)
    stats = member_stats(session, member.id, start, end)
    progress = metric_value(stats, challenge.metric)
    awards = session.exec(
        select(ChallengeAward).where(ChallengeAward.challenge_id == challenge.id)
    ).all()
    award = next((a for a in awards if a.member_id == member.id), None)
    completed_members = []
    for award_row in awards:
        who = members.get(award_row.member_id)
        if who:
            completed_members.append(_member_brief(who))
    if challenge.starts_at > today:
        status = "upcoming"
    elif challenge.ends_at < today:
        status = "ended"
    else:
        status = "active"
    if not challenge.active:
        status = "inactive"
    days_left = max(0, (challenge.ends_at - today).days)
    target = int(challenge.target or 0)
    return {
        "id": challenge.id,
        "title": challenge.title,
        "description": challenge.description or "",
        "metric": challenge.metric,
        "metric_label": CHALLENGE_METRICS.get(challenge.metric, challenge.metric),
        "target": target,
        "reward_points": int(challenge.reward_points or 0),
        "starts_at": challenge.starts_at.isoformat(),
        "ends_at": challenge.ends_at.isoformat(),
        "active": bool(challenge.active),
        "status": status,
        "days_left": days_left,
        "progress": progress,
        "progress_capped": min(progress, target),
        "percent": min(100, round((progress / target) * 100)) if target > 0 else 0,
        "completed": award is not None,
        "awarded_at": _iso(award.awarded_at) if award else "",
        "awarded_points": int(award.points or 0) if award else 0,
        "completed_count": len(awards),
        "completed_members": completed_members,
        "created_by": challenge.created_by,
        "created_by_name": full_name(members.get(challenge.created_by))
        if members.get(challenge.created_by)
        else "",
        "created_at": _iso(challenge.created_at),
        "updated_at": _iso(challenge.updated_at),
    }


def _gift_dict(gift: Gift, members: dict[int, Member]) -> dict:
    sender = members.get(gift.sender_id)
    recipient = members.get(gift.recipient_id)
    return {
        "id": gift.id,
        "sender_id": gift.sender_id,
        "sender_name": full_name(sender) if sender else "?",
        "sender_color": sender.color if sender else "#64748b",
        "sender_avatar": media_url(sender.avatar) if sender else "",
        "recipient_id": gift.recipient_id,
        "recipient_name": full_name(recipient) if recipient else "?",
        "recipient_color": recipient.color if recipient else "#64748b",
        "recipient_avatar": media_url(recipient.avatar) if recipient else "",
        "amount": int(gift.amount or 0),
        "message": gift.message or "",
        "created_at": _iso(gift.created_at),
    }


async def evaluate_and_publish(
    session: SessionDep, member_ids: list[int] | None = None
) -> dict:
    """Evalúa retos/logros, confirma lo nuevo y avisa por WS y push."""
    result = evaluate_gamification(session, member_ids)
    if not result["awards"] and not result["unlocks"]:
        return result
    session.commit()
    for award, challenge in result["awards"]:
        session.refresh(award)
        new_balance = balance(session, award.member_id)
        await manager.broadcast(
            "points.updated",
            {
                "member_id": award.member_id,
                "delta": int(award.points or 0),
                "reason": f"Reto: {challenge.title}",
                "balance": new_balance,
            },
        )
        payload = {
            "action": "awarded",
            "id": award.id,
            "challenge_id": challenge.id,
            "member_id": award.member_id,
            "points": int(award.points or 0),
            "awarded_at": _iso(award.awarded_at),
        }
        await manager.broadcast("challenges.updated", payload)
        _notify(
            [award.member_id],
            "Reto superado",
            f"«{challenge.title}» · +{int(award.points or 0)} pts",
        )
    for unlock in result["unlocks"]:
        session.refresh(unlock)
        spec = ACHIEVEMENTS_BY_KEY.get(unlock.key, {})
        title = spec.get("title", unlock.key)
        points = int(unlock.awarded_points or 0)
        new_balance = balance(session, unlock.member_id)
        await manager.broadcast(
            "points.updated",
            {
                "member_id": unlock.member_id,
                "delta": points,
                "reason": f"Logro: {title}",
                "balance": new_balance,
            },
        )
        payload = {
            "action": "unlocked",
            "id": unlock.id,
            "member_id": unlock.member_id,
            "key": unlock.key,
            "title": title,
            "points": points,
            "unlocked_at": _iso(unlock.unlocked_at),
        }
        await manager.broadcast("achievements.updated", payload)
        _notify(
            [unlock.member_id],
            "Logro desbloqueado",
            f"«{title}» · +{points} pts",
        )
    return result


# ---------------------------------------------------------------------------
# Logros
# ---------------------------------------------------------------------------


@router.get("/api/achievements")
async def list_achievements(
    session: SessionDep, member: CurrentMember, member_id: int | None = None
) -> dict:
    target = session.get(Member, member_id) if member_id else member
    if target is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    if target.id != member.id and not member.is_admin:
        target = member
    await evaluate_and_publish(session, [target.id])
    unlocks = session.exec(
        select(AchievementUnlock).where(AchievementUnlock.member_id == target.id)
    ).all()
    by_key = {row.key: row for row in unlocks}
    stats = member_stats(session, target.id)
    rows = []
    for spec in ACHIEVEMENTS:
        row = by_key.get(spec["key"])
        progress = int(stats.get(spec["metric"], 0))
        rows.append({
            "key": spec["key"],
            "title": spec["title"],
            "description": spec["description"],
            "icon": spec["icon"],
            "points": int(spec["points"]),
            "target": int(spec["target"]),
            "metric": spec["metric"],
            "progress": progress,
            "progress_capped": min(progress, int(spec["target"])),
            "percent": min(100, round((progress / int(spec["target"])) * 100))
            if int(spec["target"]) > 0
            else 0,
            "unlocked": row is not None,
            "unlocked_at": _iso(row.unlocked_at) if row else "",
            "awarded_points": int(row.awarded_points or 0) if row else 0,
        })
    all_unlocks = session.exec(select(AchievementUnlock)).all()
    counts: dict[int, int] = {}
    for row in all_unlocks:
        counts[row.member_id] = counts.get(row.member_id, 0) + 1
    members = _members(session)
    return {
        "member": _member_brief(target),
        "achievements": rows,
        "unlocked_count": len(unlocks),
        "total": len(ACHIEVEMENTS),
        "by_member": [
            {
                "member_id": mid,
                "name": full_name(members[mid]) if mid in members else "?",
                "color": members[mid].color if mid in members else "#64748b",
                "unlocked": count,
                "total": len(ACHIEVEMENTS),
            }
            for mid, count in sorted(counts.items())
        ],
    }


# ---------------------------------------------------------------------------
# Retos
# ---------------------------------------------------------------------------


@router.get("/api/challenges")
async def list_challenges(
    session: SessionDep, member: CurrentMember, include_inactive: bool = False
) -> dict:
    await evaluate_and_publish(session)
    query = select(Challenge).order_by(Challenge.active.desc(), Challenge.id.desc())
    if not (member.is_admin and include_inactive):
        query = query.where(Challenge.active == True)  # noqa: E712
    rows = session.exec(query).all()
    members = _members(session)
    return {
        "challenges": [
            _challenge_dict(session, row, member, members) for row in rows
        ],
        "metrics": [
            {"value": key, "label": label} for key, label in CHALLENGE_METRICS.items()
        ],
        "is_admin": bool(member.is_admin),
    }


@router.post("/api/challenges")
async def create_challenge(
    body: ChallengeInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede crear retos"
        )
    title = _clean_title(body.title)
    description = _clean_description(body.description)
    metric = _clean_metric(body.metric)
    target = _clean_int(body.target, 1, MAX_TARGET, "La meta debe ser mayor que 0")
    reward = _clean_int(
        body.reward_points, 1, MAX_REWARD, f"La recompensa debe estar entre 1 y {MAX_REWARD} puntos"
    )
    starts, ends = _clean_dates(body.starts_at, body.ends_at)
    challenge = Challenge(
        title=title,
        description=description,
        metric=metric,
        target=target,
        reward_points=reward,
        starts_at=starts,
        ends_at=ends,
        active=bool(body.active),
        created_by=member.id,
        updated_at=utcnow(),
    )
    session.add(challenge)
    session.commit()
    session.refresh(challenge)
    await evaluate_and_publish(session)
    session.refresh(challenge)
    data = _challenge_dict(session, challenge, member, _members(session))
    await manager.broadcast("challenges.updated", {"action": "created", "challenge": data})
    return data


@router.patch("/api/challenges/{challenge_id}")
async def update_challenge(
    challenge_id: int,
    body: ChallengePatch,
    session: SessionDep,
    member: CurrentMember,
) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede editar retos"
        )
    challenge = session.get(Challenge, challenge_id)
    if challenge is None:
        raise HTTPException(status_code=404, detail="Reto no encontrado")
    if body.title is not None:
        challenge.title = _clean_title(body.title)
    if body.description is not None:
        challenge.description = _clean_description(body.description)
    if body.metric is not None:
        challenge.metric = _clean_metric(body.metric)
    if body.target is not None:
        challenge.target = _clean_int(body.target, 1, MAX_TARGET, "La meta debe ser mayor que 0")
    if body.reward_points is not None:
        challenge.reward_points = _clean_int(
            body.reward_points, 1, MAX_REWARD, f"La recompensa debe estar entre 1 y {MAX_REWARD} puntos"
        )
    if body.starts_at is not None or body.ends_at is not None:
        starts, ends = _clean_dates(
            body.starts_at if body.starts_at is not None else challenge.starts_at,
            body.ends_at if body.ends_at is not None else challenge.ends_at,
        )
        challenge.starts_at = starts
        challenge.ends_at = ends
    if body.active is not None:
        challenge.active = bool(body.active)
    challenge.updated_at = utcnow()
    session.add(challenge)
    session.commit()
    session.refresh(challenge)
    await evaluate_and_publish(session)
    session.refresh(challenge)
    data = _challenge_dict(session, challenge, member, _members(session))
    await manager.broadcast("challenges.updated", {"action": "updated", "challenge": data})
    return data


@router.delete("/api/challenges/{challenge_id}")
async def deactivate_challenge(
    challenge_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede desactivar retos"
        )
    challenge = session.get(Challenge, challenge_id)
    if challenge is None:
        raise HTTPException(status_code=404, detail="Reto no encontrado")
    challenge.active = False
    challenge.updated_at = utcnow()
    session.add(challenge)
    session.commit()
    session.refresh(challenge)
    data = _challenge_dict(session, challenge, member, _members(session))
    await manager.broadcast(
        "challenges.updated", {"action": "deactivated", "id": challenge.id, "challenge": data}
    )
    return data


# ---------------------------------------------------------------------------
# Regalos de puntos
# ---------------------------------------------------------------------------


@router.get("/api/gifts")
def list_gifts(session: SessionDep, member: CurrentMember) -> dict:
    members = _members(session)
    sent = session.exec(
        select(Gift)
        .where(Gift.sender_id == member.id)
        .order_by(Gift.id.desc())
        .limit(50)
    ).all()
    received = session.exec(
        select(Gift)
        .where(Gift.recipient_id == member.id)
        .order_by(Gift.id.desc())
        .limit(50)
    ).all()
    return {
        "sent": [_gift_dict(g, members) for g in sent],
        "received": [_gift_dict(g, members) for g in received],
        "balance": balance(session, member.id),
    }


@router.post("/api/gifts")
async def send_gift(
    body: GiftInput, session: SessionDep, member: CurrentMember
) -> dict:
    recipient = session.get(Member, body.recipient_id)
    if recipient is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    if recipient.id == member.id:
        raise HTTPException(status_code=422, detail="Elige a otra persona para regalar")
    amount = _clean_int(
        body.amount, 1, MAX_GIFT, f"El regalo debe estar entre 1 y {MAX_GIFT} puntos"
    )
    message = (body.message or "").strip()
    if len(message) > MAX_MESSAGE:
        raise HTTPException(
            status_code=422,
            detail=f"El mensaje no puede pasar de {MAX_MESSAGE} caracteres",
        )
    if balance(session, member.id) < amount:
        raise HTTPException(status_code=422, detail="No tienes puntos suficientes")
    gift = Gift(
        sender_id=member.id,
        recipient_id=recipient.id,
        amount=amount,
        message=message,
    )
    session.add(gift)
    session.flush()
    sender_name = full_name(member)
    recipient_name = full_name(recipient)
    add_entry(
        session,
        member_id=member.id,
        delta=-amount,
        reason=f"Regalo a {recipient_name}",
        kind="gift_sent",
        ref_type="gift",
        ref_id=gift.id,
        created_by=member.id,
    )
    add_entry(
        session,
        member_id=recipient.id,
        delta=amount,
        reason=f"Regalo de {sender_name}",
        kind="gift_received",
        ref_type="gift",
        ref_id=gift.id,
        created_by=member.id,
    )
    session.commit()
    session.refresh(gift)
    members = _members(session)
    data = _gift_dict(gift, members)
    for target_id, delta, reason in (
        (member.id, -amount, f"Regalo a {recipient_name}"),
        (recipient.id, amount, f"Regalo de {sender_name}"),
    ):
        await manager.broadcast(
            "points.updated",
            {
                "member_id": target_id,
                "delta": delta,
                "reason": reason,
                "balance": balance(session, target_id),
            },
        )
    await manager.broadcast("gifts.updated", {"action": "sent", "gift": data})
    detail = f"{sender_name} te regaló {amount} pts" + (f" · {message}" if message else "")
    _notify([recipient.id], "Te regalaron puntos", detail)
    await evaluate_and_publish(session, [member.id, recipient.id])
    return {**data, "balance": balance(session, member.id)}
