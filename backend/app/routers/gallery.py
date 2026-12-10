import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlmodel import select

from app.database import DATA_DIR
from app.deps import CurrentMember, SessionDep
from app.models import Member, Photo, full_name
from app.routers import push as push_utils
from app.ws import manager

router = APIRouter(prefix="/api/gallery", tags=["gallery"])

MEDIA_DIR = DATA_DIR / "media"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".heic",
                      ".mp4", ".webm", ".mov", ".m4v"}
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB


def _serialize(photo: Photo, session: SessionDep) -> dict:
    member = session.get(Member, photo.member_id)
    ext = Path(photo.filename).suffix.lower()
    return {
        "id": photo.id,
        "url": f"/api/media/{photo.filename}",
        "thumb": f"/api/media/{photo.thumb}" if photo.thumb else f"/api/media/{photo.filename}",
        "caption": photo.caption,
        "is_video": ext in {".mp4", ".webm", ".mov", ".m4v"},
        "member_id": photo.member_id,
        "member_name": full_name(member) if member else "?",
        "member_color": member.color if member else "#64748b",
        "created_at": photo.created_at.isoformat(),
    }


@router.get("")
def list_photos(session: SessionDep, _: CurrentMember, limit: int = 200) -> list[dict]:
    rows = session.exec(select(Photo).order_by(Photo.id.desc()).limit(limit)).all()
    return [_serialize(p, session) for p in rows]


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
    if ext not in {".mp4", ".webm", ".mov", ".m4v"}:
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
        member.id, "📸 Nueva foto", caption.strip() or f"{member.name} subió una foto"
    )
    return data


@router.patch("/{photo_id}")
async def update_caption(
    photo_id: int, session: SessionDep, member: CurrentMember,
    caption: str = Form(...),
) -> dict:
    photo = session.get(Photo, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    if photo.member_id != member.id and not member.is_admin:
        raise HTTPException(status_code=403, detail="Solo el autor puede editar el pie")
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
