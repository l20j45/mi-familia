"""Medical module: appointments + per-member medical record (expediente),
vital signs and scanned studies (stored in Papra)."""
import mimetypes
import unicodedata
import uuid
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app import llm
from app.database import DATA_DIR
from app.deps import CurrentMember, SessionDep
from app.diet import DIET_KEYS, diet_catalog, diet_info, INGREDIENT_LABELS, suggest as diet_suggest
from app.media import media_url
from app.medical_calendar import (
    remove_source_event,
    sync_appointment_event,
    sync_followup_event,
)
from app.models import (
    Appointment,
    AppointmentPhoto,
    Event,
    FirstAidItem,
    FollowUp,
    FollowUpPhoto,
    Member,
    MedicalDiet,
    MedicalDietFile,
    MedicalEntry,
    MedicalPending,
    MedicalStudy,
    MedicalVital,
    Recipe,
    full_name,
    utcnow,
)
from app.routers import papra as papra_proxy
from app.security import validate_token
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/medical", tags=["medical"])

APPT_MEDIA_DIR = DATA_DIR / "media" / "appointments"
APPT_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
# Las fotos de seguimientos van con token (no bajo /api/media estático).
FOLLOWUP_MEDIA_DIR = DATA_DIR / "followups"
FOLLOWUP_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
# Las fotos del botiquín sí se sirven desde /api/media (como las de casa).
FIRSTAID_MEDIA_DIR = DATA_DIR / "media" / "firstaid"
FIRSTAID_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
# Dietas del bariatra (PDF o foto): se sirven con token, no por /api/media.
DIET_FILES_DIR = DATA_DIR / "diet-files"
DIET_FILES_DIR.mkdir(parents=True, exist_ok=True)
DIET_FILE_EXTS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic", ".heif",
}
MAX_DIET_FILE_SIZE = 20 * 1024 * 1024  # 20 MB

APPOINTMENT_STATUS = ("scheduled", "done", "missed", "rescheduled", "cancelled")
APPOINTMENT_STATUS_LABELS = {
    "scheduled": "Programada",
    "done": "Asistida",
    "missed": "No asistida",
    "rescheduled": "Reagendada",
    "cancelled": "Cancelada",
}
ENTRY_KINDS = ("alergia", "condicion", "medicacion", "vacuna", "nota")
KIND_LABELS = {
    "alergia": "Alergias",
    "condicion": "Condiciones",
    "medicacion": "Medicación",
    "vacuna": "Vacunas",
    "nota": "Notas",
}


class AppointmentInput(BaseModel):
    member_id: int
    title: str
    doctor: str = ""
    place: str = ""
    at: datetime
    status: str = "scheduled"
    notes: str = ""
    private: bool = False
    show_on_wall: bool = False

    @field_validator("status")
    @classmethod
    def valid_status(cls, v: str) -> str:
        if v not in APPOINTMENT_STATUS:
            raise ValueError("Estado inválido")
        return v


class PhotoCaptionInput(BaseModel):
    caption: str = ""


class MedicalEntryInput(BaseModel):
    member_id: int
    kind: str = "nota"
    title: str
    detail: str = ""
    day: date | None = None
    dose: str = ""
    frequency: str = ""
    end_date: date | None = None
    private: bool = False
    show_on_wall: bool = False

    @field_validator("kind")
    @classmethod
    def valid_kind(cls, v: str) -> str:
        if v not in ENTRY_KINDS:
            raise ValueError("Tipo inválido")
        return v


VITAL_KINDS = {
    "peso": {"label": "Peso", "unit": "kg", "icon": "scale"},
    "talla": {"label": "Talla", "unit": "cm", "icon": "ruler"},
    "presion": {"label": "Presión", "unit": "mmHg", "icon": "heart-pulse"},
    "glucosa": {"label": "Glucosa", "unit": "mg/dL", "icon": "droplet"},
    "temperatura": {"label": "Temperatura", "unit": "°C", "icon": "thermometer"},
    "pulso": {"label": "Pulso", "unit": "lpm", "icon": "heart-pulse"},
    "saturacion": {"label": "Saturación", "unit": "%", "icon": "lungs"},
}

STUDY_KINDS = {
    "analisis": {"label": "Análisis", "icon": "flask-conical"},
    "radiografia": {"label": "Radiografía", "icon": "bone"},
    "ecografia": {"label": "Ecografía", "icon": "scan"},
    "resonancia": {"label": "Resonancia", "icon": "layers"},
    "tomografia": {"label": "Tomografía", "icon": "layers"},
    "otro": {"label": "Otro", "icon": "file"},
}

FOLLOWUP_KINDS = {
    "consulta": {"label": "Consulta", "icon": "stethoscope"},
    "receta": {"label": "Receta", "icon": "pill"},
    "tratamiento": {"label": "Tratamiento", "icon": "clipboard"},
    "control": {"label": "Control", "icon": "calendar"},
    "otro": {"label": "Otro", "icon": "file"},
}

FOLLOWUP_STATUSES = {
    "pending": "Pendiente",
    "done": "Asistido",
    "missed": "No asistido",
    "rescheduled": "Reagendado",
    "cancelled": "Cancelado",
}

PENDING_KINDS = {
    "cita": "Cita pendiente",
    "tema": "Tema médico",
}

FIRSTAID_CATEGORIES = {
    "medicamento": {"label": "Medicamento", "icon": "pill"},
    "material": {"label": "Material de curación", "icon": "shield"},
    "instrumental": {"label": "Instrumental", "icon": "wrench"},
    "otro": {"label": "Otro", "icon": "package"},
}


class FollowUpInput(BaseModel):
    member_id: int
    kind: str = "consulta"
    title: str
    doctor: str = ""
    place: str = ""
    day: date | None = None
    notes: str = ""
    next_date: date | None = None
    status: str = "pending"
    private: bool = False
    show_on_wall: bool = False

    @field_validator("kind")
    @classmethod
    def valid_followup_kind(cls, v: str) -> str:
        if v not in FOLLOWUP_KINDS:
            raise ValueError("Tipo inválido")
        return v

    @field_validator("status")
    @classmethod
    def valid_followup_status(cls, v: str) -> str:
        if v not in FOLLOWUP_STATUSES:
            raise ValueError("Estado inválido")
        return v


class PendingInput(BaseModel):
    member_id: int
    kind: str = "tema"
    title: str
    doctor: str = ""
    place: str = ""
    notes: str = ""
    done: bool = False

    @field_validator("kind")
    @classmethod
    def valid_pending_kind(cls, v: str) -> str:
        if v not in PENDING_KINDS:
            raise ValueError("Tipo inválido")
        return v


class FirstAidInput(BaseModel):
    name: str
    category: str = "medicamento"
    uses: str = ""
    quantity: str = ""
    location: str = ""
    expires_at: date | None = None
    notes: str = ""

    @field_validator("category")
    @classmethod
    def valid_firstaid_category(cls, v: str) -> str:
        if v not in FIRSTAID_CATEGORIES:
            raise ValueError("Categoría inválida")
        return v


class VitalInput(BaseModel):
    member_id: int
    kind: str = "peso"
    value: float
    value2: float | None = None
    day: date | None = None
    notes: str = ""
    private: bool = False

    @field_validator("kind")
    @classmethod
    def valid_vital(cls, v: str) -> str:
        if v not in VITAL_KINDS:
            raise ValueError("Tipo de medición inválido")
        return v


class DietInput(BaseModel):
    diet_type: str = "omnivora"
    notes: str = ""

    @field_validator("diet_type")
    @classmethod
    def valid_diet(cls, v: str) -> str:
        if v not in DIET_KEYS:
            raise ValueError("Tipo de dieta inválido")
        return v


def _serialize_diet(diet: MedicalDiet) -> dict:
    info = diet_info(diet.diet_type)
    return {
        "id": diet.id,
        "member_id": diet.member_id,
        "diet_type": info["key"],
        "diet_label": info["label"],
        "notes": diet.notes,
        "updated_by": diet.updated_by,
        "updated_at": diet.updated_at.isoformat() if diet.updated_at else None,
    }


def _serialize_diet_file(f: MedicalDietFile) -> dict:
    return {
        "id": f.id,
        "member_id": f.member_id,
        "title": f.title,
        "original_name": f.original_name,
        "mime": f.mime,
        "size": f.size,
        "url": f"/api/medical/diet-files/{f.filename}",
        "created_by": f.created_by,
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }


def _can_see(obj, member: Member) -> bool:
    """Lo privado solo lo ve quien lo creó; lo compartido lo ve la familia."""
    return not bool(getattr(obj, "private", False)) or obj.created_by == member.id


def _require_visible(obj, member: Member, detail: str):
    if obj is None or not _can_see(obj, member):
        raise HTTPException(status_code=404, detail=detail)
    return obj


def _check_privacy_change(existing, wanted: bool, member: Member) -> None:
    if bool(wanted) != bool(getattr(existing, "private", False)) and existing.created_by != member.id:
        raise HTTPException(
            status_code=403,
            detail="Solo quien lo creó puede cambiar la privacidad",
        )


async def _broadcast_visibility(
    type_: str, data: dict, obj, was_private: bool, deleted_type: str | None = None
) -> None:
    if obj.private:
        await manager.broadcast(type_, data, only_member_id=obj.created_by)
        if not was_private and deleted_type:
            if deleted_type in ("medical.vital", "medical.study"):
                payload = {"id": obj.id, "deleted": True}
            else:
                payload = {"id": obj.id}
            await manager.broadcast(
                deleted_type, payload, except_member_id=obj.created_by
            )
    else:
        await manager.broadcast(type_, data)


def _serialize_appt_photo(p: AppointmentPhoto, session: SessionDep) -> dict:
    creator = session.get(Member, p.created_by)
    return {
        "id": p.id,
        "url": f"/api/medical/photos/{p.filename}",
        "caption": p.caption,
        "created_by_name": full_name(creator) if creator else "?",
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def _calendar_link(session: SessionDep, source_type: str, source_id: int) -> dict:
    """Id y fecha del evento de calendario generado desde Salud (si existe)."""
    event = session.exec(
        select(Event).where(
            Event.source_type == source_type,
            Event.source_id == source_id,
        )
    ).first()
    return {
        "calendar_event_id": event.id if event else None,
        "calendar_event_start": event.start_at.isoformat() if event else None,
        "calendar_event_title": event.title if event else None,
    }


def _serialize_appt(a: Appointment, session: SessionDep) -> dict:
    member = session.get(Member, a.member_id)
    photos = session.exec(
        select(AppointmentPhoto)
        .where(AppointmentPhoto.appointment_id == a.id)
        .order_by(AppointmentPhoto.id)
    ).all()
    return {
        "id": a.id,
        "member_id": a.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "title": a.title,
        "doctor": a.doctor,
        "place": a.place,
        "at": a.at.isoformat(),
        "status": a.status,
        "status_label": APPOINTMENT_STATUS_LABELS.get(a.status, "Programada"),
        "notes": a.notes,
        "private": bool(a.private),
        "show_on_wall": bool(a.show_on_wall),
        "created_by": a.created_by,
        "photos": [_serialize_appt_photo(p, session) for p in photos],
        **_calendar_link(session, "appointment", a.id),
    }


def _serialize_entry(e: MedicalEntry, session: SessionDep) -> dict:
    member = session.get(Member, e.member_id)
    active = None
    if e.kind == "medicacion":
        active = e.end_date is None or e.end_date >= date.today()
    return {
        "id": e.id,
        "member_id": e.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "kind": e.kind,
        "kind_label": KIND_LABELS[e.kind],
        "title": e.title,
        "detail": e.detail,
        "day": e.day.isoformat() if e.day else None,
        "dose": e.dose,
        "frequency": e.frequency,
        "end_date": e.end_date.isoformat() if e.end_date else None,
        "active": active,
        "private": bool(e.private),
        "show_on_wall": bool(e.show_on_wall),
        "created_by": e.created_by,
    }


def _serialize_vital(v: MedicalVital) -> dict:
    meta = VITAL_KINDS[v.kind]
    return {
        "id": v.id,
        "member_id": v.member_id,
        "kind": v.kind,
        "kind_label": meta["label"],
        "unit": meta["unit"],
        "icon": meta["icon"],
        "value": v.value,
        "value2": v.value2,
        "day": v.day.isoformat(),
        "notes": v.notes,
        "private": bool(v.private),
        "created_by": v.created_by,
    }


def _slug(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in norm if not unicodedata.combining(c)).lower()
    out = []
    for ch in plain:
        out.append(ch if ch.isalnum() else "-")
    return "-".join(part for part in "".join(out).split("-") if part)


def _serialize_study(s: MedicalStudy, session: SessionDep) -> dict:
    member = session.get(Member, s.member_id)
    meta = STUDY_KINDS.get(s.kind, STUDY_KINDS["otro"])
    return {
        "id": s.id,
        "member_id": s.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "kind": s.kind,
        "kind_label": meta["label"],
        "icon": meta["icon"],
        "title": s.title,
        "day": s.day.isoformat() if s.day else None,
        "provider": s.provider,
        "notes": s.notes,
        "filename": s.filename,
        "papra_id": s.papra_id,
        "url": f"/api/papra/documents/{s.papra_id}/file" if s.papra_id else "",
        "private": bool(s.private),
        "show_on_wall": bool(s.show_on_wall),
        "created_by": s.created_by,
    }


def _serialize_followup_photo(p: FollowUpPhoto, session: SessionDep) -> dict:
    creator = session.get(Member, p.created_by)
    return {
        "id": p.id,
        "url": f"/api/medical/followup-photos/{p.filename}",
        "caption": p.caption,
        "created_by_name": full_name(creator) if creator else "?",
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def _serialize_followup(f: FollowUp, session: SessionDep) -> dict:
    member = session.get(Member, f.member_id)
    meta = FOLLOWUP_KINDS.get(f.kind, FOLLOWUP_KINDS["otro"])
    photos = session.exec(
        select(FollowUpPhoto)
        .where(FollowUpPhoto.followup_id == f.id)
        .order_by(FollowUpPhoto.id)
    ).all()
    return {
        "id": f.id,
        "member_id": f.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "kind": f.kind,
        "kind_label": meta["label"],
        "icon": meta["icon"],
        "title": f.title,
        "doctor": f.doctor,
        "place": f.place,
        "day": f.day.isoformat() if f.day else None,
        "notes": f.notes,
        "next_date": f.next_date.isoformat() if f.next_date else None,
        "status": f.status or "pending",
        "status_label": FOLLOWUP_STATUSES.get(f.status, "Pendiente"),
        "private": bool(f.private),
        "show_on_wall": bool(f.show_on_wall),
        "created_by": f.created_by,
        "photos": [_serialize_followup_photo(p, session) for p in photos],
        **_calendar_link(session, "followup", f.id),
    }


def _serialize_pending(p: MedicalPending, session: SessionDep) -> dict:
    member = session.get(Member, p.member_id)
    return {
        "id": p.id,
        "member_id": p.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "kind": p.kind,
        "kind_label": PENDING_KINDS.get(p.kind, "Tema médico"),
        "title": p.title,
        "doctor": p.doctor,
        "place": p.place,
        "notes": p.notes,
        "done": bool(p.done),
        "created_by": p.created_by,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "done_at": p.done_at.isoformat() if p.done_at else None,
    }


def _serialize_firstaid(item: FirstAidItem) -> dict:
    meta = FIRSTAID_CATEGORIES.get(item.category, FIRSTAID_CATEGORIES["otro"])
    return {
        "id": item.id,
        "name": item.name,
        "category": item.category,
        "category_label": meta["label"],
        "icon": meta["icon"],
        "uses": item.uses,
        "quantity": item.quantity,
        "location": item.location,
        "expires_at": item.expires_at.isoformat() if item.expires_at else None,
        "notes": item.notes,
        "image_url": media_url(f"firstaid/{item.image}") if item.image else "",
        "created_by": item.created_by,
    }


def _save_upload_image(
    file: UploadFile, dest_dir, prefix: str, max_side: int = 1400
) -> str:
    """Procesa una imagen subida (orientación EXIF + JPEG reducido)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageOps

        with Image.open(file.file) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((max_side, max_side))
            filename = f"{prefix}_{uuid.uuid4().hex[:8]}.jpg"
            img.save(dest_dir / filename, "JPEG", quality=85)
            return filename
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")


# ---------- Appointments ----------
@router.get("/appointments")
def list_appointments(
    session: SessionDep, member: CurrentMember, member_id: int | None = None
) -> list[dict]:
    q = select(Appointment)
    if member_id:
        q = q.where(Appointment.member_id == member_id)
    rows = session.exec(q).all()
    return [
        _serialize_appt(a, session) for a in rows if _can_see(a, member)
    ]


@router.post("/appointments")
async def create_appointment(
    body: AppointmentInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El motivo es obligatorio")
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    appt = Appointment(
        member_id=body.member_id,
        title=body.title.strip(),
        doctor=body.doctor.strip(),
        place=body.place.strip(),
        at=body.at,
        status=body.status,
        notes=body.notes.strip(),
        private=body.private,
        show_on_wall=body.show_on_wall and not body.private,
        created_by=member.id,
    )
    session.add(appt)
    session.commit()
    session.refresh(appt)
    await sync_appointment_event(session, appt)
    data = _serialize_appt(appt, session)
    await manager.broadcast(
        "appointment.created", data,
        only_member_id=appt.created_by if appt.private else None,
    )
    if not appt.private:
        push_utils.notify_all_except(
            member.id, "🩺 Nueva cita médica",
            f"{data['member_name']}: {appt.title} — {appt.at:%d/%m %H:%M}",
            area="salud",
        )
    return data


@router.post("/appointments/{appt_id}/photos")
async def upload_appointment_photo(
    appt_id: int,
    session: SessionDep,
    member: CurrentMember,
    file: UploadFile = File(...),
    caption: str = Form(""),
) -> dict:
    appt = _require_visible(
        session.get(Appointment, appt_id), member, "Cita no encontrada"
    )
    APPT_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image

        with Image.open(file.file) as img:
            img = img.convert("RGB")
            img.thumbnail((1400, 1400))
            filename = f"appt_{appt_id}_{uuid.uuid4().hex[:8]}.jpg"
            img.save(APPT_MEDIA_DIR / filename, "JPEG", quality=85)
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    photo = AppointmentPhoto(
        appointment_id=appt_id,
        filename=filename,
        caption=caption.strip()[:200],
        created_by=member.id,
    )
    session.add(photo)
    session.commit()
    session.refresh(photo)
    data = _serialize_appt(appt, session)
    await manager.broadcast(
        "appointment.updated", data,
        only_member_id=appt.created_by if appt.private else None,
    )
    return data


@router.get("/photos/{filename}")
def get_appointment_photo(filename: str, session: SessionDep, token: str = Query(...)):
    """Foto de cita. Va con ?token= porque un <img> no envía cabeceras."""
    member = validate_token(session, token, touch=False)
    if member is None:
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada")
    photo = session.exec(
        select(AppointmentPhoto).where(AppointmentPhoto.filename == filename)
    ).first()
    appt = session.get(Appointment, photo.appointment_id) if photo else None
    path = APPT_MEDIA_DIR / filename
    if appt is None or not _can_see(appt, member) or not path.is_file():
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    return FileResponse(path)


@router.patch("/appointment-photos/{photo_id}")
async def update_appointment_photo(
    photo_id: int, body: PhotoCaptionInput, session: SessionDep, member: CurrentMember
) -> dict:
    photo = session.get(AppointmentPhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    appt = _require_visible(
        session.get(Appointment, photo.appointment_id), member, "Foto no encontrada"
    )
    photo.caption = body.caption.strip()[:200]
    session.add(photo)
    session.commit()
    session.refresh(photo)
    data = _serialize_appt(appt, session)
    await manager.broadcast(
        "appointment.updated", data,
        only_member_id=appt.created_by if appt.private else None,
    )
    return data


@router.delete("/appointment-photos/{photo_id}")
async def delete_appointment_photo(
    photo_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    photo = session.get(AppointmentPhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    appt_id = photo.appointment_id
    appt = _require_visible(
        session.get(Appointment, appt_id), member, "Foto no encontrada"
    )
    filename = photo.filename
    session.delete(photo)
    session.commit()
    (APPT_MEDIA_DIR / filename).unlink(missing_ok=True)
    data = _serialize_appt(appt, session)
    await manager.broadcast(
        "appointment.updated", data,
        only_member_id=appt.created_by if appt.private else None,
    )
    return data


@router.patch("/appointments/{appt_id}")
async def update_appointment(
    appt_id: int, body: AppointmentInput, session: SessionDep, member: CurrentMember
) -> dict:
    appt = _require_visible(
        session.get(Appointment, appt_id), member, "Cita no encontrada"
    )
    _check_privacy_change(appt, body.private, member)
    was_private = bool(appt.private)
    appt.member_id = body.member_id
    appt.title = body.title.strip()
    appt.doctor = body.doctor.strip()
    appt.place = body.place.strip()
    appt.at = body.at
    appt.status = body.status
    appt.notes = body.notes.strip()
    appt.private = body.private
    appt.show_on_wall = body.show_on_wall and not body.private
    session.add(appt)
    session.commit()
    session.refresh(appt)
    await sync_appointment_event(session, appt)
    data = _serialize_appt(appt, session)
    await _broadcast_visibility(
        "appointment.updated", data, appt, was_private, "appointment.deleted"
    )
    return data


@router.delete("/appointments/{appt_id}")
async def delete_appointment(
    appt_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    appt = _require_visible(
        session.get(Appointment, appt_id), member, "Cita no encontrada"
    )
    was_private = bool(appt.private)
    photos = session.exec(
        select(AppointmentPhoto).where(AppointmentPhoto.appointment_id == appt_id)
    ).all()
    filenames = [p.filename for p in photos]
    for photo in photos:
        session.delete(photo)
    session.delete(appt)
    session.commit()
    for filename in filenames:
        (APPT_MEDIA_DIR / filename).unlink(missing_ok=True)
    await manager.broadcast(
        "appointment.deleted", {"id": appt_id},
        only_member_id=appt.created_by if was_private else None,
    )
    await remove_source_event(session, "appointment", appt_id)
    return {"ok": True}


# ---------- Medical record ----------
@router.get("/records")
def list_records(
    session: SessionDep, member: CurrentMember, member_id: int
) -> list[dict]:
    rows = session.exec(
        select(MedicalEntry)
        .where(MedicalEntry.member_id == member_id)
        .order_by(MedicalEntry.kind, MedicalEntry.day.desc().nullslast(), MedicalEntry.id.desc())
    ).all()
    return [_serialize_entry(e, session) for e in rows if _can_see(e, member)]


@router.post("/records")
async def create_record(
    body: MedicalEntryInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    entry = MedicalEntry(
        member_id=body.member_id,
        kind=body.kind,
        title=body.title.strip(),
        detail=body.detail.strip(),
        day=body.day,
        dose=body.dose.strip(),
        frequency=body.frequency.strip(),
        end_date=body.end_date,
        private=body.private,
        show_on_wall=body.show_on_wall and not body.private,
        created_by=member.id,
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    data = _serialize_entry(entry, session)
    await manager.broadcast(
        "medical.created", data,
        only_member_id=entry.created_by if entry.private else None,
    )
    return data


@router.patch("/records/{entry_id}")
async def update_record(
    entry_id: int, body: MedicalEntryInput, session: SessionDep, member: CurrentMember
) -> dict:
    entry = _require_visible(
        session.get(MedicalEntry, entry_id), member, "Entrada no encontrada"
    )
    _check_privacy_change(entry, body.private, member)
    was_private = bool(entry.private)
    entry.member_id = body.member_id
    entry.kind = body.kind
    entry.title = body.title.strip()
    entry.detail = body.detail.strip()
    entry.day = body.day
    entry.dose = body.dose.strip()
    entry.frequency = body.frequency.strip()
    entry.end_date = body.end_date
    entry.private = body.private
    entry.show_on_wall = body.show_on_wall and not body.private
    session.add(entry)
    session.commit()
    session.refresh(entry)
    data = _serialize_entry(entry, session)
    await _broadcast_visibility(
        "medical.updated", data, entry, was_private, "medical.deleted"
    )
    return data


@router.delete("/records/{entry_id}")
async def delete_record(
    entry_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    entry = _require_visible(
        session.get(MedicalEntry, entry_id), member, "Entrada no encontrada"
    )
    was_private = bool(entry.private)
    created_by = entry.created_by
    session.delete(entry)
    session.commit()
    await manager.broadcast(
        "medical.deleted", {"id": entry_id},
        only_member_id=created_by if was_private else None,
    )
    return {"ok": True}


# ---------- Signos vitales ----------
@router.get("/vitals")
def list_vitals(
    session: SessionDep, member: CurrentMember, member_id: int, kind: str | None = None
) -> list[dict]:
    q = select(MedicalVital).where(MedicalVital.member_id == member_id)
    if kind:
        q = q.where(MedicalVital.kind == kind)
    rows = session.exec(
        q.order_by(MedicalVital.day.desc(), MedicalVital.id.desc())
    ).all()
    return [_serialize_vital(v) for v in rows if _can_see(v, member)]


@router.post("/vitals")
async def add_vital(
    body: VitalInput, session: SessionDep, member: CurrentMember
) -> dict:
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    if body.kind == "presion" and body.value2 is None:
        raise HTTPException(status_code=422, detail="La presión necesita sistólica y diastólica")
    vital = MedicalVital(
        member_id=body.member_id,
        kind=body.kind,
        value=body.value,
        value2=body.value2,
        day=body.day or date.today(),
        notes=body.notes.strip(),
        private=body.private,
        created_by=member.id,
    )
    session.add(vital)
    session.commit()
    session.refresh(vital)
    data = _serialize_vital(vital)
    await manager.broadcast(
        "medical.vital", data,
        only_member_id=vital.created_by if vital.private else None,
    )
    return data


@router.delete("/vitals/{vital_id}")
async def delete_vital(
    vital_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    vital = _require_visible(
        session.get(MedicalVital, vital_id), member, "Medición no encontrada"
    )
    was_private = bool(vital.private)
    created_by = vital.created_by
    session.delete(vital)
    session.commit()
    await manager.broadcast(
        "medical.vital", {"id": vital_id, "deleted": True},
        only_member_id=created_by if was_private else None,
    )
    return {"ok": True}


# ---------- Dieta ----------
@router.get("/diets")
def list_diets(session: SessionDep, _: CurrentMember) -> dict:
    """Dietas guardadas de cada miembro y catálogo de tipos e ingredientes."""
    rows = session.exec(select(MedicalDiet)).all()
    files = session.exec(
        select(MedicalDietFile).order_by(
            MedicalDietFile.created_at.desc(), MedicalDietFile.id.desc()
        )
    ).all()
    return {
        "diets": [_serialize_diet(d) for d in rows],
        "files": [_serialize_diet_file(f) for f in files],
        "types": diet_catalog(),
        "ingredients": INGREDIENT_LABELS,
        "ai": llm.config(),
    }


@router.get("/diets/suggestions")
async def diet_suggestions(
    session: SessionDep,
    _: CurrentMember,
    ingredient: str = Query(..., max_length=80),
    member_id: int | None = None,
) -> dict:
    """Ideas locales, recetas de la familia y (si hay LLM) recetas con IA."""
    diet_type = "omnivora"
    if member_id is not None:
        diet = session.exec(
            select(MedicalDiet).where(MedicalDiet.member_id == member_id)
        ).first()
        if diet:
            diet_type = diet.diet_type
    recipes = [
        {"id": r.id, "title": r.title, "ingredients": r.ingredients}
        for r in session.exec(select(Recipe).order_by(Recipe.title)).all()
    ]
    result = diet_suggest(ingredient, diet_type, recipes)
    if llm.configured():
        result["llm"] = await llm.recipe_suggestions(ingredient, diet_type)
    else:
        result["llm"] = {
            "configured": False,
            "recipes": [],
            "note": "",
            "error": "",
        }
    return result


@router.put("/diets/{member_id}")
async def save_diet(
    member_id: int, body: DietInput, session: SessionDep, member: CurrentMember
) -> dict:
    if session.get(Member, member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    diet = session.exec(
        select(MedicalDiet).where(MedicalDiet.member_id == member_id)
    ).first()
    if diet is None:
        diet = MedicalDiet(
            member_id=member_id,
            diet_type=body.diet_type,
            notes=body.notes.strip()[:500],
            updated_by=member.id,
        )
    else:
        diet.diet_type = body.diet_type
        diet.notes = body.notes.strip()[:500]
        diet.updated_by = member.id
        diet.updated_at = utcnow()
    session.add(diet)
    session.commit()
    session.refresh(diet)
    data = _serialize_diet(diet)
    await manager.broadcast("medical.diet", data)
    return data


@router.post("/diets/files")
async def upload_diet_file(
    session: SessionDep,
    member: CurrentMember,
    member_id: int = Form(...),
    title: str = Form(""),
    file: UploadFile = File(...),
) -> dict:
    """Sube la dieta del bariatra (PDF o foto) de un miembro."""
    if session.get(Member, member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    ext = Path(file.filename or "").suffix.lower()
    if not ext and file.content_type:
        ext = {
            "application/pdf": ".pdf",
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/heic": ".heic",
            "image/heif": ".heif",
        }.get(file.content_type.lower(), "")
    if ext not in DIET_FILE_EXTS:
        raise HTTPException(
            status_code=422, detail="Formato no soportado: sube un PDF o una imagen"
        )
    raw = await file.read(MAX_DIET_FILE_SIZE + 1)
    if not raw:
        raise HTTPException(status_code=422, detail="El archivo está vacío")
    if len(raw) > MAX_DIET_FILE_SIZE:
        raise HTTPException(status_code=413, detail="El archivo es demasiado grande (máx. 20 MB)")
    filename = f"diet_{uuid.uuid4().hex}{ext}"
    (DIET_FILES_DIR / filename).write_bytes(raw)
    orig = Path(file.filename or f"dieta{ext}").name[:200] or f"dieta{ext}"
    clean_title = title.strip()[:120] or Path(orig).stem[:120] or "Dieta"
    mime = mimetypes.guess_type(filename)[0] or file.content_type or "application/octet-stream"
    rec = MedicalDietFile(
        member_id=member_id,
        title=clean_title,
        original_name=orig,
        filename=filename,
        mime=mime,
        size=len(raw),
        created_by=member.id,
    )
    session.add(rec)
    session.commit()
    session.refresh(rec)
    data = _serialize_diet_file(rec)
    await manager.broadcast("medical.diet_file", data)
    return data


@router.get("/diet-files/{filename}")
def get_diet_file(filename: str, session: SessionDep, token: str = Query(...)):
    """Archivo de dieta; va con ?token= porque un enlace o <img> no envía cabeceras."""
    member = validate_token(session, token, touch=False)
    if member is None:
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada")
    rec = session.exec(
        select(MedicalDietFile).where(MedicalDietFile.filename == filename)
    ).first()
    path = DIET_FILES_DIR / filename
    if rec is None or not path.is_file():
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    media_type = rec.mime or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return FileResponse(
        path,
        media_type=media_type,
        filename=rec.original_name or filename,
        content_disposition_type="inline",
    )


@router.delete("/diet-files/{file_id}")
async def delete_diet_file(
    file_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    rec = session.get(MedicalDietFile, file_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    (DIET_FILES_DIR / rec.filename).unlink(missing_ok=True)
    member_id = rec.member_id
    session.delete(rec)
    session.commit()
    await manager.broadcast(
        "medical.diet_file", {"id": file_id, "member_id": member_id, "deleted": True}
    )
    return {"ok": True}


@router.get("/overview")
def overview(session: SessionDep, member: CurrentMember) -> dict:
    """Resumen del expediente por miembro: entradas, medicación activa,
    próxima cita, estudios y última medición de cada signo vital."""
    members = session.exec(select(Member).order_by(Member.name)).all()
    diets = {d.member_id: d for d in session.exec(select(MedicalDiet)).all()}
    today = date.today()
    out = []
    for m in members:
        entries = [
            e for e in session.exec(
                select(MedicalEntry)
                .where(MedicalEntry.member_id == m.id)
                .order_by(MedicalEntry.day.desc().nullslast(), MedicalEntry.id.desc())
            ).all()
            if _can_see(e, member)
        ]
        appts = [
            a for a in session.exec(
                select(Appointment)
                .where(Appointment.member_id == m.id, Appointment.status.in_(["scheduled", "rescheduled"]))
                .order_by(Appointment.at)
            ).all()
            if _can_see(a, member)
        ]
        next_appt = next((a for a in appts if a.at.date() >= today), None)
        vitals = [
            v for v in session.exec(
                select(MedicalVital)
                .where(MedicalVital.member_id == m.id)
                .order_by(MedicalVital.day.desc(), MedicalVital.id.desc())
            ).all()
            if _can_see(v, member)
        ]
        latest_vitals = {}
        for v in vitals:
            if v.kind not in latest_vitals:
                latest_vitals[v.kind] = _serialize_vital(v)
        active_meds = [
            e for e in entries
            if e.kind == "medicacion" and (e.end_date is None or e.end_date >= today)
        ]
        studies = [
            st for st in session.exec(
                select(MedicalStudy)
                .where(MedicalStudy.member_id == m.id)
                .order_by(MedicalStudy.day.desc().nullslast(), MedicalStudy.id.desc())
            ).all()
            if _can_see(st, member)
        ]
        out.append({
            "member_id": m.id,
            "name": full_name(m),
            "color": m.color,
            "birthday": m.birthday.isoformat() if getattr(m, "birthday", None) else None,
            "entries": [_serialize_entry(e, session) for e in entries],
            "allergies": len([e for e in entries if e.kind == "alergia"]),
            "conditions": len([e for e in entries if e.kind == "condicion"]),
            "active_meds": len(active_meds),
            "vaccines": len([e for e in entries if e.kind == "vacuna"]),
            "next_appointment": _serialize_appt(next_appt, session) if next_appt else None,
            "latest_vitals": latest_vitals,
            "studies": len(studies),
            "last_study": _serialize_study(studies[0], session) if studies else None,
            "diet": _serialize_diet(diets[m.id]) if m.id in diets else None,
        })
    return {"members": out, "vital_kinds": VITAL_KINDS, "study_kinds": STUDY_KINDS}


# ---------- Estudios (escaneados a Papra) ----------
@router.get("/studies")
def list_studies(
    session: SessionDep, member: CurrentMember, member_id: int
) -> list[dict]:
    rows = session.exec(
        select(MedicalStudy)
        .where(MedicalStudy.member_id == member_id)
        .order_by(MedicalStudy.day.desc().nullslast(), MedicalStudy.id.desc())
    ).all()
    return [_serialize_study(s, session) for s in rows if _can_see(s, member)]


@router.post("/studies")
async def upload_study(
    session: SessionDep,
    member: CurrentMember,
    file: UploadFile = File(...),
    member_id: int = Form(...),
    kind: str = Form("analisis"),
    title: str = Form(""),
    day: str = Form(""),
    provider: str = Form(""),
    notes: str = Form(""),
    private: bool = Form(False),
    show_on_wall: bool = Form(False),
) -> dict:
    """Sube el estudio a Papra (tags: family, estudio, salud-<miembro>) y guarda
    los metadatos para listarlo en el expediente."""
    if kind not in STUDY_KINDS:
        raise HTTPException(status_code=422, detail="Tipo de estudio inválido")
    patient = session.get(Member, member_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")

    study_day = None
    if day.strip():
        try:
            study_day = date.fromisoformat(day.strip())
        except ValueError:
            raise HTTPException(status_code=422, detail="Fecha inválida")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="El archivo está vacío")
    member_tag = f"salud-{_slug(full_name(patient))}"
    uploaded = await papra_proxy.upload_bytes(
        file.filename,
        data,
        file.content_type,
        extra_tags=["estudio", member_tag],
    )

    study = MedicalStudy(
        member_id=member_id,
        kind=kind,
        title=title.strip() or (file.filename or "Estudio"),
        day=study_day or date.today(),
        provider=provider.strip(),
        notes=notes.strip(),
        papra_id=uploaded["id"],
        filename=file.filename or "",
        private=private,
        show_on_wall=show_on_wall and not private,
        created_by=member.id,
    )
    session.add(study)
    session.commit()
    session.refresh(study)
    data_out = _serialize_study(study, session)
    await manager.broadcast(
        "medical.study", data_out,
        only_member_id=study.created_by if study.private else None,
    )
    return data_out


@router.delete("/studies/{study_id}")
async def delete_study(
    study_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    study = _require_visible(
        session.get(MedicalStudy, study_id), member, "Estudio no encontrado"
    )
    was_private = bool(study.private)
    created_by = study.created_by
    if study.papra_id:
        try:
            await papra_proxy.delete_bytes(study.papra_id)
        except HTTPException:
            # si Papra ya no lo tiene, igual quitamos el registro local
            pass
    session.delete(study)
    session.commit()
    await manager.broadcast(
        "medical.study", {"id": study_id, "deleted": True},
        only_member_id=created_by if was_private else None,
    )
    return {"ok": True}


# ---------- Seguimientos (recetas, consultas y próximas citas) ----------
@router.get("/followups")
def list_followups(
    session: SessionDep, member: CurrentMember, member_id: int | None = None
) -> list[dict]:
    q = select(FollowUp)
    if member_id:
        q = q.where(FollowUp.member_id == member_id)
    rows = session.exec(q.order_by(FollowUp.day.desc(), FollowUp.id.desc())).all()
    return [_serialize_followup(f, session) for f in rows if _can_see(f, member)]


@router.post("/followups")
async def create_followup(
    body: FollowUpInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    followup = FollowUp(
        member_id=body.member_id,
        kind=body.kind,
        title=body.title.strip(),
        doctor=body.doctor.strip(),
        place=body.place.strip(),
        day=body.day or date.today(),
        notes=body.notes.strip(),
        next_date=body.next_date,
        status=body.status,
        private=body.private,
        show_on_wall=body.show_on_wall and not body.private,
        created_by=member.id,
    )
    session.add(followup)
    session.commit()
    session.refresh(followup)
    await sync_followup_event(session, followup)
    data = _serialize_followup(followup, session)
    await manager.broadcast(
        "followup.created",
        data,
        only_member_id=followup.created_by if followup.private else None,
    )
    if not followup.private:
        push_utils.notify_all_except(
            member.id,
            "🩺 Nuevo seguimiento médico",
            f"{data['member_name']}: {followup.title}",
            area="salud",
        )
    return data


@router.post("/followups/{followup_id}/photos")
async def upload_followup_photo(
    followup_id: int,
    session: SessionDep,
    member: CurrentMember,
    file: UploadFile = File(...),
    caption: str = Form(""),
) -> dict:
    followup = _require_visible(
        session.get(FollowUp, followup_id), member, "Seguimiento no encontrado"
    )
    filename = _save_upload_image(file, FOLLOWUP_MEDIA_DIR, f"followup_{followup_id}")
    photo = FollowUpPhoto(
        followup_id=followup_id,
        filename=filename,
        caption=caption.strip()[:200],
        created_by=member.id,
    )
    session.add(photo)
    session.commit()
    session.refresh(photo)
    data = _serialize_followup(followup, session)
    await manager.broadcast(
        "followup.updated",
        data,
        only_member_id=followup.created_by if followup.private else None,
    )
    return data


@router.get("/followup-photos/{filename}")
def get_followup_photo(filename: str, session: SessionDep, token: str = Query(...)):
    """Foto de seguimiento; va con ?token= porque un <img> no envía cabeceras."""
    member = validate_token(session, token, touch=False)
    if member is None:
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada")
    photo = session.exec(
        select(FollowUpPhoto).where(FollowUpPhoto.filename == filename)
    ).first()
    followup = session.get(FollowUp, photo.followup_id) if photo else None
    path = FOLLOWUP_MEDIA_DIR / filename
    if followup is None or not _can_see(followup, member) or not path.is_file():
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    return FileResponse(path)


@router.patch("/followup-photos/{photo_id}")
async def update_followup_photo(
    photo_id: int, body: PhotoCaptionInput, session: SessionDep, member: CurrentMember
) -> dict:
    photo = session.get(FollowUpPhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    followup = _require_visible(
        session.get(FollowUp, photo.followup_id), member, "Foto no encontrada"
    )
    photo.caption = body.caption.strip()[:200]
    session.add(photo)
    session.commit()
    session.refresh(photo)
    data = _serialize_followup(followup, session)
    await manager.broadcast(
        "followup.updated",
        data,
        only_member_id=followup.created_by if followup.private else None,
    )
    return data


@router.delete("/followup-photos/{photo_id}")
async def delete_followup_photo(
    photo_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    photo = session.get(FollowUpPhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    followup = _require_visible(
        session.get(FollowUp, photo.followup_id), member, "Foto no encontrada"
    )
    filename = photo.filename
    session.delete(photo)
    session.commit()
    (FOLLOWUP_MEDIA_DIR / filename).unlink(missing_ok=True)
    data = _serialize_followup(followup, session)
    await manager.broadcast(
        "followup.updated",
        data,
        only_member_id=followup.created_by if followup.private else None,
    )
    return data


@router.patch("/followups/{followup_id}")
async def update_followup(
    followup_id: int, body: FollowUpInput, session: SessionDep, member: CurrentMember
) -> dict:
    followup = _require_visible(
        session.get(FollowUp, followup_id), member, "Seguimiento no encontrado"
    )
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    _check_privacy_change(followup, body.private, member)
    was_private = bool(followup.private)
    followup.member_id = body.member_id
    followup.kind = body.kind
    followup.title = body.title.strip()
    followup.doctor = body.doctor.strip()
    followup.place = body.place.strip()
    followup.day = body.day or date.today()
    followup.notes = body.notes.strip()
    followup.next_date = body.next_date
    followup.status = body.status
    followup.private = body.private
    followup.show_on_wall = body.show_on_wall and not body.private
    session.add(followup)
    session.commit()
    session.refresh(followup)
    await sync_followup_event(session, followup)
    data = _serialize_followup(followup, session)
    await _broadcast_visibility(
        "followup.updated", data, followup, was_private, "followup.deleted"
    )
    return data


@router.delete("/followups/{followup_id}")
async def delete_followup(
    followup_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    followup = _require_visible(
        session.get(FollowUp, followup_id), member, "Seguimiento no encontrado"
    )
    was_private = bool(followup.private)
    created_by = followup.created_by
    photos = session.exec(
        select(FollowUpPhoto).where(FollowUpPhoto.followup_id == followup_id)
    ).all()
    filenames = [p.filename for p in photos]
    for photo in photos:
        session.delete(photo)
    session.delete(followup)
    session.commit()
    for filename in filenames:
        (FOLLOWUP_MEDIA_DIR / filename).unlink(missing_ok=True)
    await manager.broadcast(
        "followup.deleted",
        {"id": followup_id},
        only_member_id=created_by if was_private else None,
    )
    await remove_source_event(session, "followup", followup_id)
    return {"ok": True}


# ---------- Pendientes médicos (citas sin fecha y temas por resolver) ----------
@router.get("/pending")
def list_pending(
    session: SessionDep,
    member: CurrentMember,
    member_id: int | None = None,
    kind: str | None = None,
) -> list[dict]:
    q = select(MedicalPending)
    if member_id is not None:
        q = q.where(MedicalPending.member_id == member_id)
    if kind:
        q = q.where(MedicalPending.kind == kind)
    rows = session.exec(q.order_by(MedicalPending.done, MedicalPending.id.desc())).all()
    return [_serialize_pending(p, session) for p in rows]


@router.post("/pending")
async def create_pending(
    body: PendingInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    item = MedicalPending(
        member_id=body.member_id,
        kind=body.kind,
        title=body.title.strip(),
        doctor=body.doctor.strip() if body.kind == "cita" else "",
        place=body.place.strip() if body.kind == "cita" else "",
        notes=body.notes.strip(),
        done=body.done,
        done_at=utcnow() if body.done else None,
        created_by=member.id,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize_pending(item, session)
    await manager.broadcast("medical.pending", data)
    return data


@router.patch("/pending/{pending_id}")
async def update_pending(
    pending_id: int, body: PendingInput, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(MedicalPending, pending_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Pendiente no encontrado")
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if session.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    item.member_id = body.member_id
    item.kind = body.kind
    item.title = body.title.strip()
    item.doctor = body.doctor.strip() if body.kind == "cita" else ""
    item.place = body.place.strip() if body.kind == "cita" else ""
    item.notes = body.notes.strip()
    if bool(body.done) != bool(item.done):
        item.done_at = utcnow() if body.done else None
    item.done = body.done
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize_pending(item, session)
    await manager.broadcast("medical.pending", data)
    return data


@router.delete("/pending/{pending_id}")
async def delete_pending(
    pending_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(MedicalPending, pending_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Pendiente no encontrado")
    session.delete(item)
    session.commit()
    await manager.broadcast("medical.pending", {"id": pending_id, "deleted": True})
    return {"ok": True}


# ---------- Botiquín ----------
@router.get("/firstaid")
def list_firstaid(session: SessionDep, member: CurrentMember) -> list[dict]:
    rows = session.exec(
        select(FirstAidItem).order_by(FirstAidItem.category, FirstAidItem.name)
    ).all()
    return [_serialize_firstaid(item) for item in rows]


@router.get("/firstaid/lookup/status")
def firstaid_lookup_status(_: CurrentMember) -> dict:
    return llm.config()


@router.get("/firstaid/lookup")
async def firstaid_lookup(
    _: CurrentMember,
    name: str = Query(..., min_length=2, max_length=120),
) -> dict:
    """Busca con un LLM para qué sirve un medicamento (para el botiquín)."""
    clean = " ".join(name.split())[:120]
    if not llm.configured():
        raise HTTPException(
            status_code=503,
            detail="Búsqueda con IA no configurada: añade LLM_API_KEY en el servidor",
        )
    try:
        uses = await llm.medicine_uses(clean)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"name": clean, "uses": uses}


@router.post("/firstaid")
async def create_firstaid(
    body: FirstAidInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.name.strip():
        raise HTTPException(status_code=422, detail="El nombre es obligatorio")
    item = FirstAidItem(
        name=body.name.strip(),
        category=body.category,
        uses=body.uses.strip(),
        quantity=body.quantity.strip(),
        location=body.location.strip(),
        expires_at=body.expires_at,
        notes=body.notes.strip(),
        created_by=member.id,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize_firstaid(item)
    await manager.broadcast("firstaid.created", data)
    return data


@router.patch("/firstaid/{item_id}")
async def update_firstaid(
    item_id: int, body: FirstAidInput, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(FirstAidItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    if not body.name.strip():
        raise HTTPException(status_code=422, detail="El nombre es obligatorio")
    item.name = body.name.strip()
    item.category = body.category
    item.uses = body.uses.strip()
    item.quantity = body.quantity.strip()
    item.location = body.location.strip()
    item.expires_at = body.expires_at
    item.notes = body.notes.strip()
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize_firstaid(item)
    await manager.broadcast("firstaid.updated", data)
    return data


@router.delete("/firstaid/{item_id}")
async def delete_firstaid(
    item_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(FirstAidItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    if item.image:
        (FIRSTAID_MEDIA_DIR / item.image).unlink(missing_ok=True)
    session.delete(item)
    session.commit()
    await manager.broadcast("firstaid.deleted", {"id": item_id})
    return {"ok": True}


@router.post("/firstaid/{item_id}/photo")
async def upload_firstaid_photo(
    item_id: int, session: SessionDep, member: CurrentMember, file: UploadFile = File(...)
) -> dict:
    item = session.get(FirstAidItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    filename = _save_upload_image(file, FIRSTAID_MEDIA_DIR, f"firstaid_{item_id}")
    if item.image and item.image != filename:
        (FIRSTAID_MEDIA_DIR / item.image).unlink(missing_ok=True)
    item.image = filename
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize_firstaid(item)
    await manager.broadcast("firstaid.updated", data)
    return data


@router.delete("/firstaid/{item_id}/photo")
async def delete_firstaid_photo(
    item_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(FirstAidItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Elemento no encontrado")
    if item.image:
        (FIRSTAID_MEDIA_DIR / item.image).unlink(missing_ok=True)
    item.image = ""
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize_firstaid(item)
    await manager.broadcast("firstaid.updated", data)
    return data
