from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import ListItem, ListItemNote, Member, TaskList
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/lists", tags=["lists"])


class ListInput(BaseModel):
    name: str
    kind: str = "todo"  # shopping | todo | categorías libres creadas por el usuario
    rotates: bool = False
    private: bool = False  # solo la ve quien la crea


class ItemInput(BaseModel):
    text: str
    member_id: int | None = None


class ItemPatch(BaseModel):
    text: str | None = None
    done: bool | None = None
    status: str | None = None
    member_id: int | None = None


class ListPatch(BaseModel):
    name: str | None = None
    private: bool | None = None


class NoteInput(BaseModel):
    text: str


STATUSES = ("todo", "doing", "done")


class OrderInput(BaseModel):
    ids: list[int]


def _touch(lst: TaskList) -> None:
    """Marca la lista como movida (alimenta el recordatorio de lista parada)."""
    lst.updated_at = datetime.now(timezone.utc)


def _visible(lst: TaskList, member: Member) -> bool:
    return not lst.private or lst.created_by == member.id


def _get_list(list_id: int, session: SessionDep, member: Member) -> TaskList:
    lst = session.get(TaskList, list_id)
    if lst is None or not _visible(lst, member):
        raise HTTPException(status_code=404, detail="Lista no encontrada")
    return lst


async def _publish(lst: TaskList | None, type_: str, data: dict) -> None:
    await manager.broadcast(
        type_,
        data,
        only_member_id=lst.created_by if (lst is not None and lst.private) else None,
    )


def _serialize_list(lst: TaskList, session: SessionDep) -> dict:
    items = session.exec(
        select(ListItem)
        .where(ListItem.list_id == lst.id)
        .order_by(ListItem.done, ListItem.position, ListItem.id)
    ).all()
    return {
        "id": lst.id,
        "name": lst.name,
        "kind": lst.kind,
        "rotates": lst.rotates,
        "position": lst.position,
        "private": bool(lst.private),
        "created_by": lst.created_by,
        "items": [_serialize_item(i, session) for i in items],
    }


def _serialize_item(item: ListItem, session: SessionDep) -> dict:
    member = session.get(Member, item.member_id) if item.member_id else None
    creator = session.get(Member, item.created_by) if item.created_by else None
    notes = session.exec(
        select(ListItemNote)
        .where(ListItemNote.item_id == item.id)
        .order_by(ListItemNote.created_at, ListItemNote.id)
    ).all()
    return {
        "id": item.id,
        "list_id": item.list_id,
        "text": item.text,
        "done": item.done,
        "status": item.status,
        "member_id": item.member_id,
        "member_name": member.name if member else None,
        "member_color": member.color if member else None,
        "created_by": item.created_by or None,
        "created_by_name": creator.name if creator else None,
        "created_by_color": creator.color if creator else None,
        "created_by_avatar": (
            f"/api/media/{creator.avatar}" if creator and creator.avatar else ""
        ),
        "notes": [_serialize_note(note, session) for note in notes],
    }


def _serialize_note(note: ListItemNote, session: SessionDep) -> dict:
    member = session.get(Member, note.member_id) if note.member_id else None
    return {
        "id": note.id,
        "item_id": note.item_id,
        "member_id": note.member_id,
        "member_name": member.name if member else "",
        "member_color": member.color if member else None,
        "member_avatar": (
            f"/api/media/{member.avatar}" if member and member.avatar else ""
        ),
        "text": note.text,
        "created_at": note.created_at.isoformat() if note.created_at else None,
    }


@router.get("")
def list_lists(session: SessionDep, member: CurrentMember) -> list[dict]:
    rows = session.exec(select(TaskList).order_by(TaskList.position, TaskList.id)).all()
    return [_serialize_list(lst, session) for lst in rows if _visible(lst, member)]


@router.post("")
async def create_list(
    body: ListInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.kind.strip() or len(body.kind.strip()) > 24:
        raise HTTPException(status_code=422, detail="Tipo de lista inválido")
    positions = [lst.position for lst in session.exec(select(TaskList)).all()]
    lst = TaskList(
        name=body.name.strip(),
        kind=body.kind.strip().lower(),
        rotates=body.rotates,
        private=body.private,
        position=(max(positions) + 1) if positions else 0,
        created_by=member.id,
    )
    session.add(lst)
    session.commit()
    session.refresh(lst)
    data = _serialize_list(lst, session)
    await _publish(lst, "list.created", data)
    return data


@router.patch("/order")
async def reorder_lists(
    body: OrderInput, session: SessionDep, member: CurrentMember
) -> dict:
    """Orden manual de las listas: el índice del array pasa a ser la posición."""
    ids = list(body.ids)
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Hay listas repetidas")
    existing = session.exec(select(TaskList).where(TaskList.id.in_(ids))).all()
    found = {lst.id: lst for lst in existing if _visible(lst, member)}
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(
            status_code=404, detail=f"Lista no encontrada: {missing[0]}"
        )
    for index, list_id in enumerate(ids):
        lst = found[list_id]
        lst.position = index
        session.add(lst)
    session.commit()
    has_private = any(lst.private for lst in found.values())
    if not has_private:
        await manager.broadcast("lists.reordered", {"ids": ids})
    else:
        # Quien reordena ve todas sus listas; el resto solo las compartidas.
        public_ids = [i for i in ids if not found[i].private]
        await manager.broadcast(
            "lists.reordered", {"ids": ids}, only_member_id=member.id
        )
        if public_ids:
            await manager.broadcast(
                "lists.reordered", {"ids": public_ids}, except_member_id=member.id
            )
    return {"ok": True}


@router.patch("/{list_id}")
async def update_list(
    list_id: int, body: ListPatch, session: SessionDep, member: CurrentMember
) -> dict:
    """Renombrar o cambiar la privacidad de una lista."""
    lst = _get_list(list_id, session, member)
    was_private = bool(lst.private)
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="El nombre es obligatorio")
        lst.name = name
        _touch(lst)
        session.add(lst)
        session.commit()
        session.refresh(lst)
    if body.private is not None and bool(body.private) != was_private:
        if lst.created_by != member.id:
            raise HTTPException(
                status_code=403,
                detail="Solo quien creó la lista puede cambiar su privacidad",
            )
        lst.private = bool(body.private)
        lst.updated_at = datetime.now(timezone.utc)
        session.add(lst)
        session.commit()
        session.refresh(lst)
    data = _serialize_list(lst, session)
    if lst.private:
        await manager.broadcast("list.updated", data, only_member_id=lst.created_by)
        if not was_private:
            # Al volverse privada deja de existir para el resto.
            await manager.broadcast(
                "list.deleted", {"id": lst.id}, except_member_id=lst.created_by
            )
    else:
        await manager.broadcast("list.updated", data)
    return data


@router.delete("/{list_id}")
async def delete_list(
    list_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    lst = _get_list(list_id, session, member)
    items = session.exec(select(ListItem).where(ListItem.list_id == list_id)).all()
    for item in items:
        for note in session.exec(
            select(ListItemNote).where(ListItemNote.item_id == item.id)
        ).all():
            session.delete(note)
        session.delete(item)
    was_private = bool(lst.private)
    owner_id = lst.created_by
    session.delete(lst)
    session.commit()
    await manager.broadcast(
        "list.deleted",
        {"id": list_id},
        only_member_id=owner_id if was_private else None,
    )
    return {"ok": True}


@router.post("/{list_id}/items")
async def add_item(
    list_id: int, body: ItemInput, session: SessionDep, member: CurrentMember
) -> dict:
    lst = _get_list(list_id, session, member)
    if not body.text.strip():
        raise HTTPException(status_code=422, detail="El texto es obligatorio")
    count = len(
        session.exec(select(ListItem).where(ListItem.list_id == list_id)).all()
    )
    item = ListItem(
        list_id=list_id,
        text=body.text.strip(),
        member_id=body.member_id,
        position=count,
        created_by=member.id,
    )
    _touch(lst)
    session.add(lst)
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize_item(item, session)
    await _publish(lst, "item.created", data)
    if lst.kind == "shopping" and not lst.private:
        try:
            push_utils.notify_all_except(
                member.id, lst.name, f"{member.name} añadió: {item.text}", area="lists"
            )
        except Exception:  # el aviso es best-effort: nunca rompe la petición
            pass
    return data


@router.post("/{list_id}/rotate")
async def rotate_list(
    list_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    """Chore rotation: assign all unassigned pending items to the next member in turn."""
    lst = _get_list(list_id, session, member)
    if not lst.rotates:
        raise HTTPException(status_code=400, detail="Esta lista no tiene rotación activada")
    if lst.private:
        owner = session.get(Member, lst.created_by)
        members = [owner] if owner is not None else []
    else:
        members = session.exec(select(Member).order_by(Member.id)).all()
    if not members:
        raise HTTPException(status_code=400, detail="No hay miembros en la familia")

    idx = lst.rotation_index % len(members)
    target = members[idx]
    pending = session.exec(
        select(ListItem).where(ListItem.list_id == list_id, ListItem.done == False)  # noqa: E712
    ).all()
    assigned = 0
    for item in pending:
        item.member_id = target.id
        session.add(item)
        assigned += 1
    lst.rotation_index = idx + 1
    _touch(lst)
    session.add(lst)
    session.commit()
    for item in pending:
        session.refresh(item)
        await _publish(lst, "item.updated", _serialize_item(item, session))
    await _publish(lst, "list.rotated", {
        "list_id": list_id, "assigned_to": target.name, "count": assigned,
    })
    return {"assigned_to": target.name, "count": assigned}


@router.patch("/items/{item_id}")
async def patch_item(
    item_id: int, body: ItemPatch, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(ListItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    parent = _get_list(item.list_id, session, member)
    if body.text is not None and body.text.strip():
        item.text = body.text.strip()
    if body.status is not None:
        if body.status not in STATUSES:
            raise HTTPException(status_code=422, detail="Estado inválido")
        item.status = body.status
        item.done = body.status == "done"
    if body.done is not None:
        item.done = body.done
        if body.done:
            item.status = "done"
        elif item.status == "done":
            item.status = "todo"
    if body.member_id is not None or "member_id" in body.model_fields_set:
        item.member_id = body.member_id
    session.add(item)
    _touch(parent)
    session.add(parent)
    session.commit()
    session.refresh(item)
    data = _serialize_item(item, session)
    await _publish(parent, "item.updated", data)
    return data


@router.delete("/items/{item_id}")
async def delete_item(item_id: int, session: SessionDep, member: CurrentMember) -> dict:
    item = session.get(ListItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    lst = _get_list(item.list_id, session, member)
    _touch(lst)
    session.add(lst)
    for note in session.exec(
        select(ListItemNote).where(ListItemNote.item_id == item_id)
    ).all():
        session.delete(note)
    session.delete(item)
    session.commit()
    await _publish(lst, "item.deleted", {"id": item_id, "list_id": item.list_id})
    return {"ok": True}


@router.post("/items/{item_id}/notes")
async def add_note(
    item_id: int, body: NoteInput, session: SessionDep, member: CurrentMember
) -> dict:
    """Seguimiento de un elemento: queda firmado con quien lo escribió."""
    item = session.get(ListItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    lst = _get_list(item.list_id, session, member)
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Escribe el seguimiento")
    session.add(ListItemNote(item_id=item_id, member_id=member.id, text=text))
    _touch(lst)
    session.add(lst)
    session.commit()
    session.refresh(item)
    data = _serialize_item(item, session)
    await _publish(lst, "item.updated", data)
    return data


@router.delete("/notes/{note_id}")
async def delete_note(note_id: int, session: SessionDep, member: CurrentMember) -> dict:
    note = session.get(ListItemNote, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Seguimiento no encontrado")
    if note.member_id != member.id and not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo quien lo escribió (o el administrador) puede borrarlo"
        )
    item = session.get(ListItem, note.item_id)
    lst = _get_list(item.list_id, session, member) if item else None
    session.delete(note)
    session.commit()
    data = _serialize_item(item, session) if item else None
    if data is not None:
        await _publish(lst, "item.updated", data)
    return data or {"ok": True}
