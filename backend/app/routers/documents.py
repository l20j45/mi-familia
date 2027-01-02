import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlmodel import select

from app.database import DATA_DIR
from app.deps import CurrentMember, SessionDep
from app.models import FamilyFile, Member
from app.ws import manager

router = APIRouter(prefix="/api/documents", tags=["documents"])

FILES_DIR = DATA_DIR / "files"
FILES_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB
ALLOWED_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic",
    ".txt", ".csv", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".odt", ".ods", ".odp", ".zip",
}


def _serialize(doc: FamilyFile, session: SessionDep) -> dict:
    member = session.get(Member, doc.member_id)
    return {
        "id": doc.id,
        "url": f"/api/files/{doc.filename}",
        "original_name": doc.original_name,
        "folder": doc.folder,
        "member_name": member.name if member else "?",
        "created_at": doc.created_at.isoformat(),
    }


@router.get("")
def list_documents(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(
        select(FamilyFile).order_by(FamilyFile.folder, FamilyFile.original_name)
    ).all()
    return [_serialize(d, session) for d in rows]


@router.post("")
async def upload_document(
    session: SessionDep,
    member: CurrentMember,
    file: UploadFile = File(...),
    folder: str = Form("General"),
) -> dict:
    original = Path(file.filename or "").name
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=422, detail=f"Formato no permitido: {ext or 'sin extensión'}")

    stored = f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}{ext}"
    dest = FILES_DIR / stored
    size = 0
    with dest.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_FILE_SIZE:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="El archivo supera 100 MB")
            out.write(chunk)

    doc = FamilyFile(
        filename=stored,
        original_name=original,
        folder=folder.strip() or "General",
        member_id=member.id,
    )
    session.add(doc)
    session.commit()
    session.refresh(doc)
    data = _serialize(doc, session)
    await manager.broadcast("document.created", data)
    return data


@router.delete("/{doc_id}")
async def delete_document(doc_id: int, session: SessionDep, _: CurrentMember) -> dict:
    doc = session.get(FamilyFile, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    (FILES_DIR / doc.filename).unlink(missing_ok=True)
    session.delete(doc)
    session.commit()
    await manager.broadcast("document.deleted", {"id": doc_id})
    return {"ok": True}
