from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Expense, ExpenseCategory, Member, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/budget", tags=["budget"])


class ExpenseInput(BaseModel):
    title: str
    amount: float
    category: str = ""
    day: date
    member_id: int | None = None  # who paid


class CategoryInput(BaseModel):
    name: str


def _serialize(exp: Expense, session: SessionDep) -> dict:
    member = session.get(Member, exp.member_id) if exp.member_id else None
    return {
        "id": exp.id,
        "title": exp.title,
        "amount": exp.amount,
        "category": exp.category,
        "day": exp.day.isoformat(),
        "member_id": exp.member_id,
        "member_name": full_name(member) if member else None,
        "member_color": member.color if member else None,
    }


def _category_dict(cat: ExpenseCategory) -> dict:
    return {"id": cat.id, "name": cat.name}


def _all_categories(session: SessionDep) -> list[dict]:
    cats = session.exec(select(ExpenseCategory)).all()
    cats.sort(key=lambda c: c.name.casefold())
    return [_category_dict(c) for c in cats]


@router.get("/categories")
def list_categories(session: SessionDep, _: CurrentMember) -> list[dict]:
    return _all_categories(session)


@router.post("/categories")
async def create_category(
    body: CategoryInput, session: SessionDep, _: CurrentMember
) -> dict:
    name = body.name.strip()
    if not name or len(name) > 30:
        raise HTTPException(status_code=422, detail="Nombre de categoría inválido")
    existing = session.exec(select(ExpenseCategory)).all()
    if any(c.name.casefold() == name.casefold() for c in existing):
        raise HTTPException(status_code=409, detail="Esa categoría ya existe")
    cat = ExpenseCategory(name=name)
    session.add(cat)
    session.commit()
    session.refresh(cat)
    data = _category_dict(cat)
    await manager.broadcast("expense.category", {"action": "created", "category": data})
    return data


@router.delete("/categories/{category_id}")
async def delete_category(
    category_id: int, session: SessionDep, _: CurrentMember
) -> dict:
    cat = session.get(ExpenseCategory, category_id)
    if cat is None:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    session.delete(cat)
    session.commit()
    await manager.broadcast("expense.category", {"action": "deleted", "id": category_id})
    return {"ok": True}


@router.get("")
def list_expenses(
    session: SessionDep, _: CurrentMember, year: int, month: int
) -> dict:
    first = date(year, month, 1)
    last = date(year + (month == 12), (month % 12) + 1, 1)
    rows = session.exec(
        select(Expense)
        .where(Expense.day >= first, Expense.day < last)
        .order_by(Expense.day.desc())
    ).all()

    total = sum(e.amount for e in rows)
    by_category: dict[str, float] = {}
    for e in rows:
        by_category[e.category] = round(by_category.get(e.category, 0) + e.amount, 2)

    by_member: dict[str, float] = {}
    for e in rows:
        if e.member_id:
            m = session.get(Member, e.member_id)
            if m:
                by_member[m.name] = round(by_member.get(m.name, 0) + e.amount, 2)

    return {
        "expenses": [_serialize(e, session) for e in rows],
        "total": round(total, 2),
        "by_category": dict(sorted(by_category.items(), key=lambda kv: -kv[1])),
        "by_member": by_member,
        "categories": _all_categories(session),
    }


@router.post("")
async def create_expense(
    body: ExpenseInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El concepto es obligatorio")
    if body.amount <= 0:
        raise HTTPException(status_code=422, detail="El importe debe ser mayor que cero")
    cat_name = body.category.strip()
    if not cat_name:
        raise HTTPException(status_code=422, detail="La categoría es obligatoria")
    cats = session.exec(select(ExpenseCategory)).all()
    match = next(
        (c for c in cats if c.name.casefold() == cat_name.casefold()), None
    )
    if match is None:
        raise HTTPException(status_code=422, detail="Crea primero esa categoría")
    exp = Expense(
        title=body.title.strip(),
        amount=round(body.amount, 2),
        category=match.name,
        day=body.day,
        member_id=body.member_id,
        created_by=member.id,
    )
    session.add(exp)
    session.commit()
    session.refresh(exp)
    data = _serialize(exp, session)
    await manager.broadcast("expense.created", data)
    push_utils.notify_all_except(
        member.id, "💰 Nuevo gasto", f"{member.name}: {exp.title} ({exp.amount:.2f})", area="budget"
    )
    return data


@router.delete("/{expense_id}")
async def delete_expense(
    expense_id: int, session: SessionDep, _: CurrentMember
) -> dict:
    exp = session.get(Expense, expense_id)
    if exp is None:
        raise HTTPException(status_code=404, detail="Gasto no encontrado")
    session.delete(exp)
    session.commit()
    await manager.broadcast("expense.deleted", {"id": expense_id})
    return {"ok": True}
