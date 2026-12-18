"""Debts between members, with kinds, due dates, notes and partial payments."""
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Debt, DebtPayment, DebtPerson, Member, full_name
from app.ws import manager

router = APIRouter(prefix="/api/debts", tags=["debts"])

KINDS = {
    "familiar": "Familiar",
    "prestamo": "Préstamo",
    "tarjeta": "Tarjeta de crédito",
    "meses": "Meses sin intereses",
    "servicio": "Servicio",
}
EXTERNAL_COLOR = "#64748b"


class DebtInput(BaseModel):
    lender_id: int | None = None  # miembro que prestó / pagó
    debtor_id: int | None = None  # miembro que debe
    lender_person_id: int | None = None  # persona externa que prestó
    debtor_person_id: int | None = None  # persona externa que debe
    amount: float
    description: str = ""
    kind: str = "familiar"
    installments: int = 0  # meses sin intereses (0 = no aplica)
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
    installments: int | None = None
    notes: str | None = None
    due_date: date | None = None
    amount: float | None = None


class PersonInput(BaseModel):
    name: str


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


def _party(
    session: SessionDep, member_id: int | None, person_id: int | None, fallback: str = "?"
) -> dict:
    if member_id is not None:
        member = session.get(Member, member_id)
        return {
            "id": member_id,
            "person_id": None,
            "name": full_name(member) if member else fallback,
            "color": member.color if member else EXTERNAL_COLOR,
            "external": False,
        }
    if person_id is not None:
        person = session.get(DebtPerson, person_id)
        return {
            "id": None,
            "person_id": person_id,
            "name": person.name if person else fallback,
            "color": EXTERNAL_COLOR,
            "external": True,
        }
    return {"id": None, "person_id": None, "name": fallback, "color": EXTERNAL_COLOR, "external": True}


def _serialize(d: Debt, session: SessionDep, with_payments: bool = True) -> dict:
    lender = _party(session, d.lender_id, d.lender_person_id, "?")
    debtor = _party(session, d.debtor_id, d.debtor_person_id, "?")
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
    installments = d.installments if d.kind == "meses" and d.installments > 0 else 0
    monthly_amount = round(d.amount / installments, 2) if installments else None
    installments_paid = 0
    if installments and monthly_amount:
        installments_paid = installments if d.settled else min(
            installments, int((paid + 0.005) / (d.amount / installments))
        )
    out = {
        "id": d.id,
        "lender_id": lender["id"],
        "lender_person_id": lender["person_id"],
        "lender_name": lender["name"],
        "lender_color": lender["color"],
        "lender_external": lender["external"],
        "debtor_id": debtor["id"],
        "debtor_person_id": debtor["person_id"],
        "debtor_name": debtor["name"],
        "debtor_color": debtor["color"],
        "debtor_external": debtor["external"],
        "amount": d.amount,
        "paid": paid,
        "remaining": remaining,
        "pct": round(min(100.0, paid / d.amount * 100), 1) if d.amount else 0,
        "description": d.description,
        "kind": d.kind,
        "kind_label": KINDS.get(d.kind, d.kind),
        "installments": installments,
        "monthly_amount": monthly_amount,
        "installments_paid": installments_paid,
        "installments_left": max(0, installments - installments_paid) if installments else 0,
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


def _people(session: SessionDep) -> list[dict]:
    rows = session.exec(select(DebtPerson)).all()
    return [
        {"id": p.id, "name": p.name}
        for p in sorted(rows, key=lambda p: (p.name or "").casefold())
    ]


def _check_parties(
    session: SessionDep,
    lender_id: int | None,
    lender_person_id: int | None,
    debtor_id: int | None,
    debtor_person_id: int | None,
) -> None:
    if (lender_id is None) == (lender_person_id is None):
        raise HTTPException(status_code=422, detail="Indica quién prestó")
    if (debtor_id is None) == (debtor_person_id is None):
        raise HTTPException(status_code=422, detail="Indica quién debe")
    if lender_id is not None and session.get(Member, lender_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    if debtor_id is not None and session.get(Member, debtor_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    if lender_person_id is not None and session.get(DebtPerson, lender_person_id) is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    if debtor_person_id is not None and session.get(DebtPerson, debtor_person_id) is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    if lender_id is not None and debtor_id is not None and lender_id == debtor_id:
        raise HTTPException(
            status_code=422, detail="El prestamista y el deudor no pueden ser el mismo"
        )
    if (
        lender_person_id is not None
        and debtor_person_id is not None
        and lender_person_id == debtor_person_id
    ):
        raise HTTPException(
            status_code=422, detail="El prestamista y el deudor no pueden ser el mismo"
        )


def _check_installments(kind: str, installments: int) -> int:
    if kind == "meses":
        if installments < 2 or installments > 120:
            raise HTTPException(
                status_code=422, detail="Indica el número de meses (entre 2 y 120)"
            )
        return installments
    return 0


@router.get("")
def list_debts(session: SessionDep, _: CurrentMember) -> dict:
    rows = session.exec(select(Debt).order_by(Debt.settled, Debt.day.desc())).all()
    debts = [_serialize(d, session) for d in rows]

    balance: dict[int, float] = {}
    for d in debts:
        if d["settled"]:
            continue
        # Los préstamos con alguien fuera de la app no entran en el balance
        # interno entre miembros.
        if d["debtor_id"] is None or d["lender_id"] is None:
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
        "people": _people(session),
    }


@router.get("/people")
def list_people(session: SessionDep, _: CurrentMember) -> list[dict]:
    return _people(session)


@router.post("/people")
async def create_person(
    body: PersonInput, session: SessionDep, member: CurrentMember
) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="El nombre es obligatorio")
    if len(name) > 60:
        raise HTTPException(status_code=422, detail="El nombre es demasiado largo")
    existing = session.exec(select(DebtPerson)).all()
    if any((p.name or "").casefold() == name.casefold() for p in existing):
        raise HTTPException(status_code=409, detail="Esa persona ya existe")
    person = DebtPerson(name=name, created_by=member.id)
    session.add(person)
    session.commit()
    session.refresh(person)
    data = {"id": person.id, "name": person.name}
    await manager.broadcast("debt.person", data)
    return data


@router.delete("/people/{person_id}")
async def delete_person(
    person_id: int, session: SessionDep, _: CurrentMember
) -> dict:
    person = session.get(DebtPerson, person_id)
    if person is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    used = session.exec(
        select(Debt).where(
            (Debt.lender_person_id == person_id) | (Debt.debtor_person_id == person_id)
        )
    ).all()
    if used:
        raise HTTPException(
            status_code=400, detail="La persona tiene deudas asociadas; no se puede borrar"
        )
    session.delete(person)
    session.commit()
    await manager.broadcast("debt.person.deleted", {"id": person_id})
    return {"ok": True}


@router.post("")
async def create_debt(
    body: DebtInput, session: SessionDep, member: CurrentMember
) -> dict:
    if body.amount <= 0:
        raise HTTPException(status_code=422, detail="El importe debe ser mayor que cero")
    _check_parties(
        session,
        body.lender_id,
        body.lender_person_id,
        body.debtor_id,
        body.debtor_person_id,
    )
    installments = _check_installments(body.kind, body.installments)
    debt = Debt(
        lender_id=body.lender_id,
        debtor_id=body.debtor_id,
        lender_person_id=body.lender_person_id,
        debtor_person_id=body.debtor_person_id,
        amount=round(body.amount, 2),
        description=body.description.strip(),
        kind=body.kind,
        installments=installments,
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
    new_kind = body.kind if body.kind is not None else debt.kind
    new_installments = (
        body.installments if body.installments is not None else debt.installments
    )
    if body.kind is not None or body.installments is not None:
        debt.installments = _check_installments(new_kind, new_installments)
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
