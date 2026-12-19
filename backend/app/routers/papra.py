"""Proxy to the Papra document manager (self-hosted, OCR + full-text search).

Papra is the core file repository. Policy: every document uploaded through this
app gets the `family` tag (plus any extra topical tag), and every list/search
from the app is scoped to documents carrying that tag. Documents uploaded
directly in Papra (untagged) stay invisible to the app.

Configure via env vars on the backend (loaded from backend/.env):
  PAPRA_URL     — base URL of the Papra instance
  PAPRA_API_KEY — personal API key generated in Papra (Account menu → API keys)
  PAPRA_ORG_ID  — optional; defaults to the first organization of the key
"""
import mimetypes
import os

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from sqlmodel import select

from app.database import get_session
from app.deps import CurrentMember
from app.models import MedicalStudy

router = APIRouter(prefix="/api/papra", tags=["papra"])

PAPRA_URL = os.environ.get("PAPRA_URL", "").rstrip("/")
PAPRA_API_KEY = os.environ.get("PAPRA_API_KEY", "")
PAPRA_ORG_ID = os.environ.get("PAPRA_ORG_ID", "")

FAMILY_TAG = "family"
_tag_cache: dict[str, str] = {}  # org → tagId del tag `family`


def _papra_error(resp: httpx.Response, action: str) -> HTTPException:
    try:
        body = resp.json()
        detail = body.get("detail") or body.get("message") or str(body)[:200]
    except Exception:
        detail = resp.text[:200]
    return HTTPException(
        status_code=502,
        detail=f"Papra ({action}) devolvió HTTP {resp.status_code}: {detail}",
    )


async def _client() -> httpx.AsyncClient:
    if not PAPRA_URL or not PAPRA_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Papra no configurada: faltan PAPRA_URL y PAPRA_API_KEY en el backend",
        )
    return httpx.AsyncClient(
        base_url=PAPRA_URL,
        headers={"Authorization": f"Bearer {PAPRA_API_KEY}"},
        timeout=120,
    )


async def _org_id(client: httpx.AsyncClient) -> str:
    if PAPRA_ORG_ID:
        return PAPRA_ORG_ID
    resp = await client.get("/api/organizations")
    if resp.status_code != 200:
        raise _papra_error(resp, "buscar organización")
    orgs = resp.json().get("organizations") or []
    if not orgs:
        raise HTTPException(
            status_code=502,
            detail="Papra: la API key no pertenece a ninguna organización",
        )
    return orgs[0]["id"]


async def _find_tag(client: httpx.AsyncClient, org: str, name: str) -> str | None:
    resp = await client.get(f"/api/organizations/{org}/tags")
    if resp.status_code != 200:
        raise _papra_error(resp, "listar tags")
    for t in resp.json().get("tags") or []:
        if (t.get("normalizedName") or t.get("name", "")).lower() == name.lower():
            return t["id"]
    return None


async def _tag_id(client: httpx.AsyncClient, org: str, name: str, create: bool = True) -> str:
    """Get-or-create a tag by name. The `family` tag result is cached per org."""
    if name.lower() == FAMILY_TAG and org in _tag_cache:
        return _tag_cache[org]
    found = await _find_tag(client, org, name)
    if found is None:
        if not create:
            raise HTTPException(status_code=502, detail=f"Papra: no existe el tag '{name}'")
        resp = await client.post(
            f"/api/organizations/{org}/tags",
            json={"name": name, "color": "#4f6af5" if name.lower() == FAMILY_TAG else "#94a3b8"},
        )
        if resp.status_code not in (200, 201):
            raise _papra_error(resp, f"crear tag '{name}'")
        found = resp.json()["tag"]["id"]
    if name.lower() == FAMILY_TAG:
        _tag_cache[org] = found
    return found


async def _attach_tag(client: httpx.AsyncClient, org: str, doc_id: str, tag_id: str) -> None:
    resp = await client.post(
        f"/api/organizations/{org}/documents/{doc_id}/tags",
        json={"tagId": tag_id},
    )
    # 409 = el documento ya tiene ese tag (p. ej. lo puso una regla de Papra):
    # etiquetar es idempotente, no un error.
    if resp.status_code not in (200, 201, 204, 409):
        raise _papra_error(resp, "etiquetar documento")


def _has_family_tag(doc: dict, family_id: str) -> bool:
    return any(t.get("id") == family_id for t in doc.get("tags") or [])


def _private_study_docs(member_id: int) -> dict[str, int]:
    """Estudios médicos privados: papra_id → dueño. Solo su dueño los ve."""
    with next(get_session()) as session:
        rows = session.exec(
            select(MedicalStudy).where(MedicalStudy.private == True)  # noqa: E712
        ).all()
    return {r.papra_id: r.created_by for r in rows if r.papra_id}


def _study_access_denied(doc_id: str, member_id: int) -> bool:
    owners = _private_study_docs(member_id)
    return doc_id in owners and owners[doc_id] != member_id


def _shape(doc: dict) -> dict:
    return {
        "id": doc["id"],
        "name": doc.get("originalName") or doc.get("name"),
        "size": doc.get("originalSize", 0),
        "mime_type": doc.get("mimeType", ""),
        "created_at": doc.get("createdAt"),
        "tags": [t.get("name", "") for t in doc.get("tags") or []],
    }


async def upload_bytes(
    filename: str | None,
    data: bytes,
    content_type: str | None = None,
    extra_tags: list[str] | None = None,
) -> dict:
    """Sube un archivo a Papra con el tag `family` + etiquetas extra.

    Reutilizable por otros módulos (p. ej. estudios médicos). Deduce el MIME por
    extensión para que Papra extraiga texto (OCR). Devuelve el documento con sus
    tags. Lanza 409 si ya existe un documento con ese nombre.
    """
    guessed, _ = mimetypes.guess_type(filename or "")
    ctype = (
        content_type
        if content_type not in (None, "application/octet-stream")
        else guessed
    )
    async with await _client() as client:
        org = await _org_id(client)

        async def _post(name: str) -> httpx.Response:
            return await client.post(
                f"/api/organizations/{org}/documents",
                files={"file": (name, data, ctype or "application/octet-stream")},
            )

        base = filename or "documento"
        resp = await _post(base)
        if resp.status_code == 409:
            # Papra no admite dos documentos con el mismo nombre: renombrar
            # automáticamente en vez de hacer fallar la subida (habitual en
            # estudios y fotos con nombres genéricos).
            from datetime import datetime as _dt

            stem, dot, ext = base.rpartition(".")
            if not dot:
                stem, ext = base, ""
            stamp = _dt.now().strftime("%Y%m%d-%H%M%S")
            base = f"{stem}-{stamp}{('.' + ext) if ext else ''}"
            resp = await _post(base)
        if resp.status_code == 409:
            raise HTTPException(
                status_code=409,
                detail="Ya existe un documento con ese nombre en Papra",
            )
        if resp.status_code not in (200, 201):
            raise _papra_error(resp, "subir documento")
        doc = resp.json().get("document") or {}
        doc_id = doc.get("id")
        if not doc_id:
            raise HTTPException(status_code=502, detail="Papra no devolvió el documento creado")

        family_id = await _tag_id(client, org, FAMILY_TAG)
        await _attach_tag(client, org, doc_id, family_id)
        tags = [FAMILY_TAG]
        for raw in extra_tags or []:
            name = (raw or "").strip()
            if not name or name.lower() == FAMILY_TAG:
                continue
            if name.lower() in [t.lower() for t in tags]:
                continue
            tid = await _tag_id(client, org, name)
            await _attach_tag(client, org, doc_id, tid)
            tags.append(name)

        return {
            "id": doc_id,
            "name": doc.get("originalName") or doc.get("name"),
            "size": doc.get("originalSize", 0),
            "created_at": doc.get("createdAt"),
            "tags": tags,
        }


async def delete_bytes(doc_id: str) -> None:
    """Elimina un documento de Papra (y su papelera)."""
    async with await _client() as client:
        org = await _org_id(client)
        resp = await client.delete(f"/api/organizations/{org}/documents/{doc_id}")
        if resp.status_code not in (200, 204):
            raise _papra_error(resp, "eliminar documento")


@router.get("/status")
async def status(_: CurrentMember) -> dict:
    if not PAPRA_URL:
        return {"connected": False, "url": PAPRA_URL, "error": "sin PAPRA_URL"}
    if not PAPRA_API_KEY:
        return {"connected": False, "url": PAPRA_URL, "error": "sin PAPRA_API_KEY"}
    try:
        async with await _client() as client:
            resp = await client.get("/api/organizations")
            if resp.status_code != 200:
                return {"connected": False, "url": PAPRA_URL, "error": f"HTTP {resp.status_code}"}
            orgs = resp.json().get("organizations") or []
            org = next((o for o in orgs if o["id"] == PAPRA_ORG_ID), orgs[0] if orgs else None)
            return {
                "connected": True,
                "url": PAPRA_URL,
                "organization": org.get("name") if org else None,
            }
    except httpx.HTTPError as exc:
        return {"connected": False, "url": PAPRA_URL, "error": str(exc)}


@router.get("/documents")
async def list_documents(member: CurrentMember) -> list[dict]:
    """Solo documentos con el tag `family` (hasta 500)."""
    hidden = _private_study_docs(member.id)
    async with await _client() as client:
        org = await _org_id(client)
        family_id = await _tag_id(client, org, FAMILY_TAG)
        docs: list[dict] = []
        for page in range(5):  # 5 × 100 = 500 máx
            resp = await client.get(
                f"/api/organizations/{org}/documents",
                params={"pageIndex": str(page), "pageSize": "100"},
            )
            if resp.status_code != 200:
                raise _papra_error(resp, "listar documentos")
            batch = resp.json().get("documents") or []
            docs.extend(
                d for d in batch
                if _has_family_tag(d, family_id)
                and not (d.get("id") in hidden and hidden[d["id"]] != member.id)
            )
            if len(batch) < 100:
                break
        docs.sort(key=lambda d: d.get("createdAt") or "", reverse=True)
        return [_shape(d) for d in docs]


@router.post("/documents")
async def upload_document(
    member: CurrentMember, file: UploadFile = File(...), tag: str = Form("")
) -> dict:
    data = await file.read()
    extra = [tag] if tag.strip() else []
    return await upload_bytes(file.filename, data, file.content_type, extra)


@router.get("/documents/{doc_id}/file")
async def download_document(doc_id: str, member: CurrentMember):
    if _study_access_denied(doc_id, member.id):
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    async with await _client() as client:
        org = await _org_id(client)
        resp = await client.get(f"/api/organizations/{org}/documents/{doc_id}/file")
        if resp.status_code != 200:
            raise _papra_error(resp, "descargar documento")
        return StreamingResponse(
            iter([resp.content]),
            media_type=resp.headers.get("content-type", "application/octet-stream"),
            headers={
                "Content-Disposition": resp.headers.get("content-disposition", "attachment"),
            },
        )


@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str, member: CurrentMember) -> dict:
    if _study_access_denied(doc_id, member.id):
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    await delete_bytes(doc_id)
    return {"ok": True}


@router.get("/search")
async def search_documents(
    member: CurrentMember, q: str, limit: int = 20
) -> list[dict]:
    """Búsqueda full-text (incluye OCR) restringida a documentos con tag `family`."""
    if not q.strip():
        return []
    hidden = _private_study_docs(member.id)
    async with await _client() as client:
        org = await _org_id(client)
        family_id = await _tag_id(client, org, FAMILY_TAG)
        resp = await client.get(
            f"/api/organizations/{org}/documents",
            params={"searchQuery": q.strip(), "pageIndex": "0", "pageSize": "100"},
        )
        if resp.status_code != 200:
            raise _papra_error(resp, "buscar documentos")
        docs = resp.json().get("documents") or []
        return [
            {
                "id": d["id"],
                "name": _shape(d)["name"],
                "url": f"{PAPRA_URL}/documents/{d['id']}",
            }
            for d in docs
            if _has_family_tag(d, family_id)
            and not (d["id"] in hidden and hidden[d["id"]] != member.id)
        ][: max(0, min(limit, 50))]
