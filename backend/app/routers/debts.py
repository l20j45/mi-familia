"""Debts between members, with kinds, due dates, notes and partial payments."""
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Debt, DebtPayment, Member, full_name
from app.ws import manager

router = APIRouter(prefix="/api/debts", tags=["debts"])

KINDS = {
    "familiar": "👨‍👩‍👧 Familiar",
    "prestamo": "🏦 Préstamo",
    "tarjeta": "💳 Tarjeta",
    "servicio": "🧾 Servicio",
}


class DebtInput(BaseModel):
    lender_id: int  # who paid
    debtor_id: int  # who owes
    amount: float
    description: str = ""
    kind: str = "familiar"
    notes: str = ""
    due_date: date | None = None
    day: date | None = None

    @field_validator("kind")
    @classmethod
    def valid_kind(cls, v: str) -> str:
        if v not in KINDS:
            raise ValueError("Tipo de deuda inválido")
        return v


class DebtPatch(BaseModel):
    description: str | None = None
    kind: str | None = None
    notes: str | None = None
    due_date: date | None = None
    amount: float | None = None


class PaymentInput(BaseModel):
    amount: float
    day: date | None = None
    notes: str = ""


def _payments(debt_id: int, session: SessionDep) -> list[dict]:
    rows = session.exec(
        select(DebtPayment)
        .where(DebtPayment.debt_id == debt_id)
        .order_by(DebtPayment.day.desc(), DebtPayment.id.desc())
    ).all()
    return [
        {
            "id": p.id,
            "amount": p.amount,
            "day": p.day.isoformat(),
            "notes": p.notes,
        }
        for p in rows
    ]


def _serialize(d: Debt, session: SessionDep, with_payments: bool = True) -> dict:
    lender = session.get(Member, d.lender_id)
    debtor = session.get(Member, d.debtor_id)
    payments = _payments(d.id, session)
    paid = round(sum(p["amount"] for p in payments), 2)
    if d.settled:
        paid = d.amount
    remaining = 0.0 if d.settled else round(max(0.0, d.amount - paid), 2)
    due_soon = overdue = None
    if d.due_date and not d.settled:
        days = (d.due_date - date.today()).days
        overdue = days < 0
        due_soon = 0 <= days <= 7
    out = {
        "id": d.id,
        "lender_id": d.lender_id,
        "lender_name": full_name(lender) if lender else "?",
        "lender_color": lender.color if lender else "#64748b",
        "debtor_id": d.debtor_id,
        "debtor_name": full_name(debtor) if debtor else "?",
        "debtor_color": debtor.color if debtor else "#64748b",
        "amount": d.amount,
        "paid": paid,
        "remaining": remaining,
        "pct": round(min(100.0, paid / d.amount * 100), 1) if d.amount else 0,
        "description": d.description,
        "kind": d.kind,
        "kind_label": KINDS.get(d.kind, d.kind),
        "notes": d.notes,
        "due_date": d.due_date.isoformat() if d.due_date else None,
        "due_soon": due_soon,
        "overdue": overdue,
        "settled": d.settled,
        "day": d.day.isoformat(),
    }
    if with_payments:
        out["payments"] = payments
    return out


@router.get("")
def list_debts(session: SessionDep, _: CurrentMember) -> dict:
    rows = session.exec(select(Debt).order_by(Debt.settled, Debt.day.desc())).all()
    debts = [_serialize(d, session) for d in rows]

    balance: dict[int, float] = {}
    for d in debts:
        if d["settled"]:
            continue
        balance[d["debtor_id"]] = round(balance.get(d["debtor_id"], 0) - d["remaining"], 2)
        balance[d["lender_id"]] = round(balance.get(d["lender_id"], 0) + d["remaining"], 2)
    balances = []
    for m in session.exec(select(Member)).all():
        if abs(balance.get(m.id, 0)) > 0.005:
            balances.append({
                "member_id": m.id,
                "name": m.name,
                "color": m.color,
                "amount": balance[m.id],
            })

    pending = [d for d in debts if not d["settled"]]
    return {
        "debts": debts,
        "balances": balances,
        "summary": {
            "pending_total": round(sum(d["remaining"] for d in pending), 2),
            "overdue": len([d for d in pending if d["overdue"]]),
            "due_soon": len([d for d in pending if d["due_soon"]]),
            "settled": len([d for d in debts if d["settled"]]),
        },
        "kinds": KINDS,
    }


@router.post("")
async def create_debt(
    body: DebtInput, session: SessionDep, member: CurrentMember
) -> dict:
    if body.amount <= 0:
        raise HTTPException(status_code=422, detail="El importe debe ser mayor que cero")
    if body.lender_id == body.debtor_id:
        raise HTTPException(
            status_code=422, detail="El prestamista y el deudor no pueden ser el mismo"
        )
    if session.get(Member, body.lender_id) is None or session.get(Member, body.debtor_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    debt = Debt(
        lender_id=body.lender_id,
        debtor_id=body.debtor_id,
        amount=round(body.amount, 2),
        description=body.description.strip(),
        kind=body.kind,
        notes=body.notes.strip(),
        due_date=body.due_date,
        day=body.day or date.today(),
        created_by=member.id,
    )
    session.add(debt)
    session.commit()
    session.refresh(debt)
    data = _serialize(debt, session)
    await manager.broadcast("debt.created", data)
    return data


@router.patch("/{debt_id}")
async def update_debt(
    debt_id: int, body: DebtPatch, session: SessionDep, _: CurrentMember
) -> dict:
    debt = session.get(Debt, debt_id)
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada")
    if body.description is not None:
        debt.description = body.description.strip()
    if body.kind is not None:
        if body.kind not in KINDS:
            raise HTTPException(status_code=422, detail="Tipo de deuda inválido")
        debt.kind = body.kind
    if body.notes is not None:
        debt.notes = body.notes.strip()
    if "due_date" in body.model_fields_set:
        debt.due_date = body.due_date
    if body.amount is not None:
        if body.amount <= 0:
            raise HTTPException(status_code=422, detail="El importe debe ser mayor que cero")
        debt.amount = round(body.amount, 2)
    session.add(debt)
    session.commit()
    session.refresh(debt)
    data = _serialize(debt, session)
    await manager.broadcast("debt.updated", data)
    return data


@router.post("/{debt_id}/payments")
async def add_payment(
    debt_id: int, body: PaymentInput, session: SessionDep, member: CurrentMember
) -> dict:
    debt = session.get(Debt, debt_id)
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada")
    if body.amount <= 0:
        raise HTTPException(status_code=422, detail="El abono debe ser mayor que cero")
    current = _serialize(debt, session)
    if body.amount > current["remaining"] + 0.005:
        raise HTTPException(
            status_code=422,
            detail=f"El abono supera lo pendiente ({current['remaining']:.2f})",
        )
    pay = DebtPayment(
        debt_id=debt_id,
        amount=round(body.amount, 2),
        day=body.day or date.today(),
        notes=body.notes.strip(),
        created_by=member.id,
    )
    session.add(pay)
    session.commit()
    session.refresh(pay)

    # si ya no queda nada pendiente, la deuda se liquida sola
    after = _serialize(debt, session, with_payments=False)
    if after["remaining"] <= 0.005:
        debt.settled = True
        session.add(debt)
        session.commit()
        session.refresh(debt)

    data = _serialize(debt, session)
    await manager.broadcast("debt.updated", data)
    return data


@router.delete("/payments/{payment_id}")
async def delete_payment(payment_id: int, session: SessionDep, _: CurrentMember) -> dict:
    pay = session.get(DebtPayment, payment_id)
    if pay is None:
        raise HTTPException(status_code=404, detail="Abono no encontrado")
    debt = session.get(Debt, pay.debt_id)
    session.delete(pay)
    if debt is not None and debt.settled:
        # al quitar un abono, la deuda vuelve a pendiente
        debt.settled = False
        session.add(debt)
    session.commit()
    if debt is None:
        return {"ok": True}
    session.refresh(debt)
    data = _serialize(debt, session)
    await manager.broadcast("debt.updated", data)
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
    data = _serialize(debt, session)
    await manager.broadcast("debt.updated", data)
    return data


@router.post("/{debt_id}/reopen")
async def reopen(debt_id: int, session: SessionDep, _: CurrentMember) -> dict:
    debt = session.get(Debt, debt_id)
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada")
    debt.settled = False
    session.add(debt)
    session.commit()
    session.refresh(debt)
    data = _serialize(debt, session)
    await manager.broadcast("debt.updated", data)
    return data


@router.delete("/{debt_id}")
async def delete_debt(debt_id: int, session: SessionDep, _: CurrentMember) -> dict:
    debt = session.get(Debt, debt_id)
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada")
    for pay in session.exec(select(DebtPayment).where(DebtPayment.debt_id == debt_id)).all():
        session.delete(pay)
    session.delete(debt)
    session.commit()
    await manager.broadcast("debt.deleted", {"id": debt_id})
    return {"ok": True}
