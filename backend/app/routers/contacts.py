from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import Contact
from app.ws import manager

router = APIRouter(prefix="/api/contacts", tags=["contacts"])


class ContactInput(BaseModel):
    name: str
    relation: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    notes: str = ""


def _serialize(c: Contact) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "relation": c.relation,
        "phone": c.phone,
        "email": c.email,
        "address": c.address,
        "notes": c.notes,
    }


@router.get("")
def list_contacts(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(Contact).order_by(Contact.name)).all()
    return [_serialize(c) for c in rows]


@router.post("")
async def create_contact(
    body: ContactInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.name.strip():
        raise HTTPException(status_code=422, detail="El nombre es obligatorio")
    contact = Contact(**body.model_dump(), created_by=member.id)
    session.add(contact)
    session.commit()
    session.refresh(contact)
    data = _serialize(contact)
    await manager.broadcast("contact.created", data)
    return data


@router.patch("/{contact_id}")
async def update_contact(
    contact_id: int, body: ContactInput, session: SessionDep, _: CurrentMember
) -> dict:
    contact = session.get(Contact, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="Contacto no encontrado")
    for key, value in body.model_dump().items():
        setattr(contact, key, value)
    session.add(contact)
    session.commit()
    session.refresh(contact)
    data = _serialize(contact)
    await manager.broadcast("contact.updated", data)
    return data


@router.delete("/{contact_id}")
async def delete_contact(contact_id: int, session: SessionDep, _: CurrentMember) -> dict:
    contact = session.get(Contact, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="Contacto no encontrado")
    session.delete(contact)
    session.commit()
    await manager.broadcast("contact.deleted", {"id": contact_id})
    return {"ok": True}
