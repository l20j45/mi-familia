"""Tableros de foco personales: notas, listas, recetas, salud, documentos y dietas.

Cada miembro tiene sus tableros; puede compartirlos en solo lectura con otros
miembros de la familia. Los pines referencian el elemento original y el
servidor resuelve una vista previa respetando la privacidad de cada fuente.
"""
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import (
    Appointment,
    Board,
    BoardPin,
    BoardShare,
    Contact,
    Event,
    FirstAidItem,
    FollowUp,
    ListItem,
    MedicalDietFile,
    MedicalEntry,
    MedicalPending,
    MedicalStudy,
    Member,
    Recipe,
    RecipePhoto,
    TaskList,
    full_name,
    utcnow,
)
from app.routers import papra as papra_proxy
from app.routers.events import _serialize_occurrence
from app.routers.gallery import _collect_all as _gallery_collect
from app.routers.medical import (
    _serialize_appt,
    _serialize_entry,
    _serialize_firstaid,
    _serialize_followup,
    _serialize_study,
)
from app.ws import manager

router = APIRouter(prefix="/api/board", tags=["board"])

PIN_KINDS = {
    "note",
    "list",
    "recipe",
    "medical_pending",
    "diet",
    "followup",
    "appointment",
    "medical_study",
    "document",
    "medication",
    "contact",
    "first_aid",
    "event",
    "birthday",
    "link",
    "photo",
    "task",
}
PENDING_KINDS = {"cita": "Cita pendiente", "tema": "Tema médico"}
MAX_NOTE_TITLE = 120
MAX_NOTE_BODY = 2000


class BoardInput(BaseModel):
    name: str


class BoardPatch(BaseModel):
    name: Optional[str] = None


class SharesInput(BaseModel):
    member_ids: list[int] = []


class PinInput(BaseModel):
    kind: str
    ref_id: Optional[int] = None
    ref_key: Optional[str] = None
    title: str = ""
    body: str = ""


class PinPatch(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    position: Optional[int] = None


def _board_or_404(session: SessionDep, board_id: int) -> Board:
    board = session.get(Board, board_id)
    if board is None:
        raise HTTPException(status_code=404, detail="Tablero no encontrado")
    return board


def _share_ids(session: SessionDep, board_id: int) -> list[int]:
    rows = session.exec(select(BoardShare).where(BoardShare.board_id == board_id)).all()
    return [int(r.member_id) for r in rows]


def _viewer_ids(session: SessionDep, board: Board) -> list[int]:
    return sorted({int(board.owner_id), *_share_ids(session, board.id)})


def _can_view(session: SessionDep, board: Board, member: Member) -> bool:
    return board.owner_id == member.id or member.id in _share_ids(session, board.id)


def _require_view(session: SessionDep, board_id: int, member: Member) -> Board:
    board = _board_or_404(session, board_id)
    if not _can_view(session, board, member):
        raise HTTPException(status_code=404, detail="Tablero no encontrado")
    return board


def _require_owner(session: SessionDep, board_id: int, member: Member) -> Board:
    board = _board_or_404(session, board_id)
    if board.owner_id != member.id:
        raise HTTPException(status_code=403, detail="Solo quien creó el tablero puede cambiarlo")
    return board


def _clean_name(raw: str) -> str:
    name = (raw or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="El nombre del tablero es obligatorio")
    if len(name) > 60:
        raise HTTPException(status_code=422, detail="El nombre del tablero es demasiado largo")
    return name


async def _broadcast(board_id: int, member_ids: list[int], action: str) -> None:
    payload = {"board_id": board_id, "action": action}
    for mid in sorted(set(int(x) for x in member_ids)):
        await manager.broadcast("board.changed", payload, only_member_id=mid)


def _serialize_board(session: SessionDep, board: Board, member: Member) -> dict:
    owner = session.get(Member, board.owner_id)
    pin_count = len(
        session.exec(select(BoardPin.id).where(BoardPin.board_id == board.id)).all()
    )
    shares = []
    if board.owner_id == member.id:
        for row in session.exec(
            select(BoardShare).where(BoardShare.board_id == board.id)
        ).all():
            m = session.get(Member, row.member_id)
            if m is not None:
                shares.append({"member_id": m.id, "name": full_name(m)})
        shares.sort(key=lambda x: x["name"].lower())
    return {
        "id": board.id,
        "name": board.name,
        "owner_id": board.owner_id,
        "owner_name": full_name(owner) if owner else "?",
        "is_owner": board.owner_id == member.id,
        "position": board.position,
        "pin_count": pin_count,
        "shares": shares,
        "created_at": board.created_at.isoformat() if board.created_at else None,
        "updated_at": board.updated_at.isoformat() if board.updated_at else None,
    }


def _resolve_recipe(session: SessionDep, recipe: Recipe) -> dict:
    ingredients = [line.strip() for line in (recipe.ingredients or "").splitlines() if line.strip()]
    photos = session.exec(
        select(RecipePhoto).where(RecipePhoto.recipe_id == recipe.id).order_by(RecipePhoto.id)
    ).all()
    return {
        "id": recipe.id,
        "title": recipe.title,
        "ingredients": ingredients,
        "steps": recipe.steps or "",
        "photos": [
            {
                "id": p.id,
                "url": f"/api/media/recipes/{p.filename}",
                "caption": p.caption or "",
            }
            for p in photos
        ],
    }


def _resolve_list(session: SessionDep, lst: TaskList) -> dict:
    rows = session.exec(
        select(ListItem)
        .where(ListItem.list_id == lst.id)
        .order_by(ListItem.done, ListItem.position, ListItem.id)
    ).all()
    active = [i for i in rows if i.deleted_at is None and i.archived_at is None]
    pending = [i for i in active if not i.done]
    # Se muestran los pendientes primero; como máximo unos pocos para la tarjeta.
    shown = (pending + [i for i in active if i.done])[:8]
    return {
        "id": lst.id,
        "name": lst.name,
        "kind": lst.kind,
        "private": bool(lst.private),
        "total": len(active),
        "pending": len(pending),
        "items": [
            {
                "id": i.id,
                "text": i.text,
                "done": bool(i.done),
                "status": i.status,
            }
            for i in shown
        ],
    }


def _can_see(obj, viewer: Member) -> bool:
    return not bool(getattr(obj, "private", False)) or obj.created_by == viewer.id


def _next_birthday(birthday: date, today: date) -> tuple[date, int]:
    """Próximo cumpleaños (maneja 29 de febrero en años no bisiestos)."""
    try:
        nxt = birthday.replace(year=today.year)
    except ValueError:
        nxt = date(today.year, 2, 28)
    if nxt < today:
        try:
            nxt = birthday.replace(year=today.year + 1)
        except ValueError:
            nxt = date(today.year + 1, 2, 28)
    return nxt, nxt.year - birthday.year


def _resolve_source(
    session: SessionDep,
    pin: BoardPin,
    viewer: Member,
    gallery_cache: Optional[dict] = None,
) -> tuple[bool, Optional[dict], str]:
    if pin.kind == "note":
        return True, None, ""
    if pin.kind == "list":
        lst = session.get(TaskList, pin.ref_id) if pin.ref_id else None
        if lst is None or (lst.private and lst.created_by != viewer.id):
            return False, None, "Lista no disponible"
        return True, {"list": _resolve_list(session, lst)}, ""
    if pin.kind == "recipe":
        recipe = session.get(Recipe, pin.ref_id) if pin.ref_id else None
        if recipe is None:
            return False, None, "Receta no disponible"
        return True, {"recipe": _resolve_recipe(session, recipe)}, ""
    if pin.kind == "medical_pending":
        item = session.get(MedicalPending, pin.ref_id) if pin.ref_id else None
        if item is None:
            return False, None, "Pendiente no disponible"
        owner = session.get(Member, item.member_id)
        return True, {
            "pending": {
                "id": item.id,
                "member_id": item.member_id,
                "member_name": full_name(owner) if owner else "?",
                "member_color": owner.color if owner else "#64748b",
                "kind": item.kind,
                "kind_label": PENDING_KINDS.get(item.kind, "Tema médico"),
                "title": item.title,
                "doctor": item.doctor or "",
                "place": item.place or "",
                "notes": item.notes or "",
                "done": bool(item.done),
                "done_at": item.done_at.isoformat() if item.done_at else None,
            }
        }, ""
    if pin.kind == "diet":
        f = session.get(MedicalDietFile, pin.ref_id) if pin.ref_id else None
        if f is None:
            return False, None, "Dieta no disponible"
        owner = session.get(Member, f.member_id)
        return True, {
            "diet": {
                "id": f.id,
                "member_id": f.member_id,
                "member_name": full_name(owner) if owner else "?",
                "title": f.title or "",
                "original_name": f.original_name or "",
                "mime": f.mime or "",
                "size": f.size or 0,
                "url": f"/api/medical/diet-files/{f.filename}",
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
        }, ""
    if pin.kind == "followup":
        f = session.get(FollowUp, pin.ref_id) if pin.ref_id else None
        if f is None or not _can_see(f, viewer):
            return False, None, "Seguimiento no disponible"
        return True, {"followup": _serialize_followup(f, session)}, ""
    if pin.kind == "appointment":
        a = session.get(Appointment, pin.ref_id) if pin.ref_id else None
        if a is None or not _can_see(a, viewer):
            return False, None, "Cita no disponible"
        return True, {"appointment": _serialize_appt(a, session)}, ""
    if pin.kind == "medical_study":
        st = session.get(MedicalStudy, pin.ref_id) if pin.ref_id else None
        if st is None or not _can_see(st, viewer):
            return False, None, "Estudio no disponible"
        return True, {"study": _serialize_study(st, session)}, ""
    if pin.kind == "document":
        doc_id = (pin.ref_key or "").strip()
        if not doc_id or papra_proxy._study_access_denied(doc_id, viewer.id):
            return False, None, "Documento no disponible"
        return True, {
            "document": {
                "id": doc_id,
                "name": pin.title or "Documento",
                "url": f"/api/papra/documents/{doc_id}/file",
            }
        }, ""
    if pin.kind == "medication":
        entry = session.get(MedicalEntry, pin.ref_id) if pin.ref_id else None
        if entry is None or entry.kind != "medicacion" or not _can_see(entry, viewer):
            return False, None, "Medicación no disponible"
        return True, {"medication": _serialize_entry(entry, session)}, ""
    if pin.kind == "contact":
        contact = session.get(Contact, pin.ref_id) if pin.ref_id else None
        if contact is None:
            return False, None, "Contacto no disponible"
        return True, {
            "contact": {
                "id": contact.id,
                "name": contact.name,
                "relation": contact.relation or "",
                "phone": contact.phone or "",
                "email": contact.email or "",
                "address": contact.address or "",
                "notes": contact.notes or "",
            }
        }, ""
    if pin.kind == "first_aid":
        item = session.get(FirstAidItem, pin.ref_id) if pin.ref_id else None
        if item is None:
            return False, None, "Elemento del botiquín no disponible"
        return True, {"first_aid": _serialize_firstaid(item)}, ""
    if pin.kind == "event":
        ev = session.get(Event, pin.ref_id) if pin.ref_id else None
        if ev is None or (ev.source_type == "appointment" and ev.source_id):
            return False, None, "Evento no disponible"
        return True, {"event": _serialize_occurrence(ev, ev.start_at, session)}, ""
    if pin.kind == "birthday":
        member = session.get(Member, pin.ref_id) if pin.ref_id else None
        if member is None or member.birthday is None:
            return False, None, "Cumpleaños no disponible"
        nxt, turning = _next_birthday(member.birthday, date.today())
        return True, {
            "birthday": {
                "id": member.id,
                "name": full_name(member),
                "color": member.color,
                "birthday": member.birthday.isoformat(),
                "next_date": nxt.isoformat(),
                "days_left": (nxt - date.today()).days,
                "turning": turning,
            }
        }, ""
    if pin.kind == "link":
        url = (pin.body or "").strip()
        if not url:
            return False, None, "Enlace no disponible"
        return True, {"link": {"title": pin.title or "", "url": url}}, ""
    if pin.kind == "photo":
        uid = (pin.ref_key or "").strip()
        if not uid:
            return False, None, "Foto no disponible"
        if gallery_cache is not None:
            if "items" not in gallery_cache:
                gallery_cache["items"] = {
                    p["uid"]: p for p in _gallery_collect(session, viewer.id)
                }
            entry = gallery_cache["items"].get(uid)
        else:
            entry = next(
                (p for p in _gallery_collect(session, viewer.id) if p.get("uid") == uid),
                None,
            )
        if entry is None:
            return False, None, "Foto no disponible"
        return True, {"photo": entry}, ""
    if pin.kind == "task":
        item = session.get(ListItem, pin.ref_id) if pin.ref_id else None
        if item is None or item.deleted_at is not None or item.archived_at is not None:
            return False, None, "Tarea no disponible"
        lst = session.get(TaskList, item.list_id)
        if lst is None or (lst.private and lst.created_by != viewer.id):
            return False, None, "Tarea no disponible"
        owner = session.get(Member, item.member_id) if item.member_id else None
        return True, {
            "task": {
                "id": item.id,
                "list_id": lst.id,
                "list_name": lst.name,
                "list_kind": lst.kind,
                "text": item.text,
                "done": bool(item.done),
                "status": item.status,
                "due_date": item.due_date.isoformat() if item.due_date else None,
                "member_id": item.member_id,
                "member_name": full_name(owner) if owner else "",
                "member_color": owner.color if owner else "",
            }
        }, ""
    return False, None, "Elemento no disponible"


def _serialize_pin(
    session: SessionDep,
    pin: BoardPin,
    viewer: Member,
    gallery_cache: Optional[dict] = None,
) -> dict:
    available, source, reason = _resolve_source(session, pin, viewer, gallery_cache)
    return {
        "id": pin.id,
        "board_id": pin.board_id,
        "kind": pin.kind,
        "ref_id": pin.ref_id,
        "ref_key": pin.ref_key,
        "title": pin.title,
        "body": pin.body,
        "position": pin.position,
        "created_by": pin.created_by,
        "created_at": pin.created_at.isoformat() if pin.created_at else None,
        "available": available,
        "reason": reason,
        "source": source,
    }


def _ensure_source_visible(
    session: SessionDep, kind: str, ref_id: Optional[int], owner: Member
) -> int:
    if ref_id is None:
        raise HTTPException(status_code=422, detail="Falta el elemento que quieres fijar")
    if kind == "list":
        lst = session.get(TaskList, ref_id)
        if lst is None or (lst.private and lst.created_by != owner.id):
            raise HTTPException(status_code=404, detail="Lista no encontrada")
    elif kind == "recipe":
        if session.get(Recipe, ref_id) is None:
            raise HTTPException(status_code=404, detail="Receta no encontrada")
    elif kind == "medical_pending":
        if session.get(MedicalPending, ref_id) is None:
            raise HTTPException(status_code=404, detail="Pendiente no encontrado")
    elif kind == "diet":
        if session.get(MedicalDietFile, ref_id) is None:
            raise HTTPException(status_code=404, detail="Dieta no encontrada")
    elif kind == "followup":
        item = session.get(FollowUp, ref_id)
        if item is None or not _can_see(item, owner):
            raise HTTPException(status_code=404, detail="Seguimiento no encontrado")
    elif kind == "appointment":
        item = session.get(Appointment, ref_id)
        if item is None or not _can_see(item, owner):
            raise HTTPException(status_code=404, detail="Cita no encontrada")
    elif kind == "medical_study":
        item = session.get(MedicalStudy, ref_id)
        if item is None or not _can_see(item, owner):
            raise HTTPException(status_code=404, detail="Estudio no encontrado")
    elif kind == "medication":
        item = session.get(MedicalEntry, ref_id)
        if item is None or item.kind != "medicacion" or not _can_see(item, owner):
            raise HTTPException(status_code=404, detail="Medicación no encontrada")
    elif kind == "contact":
        if session.get(Contact, ref_id) is None:
            raise HTTPException(status_code=404, detail="Contacto no encontrado")
    elif kind == "first_aid":
        if session.get(FirstAidItem, ref_id) is None:
            raise HTTPException(status_code=404, detail="Elemento del botiquín no encontrado")
    elif kind == "event":
        ev = session.get(Event, ref_id)
        if ev is None:
            raise HTTPException(status_code=404, detail="Evento no encontrado")
    elif kind == "birthday":
        member = session.get(Member, ref_id)
        if member is None or member.birthday is None:
            raise HTTPException(status_code=404, detail="Cumpleaños no encontrado")
    elif kind == "task":
        item = session.get(ListItem, ref_id)
        if item is None or item.deleted_at is not None or item.archived_at is not None:
            raise HTTPException(status_code=404, detail="Tarea no encontrada")
        lst = session.get(TaskList, item.list_id)
        if lst is None or (lst.private and lst.created_by != owner.id):
            raise HTTPException(status_code=404, detail="Tarea no encontrada")
    else:
        raise HTTPException(status_code=422, detail="Tipo de elemento no válido")
    return int(ref_id)


@router.get("/boards")
def list_boards(session: SessionDep, member: CurrentMember) -> list[dict]:
    own = session.exec(
        select(Board).where(Board.owner_id == member.id).order_by(Board.position, Board.id)
    ).all()
    shared_ids = session.exec(
        select(BoardShare.board_id).where(BoardShare.member_id == member.id)
    ).all()
    shared: list[Board] = []
    for bid in shared_ids:
        b = session.get(Board, bid)
        if b is not None and b.owner_id != member.id:
            shared.append(b)
    shared.sort(key=lambda b: (b.name.lower(), b.id or 0))
    return [_serialize_board(session, b, member) for b in [*own, *shared]]


@router.post("/boards")
async def create_board(body: BoardInput, session: SessionDep, member: CurrentMember) -> dict:
    name = _clean_name(body.name)
    positions = [
        b.position
        for b in session.exec(select(Board).where(Board.owner_id == member.id)).all()
    ]
    board = Board(
        owner_id=member.id,
        name=name,
        position=(max(positions) + 1) if positions else 0,
    )
    session.add(board)
    session.commit()
    session.refresh(board)
    data = _serialize_board(session, board, member)
    await _broadcast(board.id, [member.id], "board.created")
    return data


@router.patch("/boards/{board_id}")
async def update_board(
    board_id: int, body: BoardPatch, session: SessionDep, member: CurrentMember
) -> dict:
    board = _require_owner(session, board_id, member)
    if body.name is not None:
        board.name = _clean_name(body.name)
    board.updated_at = utcnow()
    session.add(board)
    session.commit()
    session.refresh(board)
    data = _serialize_board(session, board, member)
    await _broadcast(board.id, _viewer_ids(session, board), "board.updated")
    return data


@router.delete("/boards/{board_id}")
async def delete_board(board_id: int, session: SessionDep, member: CurrentMember) -> dict:
    board = _require_owner(session, board_id, member)
    viewers = _viewer_ids(session, board)
    for row in session.exec(select(BoardPin).where(BoardPin.board_id == board.id)).all():
        session.delete(row)
    for row in session.exec(select(BoardShare).where(BoardShare.board_id == board.id)).all():
        session.delete(row)
    session.delete(board)
    session.commit()
    await _broadcast(board_id, viewers, "board.deleted")
    return {"ok": True, "id": board_id}


@router.put("/boards/{board_id}/shares")
async def set_board_shares(
    board_id: int, body: SharesInput, session: SessionDep, member: CurrentMember
) -> dict:
    board = _require_owner(session, board_id, member)
    before = _viewer_ids(session, board)
    wanted: list[int] = []
    for raw in body.member_ids:
        mid = int(raw)
        if mid == member.id or mid in wanted:
            continue
        if session.get(Member, mid) is None:
            raise HTTPException(status_code=404, detail="Miembro no encontrado")
        wanted.append(mid)
    old_rows = session.exec(select(BoardShare).where(BoardShare.board_id == board.id)).all()
    for row in old_rows:
        session.delete(row)
    for mid in wanted:
        session.add(BoardShare(board_id=board.id, member_id=mid))
    board.updated_at = utcnow()
    session.add(board)
    session.commit()
    session.refresh(board)
    data = _serialize_board(session, board, member)
    await _broadcast(board.id, sorted(set(before) | set(wanted) | {member.id}), "board.updated")
    return data


@router.get("/boards/{board_id}")
def get_board(board_id: int, session: SessionDep, member: CurrentMember) -> dict:
    board = _require_view(session, board_id, member)
    data = _serialize_board(session, board, member)
    pins = session.exec(
        select(BoardPin).where(BoardPin.board_id == board.id).order_by(BoardPin.position, BoardPin.id)
    ).all()
    gallery_cache: dict = {}
    data["pins"] = [_serialize_pin(session, p, member, gallery_cache) for p in pins]
    return data


@router.post("/boards/{board_id}/pins")
async def create_pin(
    board_id: int, body: PinInput, session: SessionDep, member: CurrentMember
) -> dict:
    board = _require_owner(session, board_id, member)
    kind = (body.kind or "").strip()
    if kind not in PIN_KINDS:
        raise HTTPException(status_code=422, detail="Tipo de elemento no válido")
    title = ""
    text = ""
    ref_id: Optional[int] = None
    ref_key = (body.ref_key or "").strip()
    if kind == "note":
        title = (body.title or "").strip()
        text = (body.body or "").strip()
        if not title and not text:
            raise HTTPException(status_code=422, detail="Escribe algo en la nota")
        if len(title) > MAX_NOTE_TITLE:
            raise HTTPException(status_code=422, detail="El título de la nota es demasiado largo")
        if len(text) > MAX_NOTE_BODY:
            raise HTTPException(status_code=422, detail="La nota es demasiado larga")
    elif kind == "link":
        title = (body.title or "").strip()
        text = (body.body or "").strip()
        if not text:
            raise HTTPException(status_code=422, detail="Escribe el enlace")
        if not text.lower().startswith(("http://", "https://")):
            raise HTTPException(status_code=422, detail="El enlace debe empezar por http:// o https://")
        if len(title) > MAX_NOTE_TITLE:
            raise HTTPException(status_code=422, detail="El título del enlace es demasiado largo")
        if len(text) > 2000:
            raise HTTPException(status_code=422, detail="El enlace es demasiado largo")
    elif kind == "document":
        if not ref_key:
            raise HTTPException(status_code=422, detail="Falta el documento que quieres fijar")
        if len(ref_key) > 200:
            raise HTTPException(status_code=422, detail="El documento no es válido")
        title = (body.title or "").strip()[:200] or "Documento"
    elif kind == "photo":
        if not ref_key:
            raise HTTPException(status_code=422, detail="Falta la foto que quieres fijar")
        found = next(
            (p for p in _gallery_collect(session, member.id) if p.get("uid") == ref_key),
            None,
        )
        if found is None:
            raise HTTPException(status_code=404, detail="Foto no encontrada")
        title = (body.title or "").strip()[:200] or found.get("caption") or "Foto"
    else:
        ref_id = _ensure_source_visible(session, kind, body.ref_id, member)
    positions = [
        p.position
        for p in session.exec(select(BoardPin).where(BoardPin.board_id == board.id)).all()
    ]
    pin = BoardPin(
        board_id=board.id,
        kind=kind,
        ref_id=ref_id,
        ref_key=ref_key if kind in ("document", "photo") else "",
        title=title,
        body=text,
        position=(max(positions) + 1) if positions else 0,
        created_by=member.id,
    )
    session.add(pin)
    board.updated_at = utcnow()
    session.add(board)
    session.commit()
    session.refresh(pin)
    data = _serialize_pin(session, pin, member)
    await _broadcast(board.id, _viewer_ids(session, board), "pin.created")
    return data


def _pin_owner_board(session: SessionDep, pin_id: int, member: Member) -> tuple[BoardPin, Board]:
    pin = session.get(BoardPin, pin_id)
    if pin is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    board = session.get(Board, pin.board_id)
    if board is None:
        raise HTTPException(status_code=404, detail="Tablero no encontrado")
    if board.owner_id != member.id:
        raise HTTPException(status_code=403, detail="Solo quien creó el tablero puede cambiarlo")
    return pin, board


@router.patch("/pins/{pin_id}")
async def update_pin(
    pin_id: int, body: PinPatch, session: SessionDep, member: CurrentMember
) -> dict:
    pin, board = _pin_owner_board(session, pin_id, member)
    if body.position is not None:
        pin.position = int(body.position)
    if pin.kind == "note" and (body.title is not None or body.body is not None):
        title = (body.title if body.title is not None else pin.title).strip()
        text = (body.body if body.body is not None else pin.body).strip()
        if not title and not text:
            raise HTTPException(status_code=422, detail="Escribe algo en la nota")
        if len(title) > MAX_NOTE_TITLE:
            raise HTTPException(status_code=422, detail="El título de la nota es demasiado largo")
        if len(text) > MAX_NOTE_BODY:
            raise HTTPException(status_code=422, detail="La nota es demasiado larga")
        pin.title = title
        pin.body = text
    elif pin.kind == "link" and (body.title is not None or body.body is not None):
        title = (body.title if body.title is not None else pin.title).strip()
        url = (body.body if body.body is not None else pin.body).strip()
        if not url:
            raise HTTPException(status_code=422, detail="Escribe el enlace")
        if not url.lower().startswith(("http://", "https://")):
            raise HTTPException(status_code=422, detail="El enlace debe empezar por http:// o https://")
        if len(title) > MAX_NOTE_TITLE:
            raise HTTPException(status_code=422, detail="El título del enlace es demasiado largo")
        if len(url) > 2000:
            raise HTTPException(status_code=422, detail="El enlace es demasiado largo")
        pin.title = title
        pin.body = url
    pin.updated_at = utcnow()
    board.updated_at = utcnow()
    session.add(pin)
    session.add(board)
    session.commit()
    session.refresh(pin)
    data = _serialize_pin(session, pin, member)
    await _broadcast(board.id, _viewer_ids(session, board), "pin.updated")
    return data


@router.delete("/pins/{pin_id}")
async def delete_pin(pin_id: int, session: SessionDep, member: CurrentMember) -> dict:
    pin, board = _pin_owner_board(session, pin_id, member)
    board_id = board.id
    session.delete(pin)
    board.updated_at = utcnow()
    session.add(board)
    session.commit()
    await _broadcast(board_id, _viewer_ids(session, board), "pin.deleted")
    return {"ok": True, "id": pin_id}
