from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import ListItem, Member, TaskList
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/lists", tags=["lists"])


class ListInput(BaseModel):
    name: str
    kind: str = "todo"  # shopping | todo | categorías libres creadas por el usuario
    rotates: bool = False


class ItemInput(BaseModel):
    text: str
    member_id: int | None = None


class ItemPatch(BaseModel):
    text: str | None = None
    done: bool | None = None
    member_id: int | None = None


class OrderInput(BaseModel):
    ids: list[int]


def _touch(lst: TaskList) -> None:
    """Marca la lista como movida (alimenta el recordatorio de lista parada)."""
    lst.updated_at = datetime.now(timezone.utc)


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
        "items": [_serialize_item(i, session) for i in items],
    }


def _serialize_item(item: ListItem, session: SessionDep) -> dict:
    member = session.get(Member, item.member_id) if item.member_id else None
    return {
        "id": item.id,
        "list_id": item.list_id,
        "text": item.text,
        "done": item.done,
        "member_id": item.member_id,
        "member_name": member.name if member else None,
        "member_color": member.color if member else None,
    }


@router.get("")
def list_lists(session: SessionDep, _: CurrentMember) -> list[dict]:
    lists = session.exec(select(TaskList).order_by(TaskList.position, TaskList.id)).all()
    return [_serialize_list(lst, session) for lst in lists]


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
        position=(max(positions) + 1) if positions else 0,
        created_by=member.id,
    )
    session.add(lst)
    session.commit()
    session.refresh(lst)
    data = _serialize_list(lst, session)
    await manager.broadcast("list.created", data)
    return data


@router.patch("/order")
async def reorder_lists(
    body: OrderInput, session: SessionDep, _: CurrentMember
) -> dict:
    """Orden manual de las listas: el índice del array pasa a ser la posición."""
    ids = list(body.ids)
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Hay listas repetidas")
    existing = session.exec(select(TaskList).where(TaskList.id.in_(ids))).all()
    found = {lst.id: lst for lst in existing}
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
    await manager.broadcast("lists.reordered", {"ids": ids})
    return {"ok": True}


@router.delete("/{list_id}")
async def delete_list(list_id: int, session: SessionDep, _: CurrentMember) -> dict:
    lst = session.get(TaskList, list_id)
    if lst is None:
        raise HTTPException(status_code=404, detail="Lista no encontrada")
    for item in session.exec(select(ListItem).where(ListItem.list_id == list_id)).all():
        session.delete(item)
    session.delete(lst)
    session.commit()
    await manager.broadcast("list.deleted", {"id": list_id})
    return {"ok": True}


@router.post("/{list_id}/items")
async def add_item(
    list_id: int, body: ItemInput, session: SessionDep, member: CurrentMember
) -> dict:
    lst = session.get(TaskList, list_id)
    if lst is None:
        raise HTTPException(status_code=404, detail="Lista no encontrada")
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
    await manager.broadcast("item.created", data)
    if lst.kind == "shopping":
        try:
            push_utils.notify_all_except(
                member.id, lst.name, f"{member.name} añadió: {item.text}"
            )
        except Exception:  # el aviso es best-effort: nunca rompe la petición
            pass
    return data


@router.post("/{list_id}/rotate")
async def rotate_list(
    list_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    """Chore rotation: assign all unassigned pending items to the next member in turn."""
    lst = session.get(TaskList, list_id)
    if lst is None:
        raise HTTPException(status_code=404, detail="Lista no encontrada")
    if not lst.rotates:
        raise HTTPException(status_code=400, detail="Esta lista no tiene rotación activada")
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
        await manager.broadcast("item.updated", _serialize_item(item, session))
    await manager.broadcast("list.rotated", {
        "list_id": list_id, "assigned_to": target.name, "count": assigned,
    })
    return {"assigned_to": target.name, "count": assigned}


@router.patch("/items/{item_id}")
async def patch_item(
    item_id: int, body: ItemPatch, session: SessionDep, _: CurrentMember
) -> dict:
    item = session.get(ListItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    if body.text is not None and body.text.strip():
        item.text = body.text.strip()
    if body.done is not None:
        item.done = body.done
    if body.member_id is not None or "member_id" in body.model_fields_set:
        item.member_id = body.member_id
    session.add(item)
    parent = session.get(TaskList, item.list_id)
    if parent is not None:
        _touch(parent)
        session.add(parent)
    session.commit()
    session.refresh(item)
    data = _serialize_item(item, session)
    await manager.broadcast("item.updated", data)
    return data


@router.delete("/items/{item_id}")
async def delete_item(item_id: int, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(ListItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    lst = session.get(TaskList, item.list_id)
    if lst is not None:
        _touch(lst)
        session.add(lst)
    session.delete(item)
    session.commit()
    await manager.broadcast("item.deleted", {"id": item_id, "list_id": item.list_id})
    return {"ok": True}
