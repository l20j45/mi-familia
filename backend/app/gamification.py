"""Fase 3 de gamificación: logros automáticos, retos y regalos de puntos."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlmodel import select

from app.models import (
    AchievementUnlock,
    Challenge,
    ChallengeAward,
    Coupon,
    Gift,
    ListItem,
    Member,
    PointEntry,
)
from app.points import add_entry, as_utc

ACHIEVEMENTS: tuple[dict, ...] = (
    {
        "key": "first_task",
        "title": "Primer paso",
        "description": "Completa tu primera tarea.",
        "metric": "tasks",
        "target": 1,
        "points": 5,
        "icon": "sparkles",
    },
    {
        "key": "tasks_5",
        "title": "Manos a la obra",
        "description": "Completa 5 tareas.",
        "metric": "tasks",
        "target": 5,
        "points": 10,
        "icon": "list-checks",
    },
    {
        "key": "tasks_25",
        "title": "Imparable",
        "description": "Completa 25 tareas.",
        "metric": "tasks",
        "target": 25,
        "points": 25,
        "icon": "flame",
    },
    {
        "key": "tasks_100",
        "title": "Pilar de la casa",
        "description": "Completa 100 tareas.",
        "metric": "tasks",
        "target": 100,
        "points": 60,
        "icon": "trophy",
    },
    {
        "key": "task_days_3",
        "title": "Tres de tres",
        "description": "Completa tareas en 3 días distintos.",
        "metric": "task_days",
        "target": 3,
        "points": 10,
        "icon": "calendar-check",
    },
    {
        "key": "task_days_7",
        "title": "Semana completa",
        "description": "Completa tareas en 7 días distintos.",
        "metric": "task_days",
        "target": 7,
        "points": 25,
        "icon": "calendar-days",
    },
    {
        "key": "points_50",
        "title": "Buen ritmo",
        "description": "Gana 50 puntos con tareas.",
        "metric": "task_points",
        "target": 50,
        "points": 10,
        "icon": "coins",
    },
    {
        "key": "points_250",
        "title": "Ahorro en marcha",
        "description": "Gana 250 puntos con tareas.",
        "metric": "task_points",
        "target": 250,
        "points": 25,
        "icon": "piggy-bank",
    },
    {
        "key": "points_1000",
        "title": "Leyenda familiar",
        "description": "Gana 1000 puntos con tareas.",
        "metric": "task_points",
        "target": 1000,
        "points": 60,
        "icon": "crown",
    },
    {
        "key": "first_coupon",
        "title": "Primer capricho",
        "description": "Disfruta tu primer cupón completado.",
        "metric": "coupons_completed",
        "target": 1,
        "points": 5,
        "icon": "ticket",
    },
    {
        "key": "first_gift",
        "title": "Detalle",
        "description": "Regala puntos a alguien de la familia por primera vez.",
        "metric": "gifts_sent",
        "target": 1,
        "points": 5,
        "icon": "gift",
    },
    {
        "key": "generous_25",
        "title": "Corazón generoso",
        "description": "Regala 25 puntos en total.",
        "metric": "gift_points_sent",
        "target": 25,
        "points": 10,
        "icon": "heart",
    },
    {
        "key": "challenges_3",
        "title": "Reto superado",
        "description": "Supera 3 retos familiares.",
        "metric": "challenges_completed",
        "target": 3,
        "points": 15,
        "icon": "target",
    },
)

ACHIEVEMENTS_BY_KEY = {a["key"]: a for a in ACHIEVEMENTS}

CHALLENGE_METRICS = {
    "tasks": "Tareas completadas",
    "task_points": "Puntos ganados con tareas",
    "coupons": "Cupones completados",
    "gift_points": "Puntos regalados",
}

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _in_range(when: datetime | None, start: datetime | None, end: datetime | None) -> bool:
    if start is None and end is None:
        return True
    value = as_utc(when)
    if start is not None and value < start:
        return False
    if end is not None and value >= end:
        return False
    return True


def challenge_window(challenge: Challenge) -> tuple[datetime, datetime]:
    """Ventana UTC [inicio, fin) del reto a partir de sus fechas inclusivas."""
    start = datetime.combine(challenge.starts_at, time.min, tzinfo=timezone.utc)
    end = datetime.combine(challenge.ends_at + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return start, end


def member_stats(
    session,
    member_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict:
    """Métricas de un miembro para logros y retos (con ventana opcional)."""
    tasks = 0
    task_days: set[date] = set()
    done_items = session.exec(
        select(ListItem).where(ListItem.done == True)  # noqa: E712
    ).all()
    for item in done_items:
        if item.deleted_at is not None:
            continue
        owner = item.member_id or item.done_by
        if owner != member_id:
            continue
        when = item.done_at or item.created_at
        if not _in_range(when, start, end):
            continue
        tasks += 1
        task_days.add(as_utc(when).date())

    task_points = 0
    entries = session.exec(
        select(PointEntry).where(
            PointEntry.member_id == member_id,
            PointEntry.kind.in_(("task_done", "task_reopen")),  # type: ignore[attr-defined]
        )
    ).all()
    for entry in entries:
        if _in_range(entry.created_at, start, end):
            task_points += int(entry.delta or 0)

    coupons_completed = 0
    coupons = session.exec(
        select(Coupon).where(Coupon.member_id == member_id)
    ).all()
    for coupon in coupons:
        if coupon.completed_at is None:
            continue
        if _in_range(coupon.completed_at, start, end):
            coupons_completed += 1

    gifts_sent = 0
    gift_points_sent = 0
    gifts = session.exec(select(Gift).where(Gift.sender_id == member_id)).all()
    for gift in gifts:
        if _in_range(gift.created_at, start, end):
            gifts_sent += 1
            gift_points_sent += int(gift.amount or 0)

    awards = session.exec(
        select(ChallengeAward).where(ChallengeAward.member_id == member_id)
    ).all()
    challenges_completed = 0
    for award in awards:
        if _in_range(award.awarded_at, start, end):
            challenges_completed += 1

    return {
        "tasks": tasks,
        "task_days": len(task_days),
        "task_points": task_points,
        "coupons_completed": coupons_completed,
        "gifts_sent": gifts_sent,
        "gift_points_sent": gift_points_sent,
        "challenges_completed": challenges_completed,
    }


def metric_value(stats: dict, metric: str) -> int:
    if metric == "tasks":
        return int(stats.get("tasks", 0))
    if metric == "task_points":
        return int(stats.get("task_points", 0))
    if metric == "coupons":
        return int(stats.get("coupons_completed", 0))
    if metric == "gift_points":
        return int(stats.get("gift_points_sent", 0))
    return int(stats.get(metric, 0))


def evaluate_challenges(
    session,
    member_ids: list[int] | None = None,
    *,
    now: datetime | None = None,
) -> list[tuple[ChallengeAward, Challenge]]:
    """Entrega recompensas de retos superados que aún no se hayan abonado."""
    current = now or utcnow()
    today = current.date()
    if member_ids is None:
        targets = [m.id for m in session.exec(select(Member)).all()]
    else:
        targets = [i for i in dict.fromkeys(member_ids) if i]
    if not targets:
        return []

    challenges = session.exec(select(Challenge).where(Challenge.active == True)).all()  # noqa: E712
    existing = {
        (row.challenge_id, row.member_id)
        for row in session.exec(select(ChallengeAward)).all()
    }
    created: list[tuple[ChallengeAward, Challenge]] = []
    for challenge in challenges:
        if challenge.starts_at > today:
            continue
        start, end = challenge_window(challenge)
        for member_id in targets:
            if (challenge.id, member_id) in existing:
                continue
            stats = member_stats(session, member_id, start, end)
            if metric_value(stats, challenge.metric) < int(challenge.target or 0):
                continue
            award = ChallengeAward(
                challenge_id=challenge.id,
                member_id=member_id,
                points=int(challenge.reward_points or 0),
                awarded_at=current,
            )
            session.add(award)
            session.flush()
            add_entry(
                session,
                member_id=member_id,
                delta=int(challenge.reward_points or 0),
                reason=f"Reto: {challenge.title}",
                kind="challenge",
                ref_type="challenge",
                ref_id=challenge.id,
                created_by=None,
            )
            existing.add((challenge.id, member_id))
            created.append((award, challenge))
    return created


def evaluate_achievements(
    session,
    member_ids: list[int] | None = None,
) -> list[AchievementUnlock]:
    """Desbloquea logros nuevos y abona su recompensa una sola vez."""
    if member_ids is None:
        targets = [m.id for m in session.exec(select(Member)).all()]
    else:
        targets = [i for i in dict.fromkeys(member_ids) if i]
    if not targets:
        return []

    existing: dict[int, set[str]] = {}
    for row in session.exec(select(AchievementUnlock)).all():
        if row.member_id in targets:
            existing.setdefault(row.member_id, set()).add(row.key)
    unlocked: list[AchievementUnlock] = []
    for member_id in targets:
        known = existing.get(member_id, set())
        stats = member_stats(session, member_id)
        for spec in ACHIEVEMENTS:
            key = spec["key"]
            if key in known:
                continue
            if int(stats.get(spec["metric"], 0)) < int(spec["target"]):
                continue
            unlock = AchievementUnlock(
                member_id=member_id,
                key=key,
                awarded_points=int(spec["points"]),
            )
            session.add(unlock)
            session.flush()
            add_entry(
                session,
                member_id=member_id,
                delta=int(spec["points"]),
                reason=f"Logro: {spec['title']}",
                kind="achievement",
                ref_type="achievement",
                ref_id=unlock.id,
                created_by=None,
            )
            known.add(key)
            unlocked.append(unlock)
    return unlocked


def evaluate_gamification(session, member_ids: list[int] | None = None) -> dict:
    """Evalúa retos y después logros (los retos pueden contar para logros)."""
    awards = evaluate_challenges(session, member_ids)
    unlocks = evaluate_achievements(session, member_ids)
    return {"awards": awards, "unlocks": unlocks}
