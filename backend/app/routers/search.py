"""Global search across everything the family has stored."""
from fastapi import APIRouter, Query
from sqlalchemy import or_
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import (
    Appointment, Contact, Debt, Event, Expense, FamilyFile, FirstAidItem, FollowUp,
    HomeItem, ListItem, MaintenanceItem, MedicalEntry, Message, PantryItem, Photo,
    Recipe, TaskList,
)

router = APIRouter(prefix="/api/search", tags=["search"])

LIMIT_PER_TYPE = 5


@router.get("")
def global_search(
    session: SessionDep, member: CurrentMember, q: str = Query(..., min_length=2)
) -> list[dict]:
    q = q.strip()
    like = f"%{q}%"
    results: list[dict] = []

    def add(view: str, type_: str, icon: str, label: str, sub: str = ""):
        results.append({"view": view, "type": type_, "icon": icon, "label": label, "sub": sub})

    for e in session.exec(
        select(Event).where(Event.title.like(like)).order_by(Event.start_at.desc()).limit(LIMIT_PER_TYPE)
    ).all():
        add("calendar", "event", "calendar", e.title, f"Evento · {e.start_at:%d/%m/%Y}")

    for r in session.exec(
        select(Recipe).where(Recipe.title.like(like)).limit(LIMIT_PER_TYPE)
    ).all():
        add("meals", "recipe", "book-open", r.title, "Receta")

    visible_lists = [
        l.id for l in session.exec(select(TaskList)).all()
        if not l.private or l.created_by == member.id
    ]
    if visible_lists:
        for i in session.exec(
            select(ListItem)
            .where(
                ListItem.text.like(like),
                ListItem.list_id.in_(visible_lists),  # type: ignore[attr-defined]
            )
            .limit(LIMIT_PER_TYPE)
        ).all():
            add("lists", "item", "shopping-cart", i.text, "Lista")

    for m in session.exec(
        select(Message).where(Message.text.like(like)).order_by(Message.id.desc()).limit(LIMIT_PER_TYPE)
    ).all():
        add("chat", "message", "chat", m.text[:60], "Mensaje")

    for p in session.exec(
        select(Photo).where(Photo.caption.like(like)).limit(LIMIT_PER_TYPE)
    ).all():
        add("gallery", "photo", "images", p.caption or "Foto", "Galería")

    for x in session.exec(
        select(Expense).where(Expense.title.like(like)).order_by(Expense.day.desc()).limit(LIMIT_PER_TYPE)
    ).all():
        add("budget", "expense", "wallet", x.title, f"Gasto · {x.day:%d/%m/%Y}")

    for d in session.exec(
        select(FamilyFile).where(FamilyFile.original_name.like(like)).limit(LIMIT_PER_TYPE)
    ).all():
        add("documents", "doc", "folder", d.original_name, f"Documento · {d.folder}")

    for c in session.exec(
        select(Contact).where(
            or_(Contact.name.like(like), Contact.phone.like(like))
        ).limit(LIMIT_PER_TYPE)
    ).all():
        add("contacts", "contact", "contact", c.name, c.relation or "Contacto")

    for p in session.exec(
        select(PantryItem).where(PantryItem.name.like(like)).limit(LIMIT_PER_TYPE)
    ).all():
        add("pantry", "pantry", "package", p.name, p.location)

    for m in session.exec(
        select(MaintenanceItem).where(MaintenanceItem.title.like(like)).limit(LIMIT_PER_TYPE)
    ).all():
        add("maintenance", "maintenance", "wrench", m.title, "Mantenimiento")

    for d in session.exec(
        select(Debt).where(Debt.description.like(like)).limit(LIMIT_PER_TYPE)
    ).all():
        add("debts", "debt", "hand-coins", d.description or "Deuda", f"{d.amount:.2f}")

    for a in session.exec(
        select(Appointment).where(
            or_(Appointment.title.like(like), Appointment.doctor.like(like)),
            or_(
                Appointment.private == False,  # noqa: E712
                Appointment.created_by == member.id,
            ),
        ).order_by(Appointment.at.desc()).limit(LIMIT_PER_TYPE)
    ).all():
        add("salud", "appointment", "stethoscope", a.title, f"Cita médica · {a.at:%d/%m/%Y}")

    for e in session.exec(
        select(MedicalEntry).where(
            or_(MedicalEntry.title.like(like), MedicalEntry.detail.like(like)),
            or_(
                MedicalEntry.private == False,  # noqa: E712
                MedicalEntry.created_by == member.id,
            ),
        ).limit(LIMIT_PER_TYPE)
    ).all():
        add("salud", "record", "clipboard", e.title, "Expediente médico")

    for f in session.exec(
        select(FollowUp).where(
            or_(FollowUp.title.like(like), FollowUp.notes.like(like), FollowUp.doctor.like(like)),
            or_(
                FollowUp.private == False,  # noqa: E712
                FollowUp.created_by == member.id,
            ),
        ).order_by(FollowUp.day.desc()).limit(LIMIT_PER_TYPE)
    ).all():
        add("seguimiento", "followup", "clipboard", f.title, f"Seguimiento médico · {f.day:%d/%m/%Y}")

    for fa in session.exec(
        select(FirstAidItem).where(
            or_(
                FirstAidItem.name.like(like),
                FirstAidItem.uses.like(like),
                FirstAidItem.notes.like(like),
            )
        ).limit(LIMIT_PER_TYPE)
    ).all():
        add("botiquin", "firstaid", "package", fa.name, fa.uses or "Botiquín")

    for h in session.exec(
        select(HomeItem).where(
            or_(HomeItem.title.like(like), HomeItem.provider.like(like), HomeItem.detail.like(like))
        ).limit(LIMIT_PER_TYPE)
    ).all():
        add("casa", "home", "house", h.title, "Registro del hogar")

    return results
