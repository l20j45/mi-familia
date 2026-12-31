from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.media import media_url
from app.gamification import ACHIEVEMENTS_BY_KEY
from app.models import (
    AchievementUnlock,
    ActivityComment,
    ActivityReaction,
    Appointment,
    Challenge,
    ChallengeAward,
    Coupon,
    Debt,
    DebtPayment,
    DebtPerson,
    Event,
    Expense,
    FollowUp,
    Gift,
    ListItem,
    MedicalEntry,
    MedicalStudy,
    Member,
    MemberLocation,
    PantryItem,
    Photo,
    PointEntry,
    Recipe,
    ScheduleEntry,
    TaskList,
    full_name,
)
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/activity", tags=["activity"])


class CommentInput(BaseModel):
    text: str


class ReactionInput(BaseModel):
    emoji: str


def _member(session: SessionDep, member_id: int) -> Member | None:
    return session.get(Member, member_id) if member_id else None


def _fields(member: Member | None) -> dict:
    avatar = (getattr(member, "avatar", "") or "") if member else ""
    return {
        "member_name": full_name(member) if member else "?",
        "member_avatar": media_url(avatar),
        "member_color": member.color if member else "#64748b",
    }


def _member_fields(session: SessionDep, member_id: int) -> dict:
    return _fields(_member(session, member_id))


def _activity_owner_id(key: str, session: SessionDep) -> int | None:
    """Miembro dueño de la actividad referida por `key` (para avisar de comentarios)."""
    def ident(raw: str) -> int | None:
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    if key.startswith("location-"):
        return ident(key[len("location-"):])
    if key.startswith("listitem-done-"):
        item = session.get(ListItem, ident(key[len("listitem-done-"):]))
        return (item.member_id or item.created_by) if item else None
    kind, _, raw = key.partition("-")
    value = ident(raw)
    if value is None:
        return None
    if kind == "photo":
        row = session.get(Photo, value)
        return row.member_id if row else None
    if kind == "event":
        row = session.get(Event, value)
        return (row.created_by or row.member_id) if row else None
    if kind == "expense":
        row = session.get(Expense, value)
        return (row.created_by or row.member_id) if row else None
    if kind == "debt":
        row = session.get(Debt, value)
        return row.created_by if row else None
    if kind == "debtpayment":
        row = session.get(DebtPayment, value)
        return row.created_by if row else None
    if kind == "list":
        row = session.get(TaskList, value)
        return row.created_by if row else None
    if kind == "listitem":
        row = session.get(ListItem, value)
        return (row.created_by or row.member_id) if row else None
    if kind == "pointentry":
        row = session.get(PointEntry, value)
        return row.member_id if row else None
    if kind == "coupon":
        tail = key.rsplit("-", 1)[-1]
        row = session.get(Coupon, ident(tail))
        return row.member_id if row else None
    if kind == "recipe":
        row = session.get(Recipe, value)
        return row.created_by if row else None
    if kind == "pantry":
        row = session.get(PantryItem, value)
        return row.member_id if row else None
    if kind == "schedule":
        row = session.get(ScheduleEntry, value)
        return (row.created_by or row.member_id) if row else None
    if kind == "followup":
        row = session.get(FollowUp, value)
        return row.created_by if row else None
    if kind == "appointment":
        row = session.get(Appointment, value)
        return row.created_by if row else None
    if kind == "medicalentry":
        row = session.get(MedicalEntry, value)
        return row.created_by if row else None
    if kind == "medicalstudy":
        row = session.get(MedicalStudy, value)
        return row.created_by if row else None
    if kind == "gift":
        row = session.get(Gift, value)
        return row.sender_id if row else None
    if kind == "achievement":
        row = session.get(AchievementUnlock, value)
        return row.member_id if row else None
    if kind == "challenge":
        row = session.get(ChallengeAward, value)
        return row.member_id if row else None
    return None


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value else ""


APPT_STATUS_LABELS = {
    "scheduled": "Programada",
    "done": "Asistida",
    "missed": "No asistida",
    "rescheduled": "Reagendada",
    "cancelled": "Cancelada",
}
FOLLOWUP_STATUS_LABELS = {
    "pending": "Pendiente",
    "done": "Asistido",
    "missed": "No asistido",
    "rescheduled": "Reagendado",
    "cancelled": "Cancelado",
}


@router.get("")
def activity_feed(
    session: SessionDep, _: CurrentMember, limit: int = 50, offset: int = 0
) -> list[dict]:
    """Unified chronological wall: feed of everything happening in the app."""
    items: list[dict] = []
    limit = max(1, min(limit, 200))
    offset = max(0, int(offset))
    fetch = offset + limit

    members = {m.id: m for m in session.exec(select(Member)).all()}

    def actor(member_id: int | None) -> dict:
        return _fields(members.get(member_id) if member_id else None)

    for loc in session.exec(select(MemberLocation)).all():
        m = members.get(loc.member_id)
        if m is None:
            continue
        fields = _fields(m)
        items.append({
            "type": "location",
            "id": f"location-{loc.member_id}",
            "member_id": loc.member_id,
            "label": loc.label,
            "lat": loc.lat,
            "lng": loc.lng,
            "updated_at": _iso(loc.updated_at),
            **fields,
            "created_at": _iso(loc.updated_at),
        })

    for p in session.exec(select(Photo).order_by(Photo.id.desc()).limit(fetch)).all():
        ext = p.filename.rsplit(".", 1)[-1].lower()
        items.append({
            "type": "photo",
            "id": f"photo-{p.id}",
            "url": f"/api/media/{p.filename}",
            "thumb": (f"/api/media/{p.thumb}" if p.thumb else f"/api/media/{p.filename}"),
            "is_video": ext in ("mp4", "webm", "mov", "m4v"),
            "caption": p.caption,
            "member_id": p.member_id,
            **actor(p.member_id),
            "created_at": _iso(p.created_at),
        })

    for e in session.exec(select(Event).order_by(Event.id.desc()).limit(fetch)).all():
        member = members.get(e.member_id) if e.member_id else None
        items.append({
            "type": "event",
            "id": f"event-{e.id}",
            "event_id": e.id,
            "title": e.title,
            "notes": e.notes,
            "start": e.start_at.isoformat(),
            "end": e.end_at.isoformat(),
            "all_day": bool(e.all_day),
            "recurrence": e.recurrence or "",
            "source_type": e.source_type or "",
            "source_id": e.source_id,
            "member_id": e.member_id,
            "member_name": full_name(member) if member else "Toda la familia",
            "member_color": member.color if member else "#475569",
            "created_at": _iso(e.created_at),
        })

    for x in session.exec(select(Expense).order_by(Expense.id.desc()).limit(fetch)).all():
        member = members.get(x.member_id) if x.member_id else None
        items.append({
            "type": "expense",
            "id": f"expense-{x.id}",
            "title": x.title,
            "amount": x.amount,
            "category": x.category,
            "member_name": full_name(member) if member else None,
            "member_color": member.color if member else "#94a3b8",
            "created_at": _iso(x.created_at),
        })

    people = {p.id: p for p in session.exec(select(DebtPerson)).all()}

    def party_name(member_id: int | None, person_id: int | None) -> str:
        if member_id and member_id in members:
            return full_name(members[member_id])
        if person_id and person_id in people:
            return people[person_id].name
        return "?"

    def party_color(member_id: int | None) -> str:
        member = members.get(member_id) if member_id else None
        return member.color if member else "#64748b"

    paid_by_debt: dict[int, float] = {}
    for pay in session.exec(select(DebtPayment)).all():
        paid_by_debt[pay.debt_id] = round(
            paid_by_debt.get(pay.debt_id, 0) + pay.amount, 2
        )

    debt_rows = session.exec(select(Debt).order_by(Debt.id.desc()).limit(fetch)).all()
    debts_by_id = {d.id: d for d in debt_rows}
    for d in debt_rows:
        paid = round(paid_by_debt.get(d.id, 0), 2)
        remaining = 0.0 if d.settled else round(max(0.0, d.amount - paid), 2)
        lender_name = party_name(d.lender_id, d.lender_person_id)
        debtor_name = party_name(d.debtor_id, d.debtor_person_id)
        items.append({
            "type": "debt",
            "id": f"debt-{d.id}",
            "debt_id": d.id,
            "title": d.description or f"{debtor_name} → {lender_name}",
            "debtor_name": debtor_name,
            "lender_name": lender_name,
            "debtor_color": party_color(d.debtor_id),
            "lender_color": party_color(d.lender_id),
            "amount": round(d.amount, 2),
            "paid": d.amount if d.settled else paid,
            "remaining": remaining,
            "kind": d.kind,
            "settled": d.settled,
            "due_date": d.due_date.isoformat() if d.due_date else None,
            "member_id": d.created_by,
            **actor(d.created_by),
            "created_at": _iso(d.created_at),
        })

    for pay in session.exec(
        select(DebtPayment).order_by(DebtPayment.id.desc()).limit(fetch)
    ).all():
        d = debts_by_id.get(pay.debt_id) or session.get(Debt, pay.debt_id)
        if d is None:
            continue
        lender_name = party_name(d.lender_id, d.lender_person_id)
        debtor_name = party_name(d.debtor_id, d.debtor_person_id)
        items.append({
            "type": "debt_payment",
            "id": f"debtpayment-{pay.id}",
            "debt_id": d.id,
            "payment_id": pay.id,
            "title": d.description or f"{debtor_name} → {lender_name}",
            "debtor_name": debtor_name,
            "lender_name": lender_name,
            "debtor_color": party_color(d.debtor_id),
            "lender_color": party_color(d.lender_id),
            "amount": round(pay.amount, 2),
            "day": pay.day.isoformat(),
            "member_id": pay.created_by,
            **actor(pay.created_by),
            "created_at": _iso(pay.created_at),
        })

    # Lists: created lists and item added/done events (las privadas no salen al muro)
    all_lists = session.exec(select(TaskList)).all()
    lists = {l.id: l for l in all_lists if not l.private}
    public_lists = sorted(
        (l for l in all_lists if not l.private),
        key=lambda l: l.created_at.isoformat() if l.created_at else "",
        reverse=True,
    )[:fetch]
    for l in public_lists:
        items.append({
            "type": "list_created",
            "id": f"list-{l.id}",
            "list_id": l.id,
            "list_name": l.name,
            "list_kind": l.kind,
            "member_id": l.created_by,
            **actor(l.created_by),
            "created_at": _iso(l.created_at),
        })

    public_ids = list(lists)
    item_rows = []
    if public_ids:
        item_rows = session.exec(
            select(ListItem)
            .where(ListItem.list_id.in_(public_ids))  # type: ignore[attr-defined]
            .order_by(ListItem.created_at.desc())
            .limit(fetch)
        ).all()
    for it in item_rows:
        parent = lists.get(it.list_id)
        if parent is None:
            continue
        list_name = parent.name
        list_kind = parent.kind
        base = {
            "type": "list_item",
            "list_id": it.list_id,
            "list_name": list_name,
            "list_kind": list_kind,
            "text": it.text,
            "created_at": _iso(it.created_at),
        }
        items.append({
            **base,
            "action": "added",
            "id": f"listitem-{it.id}",
            "member_id": it.created_by,
            **actor(it.created_by),
        })
        if it.done or it.status == "done":
            done_by = it.member_id or it.done_by or it.created_by
            items.append({
                **base,
                "action": "done",
                "id": f"listitem-done-{it.id}",
                "member_id": done_by,
                "points": int(it.awarded_points or 0),
                "done_by": it.done_by,
                "created_at": _iso(it.done_at or it.created_at),
                **actor(done_by),
            })

    # Ajustes manuales de puntos: quedan visibles en el muro.
    for pe in session.exec(
        select(PointEntry)
        .where(PointEntry.kind == "adjustment")
        .order_by(PointEntry.id.desc())
        .limit(fetch)
    ).all():
        target = members.get(pe.member_id)
        actor_id = pe.created_by or pe.member_id
        items.append({
            "type": "points",
            "id": f"pointentry-{pe.id}",
            "member_id": actor_id,
            "target_member_id": pe.member_id,
            "target_name": full_name(target) if target else "?",
            "target_color": target.color if target else "#64748b",
            "delta": int(pe.delta or 0),
            "reason": pe.reason or "",
            "created_at": _iso(pe.created_at),
            **actor(actor_id),
        })

    # Cupones: compra/solicitud, cumplimiento y confirmación.
    for c in session.exec(select(Coupon).order_by(Coupon.id.desc()).limit(fetch)).all():
        owner = members.get(c.member_id)
        fulfiller = members.get(c.fulfiller_id) if c.fulfiller_id else None
        common = {
            "type": "coupon",
            "coupon_id": c.id,
            "title": c.title,
            "coupon_kind": c.kind,
            "cost": int(c.cost or 0),
            "status": c.status,
            "is_custom": bool(c.is_custom),
            "owner_name": full_name(owner) if owner else "?",
            "fulfiller_id": c.fulfiller_id,
            "fulfiller_name": full_name(fulfiller) if fulfiller else "",
            "image_url": media_url(c.image) if c.image else "",
        }
        requester_id = c.created_by or c.member_id
        action = "requested" if (c.kind == "favor" or c.is_custom) else "purchased"
        items.append({
            **common,
            "action": action,
            "id": f"coupon-{c.id}",
            "member_id": requester_id,
            **actor(requester_id),
            "created_at": _iso(c.created_at),
        })
        if c.fulfilled_at and c.fulfiller_id:
            items.append({
                **common,
                "action": "fulfilled",
                "id": f"coupon-fulfilled-{c.id}",
                "member_id": c.fulfiller_id,
                **actor(c.fulfiller_id),
                "created_at": _iso(c.fulfilled_at),
            })
        if c.completed_at:
            done_id = c.completed_by or c.member_id
            items.append({
                **common,
                "action": "completed",
                "id": f"coupon-completed-{c.id}",
                "member_id": done_id,
                **actor(done_id),
                "created_at": _iso(c.completed_at),
            })

    # Logros, retos y regalos de la Fase 3.
    for u in session.exec(
        select(AchievementUnlock).order_by(AchievementUnlock.id.desc()).limit(fetch)
    ).all():
        spec = ACHIEVEMENTS_BY_KEY.get(u.key, {})
        items.append({
            "type": "achievement",
            "id": f"achievement-{u.id}",
            "achievement_id": u.id,
            "key": u.key,
            "title": spec.get("title", u.key),
            "description": spec.get("description", ""),
            "points": int(u.awarded_points or 0),
            "member_id": u.member_id,
            **actor(u.member_id),
            "created_at": _iso(u.unlocked_at),
        })

    challenge_rows = {c.id: c for c in session.exec(select(Challenge)).all()}
    for a in session.exec(
        select(ChallengeAward).order_by(ChallengeAward.id.desc()).limit(fetch)
    ).all():
        challenge = challenge_rows.get(a.challenge_id)
        items.append({
            "type": "challenge",
            "id": f"challenge-{a.id}",
            "challenge_id": a.challenge_id,
            "title": challenge.title if challenge else "Reto familiar",
            "description": (challenge.description or "") if challenge else "",
            "points": int(a.points or 0),
            "member_id": a.member_id,
            **actor(a.member_id),
            "created_at": _iso(a.awarded_at),
        })

    for g in session.exec(select(Gift).order_by(Gift.id.desc()).limit(fetch)).all():
        sender = members.get(g.sender_id)
        recipient = members.get(g.recipient_id)
        recipient_name = full_name(recipient) if recipient else "?"
        items.append({
            "type": "gift",
            "id": f"gift-{g.id}",
            "gift_id": g.id,
            "title": f"Regalo a {recipient_name}",
            "message": g.message or "",
            "amount": int(g.amount or 0),
            "sender_id": g.sender_id,
            "sender_name": full_name(sender) if sender else "?",
            "recipient_id": g.recipient_id,
            "recipient_name": recipient_name,
            "recipient_color": recipient.color if recipient else "#64748b",
            "member_id": g.sender_id,
            **actor(g.sender_id),
            "created_at": _iso(g.created_at),
        })

    for r in session.exec(select(Recipe).order_by(Recipe.id.desc()).limit(fetch)).all():
        items.append({
            "type": "recipe",
            "id": f"recipe-{r.id}",
            "recipe_id": r.id,
            "title": r.title,
            "member_id": r.created_by,
            **actor(r.created_by),
            "created_at": _iso(r.created_at),
        })

    for p in session.exec(
        select(PantryItem).order_by(PantryItem.id.desc()).limit(fetch)
    ).all():
        items.append({
            "type": "pantry",
            "id": f"pantry-{p.id}",
            "pantry_id": p.id,
            "name": p.name,
            "location": p.location,
            "member_id": p.member_id,
            **actor(p.member_id),
            "created_at": _iso(p.created_at),
        })

    for s in session.exec(
        select(ScheduleEntry).order_by(ScheduleEntry.id.desc()).limit(fetch)
    ).all():
        items.append({
            "type": "schedule",
            "id": f"schedule-{s.id}",
            "entry_id": s.id,
            "title": s.title,
            "weekday": s.weekday,
            "start_time": s.start_time,
            "member_id": s.created_by,
            **actor(s.created_by),
            "created_at": _iso(s.created_at),
        })

    # Salud: solo lo que se marcó como «Mostrar en el muro» y no es privado.
    def patient_fields(member_id: int) -> dict:
        patient = members.get(member_id)
        return {
            "patient_name": full_name(patient) if patient else "",
            "patient_color": patient.color if patient else "#64748b",
        }

    source_events = {
        (ev.source_type, ev.source_id): ev
        for ev in session.exec(
            select(Event).where(Event.source_type.in_(["appointment", "followup"]))
        ).all()
    }

    def calendar_fields(source_type: str, source_id: int) -> dict:
        ev = source_events.get((source_type, source_id))
        if ev is None:
            return {"calendar_event_id": None, "calendar_event_start": None,
                    "calendar_event_title": None}
        return {
            "calendar_event_id": ev.id,
            "calendar_event_start": ev.start_at.isoformat(),
            "calendar_event_title": ev.title,
        }

    for f in session.exec(
        select(FollowUp)
        .where(FollowUp.show_on_wall == True)  # noqa: E712
        .order_by(FollowUp.id.desc())
        .limit(fetch)
    ).all():
        if f.private:
            continue
        items.append({
            "type": "medical",
            "medical_kind": "followup",
            "id": f"followup-{f.id}",
            "kind": f.kind,
            "title": f.title,
            "doctor": f.doctor,
            "place": f.place,
            "day": f.day.isoformat() if f.day else None,
            "next_date": f.next_date.isoformat() if f.next_date else None,
            "status": f.status,
            "status_label": FOLLOWUP_STATUS_LABELS.get(f.status, "Pendiente"),
            **calendar_fields("followup", f.id),
            "member_id": f.created_by,
            **patient_fields(f.member_id),
            **actor(f.created_by),
            "created_at": _iso(f.created_at),
        })

    for a in session.exec(
        select(Appointment)
        .where(Appointment.show_on_wall == True)  # noqa: E712
        .order_by(Appointment.id.desc())
        .limit(fetch)
    ).all():
        if a.private:
            continue
        items.append({
            "type": "medical",
            "medical_kind": "appointment",
            "id": f"appointment-{a.id}",
            "title": a.title,
            "doctor": a.doctor,
            "place": a.place,
            "at": a.at.isoformat(),
            "status": a.status,
            "status_label": APPT_STATUS_LABELS.get(a.status, "Programada"),
            **calendar_fields("appointment", a.id),
            "member_id": a.created_by,
            **patient_fields(a.member_id),
            **actor(a.created_by),
            "created_at": _iso(a.created_at),
        })

    for e in session.exec(
        select(MedicalEntry)
        .where(MedicalEntry.show_on_wall == True)  # noqa: E712
        .order_by(MedicalEntry.id.desc())
        .limit(fetch)
    ).all():
        if e.private:
            continue
        items.append({
            "type": "medical",
            "medical_kind": "entry",
            "id": f"medicalentry-{e.id}",
            "kind": e.kind,
            "title": e.title,
            "day": e.day.isoformat() if e.day else None,
            "member_id": e.created_by,
            **patient_fields(e.member_id),
            **actor(e.created_by),
            "created_at": _iso(e.created_at),
        })

    for st in session.exec(
        select(MedicalStudy)
        .where(MedicalStudy.show_on_wall == True)  # noqa: E712
        .order_by(MedicalStudy.id.desc())
        .limit(fetch)
    ).all():
        if st.private:
            continue
        items.append({
            "type": "medical",
            "medical_kind": "study",
            "id": f"medicalstudy-{st.id}",
            "kind": st.kind,
            "title": st.title,
            "day": st.day.isoformat() if st.day else None,
            "provider": st.provider,
            "member_id": st.created_by,
            **patient_fields(st.member_id),
            **actor(st.created_by),
            "created_at": _iso(st.created_at),
        })

    items.sort(
        key=lambda x: (x.get("created_at") or "", str(x.get("id") or "")),
        reverse=True,
    )
    items = items[offset : offset + limit]

    # Comentarios de cada actividad (como en una red social)
    keys = [item["id"] for item in items]
    by_key: dict[str, list[dict]] = {key: [] for key in keys}
    if keys:
        rows = session.exec(
            select(ActivityComment)
            .where(ActivityComment.activity_key.in_(keys))  # type: ignore[attr-defined]
            .order_by(ActivityComment.id)
        ).all()
        for c in rows:
            member = members.get(c.member_id) if c.member_id else None
            fields = _fields(member)
            by_key.setdefault(c.activity_key, []).append({
                "id": c.id,
                "activity_key": c.activity_key,
                "member_id": c.member_id,
                "member_name": fields["member_name"],
                "member_avatar": fields["member_avatar"],
                "member_color": fields["member_color"],
                "text": c.text,
                "created_at": _iso(c.created_at),
            })
    reactions_by_key: dict[str, list[dict]] = {key: [] for key in keys}
    if keys:
        rows = session.exec(
            select(ActivityReaction)
            .where(ActivityReaction.activity_key.in_(keys))  # type: ignore[attr-defined]
            .order_by(ActivityReaction.id)
        ).all()
        for reaction in rows:
            member = members.get(reaction.member_id) if reaction.member_id else None
            fields = _fields(member)
            reactions_by_key.setdefault(reaction.activity_key, []).append({
                "id": reaction.id,
                "activity_key": reaction.activity_key,
                "member_id": reaction.member_id,
                "member_name": fields["member_name"],
                "member_color": fields["member_color"],
                "emoji": reaction.emoji,
                "created_at": _iso(reaction.created_at),
            })
    for item in items:
        item["comments"] = by_key.get(item["id"], [])
        item["reactions"] = reactions_by_key.get(item["id"], [])
    return items


@router.post("/{activity_key}/reactions")
async def toggle_reaction(
    activity_key: str, body: ReactionInput, session: SessionDep, member: CurrentMember
) -> dict:
    key = (activity_key or "").strip()
    emoji = (body.emoji or "").strip()
    if not key or len(key) > 120:
        raise HTTPException(status_code=422, detail="Actividad inválida")
    if not emoji or len(emoji) > 16:
        raise HTTPException(status_code=422, detail="Reacción inválida")
    existing = session.exec(
        select(ActivityReaction).where(
            ActivityReaction.activity_key == key,
            ActivityReaction.member_id == member.id,
            ActivityReaction.emoji == emoji,
        )
    ).first()
    fields = _fields(member)
    if existing is not None:
        reaction_id = existing.id
        session.delete(existing)
        session.commit()
        payload = {
            "action": "deleted",
            "id": reaction_id,
            "activity_key": key,
            "member_id": member.id,
            "emoji": emoji,
        }
        await manager.broadcast("activity.reaction", payload)
        return payload
    reaction = ActivityReaction(
        activity_key=key, member_id=member.id, emoji=emoji
    )
    session.add(reaction)
    session.commit()
    session.refresh(reaction)
    data = {
        "id": reaction.id,
        "activity_key": reaction.activity_key,
        "member_id": reaction.member_id,
        "member_name": fields["member_name"],
        "member_color": fields["member_color"],
        "emoji": reaction.emoji,
        "created_at": _iso(reaction.created_at),
    }
    payload = {"action": "created", "reaction": data}
    await manager.broadcast("activity.reaction", payload)
    return payload


@router.post("/{activity_key}/comments")
async def add_comment(
    activity_key: str, body: CommentInput, session: SessionDep, member: CurrentMember
) -> dict:
    key = (activity_key or "").strip()
    text = body.text.strip()
    if not key or len(key) > 120:
        raise HTTPException(status_code=422, detail="Actividad inválida")
    if not text:
        raise HTTPException(status_code=422, detail="Escribe un comentario")
    if len(text) > 1000:
        raise HTTPException(status_code=422, detail="El comentario es demasiado largo")
    comment = ActivityComment(activity_key=key, member_id=member.id, text=text)
    session.add(comment)
    session.commit()
    session.refresh(comment)
    fields = _fields(member)
    data = {
        "id": comment.id,
        "activity_key": comment.activity_key,
        "member_id": comment.member_id,
        "member_name": fields["member_name"],
        "member_avatar": fields["member_avatar"],
        "member_color": fields["member_color"],
        "text": comment.text,
        "created_at": _iso(comment.created_at),
    }
    await manager.broadcast("activity.comment", {"action": "created", "comment": data})
    # Aviso al dueño de la publicación (si comenta otra persona)
    owner_id = _activity_owner_id(key, session)
    if owner_id and owner_id != member.id:
        snippet = text if len(text) <= 140 else f"{text[:139]}…"
        try:
            push_utils.notify(
                [owner_id],
                "Comentario en el muro",
                f"{full_name(member)} comentó: {snippet}",
                area="activity",
            )
        except Exception:
            pass
    return data


@router.delete("/comments/{comment_id}")
async def delete_comment(
    comment_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    comment = session.get(ActivityComment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comentario no encontrado")
    if comment.member_id != member.id and not member.is_admin:
        raise HTTPException(
            status_code=403,
            detail="Solo quien lo escribió (o el administrador) puede borrarlo",
        )
    key = comment.activity_key
    session.delete(comment)
    session.commit()
    await manager.broadcast(
        "activity.comment", {"action": "deleted", "id": comment_id, "activity_key": key}
    )
    return {"ok": True}
