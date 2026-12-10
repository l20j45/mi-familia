from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import MealEntry, Recipe
from app.ws import manager

router = APIRouter(prefix="/api/plan", tags=["plan"])

SLOTS = ("breakfast", "lunch", "dinner")


class PlanInput(BaseModel):
    date: date
    slot: str
    recipe_id: int | None = None
    note: str = ""

    @field_validator("slot")
    @classmethod
    def valid_slot(cls, v: str) -> str:
        if v not in SLOTS:
            raise ValueError("Comida inválida")
        return v


def _serialize(entry: MealEntry, session: SessionDep) -> dict:
    recipe = session.get(Recipe, entry.recipe_id) if entry.recipe_id else None
    return {
        "id": entry.id,
        "date": entry.day.isoformat(),
        "slot": entry.slot,
        "recipe_id": entry.recipe_id,
        "recipe_title": recipe.title if recipe else None,
        "note": entry.note,
        "label": recipe.title if recipe else (entry.note or ""),
    }


@router.get("")
def get_plan(session: SessionDep, _: CurrentMember, start: date, end: date) -> list[dict]:
    rows = session.exec(
        select(MealEntry).where(MealEntry.day >= start, MealEntry.day <= end)
    ).all()
    return [_serialize(e, session) for e in rows]


@router.post("")
async def set_entry(body: PlanInput, session: SessionDep, member: CurrentMember) -> dict:
    """Set the meal for a given day/slot, replacing any existing entry."""
    existing = next(
        (
            e for e in session.exec(
                select(MealEntry).where(MealEntry.day == body.date, MealEntry.slot == body.slot)
            ).all()
        ),
        None,
    )
    if existing is not None:
        session.delete(existing)
        session.commit()

    if body.recipe_id is not None and session.get(Recipe, body.recipe_id) is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    if body.recipe_id is None and not body.note.strip():
        # empty entry => just remove
        await manager.broadcast("plan.updated", {})
        return {"ok": True, "removed": True}

    entry = MealEntry(
        day=body.date,
        slot=body.slot,
        recipe_id=body.recipe_id,
        note=body.note.strip(),
        created_by=member.id,
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    await manager.broadcast("plan.updated", _serialize(entry, session))
    return _serialize(entry, session)


@router.delete("/{entry_id}")
async def delete_entry(entry_id: int, session: SessionDep, _: CurrentMember) -> dict:
    entry = session.get(MealEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Plan no encontrado")
    session.delete(entry)
    session.commit()
    await manager.broadcast("plan.updated", {})
    return {"ok": True}
