import os

import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.deps import CurrentMember

router = APIRouter(prefix="/api/papra", tags=["papra"])

# Papra instance (document management). Configure in the environment:
#   PAPRA_URL       — base URL of the Papra instance
#   PAPRA_API_KEY   — personal API key (ppapi_…). NEVER exposed to the frontend;
#                     all Papra calls are proxied through this backend.
#   PAPRA_ORG_ID    — optional; defaults to the first organization of the key.
PAPRA_URL = os.getenv("PAPRA_URL", "https://documentos.l20j45.us").rstrip("/")
PAPRA_API_KEY = os.getenv("PAPRA_API_KEY", "")
PAPRA_ORG_ID = os.getenv("PAPRA_ORG_ID", "")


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
    if not PAPRA_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Papra no configurada: falta PAPRA_API_KEY en el backend",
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


@router.get("/status")
async def status(_: CurrentMember) -> dict:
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
async def list_documents(_: CurrentMember) -> list[dict]:
    async with await _client() as client:
        org = await _org_id(client)
        docs: list[dict] = []
        page = 0
        # Papra pagina con pageIndex/pageSize (máx. 100 por página); traemos todo.
        while len(docs) < 500:
            resp = await client.get(
                f"/api/organizations/{org}/documents",
                params={"pageIndex": str(page), "pageSize": "100"},
            )
            if resp.status_code != 200:
                raise _papra_error(resp, "listar documentos")
            batch = resp.json().get("documents") or []
            docs.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return [
            {
                "id": d["id"],
                "name": d.get("originalName") or d.get("name"),
                "size": d.get("originalSize", 0),
                "mime_type": d.get("mimeType", ""),
                "created_at": d.get("createdAt"),
                "notes": d.get("notes") or "",
            }
            for d in docs
        ]


@router.get("/search")
async def search_documents(q: str, _: CurrentMember, limit: int = 10) -> list[dict]:
    if not q.strip():
        return []
    async with await _client() as client:
        org = await _org_id(client)
        resp = await client.get(
            f"/api/organizations/{org}/documents",
            params={"searchQuery": q, "pageIndex": "0", "pageSize": str(max(1, min(limit, 100)))},
        )
        if resp.status_code != 200:
            raise _papra_error(resp, "buscar documentos")
        docs = resp.json().get("documents") or []
        return [
            {
                "id": d["id"],
                "name": d.get("originalName") or d.get("name"),
                "url": f"{PAPRA_URL}/documents/{d['id']}",
            }
            for d in docs[: max(1, limit)]
        ]


@router.post("/documents")
async def upload_document(member: CurrentMember, file: UploadFile = File(...)) -> dict:
    data = await file.read()
    async with await _client() as client:
        org = await _org_id(client)
        resp = await client.post(
            f"/api/organizations/{org}/documents",
            files={
                "file": (
                    file.filename or "documento",
                    data,
                    file.content_type or "application/octet-stream",
                )
            },
        )
        if resp.status_code == 409:
            # Papra rechaza duplicados por nombre: devolvemos el existente.
            listing = await client.get(
                f"/api/organizations/{org}/documents",
                params={"pageIndex": "0", "pageSize": "100"},
            )
            if listing.status_code == 200:
                name = file.filename or "documento"
                for d in listing.json().get("documents") or []:
                    if d.get("originalName") == name:
                        return {
                            "id": d["id"],
                            "name": d.get("originalName") or d.get("name"),
                            "size": d.get("originalSize", 0),
                            "created_at": d.get("createdAt"),
                        }
            raise HTTPException(
                status_code=409,
                detail="Ya existe un documento con ese nombre en Papra",
            )
        if resp.status_code not in (200, 201):
            raise _papra_error(resp, "subir documento")
        d = resp.json().get("document") or {}
        if not d.get("id"):
            raise HTTPException(status_code=502, detail="Papra no devolvió el documento creado")
        return {
            "id": d["id"],
            "name": d.get("originalName") or d.get("name"),
            "size": d.get("originalSize", 0),
            "created_at": d.get("createdAt"),
        }


@router.get("/documents/{doc_id}/file")
async def download_document(doc_id: str, member: CurrentMember):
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
    async with await _client() as client:
        org = await _org_id(client)
        resp = await client.delete(f"/api/organizations/{org}/documents/{doc_id}")
        if resp.status_code not in (200, 204):
            raise _papra_error(resp, "eliminar documento")
        return {"ok": True}
