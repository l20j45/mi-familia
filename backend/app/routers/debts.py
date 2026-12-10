from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Debt, Member, full_name
from app.ws import manager

router = APIRouter(prefix="/api/debts", tags=["debts"])


class DebtInput(BaseModel):
    lender_id: int  # who paid
    debtor_id: int  # who owes
    amount: float
    description: str = ""
    day: date | None = None


def _serialize(d: Debt, session: SessionDep) -> dict:
    lender = session.get(Member, d.lender_id)
    debtor = session.get(Member, d.debtor_id)
    return {
        "id": d.id,
        "lender_id": d.lender_id,
        "lender_name": full_name(lender) if lender else "?",
        "lender_color": lender.color if lender else "#64748b",
        "debtor_id": d.debtor_id,
        "debtor_name": full_name(debtor) if debtor else "?",
        "debtor_color": debtor.color if debtor else "#64748b",
        "amount": d.amount,
        "description": d.description,
        "settled": d.settled,
        "day": d.day.isoformat(),
    }


@router.get("")
def list_debts(session: SessionDep, _: CurrentMember) -> dict:
    rows = session.exec(select(Debt).order_by(Debt.settled, Debt.day.desc())).all()
    balance: dict[int, float] = {}
    for d in rows:
        if d.settled:
            continue
        balance[d.debtor_id] = round(balance.get(d.debtor_id, 0) - d.amount, 2)
        balance[d.lender_id] = round(balance.get(d.lender_id, 0) + d.amount, 2)
    balances = []
    for m in session.exec(select(Member)).all():
        if abs(balance.get(m.id, 0)) > 0.005:
            balances.append({"member_id": m.id, "name": m.name, "color": m.color,
                             "amount": balance[m.id]})
    return {
        "debts": [_serialize(d, session) for d in rows],
        "balances": balances,
    }


@router.post("")
async def create_debt(
    body: DebtInput, session: SessionDep, member: CurrentMember
) -> dict:
    if body.amount <= 0:
        raise HTTPException(status_code=422, detail="El importe debe ser mayor que cero")
    if body.lender_id == body.debtor_id:
        raise HTTPException(status_code=422, detail="El prestamista y el deudor no pueden ser el mismo")
    if session.get(Member, body.lender_id) is None or session.get(Member, body.debtor_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    debt = Debt(
        lender_id=body.lender_id,
        debtor_id=body.debtor_id,
        amount=round(body.amount, 2),
        description=body.description.strip(),
        day=body.day or date.today(),
        created_by=member.id,
    )
    session.add(debt)
    session.commit()
    session.refresh(debt)
    data = _serialize(debt, session)
    await manager.broadcast("debt.created", data)
    return data


@router.post("/{debt_id}/settle")
async def settle(debt_id: int, session: SessionDep, _: CurrentMember) -> dict:
    debt = session.get(Debt, debt_id)
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada")
    debt.settled = True
    session.add(debt)
    session.commit()
    session.refresh(debt)
    await manager.broadcast("debt.updated", _serialize(debt, session))
    return {"ok": True}


@router.delete("/{debt_id}")
async def delete_debt(debt_id: int, session: SessionDep, _: CurrentMember) -> dict:
    debt = session.get(Debt, debt_id)
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada")
    session.delete(debt)
    session.commit()
    await manager.broadcast("debt.deleted", {"id": debt_id})
    return {"ok": True}
