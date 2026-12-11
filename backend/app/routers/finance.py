"""Expanded finance: income, monthly budget limits per category, balance and
yearly overview."""
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import func, select

from app.deps import CurrentMember, SessionDep
from app.models import BudgetLimit, Expense, Income, Member, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/finance", tags=["finance"])


class IncomeInput(BaseModel):
    title: str
    amount: float
    day: date
    member_id: int | None = None


class LimitInput(BaseModel):
    category: str
    monthly_amount: float


def _serialize_income(i: Income, session: SessionDep) -> dict:
    member = session.get(Member, i.member_id) if i.member_id else None
    return {
        "id": i.id,
        "title": i.title,
        "amount": i.amount,
        "day": i.day.isoformat(),
        "member_id": i.member_id,
        "member_name": member.name if member else None,
        "member_color": member.color if member else None,
    }


def _month_range(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    last = date(year + (month == 12), (month % 12) + 1, 1)
    return first, last


@router.get("/summary")
def summary(
    session: SessionDep, _: CurrentMember, year: int, month: int
) -> dict:
    """Ingresos, gastos, balance y estado del presupuesto por categoría."""
    first, last = _month_range(year, month)

    incomes = session.exec(
        select(Income).where(Income.day >= first, Income.day < last)
    ).all()
    expenses = session.exec(
        select(Expense).where(Expense.day >= first, Expense.day < last)
    ).all()

    income_total = round(sum(i.amount for i in incomes), 2)
    expense_total = round(sum(e.amount for e in expenses), 2)

    by_category: dict[str, float] = {}
    for e in expenses:
        by_category[e.category] = round(by_category.get(e.category, 0) + e.amount, 2)

    limits = []
    for lim in session.exec(select(BudgetLimit)).all():
        spent = by_category.get(lim.category, 0.0)
        limits.append({
            "category": lim.category,
            "limit": lim.monthly_amount,
            "spent": spent,
            "pct": round(spent / lim.monthly_amount * 100, 1) if lim.monthly_amount else 0,
            "over": spent > lim.monthly_amount,
        })
    limits.sort(key=lambda x: -x["pct"])

    return {
        "income": income_total,
        "expense": expense_total,
        "balance": round(income_total - expense_total, 2),
        "by_category": dict(sorted(by_category.items(), key=lambda kv: -kv[1])),
        "limits": limits,
    }


@router.get("/year")
def year_view(session: SessionDep, _: CurrentMember, year: int) -> dict:
    """Totales de ingresos y gastos por mes, para el gráfico anual."""
    out = []
    for month in range(1, 13):
        first, last = _month_range(year, month)
        income = session.exec(
            select(func.sum(Income.amount)).where(Income.day >= first, Income.day < last)
        ).one() or 0
        expense = session.exec(
            select(func.sum(Expense.amount)).where(Expense.day >= first, Expense.day < last)
        ).one() or 0
        out.append({
            "month": month,
            "income": round(float(income), 2),
            "expense": round(float(expense), 2),
        })
    return {
        "months": out,
        "income": round(sum(m["income"] for m in out), 2),
        "expense": round(sum(m["expense"] for m in out), 2),
    }


@router.get("/incomes")
def list_incomes(
    session: SessionDep, _: CurrentMember, year: int, month: int
) -> list[dict]:
    first, last = _month_range(year, month)
    rows = session.exec(
        select(Income).where(Income.day >= first, Income.day < last).order_by(Income.day.desc())
    ).all()
    return [_serialize_income(i, session) for i in rows]


@router.post("/incomes")
async def add_income(
    body: IncomeInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El concepto es obligatorio")
    if body.amount <= 0:
        raise HTTPException(status_code=422, detail="El importe debe ser mayor que cero")
    inc = Income(
        title=body.title.strip(),
        amount=round(body.amount, 2),
        day=body.day,
        member_id=body.member_id,
        created_by=member.id,
    )
    session.add(inc)
    session.commit()
    session.refresh(inc)
    data = _serialize_income(inc, session)
    await manager.broadcast("income.created", data)
    return data


@router.delete("/incomes/{income_id}")
async def delete_income(income_id: int, session: SessionDep, _: CurrentMember) -> dict:
    inc = session.get(Income, income_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Ingreso no encontrado")
    session.delete(inc)
    session.commit()
    await manager.broadcast("income.deleted", {"id": income_id})
    return {"ok": True}


@router.get("/limits")
def list_limits(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(BudgetLimit).order_by(BudgetLimit.category)).all()
    return [{"category": r.category, "limit": r.monthly_amount} for r in rows]


@router.put("/limits")
async def upsert_limit(
    body: LimitInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.category.strip():
        raise HTTPException(status_code=422, detail="La categoría es obligatoria")
    if body.monthly_amount < 0:
        raise HTTPException(status_code=422, detail="El límite no puede ser negativo")
    cat = body.category.strip()
    lim = session.exec(select(BudgetLimit).where(BudgetLimit.category == cat)).first()
    if lim is None:
        lim = BudgetLimit(category=cat, monthly_amount=round(body.monthly_amount, 2))
    else:
        lim.monthly_amount = round(body.monthly_amount, 2)
    session.add(lim)
    session.commit()
    session.refresh(lim)
    await manager.broadcast("finance.limit", {"category": lim.category, "limit": lim.monthly_amount})
    return {"category": lim.category, "limit": lim.monthly_amount}


@router.delete("/limits/{category}")
async def delete_limit(category: str, session: SessionDep, _: CurrentMember) -> dict:
    lim = session.exec(select(BudgetLimit).where(BudgetLimit.category == category)).first()
    if lim is None:
        raise HTTPException(status_code=404, detail="Límite no encontrado")
    session.delete(lim)
    session.commit()
    await manager.broadcast("finance.limit", {"category": category, "limit": 0})
    return {"ok": True}
