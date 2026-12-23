"""Reglas de cupones de la Fase 2: retención, reembolso y caducidad."""
from datetime import datetime, timedelta, timezone

from sqlmodel import select

from app.models import Coupon
from app.points import add_entry, as_utc

PENDING_DAYS = 7
FINAL_STATUSES = {"completed", "rejected", "cancelled", "expired"}
KIND_LABELS = {"reward": "Recompensa personal", "favor": "Cupón de favor"}
STATUS_LABELS = {
    "pending": "Pendiente de aprobación",
    "active": "Disponible",
    "fulfilled": "Cumplido, por confirmar",
    "completed": "Completado",
    "rejected": "Rechazado",
    "cancelled": "Cancelado",
    "expired": "Caducado",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def refund_coupon(
    session,
    coupon: Coupon,
    *,
    reason: str,
    actor_id: int | None = None,
) -> object | None:
    """Devuelve los puntos retenidos por un cupón una sola vez."""
    if coupon.refunded_at is not None or int(coupon.refunded_points or 0) > 0:
        return None
    amount = int(coupon.cost or 0)
    if amount <= 0:
        return None
    entry = add_entry(
        session,
        member_id=coupon.member_id,
        delta=amount,
        reason=reason,
        kind="coupon_refund",
        ref_type="coupon",
        ref_id=coupon.id,
        created_by=actor_id,
    )
    coupon.refunded_at = utcnow()
    coupon.refunded_points = amount
    session.add(coupon)
    return entry


def expire_pending_coupons(session, now: datetime | None = None) -> list[Coupon]:
    """Cancela solicitudes pendientes de más de 7 días y devuelve los puntos."""
    current = now or utcnow()
    cutoff = current - timedelta(days=PENDING_DAYS)
    rows = session.exec(select(Coupon).where(Coupon.status == "pending")).all()
    expired: list[Coupon] = []
    for coupon in rows:
        if as_utc(coupon.created_at) > cutoff:
            continue
        coupon.status = "expired"
        coupon.cancelled_at = current
        coupon.resolution_note = f"Solicitud caducada tras {PENDING_DAYS} días sin respuesta"
        refund_coupon(
            session,
            coupon,
            reason=f"Reembolso por caducidad: {coupon.title}",
        )
        session.add(coupon)
        expired.append(coupon)
    return expired
