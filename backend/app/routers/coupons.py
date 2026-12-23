from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlmodel import select

from app.coupons import (
    FINAL_STATUSES,
    KIND_LABELS,
    STATUS_LABELS,
    expire_pending_coupons,
    refund_coupon,
    utcnow,
)
from app.database import DATA_DIR
from app.deps import CurrentMember, SessionDep
from app.media import media_url
from app.models import Coupon, CouponTemplate, Member, full_name
from app.points import add_entry, balance
from app.routers import push as push_utils
from app.routers import gamification as gamification_utils
from app.ws import manager

router = APIRouter(prefix="/api/coupons", tags=["coupons"])

MAX_COST = 1000
MAX_TITLE = 120
MAX_DESCRIPTION = 500
MAX_NOTE = 300
KINDS = ("reward", "favor")


class BuyInput(BaseModel):
    template_id: int
    fulfiller_id: int | None = None


class ReasonInput(BaseModel):
    reason: str = ""


class ResolveInput(BaseModel):
    action: str
    refund: bool = False
    note: str = ""


def _members(session: SessionDep) -> dict[int, Member]:
    return {m.id: m for m in session.exec(select(Member)).all()}


def _member_fields(member: Member | None) -> dict:
    return {
        "name": full_name(member) if member else "?",
        "color": member.color if member else "#64748b",
        "avatar": media_url(member.avatar) if member else "",
    }


def _template_dict(template: CouponTemplate, members: dict[int, Member]) -> dict:
    fulfiller = members.get(template.fulfiller_id) if template.fulfiller_id else None
    return {
        "id": template.id,
        "title": template.title,
        "description": template.description or "",
        "kind": template.kind,
        "kind_label": KIND_LABELS.get(template.kind, template.kind),
        "cost": int(template.cost or 0),
        "image": template.image or "",
        "image_url": media_url(template.image) if template.image else "",
        "fulfiller_id": template.fulfiller_id,
        "fulfiller_name": full_name(fulfiller) if fulfiller else "",
        "fulfiller_color": fulfiller.color if fulfiller else "",
        "active": bool(template.active),
        "created_by": template.created_by,
        "created_at": template.created_at.isoformat() if template.created_at else "",
        "updated_at": template.updated_at.isoformat() if template.updated_at else "",
    }


def _coupon_dict(coupon: Coupon, members: dict[int, Member]) -> dict:
    owner = members.get(coupon.member_id)
    creator = members.get(coupon.created_by)
    fulfiller = members.get(coupon.fulfiller_id) if coupon.fulfiller_id else None
    completed_by = members.get(coupon.completed_by) if coupon.completed_by else None
    return {
        "id": coupon.id,
        "template_id": coupon.template_id,
        "title": coupon.title,
        "description": coupon.description or "",
        "kind": coupon.kind,
        "kind_label": KIND_LABELS.get(coupon.kind, coupon.kind),
        "cost": int(coupon.cost or 0),
        "image": coupon.image or "",
        "image_url": media_url(coupon.image) if coupon.image else "",
        "member_id": coupon.member_id,
        "member_name": full_name(owner) if owner else "?",
        "member_color": owner.color if owner else "#64748b",
        "member_avatar": media_url(owner.avatar) if owner else "",
        "created_by": coupon.created_by,
        "created_by_name": full_name(creator) if creator else "?",
        "fulfiller_id": coupon.fulfiller_id,
        "fulfiller_name": full_name(fulfiller) if fulfiller else "",
        "fulfiller_color": fulfiller.color if fulfiller else "",
        "status": coupon.status,
        "status_label": STATUS_LABELS.get(coupon.status, coupon.status),
        "is_custom": bool(coupon.is_custom),
        "is_final": coupon.status in FINAL_STATUSES,
        "resolution_note": coupon.resolution_note or "",
        "resolved_by": coupon.resolved_by,
        "completed_by": coupon.completed_by,
        "completed_by_name": full_name(completed_by) if completed_by else "",
        "accepted_at": coupon.accepted_at.isoformat() if coupon.accepted_at else "",
        "fulfilled_at": coupon.fulfilled_at.isoformat() if coupon.fulfilled_at else "",
        "completed_at": coupon.completed_at.isoformat() if coupon.completed_at else "",
        "cancelled_at": coupon.cancelled_at.isoformat() if coupon.cancelled_at else "",
        "refunded_at": coupon.refunded_at.isoformat() if coupon.refunded_at else "",
        "refunded_points": int(coupon.refunded_points or 0),
        "created_at": coupon.created_at.isoformat() if coupon.created_at else "",
    }


def _clean_title(raw: str | None) -> str:
    title = (raw or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="Escribe el nombre del cupón")
    if len(title) > MAX_TITLE:
        raise HTTPException(
            status_code=422, detail=f"El nombre no puede pasar de {MAX_TITLE} caracteres"
        )
    return title


def _clean_description(raw: str | None) -> str:
    text = (raw or "").strip()
    if len(text) > MAX_DESCRIPTION:
        raise HTTPException(
            status_code=422,
            detail=f"La descripción no puede pasar de {MAX_DESCRIPTION} caracteres",
        )
    return text


def _clean_kind(raw: str | None) -> str:
    kind = (raw or "").strip()
    if kind not in KINDS:
        raise HTTPException(status_code=422, detail="Tipo de cupón inválido")
    return kind


def _clean_cost(raw: int | None) -> int:
    try:
        cost = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Indica un coste en puntos")
    if cost < 1 or cost > MAX_COST:
        raise HTTPException(
            status_code=422, detail=f"El coste debe estar entre 1 y {MAX_COST} puntos"
        )
    return cost


def _clean_note(raw: str | None) -> str:
    return (raw or "").strip()[:MAX_NOTE]


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    return str(raw).strip().lower() in ("1", "true", "on", "si", "sí", "yes")


def _parse_optional_member(raw: str | None, session: SessionDep) -> int | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        member_id = int(text)
    except ValueError:
        raise HTTPException(status_code=422, detail="Miembro inválido")
    if session.get(Member, member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    return member_id


def _delete_image(relative: str) -> None:
    if not relative or not relative.startswith("coupons/"):
        return
    path = DATA_DIR / "media" / relative
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _save_image(file: UploadFile | None, old: str = "") -> str:
    """Guarda una imagen de cupón como JPEG reducido en data/media/coupons."""
    if file is None or not getattr(file, "filename", ""):
        return old
    dest = DATA_DIR / "media" / "coupons"
    dest.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageOps

        with Image.open(file.file) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA") or (
                img.mode == "P" and "transparency" in img.info
            ):
                rgba = img.convert("RGBA")
                bg = Image.new("RGB", rgba.size, "#ffffff")
                bg.paste(rgba, mask=rgba.split()[-1])
                img = bg
            else:
                img = img.convert("RGB")
            img.thumbnail((1200, 1200))
            import uuid

            filename = f"coupon_{uuid.uuid4().hex[:12]}.jpg"
            img.save(dest / filename, "JPEG", quality=88)
            relative = f"coupons/{filename}"
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    if old and old != relative:
        _delete_image(old)
    return relative


async def _expire_and_notify(session: SessionDep) -> list[Coupon]:
    expired = expire_pending_coupons(session)
    if not expired:
        return []
    session.commit()
    members = _members(session)
    for coupon in expired:
        session.refresh(coupon)
        amount = int(coupon.refunded_points or 0)
        if amount:
            await manager.broadcast(
                "points.updated",
                {
                    "member_id": coupon.member_id,
                    "delta": amount,
                    "reason": f"Reembolso por caducidad: {coupon.title}",
                    "balance": balance(session, coupon.member_id),
                },
            )
        data = _coupon_dict(coupon, members)
        await manager.broadcast(
            "coupons.updated",
            {"action": "expired", "id": coupon.id, "coupon": data},
        )
        try:
            push_utils.notify(
                [coupon.member_id],
                "Solicitud de cupón caducada",
                f"«{coupon.title}» caducó tras 7 días sin respuesta y se devolvieron {amount} pts.",
                area="points",
            )
        except Exception:
            pass
    return expired


def _notify(member_ids: list[int], title: str, body: str) -> None:
    ids = [i for i in dict.fromkeys(member_ids) if i]
    if not ids:
        return
    try:
        push_utils.notify(ids, title, body, area="points")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Catálogo (administrador)
# ---------------------------------------------------------------------------


@router.get("/templates")
def list_templates(
    session: SessionDep,
    member: CurrentMember,
    include_inactive: bool = False,
) -> list[dict]:
    query = select(CouponTemplate).order_by(CouponTemplate.id.desc())
    if not (member.is_admin and include_inactive):
        query = query.where(CouponTemplate.active == True)  # noqa: E712
    rows = session.exec(query).all()
    members = _members(session)
    return [_template_dict(row, members) for row in rows]


@router.post("/templates")
async def create_template(
    session: SessionDep,
    member: CurrentMember,
    title: str = Form(...),
    description: str = Form(""),
    kind: str = Form("reward"),
    cost: int = Form(10),
    active: str = Form("true"),
    fulfiller_id: str | None = Form(None),
    image: UploadFile | None = File(None),
) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede gestionar el catálogo"
        )
    clean_title = _clean_title(title)
    clean_description = _clean_description(description)
    clean_kind = _clean_kind(kind)
    clean_cost = _clean_cost(cost)
    clean_fulfiller = _parse_optional_member(
        fulfiller_id if clean_kind == "favor" else None, session
    )
    saved_image = _save_image(image)
    template = CouponTemplate(
        title=clean_title,
        description=clean_description,
        kind=clean_kind,
        cost=clean_cost,
        image=saved_image,
        fulfiller_id=clean_fulfiller,
        active=_parse_bool(active, True),
        created_by=member.id,
    )
    session.add(template)
    session.commit()
    session.refresh(template)
    data = _template_dict(template, _members(session))
    await manager.broadcast(
        "coupons.updated",
        {"action": "template_created", "template": data},
    )
    return data


@router.patch("/templates/{template_id}")
async def update_template(
    template_id: int,
    session: SessionDep,
    member: CurrentMember,
    title: str | None = Form(None),
    description: str | None = Form(None),
    kind: str | None = Form(None),
    cost: int | None = Form(None),
    active: str | None = Form(None),
    fulfiller_id: str | None = Form(None),
    remove_image: str | None = Form(None),
    image: UploadFile | None = File(None),
) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede gestionar el catálogo"
        )
    template = session.get(CouponTemplate, template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Cupón del catálogo no encontrado")
    if title is not None:
        template.title = _clean_title(title)
    if description is not None:
        template.description = _clean_description(description)
    if kind is not None:
        template.kind = _clean_kind(kind)
    if cost is not None:
        template.cost = _clean_cost(cost)
    if active is not None:
        template.active = _parse_bool(active)
    if fulfiller_id is not None:
        template.fulfiller_id = _parse_optional_member(fulfiller_id, session)
    if template.kind != "favor":
        template.fulfiller_id = None
    old_image = template.image or ""
    if remove_image is not None and _parse_bool(remove_image):
        _delete_image(old_image)
        template.image = ""
        old_image = ""
    if image is not None and getattr(image, "filename", ""):
        template.image = _save_image(image, old_image)
    template.updated_at = utcnow()
    session.add(template)
    session.commit()
    session.refresh(template)
    data = _template_dict(template, _members(session))
    await manager.broadcast(
        "coupons.updated",
        {"action": "template_updated", "id": template.id, "template": data},
    )
    return data


@router.delete("/templates/{template_id}")
async def deactivate_template(
    template_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede gestionar el catálogo"
        )
    template = session.get(CouponTemplate, template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Cupón del catálogo no encontrado")
    template.active = False
    template.updated_at = utcnow()
    session.add(template)
    session.commit()
    session.refresh(template)
    data = _template_dict(template, _members(session))
    await manager.broadcast(
        "coupons.updated",
        {"action": "template_deactivated", "id": template.id, "template": data},
    )
    return data


# ---------------------------------------------------------------------------
# Compra, solicitud y consulta
# ---------------------------------------------------------------------------


@router.get("")
async def list_coupons(session: SessionDep, member: CurrentMember) -> dict:
    await _expire_and_notify(session)
    members = _members(session)
    mine = session.exec(
        select(Coupon)
        .where(Coupon.member_id == member.id)
        .order_by(Coupon.id.desc())
        .limit(200)
    ).all()
    assigned = session.exec(
        select(Coupon)
        .where(
            Coupon.fulfiller_id == member.id,
            Coupon.member_id != member.id,
            Coupon.status.in_(["pending", "active", "fulfilled"]),  # type: ignore[attr-defined]
        )
        .order_by(Coupon.id.desc())
        .limit(100)
    ).all()
    all_rows = []
    if member.is_admin:
        all_rows = session.exec(select(Coupon).order_by(Coupon.id.desc()).limit(200)).all()
    return {
        "balance": balance(session, member.id),
        "mine": [_coupon_dict(c, members) for c in mine],
        "assigned": [_coupon_dict(c, members) for c in assigned],
        "all": [_coupon_dict(c, members) for c in all_rows],
    }


@router.post("/buy")
async def buy_coupon(
    body: BuyInput, session: SessionDep, member: CurrentMember
) -> dict:
    template = session.get(CouponTemplate, body.template_id)
    if template is None or not template.active:
        raise HTTPException(
            status_code=404, detail="Este cupón del catálogo no está disponible"
        )
    cost = int(template.cost or 0)
    if balance(session, member.id) < cost:
        raise HTTPException(
            status_code=422, detail="No tienes puntos suficientes para este cupón"
        )
    fulfiller_id: int | None = None
    status = "active"
    if template.kind == "favor":
        target_id = template.fulfiller_id or body.fulfiller_id
        if not target_id:
            raise HTTPException(
                status_code=422, detail="Elige quién debe cumplir el favor"
            )
        target = session.get(Member, target_id)
        if target is None:
            raise HTTPException(status_code=404, detail="Miembro no encontrado")
        if target.id == member.id:
            raise HTTPException(
                status_code=422, detail="No puedes pedirte un favor a ti mismo"
            )
        fulfiller_id = target.id
        status = "pending"
    coupon = Coupon(
        template_id=template.id,
        title=template.title,
        description=template.description or "",
        kind=template.kind,
        cost=cost,
        image=template.image or "",
        member_id=member.id,
        created_by=member.id,
        fulfiller_id=fulfiller_id,
        status=status,
        is_custom=False,
    )
    session.add(coupon)
    session.flush()
    add_entry(
        session,
        member_id=member.id,
        delta=-cost,
        reason=f"Cupón: {template.title}",
        kind="coupon_purchase",
        ref_type="coupon",
        ref_id=coupon.id,
        created_by=member.id,
    )
    session.commit()
    session.refresh(coupon)
    members = _members(session)
    data = _coupon_dict(coupon, members)
    new_balance = balance(session, member.id)
    await manager.broadcast(
        "points.updated",
        {
            "member_id": member.id,
            "delta": -cost,
            "reason": f"Cupón: {template.title}",
            "balance": new_balance,
        },
    )
    action = "requested" if status == "pending" else "purchased"
    payload = {"action": action, "id": coupon.id, "coupon": data}
    await manager.broadcast("coupons.updated", payload)
    if status == "pending":
        await manager.broadcast("coupon.requested", payload)
        _notify(
            [fulfiller_id],
            "Cupón pendiente de aprobación",
            f"{full_name(member)} solicita «{coupon.title}» · {cost} pts",
        )
    return {**data, "balance": new_balance}


@router.post("/custom")
async def create_custom_coupon(
    session: SessionDep,
    member: CurrentMember,
    title: str = Form(...),
    description: str = Form(""),
    kind: str = Form("reward"),
    cost: int = Form(...),
    fulfiller_id: int = Form(...),
    image: UploadFile | None = File(None),
) -> dict:
    clean_title = _clean_title(title)
    clean_description = _clean_description(description)
    clean_kind = _clean_kind(kind)
    clean_cost = _clean_cost(cost)
    approver = session.get(Member, fulfiller_id)
    if approver is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    if approver.id == member.id:
        raise HTTPException(
            status_code=422,
            detail="Elige a otra persona para aprobar y cumplir el cupón",
        )
    if balance(session, member.id) < clean_cost:
        raise HTTPException(
            status_code=422, detail="No tienes puntos suficientes para este cupón"
        )
    saved_image = _save_image(image)
    coupon = Coupon(
        template_id=None,
        title=clean_title,
        description=clean_description,
        kind=clean_kind,
        cost=clean_cost,
        image=saved_image,
        member_id=member.id,
        created_by=member.id,
        fulfiller_id=approver.id,
        status="pending",
        is_custom=True,
    )
    session.add(coupon)
    session.flush()
    add_entry(
        session,
        member_id=member.id,
        delta=-clean_cost,
        reason=f"Cupón a medida: {clean_title}",
        kind="coupon_purchase",
        ref_type="coupon",
        ref_id=coupon.id,
        created_by=member.id,
    )
    session.commit()
    session.refresh(coupon)
    members = _members(session)
    data = _coupon_dict(coupon, members)
    new_balance = balance(session, member.id)
    await manager.broadcast(
        "points.updated",
        {
            "member_id": member.id,
            "delta": -clean_cost,
            "reason": f"Cupón a medida: {clean_title}",
            "balance": new_balance,
        },
    )
    payload = {"action": "requested", "id": coupon.id, "coupon": data}
    await manager.broadcast("coupons.updated", payload)
    await manager.broadcast("coupon.requested", payload)
    _notify(
        [approver.id],
        "Cupón a medida pendiente",
        f"{full_name(member)} propone «{clean_title}» · {clean_cost} pts",
    )
    return {**data, "balance": new_balance}


# ---------------------------------------------------------------------------
# Acciones del flujo de un cupón
# ---------------------------------------------------------------------------


def _coupon_or_404(session: SessionDep, coupon_id: int) -> Coupon:
    coupon = session.get(Coupon, coupon_id)
    if coupon is None:
        raise HTTPException(status_code=404, detail="Cupón no encontrado")
    return coupon


async def _after_change(
    session: SessionDep,
    coupon: Coupon,
    action: str,
    *,
    points_delta: int = 0,
    points_reason: str = "",
    extra_event: str | None = None,
) -> tuple[dict, int]:
    members = _members(session)
    data = _coupon_dict(coupon, members)
    balance_now = balance(session, coupon.member_id)
    if points_delta:
        await manager.broadcast(
            "points.updated",
            {
                "member_id": coupon.member_id,
                "delta": points_delta,
                "reason": points_reason,
                "balance": balance_now,
            },
        )
    payload = {"action": action, "id": coupon.id, "coupon": data}
    await manager.broadcast("coupons.updated", payload)
    if extra_event:
        await manager.broadcast(extra_event, payload)
    if action == "completed":
        await gamification_utils.evaluate_and_publish(session)
    return data, balance_now


@router.post("/{coupon_id}/accept")
async def accept_coupon(
    coupon_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    coupon = _coupon_or_404(session, coupon_id)
    if coupon.fulfiller_id != member.id:
        raise HTTPException(
            status_code=403, detail="Solo quien debe cumplirlo puede aceptarlo"
        )
    if coupon.status != "pending":
        raise HTTPException(status_code=409, detail="Este cupón ya no está pendiente")
    coupon.status = "active"
    coupon.accepted_at = utcnow()
    session.add(coupon)
    session.commit()
    session.refresh(coupon)
    data, _ = await _after_change(session, coupon, "accepted")
    owner_ids = [coupon.member_id] if coupon.member_id != member.id else []
    _notify(
        owner_ids,
        "Cupón aceptado",
        f"{full_name(member)} aceptó «{coupon.title}»",
    )
    return data


@router.post("/{coupon_id}/reject")
async def reject_coupon(
    coupon_id: int,
    session: SessionDep,
    member: CurrentMember,
    body: ReasonInput | None = None,
) -> dict:
    coupon = _coupon_or_404(session, coupon_id)
    if coupon.fulfiller_id != member.id:
        raise HTTPException(
            status_code=403, detail="Solo quien debe cumplirlo puede rechazarlo"
        )
    if coupon.status != "pending":
        raise HTTPException(status_code=409, detail="Este cupón ya no está pendiente")
    note = _clean_note(body.reason if body else "")
    coupon.status = "rejected"
    coupon.cancelled_at = utcnow()
    coupon.resolution_note = note or "Rechazado por quien debía cumplirlo"
    session.add(coupon)
    entry = refund_coupon(
        session,
        coupon,
        reason=f"Reembolso por rechazo: {coupon.title}",
        actor_id=member.id,
    )
    session.commit()
    session.refresh(coupon)
    refunded = int(entry.delta) if entry is not None else 0
    data, _ = await _after_change(
        session,
        coupon,
        "rejected",
        points_delta=refunded,
        points_reason=f"Reembolso por rechazo: {coupon.title}",
    )
    _notify(
        [coupon.member_id],
        "Cupón rechazado",
        f"{full_name(member)} rechazó «{coupon.title}»"
        + (f" · te devolvimos {refunded} pts" if refunded else ""),
    )
    return data


@router.post("/{coupon_id}/cancel")
async def cancel_coupon(
    coupon_id: int,
    session: SessionDep,
    member: CurrentMember,
    body: ReasonInput | None = None,
) -> dict:
    coupon = _coupon_or_404(session, coupon_id)
    if coupon.member_id != member.id:
        raise HTTPException(
            status_code=403, detail="Solo quien compró el cupón puede cancelarlo"
        )
    if coupon.status not in ("pending", "active"):
        raise HTTPException(
            status_code=409, detail="Este cupón ya no se puede cancelar"
        )
    note = _clean_note(body.reason if body else "")
    coupon.status = "cancelled"
    coupon.cancelled_at = utcnow()
    coupon.resolution_note = note or "Cancelado por quien lo compró"
    session.add(coupon)
    entry = refund_coupon(
        session,
        coupon,
        reason=f"Reembolso por cancelación: {coupon.title}",
        actor_id=member.id,
    )
    session.commit()
    session.refresh(coupon)
    refunded = int(entry.delta) if entry is not None else 0
    data, _ = await _after_change(
        session,
        coupon,
        "cancelled",
        points_delta=refunded,
        points_reason=f"Reembolso por cancelación: {coupon.title}",
    )
    if coupon.fulfiller_id and coupon.fulfiller_id != member.id:
        _notify(
            [coupon.fulfiller_id],
            "Cupón cancelado",
            f"{full_name(member)} canceló «{coupon.title}»",
        )
    return data


@router.post("/{coupon_id}/fulfill")
async def fulfill_coupon(
    coupon_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    coupon = _coupon_or_404(session, coupon_id)
    if coupon.fulfiller_id != member.id:
        raise HTTPException(
            status_code=403, detail="Solo quien debe cumplirlo puede marcarlo"
        )
    if coupon.kind != "favor":
        raise HTTPException(
            status_code=422, detail="Este cupón no es un favor que deba cumplirse"
        )
    if coupon.status != "active":
        raise HTTPException(
            status_code=409, detail="El cupón debe estar aceptado antes de cumplirse"
        )
    coupon.status = "fulfilled"
    coupon.fulfilled_at = utcnow()
    session.add(coupon)
    session.commit()
    session.refresh(coupon)
    data, _ = await _after_change(session, coupon, "fulfilled", extra_event="coupon.fulfilled")
    _notify(
        [coupon.member_id],
        "Cupón cumplido",
        f"{full_name(member)} cumplió «{coupon.title}». Confírmalo cuando lo recibas.",
    )
    return data


@router.post("/{coupon_id}/confirm")
async def confirm_coupon(
    coupon_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    coupon = _coupon_or_404(session, coupon_id)
    if coupon.member_id != member.id:
        raise HTTPException(
            status_code=403, detail="Solo quien recibió el cupón puede confirmarlo"
        )
    if coupon.status != "fulfilled":
        raise HTTPException(
            status_code=409, detail="Este cupón no está pendiente de confirmación"
        )
    coupon.status = "completed"
    coupon.completed_at = utcnow()
    coupon.completed_by = member.id
    session.add(coupon)
    session.commit()
    session.refresh(coupon)
    data, _ = await _after_change(session, coupon, "completed")
    if coupon.fulfiller_id and coupon.fulfiller_id != member.id:
        _notify(
            [coupon.fulfiller_id],
            "Cupón confirmado",
            f"{full_name(member)} confirmó «{coupon.title}»",
        )
    return data


@router.post("/{coupon_id}/use")
async def use_coupon(
    coupon_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    coupon = _coupon_or_404(session, coupon_id)
    if coupon.member_id != member.id:
        raise HTTPException(
            status_code=403, detail="Solo quien compró el cupón puede usarlo"
        )
    if coupon.kind != "reward":
        raise HTTPException(
            status_code=422, detail="Los cupones de favor se confirman al recibirlos"
        )
    if coupon.status != "active":
        raise HTTPException(status_code=409, detail="Este cupón no está disponible")
    coupon.status = "completed"
    coupon.completed_at = utcnow()
    coupon.completed_by = member.id
    session.add(coupon)
    session.commit()
    session.refresh(coupon)
    data, _ = await _after_change(session, coupon, "completed")
    return data


@router.post("/{coupon_id}/resolve")
async def resolve_coupon(
    coupon_id: int,
    body: ResolveInput,
    session: SessionDep,
    member: CurrentMember,
) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede resolver cupones"
        )
    coupon = _coupon_or_404(session, coupon_id)
    if coupon.status in FINAL_STATUSES:
        raise HTTPException(status_code=409, detail="Este cupón ya está cerrado")
    action = (body.action or "").strip().lower()
    if action not in ("complete", "cancel"):
        raise HTTPException(
            status_code=422, detail="La acción debe ser completar o cancelar"
        )
    note = _clean_note(body.note)
    now = utcnow()
    coupon.resolved_by = member.id
    if action == "complete":
        coupon.status = "completed"
        coupon.completed_at = now
        coupon.completed_by = member.id
        if coupon.accepted_at is None and coupon.kind == "favor":
            coupon.accepted_at = now
        coupon.resolution_note = note or "Resuelto como completado por administración"
        session.add(coupon)
        session.commit()
        session.refresh(coupon)
        data, _ = await _after_change(session, coupon, "completed")
        ids = [coupon.member_id]
        if coupon.fulfiller_id:
            ids.append(coupon.fulfiller_id)
        _notify(
            ids,
            "Cupón resuelto",
            f"Administración marcó «{coupon.title}» como completado",
        )
        return data

    coupon.status = "cancelled"
    coupon.cancelled_at = now
    coupon.resolution_note = note or "Resuelto como cancelado por administración"
    session.add(coupon)
    entry = None
    if body.refund:
        entry = refund_coupon(
            session,
            coupon,
            reason=f"Resolución admin: {coupon.title}",
            actor_id=member.id,
        )
    session.commit()
    session.refresh(coupon)
    refunded = int(entry.delta) if entry is not None else 0
    data, _ = await _after_change(
        session,
        coupon,
        "cancelled",
        points_delta=refunded,
        points_reason=f"Resolución admin: {coupon.title}",
    )
    ids = [coupon.member_id]
    if coupon.fulfiller_id:
        ids.append(coupon.fulfiller_id)
    _notify(
        ids,
        "Cupón resuelto",
        f"Administración canceló «{coupon.title}»"
        + (f" y devolvió {refunded} pts" if refunded else ""),
    )
    return data
