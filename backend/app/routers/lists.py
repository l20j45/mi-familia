from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.media import media_url
from app.models import ListItem, ListItemNote, Member, Setting, TaskList
from app.points import award_item_points, balance, reverse_item_points
from app.routers import push as push_utils
from app.routers import gamification as gamification_utils
from app.ws import manager

router = APIRouter(prefix="/api/lists", tags=["lists"])


class ListInput(BaseModel):
    name: str
    kind: str = "todo"  # shopping | todo | categorías libres creadas por el usuario
    rotates: bool = False
    private: bool = False  # solo la ve quien la crea
    points_enabled: bool | None = None  # por defecto: solo listas de tareas


class ItemInput(BaseModel):
    text: str
    member_id: int | None = None
    points: int | None = None
    due_date: date | None = None


class ItemPatch(BaseModel):
    text: str | None = None
    done: bool | None = None
    status: str | None = None
    member_id: int | None = None
    points: int | None = None
    due_date: date | None = None


class ListPatch(BaseModel):
    name: str | None = None
    private: bool | None = None
    points_enabled: bool | None = None


class NoteInput(BaseModel):
    text: str


STATUSES = ("todo", "doing", "done")
DEFAULT_TASK_POINTS = 5
MAX_TASK_POINTS = 500


class OrderInput(BaseModel):
    ids: list[int]


def _validate_points(value: int | None) -> int | None:
    if value is None:
        return None
    points = int(value)
    if points < 0 or points > MAX_TASK_POINTS:
        raise HTTPException(
            status_code=422,
            detail=f"Los puntos deben estar entre 0 y {MAX_TASK_POINTS}",
        )
    return points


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


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _archive_days(session: SessionDep) -> int:
    setting = session.exec(select(Setting)).first()
    days = setting.list_archive_days if setting is not None else 7
    return max(1, min(365, int(days or 7)))


def _auto_archive(session: SessionDep) -> int:
    """Pasa al archivo lo hecho o eliminado hace más de N días."""
    days = _archive_days(session)
    now = _now()
    cutoff = _naive_utc(now) - timedelta(days=days)
    rows = session.exec(select(ListItem)).all()
    changed = 0
    for item in rows:
        if item.archived_at is not None:
            continue
        if item.deleted_at is not None:
            when = _naive_utc(item.deleted_at)
            if when is not None and when <= cutoff:
                item.archived_at = now
                session.add(item)
                changed += 1
        elif item.done:
            when = _naive_utc(item.done_at)
            if when is None:
                item.done_at = now
                session.add(item)
                changed += 1
            elif when <= cutoff:
                item.archived_at = now
                session.add(item)
                changed += 1
    if changed:
        session.commit()
    return changed


def _serialize_list(lst: TaskList, session: SessionDep) -> dict:
    items = session.exec(
        select(ListItem)
        .where(ListItem.list_id == lst.id)
        .order_by(ListItem.done, ListItem.position, ListItem.id)
    ).all()
    active = [i for i in items if i.deleted_at is None and i.archived_at is None]
    return {
        "id": lst.id,
        "name": lst.name,
        "kind": lst.kind,
        "rotates": lst.rotates,
        "position": lst.position,
        "private": bool(lst.private),
        "points_enabled": bool(lst.points_enabled),
        "created_by": lst.created_by,
        "items": [_serialize_item(i, session) for i in active],
    }


def _serialize_archive_item(item: ListItem, lst: TaskList, session: SessionDep) -> dict:
    data = _serialize_item(item, session)
    data.update(
        {
            "list_name": lst.name,
            "done": bool(item.done),
            "done_at": item.done_at.isoformat() if item.done_at else None,
            "deleted_at": item.deleted_at.isoformat() if item.deleted_at else None,
            "archived_at": item.archived_at.isoformat() if item.archived_at else None,
            "deleted": item.deleted_at is not None,
        }
    )
    return data


def _serialize_item(item: ListItem, session: SessionDep) -> dict:
    member = session.get(Member, item.member_id) if item.member_id else None
    creator = session.get(Member, item.created_by) if item.created_by else None
    notes = session.exec(
        select(ListItemNote)
        .where(ListItemNote.item_id == item.id)
        .order_by(ListItemNote.created_at, ListItemNote.id)
    ).all()
    done_by = session.get(Member, item.done_by) if item.done_by else None
    return {
        "id": item.id,
        "list_id": item.list_id,
        "text": item.text,
        "done": item.done,
        "status": item.status,
        "done_at": item.done_at.isoformat() if item.done_at else None,
        "points": int(item.points or 0),
        "awarded_points": int(item.awarded_points or 0),
        "awarded_to": item.awarded_to,
        "done_by": item.done_by,
        "done_by_name": done_by.name if done_by else None,
        "due_date": item.due_date.isoformat() if item.due_date else None,
        "member_id": item.member_id,
        "member_name": member.name if member else None,
        "member_color": member.color if member else None,
        "created_by": item.created_by or None,
        "created_by_name": creator.name if creator else None,
        "created_by_color": creator.color if creator else None,
        "created_by_avatar": media_url(creator.avatar) if creator else "",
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
        "member_avatar": media_url(member.avatar) if member else "",
        "text": note.text,
        "created_at": note.created_at.isoformat() if note.created_at else None,
    }


@router.get("")
def list_lists(session: SessionDep, member: CurrentMember) -> list[dict]:
    _auto_archive(session)
    rows = session.exec(select(TaskList).order_by(TaskList.position, TaskList.id)).all()
    return [_serialize_list(lst, session) for lst in rows if _visible(lst, member)]


@router.get("/archive")
def list_archive(
    session: SessionDep, member: CurrentMember, list_id: int | None = None
) -> list[dict]:
    """Elementos ya archivados (hechos o eliminados hace más de N días)."""
    _auto_archive(session)
    if list_id is not None:
        lists = [_get_list(list_id, session, member)]
    else:
        lists = [
            lst
            for lst in session.exec(
                select(TaskList).order_by(TaskList.position, TaskList.id)
            ).all()
            if _visible(lst, member)
        ]
    if not lists:
        return []
    by_id = {lst.id: lst for lst in lists}
    rows = session.exec(
        select(ListItem).where(ListItem.list_id.in_(list(by_id)))
    ).all()
    archived = [i for i in rows if i.archived_at is not None]
    archived.sort(
        key=lambda i: i.archived_at.isoformat() if i.archived_at else "", reverse=True
    )
    return [_serialize_archive_item(i, by_id[i.list_id], session) for i in archived]


@router.post("")
async def create_list(
    body: ListInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.kind.strip() or len(body.kind.strip()) > 24:
        raise HTTPException(status_code=422, detail="Tipo de lista inválido")
    positions = [lst.position for lst in session.exec(select(TaskList)).all()]
    kind = body.kind.strip().lower()
    points_enabled = (
        bool(body.points_enabled) if body.points_enabled is not None else kind == "todo"
    )
    lst = TaskList(
        name=body.name.strip(),
        kind=kind,
        rotates=body.rotates,
        private=body.private,
        points_enabled=points_enabled,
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
    changed = False
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="El nombre es obligatorio")
        lst.name = name
        _touch(lst)
        changed = True
    if body.private is not None and bool(body.private) != was_private:
        if lst.created_by != member.id:
            raise HTTPException(
                status_code=403,
                detail="Solo quien creó la lista puede cambiar su privacidad",
            )
        lst.private = bool(body.private)
        _touch(lst)
        changed = True
    if body.points_enabled is not None and bool(body.points_enabled) != bool(lst.points_enabled):
        lst.points_enabled = bool(body.points_enabled)
        _touch(lst)
        changed = True
    if changed:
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
    points = _validate_points(body.points)
    if points is None:
        points = DEFAULT_TASK_POINTS if lst.points_enabled else 0
    item = ListItem(
        list_id=list_id,
        text=body.text.strip(),
        member_id=body.member_id,
        points=points,
        due_date=body.due_date,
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


@router.post("/{list_id}/archive-done")
async def archive_done(
    list_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    """Manda al archivo los elementos hechos de la lista ahora mismo."""
    lst = _get_list(list_id, session, member)
    _auto_archive(session)
    rows = session.exec(select(ListItem).where(ListItem.list_id == list_id)).all()
    now = _now()
    targets = [
        i for i in rows
        if i.done and i.archived_at is None and i.deleted_at is None
    ]
    for item in targets:
        item.archived_at = now
        if item.done_at is None:
            item.done_at = now
        session.add(item)
    if targets:
        _touch(lst)
        session.add(lst)
        session.commit()
        for item in targets:
            await _publish(lst, "item.deleted", {"id": item.id, "list_id": list_id})
    return {"archived": len(targets)}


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
    if item is None or item.archived_at is not None or item.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    parent = _get_list(item.list_id, session, member)
    now = _now()
    was_done = bool(item.done)
    if body.text is not None and body.text.strip():
        item.text = body.text.strip()
    if body.status is not None:
        if body.status not in STATUSES:
            raise HTTPException(status_code=422, detail="Estado inválido")
        item.status = body.status
        item.done = body.status == "done"
        item.done_at = (item.done_at or now) if item.done else None
    if body.done is not None:
        item.done = body.done
        if body.done:
            item.status = "done"
            item.done_at = item.done_at or now
        else:
            if item.status == "done":
                item.status = "todo"
            item.done_at = None
    if body.points is not None:
        item.points = _validate_points(body.points) or 0
    if body.member_id is not None or "member_id" in body.model_fields_set:
        item.member_id = body.member_id
    if "due_date" in body.model_fields_set:
        item.due_date = body.due_date
    points_events: list[dict] = []
    is_done = bool(item.done)
    if is_done and not was_done:
        item.done_by = member.id
        entry, _target = award_item_points(session, item, parent, actor_id=member.id)
        if entry is not None:
            points_events.append({"member_id": entry.member_id, "delta": entry.delta})
    elif not is_done and was_done:
        item.done_by = None
        entry = reverse_item_points(session, item, actor_id=member.id)
        if entry is not None:
            points_events.append({"member_id": entry.member_id, "delta": entry.delta})
    session.add(item)
    _touch(parent)
    session.add(parent)
    session.commit()
    session.refresh(item)
    data = _serialize_item(item, session)
    await _publish(parent, "item.updated", data)
    for event in points_events:
        event["balance"] = balance(session, event["member_id"])
        await manager.broadcast("points.updated", event)
    await gamification_utils.evaluate_and_publish(session)
    return data


@router.delete("/items/{item_id}")
async def delete_item(item_id: int, session: SessionDep, member: CurrentMember) -> dict:
    item = session.get(ListItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    lst = _get_list(item.list_id, session, member)
    if item.archived_at is not None or item.deleted_at is not None:
        # Eliminar desde el archivo (o purgar un borrado): definitivo.
        for note in session.exec(
            select(ListItemNote).where(ListItemNote.item_id == item_id)
        ).all():
            session.delete(note)
        session.delete(item)
        session.commit()
        await _publish(lst, "item.deleted", {"id": item_id, "list_id": item.list_id})
        return {"ok": True}
    # Borrado suave: desaparece de la lista y pasa al archivo tras N días.
    _touch(lst)
    session.add(lst)
    item.deleted_at = _now()
    session.add(item)
    session.commit()
    await _publish(lst, "item.deleted", {"id": item_id, "list_id": item.list_id})
    return {"ok": True}


@router.post("/items/{item_id}/restore")
async def restore_item(item_id: int, session: SessionDep, member: CurrentMember) -> dict:
    item = session.get(ListItem, item_id)
    if item is None or item.archived_at is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado en el archivo")
    lst = _get_list(item.list_id, session, member)
    count = len(
        session.exec(select(ListItem).where(ListItem.list_id == item.list_id)).all()
    )
    item.archived_at = None
    item.deleted_at = None
    if item.done or item.awarded_points:
        item.done_by = None
        entry = reverse_item_points(session, item, actor_id=member.id)
        if entry is not None:
            session.flush()
    else:
        entry = None
    item.done = False
    item.status = "todo"
    item.done_at = None
    item.position = count
    session.add(item)
    _touch(lst)
    session.add(lst)
    session.commit()
    session.refresh(item)
    data = _serialize_item(item, session)
    await _publish(lst, "item.created", data)
    if entry is not None:
        await manager.broadcast(
            "points.updated",
            {
                "member_id": entry.member_id,
                "delta": entry.delta,
                "balance": balance(session, entry.member_id),
            },
        )
    return data


@router.post("/items/{item_id}/notes")
async def add_note(
    item_id: int, body: NoteInput, session: SessionDep, member: CurrentMember
) -> dict:
    """Seguimiento de un elemento: queda firmado con quien lo escribió."""
    item = session.get(ListItem, item_id)
    if item is None or item.archived_at is not None or item.deleted_at is not None:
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
