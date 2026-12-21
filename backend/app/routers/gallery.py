import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from sqlmodel import select

from app.database import DATA_DIR
from app.media import media_url
from app.deps import CurrentMember, SessionDep
from app.models import (
    Appointment,
    AppointmentPhoto,
    HomeItem,
    MaintenanceItem,
    Member,
    PantryConsumption,
    PantryItem,
    Photo,
    Recipe,
    RecipePhoto,
    full_name,
)
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/gallery", tags=["gallery"])

MEDIA_DIR = DATA_DIR / "media"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".heic",
                      ".mp4", ".webm", ".mov", ".m4v"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v"}
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB

SOURCE_LABELS = {
    "galeria": "Galería",
    "recetas": "Recetas",
    "casa": "Casa",
    "mantenimiento": "Mantenimiento",
    "despensa": "Despensa",
    "citas": "Citas médicas",
}


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value else ""


def _entry(
    session: SessionDep,
    *,
    id: int,
    uid: str,
    source: str,
    url: str,
    thumb: str,
    caption: str,
    is_video: bool,
    member_id: int | None,
    created_at: datetime | None,
) -> dict:
    member = session.get(Member, member_id) if member_id else None
    avatar = (getattr(member, "avatar", "") or "") if member else ""
    return {
        "id": id,
        "uid": uid,
        "source": source,
        "source_label": SOURCE_LABELS[source],
        "url": url,
        "thumb": thumb,
        "caption": caption or "",
        "is_video": is_video,
        "member_id": member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "member_avatar": media_url(avatar),
        "created_at": _iso(created_at),
    }


def _serialize(photo: Photo, session: SessionDep) -> dict:
    ext = Path(photo.filename).suffix.lower()
    return _entry(
        session,
        id=photo.id,
        uid=f"galeria-{photo.id}",
        source="galeria",
        url=f"/api/media/{photo.filename}",
        thumb=(f"/api/media/{photo.thumb}" if photo.thumb else f"/api/media/{photo.filename}"),
        caption=photo.caption,
        is_video=ext in VIDEO_EXTENSIONS,
        member_id=photo.member_id,
        created_at=photo.created_at,
    )


def _media_entry(
    session: SessionDep,
    *,
    id: int,
    uid: str,
    source: str,
    url: str,
    caption: str,
    member_id: int | None,
    created_at: datetime | None,
    filename: str,
) -> dict:
    return _entry(
        session,
        id=id,
        uid=uid,
        source=source,
        url=url,
        thumb=url,
        caption=caption,
        is_video=Path(filename).suffix.lower() in VIDEO_EXTENSIONS,
        member_id=member_id,
        created_at=created_at,
    )


def _collect_all(session: SessionDep, viewer_id: int | None = None) -> list[dict]:
    items: list[dict] = []

    # Galería propia
    for photo in session.exec(select(Photo)).all():
        items.append(_serialize(photo, session))

    # Recetas
    recipes = {r.id: r.title for r in session.exec(select(Recipe)).all()}
    for photo in session.exec(select(RecipePhoto)).all():
        if not photo.filename:
            continue
        title = recipes.get(photo.recipe_id, "")
        items.append(_media_entry(
            session,
            id=photo.id,
            uid=f"receta-{photo.id}",
            source="recetas",
            url=f"/api/media/recipes/{photo.filename}",
            caption=photo.caption or title,
            member_id=photo.created_by,
            created_at=photo.created_at,
            filename=photo.filename,
        ))

    # Casa
    for item in session.exec(select(HomeItem)).all():
        if not item.image:
            continue
        items.append(_media_entry(
            session,
            id=item.id,
            uid=f"casa-{item.id}",
            source="casa",
            url=f"/api/media/home/{item.image}",
            caption=item.title,
            member_id=item.created_by or item.member_id,
            created_at=item.created_at,
            filename=item.image,
        ))

    # Mantenimiento
    for item in session.exec(select(MaintenanceItem)).all():
        if not item.image:
            continue
        items.append(_media_entry(
            session,
            id=item.id,
            uid=f"maint-{item.id}",
            source="mantenimiento",
            url=f"/api/media/maintenance/{item.image}",
            caption=item.title,
            member_id=item.created_by or item.member_id,
            created_at=item.created_at,
            filename=item.image,
        ))

    # Despensa (productos e histórico de consumos)
    for item in session.exec(select(PantryItem)).all():
        if not item.image:
            continue
        items.append(_media_entry(
            session,
            id=item.id,
            uid=f"despensa-{item.id}",
            source="despensa",
            url=f"/api/media/pantry/{item.image}",
            caption=item.name,
            member_id=item.member_id,
            created_at=item.created_at,
            filename=item.image,
        ))
    for record in session.exec(select(PantryConsumption)).all():
        if not record.image:
            continue
        created_at = getattr(record, "created_at", None) or getattr(record, "consumed_at", None)
        items.append(_media_entry(
            session,
            id=record.id,
            uid=f"despensa-hist-{record.id}",
            source="despensa",
            url=f"/api/media/pantry/{record.image}",
            caption=getattr(record, "caption", "") or record.name,
            member_id=record.member_id,
            created_at=created_at,
            filename=record.image,
        ))

    # Citas médicas (las fotos de citas privadas solo las ve su dueño)
    all_appts = session.exec(select(Appointment)).all()
    appointments = {a.id: a for a in all_appts}
    for photo in session.exec(select(AppointmentPhoto)).all():
        if not photo.filename:
            continue
        appt = appointments.get(photo.appointment_id)
        if appt is not None and appt.private and appt.created_by != viewer_id:
            continue
        items.append(_media_entry(
            session,
            id=photo.id,
            uid=f"cita-{photo.id}",
            source="citas",
            url=f"/api/medical/photos/{photo.filename}",
            caption=photo.caption or (appt.title if appt else ""),
            member_id=photo.created_by,
            created_at=photo.created_at,
            filename=photo.filename,
        ))

    items.sort(key=lambda p: p.get("created_at") or "", reverse=True)
    return items


@router.get("")
def list_photos(session: SessionDep, member: CurrentMember, limit: int = 200) -> list[dict]:
    if limit <= 0:
        return []
    return _collect_all(session, member.id)[:limit]


@router.post("")
async def upload_photo(
    session: SessionDep,
    member: CurrentMember,
    file: UploadFile = File(...),
    caption: str = Form(""),
) -> dict:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=422, detail=f"Formato no permitido: {ext or '(desconocido)'}")

    stored = f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}{ext}"
    dest = MEDIA_DIR / stored
    size = 0
    with dest.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_FILE_SIZE:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="El archivo supera 50 MB")
            out.write(chunk)

    photo = Photo(filename=stored, thumb="", caption=caption.strip(), member_id=member.id)

    # Thumbnail for images (Pillow); videos keep empty thumb.
    if ext not in VIDEO_EXTENSIONS:
        try:
            from PIL import Image

            with Image.open(dest) as img:
                img = img.convert("RGB")
                img.thumbnail((640, 640))
                thumb_name = stored.rsplit(".", 1)[0] + "_t.jpg"
                img.save(MEDIA_DIR / thumb_name, "JPEG", quality=80)
                photo.thumb = thumb_name
        except Exception:
            photo.thumb = ""

    session.add(photo)
    session.commit()
    session.refresh(photo)
    data = _serialize(photo, session)
    await manager.broadcast("photo.created", data)
    push_utils.notify_all_except(
        member.id, "📸 Nueva foto", caption.strip() or f"{member.name} subió una foto", area="gallery"
    )
    return data


@router.patch("/{photo_id}")
async def update_caption(
    photo_id: int, request: Request, session: SessionDep, member: CurrentMember,
) -> dict:
    photo = session.get(Photo, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    if photo.member_id != member.id and not member.is_admin:
        raise HTTPException(status_code=403, detail="Solo el autor puede editar el pie")

    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
        if not isinstance(body, dict) or "caption" not in body:
            raise HTTPException(status_code=422, detail="El pie es obligatorio")
        caption = body.get("caption")
    else:
        form = await request.form()
        if "caption" not in form:
            raise HTTPException(status_code=422, detail="El pie es obligatorio")
        caption = form.get("caption")
    if not isinstance(caption, str):
        caption = str(caption or "")

    photo.caption = caption.strip()
    session.add(photo)
    session.commit()
    session.refresh(photo)
    data = _serialize(photo, session)
    await manager.broadcast("photo.updated", data)
    return data


@router.delete("/{photo_id}")
async def delete_photo(
    photo_id: int, session: SessionDep, member: CurrentMember
) -> dict:
    photo = session.get(Photo, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    if photo.member_id != member.id and not member.is_admin:
        raise HTTPException(status_code=403, detail="Solo el autor o un admin puede borrarla")
    (MEDIA_DIR / photo.filename).unlink(missing_ok=True)
    if photo.thumb:
        (MEDIA_DIR / photo.thumb).unlink(missing_ok=True)
    session.delete(photo)
    session.commit()
    await manager.broadcast("photo.deleted", {"id": photo_id})
    return {"ok": True}
