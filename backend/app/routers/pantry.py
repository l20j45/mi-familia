import csv
import io
import unicodedata
import uuid
from datetime import date, datetime

from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from PIL import Image
from pydantic import BaseModel, field_validator
from sqlmodel import select

from app.database import DATA_DIR
from app.media import media_url
from app.deps import CurrentMember, SessionDep
from app.models import Member, PantryConsumption, PantryItem, full_name, utcnow
from app.ws import manager

router = APIRouter(prefix="/api/pantry", tags=["pantry"])

LOCATIONS = ("Despensa", "Nevera", "Congelador")

TEMPLATE_HEADERS = ("nombre", "cantidad", "ubicacion", "caduca")
TEMPLATE_ROWS = (
    ("Leche entera", "1 l", "Nevera", "2027-01-15"),
    ("Arroz redondo", "1 kg", "Despensa", ""),
    ("Guisantes", "2 bolsas", "Congelador", ""),
)

HEADER_ALIASES = {
    "nombre": "name",
    "name": "name",
    "producto": "name",
    "articulo": "name",
    "item": "name",
    "cantidad": "quantity",
    "quantity": "quantity",
    "cant": "quantity",
    "qty": "quantity",
    "ubicacion": "location",
    "location": "location",
    "lugar": "location",
    "sitio": "location",
    "donde": "location",
    "caduca": "expires",
    "caducidad": "expires",
    "caduca el": "expires",
    "expira": "expires",
    "expires": "expires",
    "vencimiento": "expires",
    "fecha": "expires",
    "fecha de caducidad": "expires",
}

LOCATION_ALIASES = {
    "despensa": "Despensa",
    "alacena": "Despensa",
    "almacen": "Despensa",
    "armario": "Despensa",
    "estante": "Despensa",
    "pantry": "Despensa",
    "nevera": "Nevera",
    "refrigerador": "Nevera",
    "refrigeradora": "Nevera",
    "frigorifico": "Nevera",
    "heladera": "Nevera",
    "refri": "Nevera",
    "fridge": "Nevera",
    "congelador": "Congelador",
    "congeladora": "Congelador",
    "freezer": "Congelador",
}

MAX_IMPORT_BYTES = 1_000_000
MAX_IMPORT_ROWS = 400


def _norm(value: str) -> str:
    raw = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    return " ".join(raw.lower().split())


def _decode_csv(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise HTTPException(status_code=422, detail="No se pudo leer el archivo (usa UTF-8)")


def _detect_delimiter(sample: str) -> str:
    first = next((line for line in sample.splitlines() if line.strip()), "")
    if first.strip().lower().startswith("sep="):
        candidate = first.strip()[4:].strip()
        if candidate in (";", ",", "\t"):
            return candidate
    counts = {d: first.count(d) for d in (";", ",", "\t")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def _parse_date(raw: str, line_no: int) -> date | None:
    text = (raw or "").strip()
    if not text:
        return None
    text = text.split("T")[0].split(" ")[0].strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(
        f"Fila {line_no}: fecha «{raw}» no válida (usa AAAA-MM-DD o DD/MM/AAAA)"
    )


def _parse_import(raw: bytes) -> tuple[list[dict], list[str]]:
    if not raw:
        raise HTTPException(status_code=422, detail="El archivo está vacío")
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=422, detail="El archivo es demasiado grande (máximo 1 MB)")
    text = _decode_csv(raw)
    lines = text.splitlines()
    if lines and lines[0].strip().lower().startswith("sep="):
        lines = lines[1:]
    body_text = "\n".join(lines)
    if not body_text.strip():
        raise HTTPException(status_code=422, detail="El archivo está vacío")
    reader = csv.reader(io.StringIO(body_text), delimiter=_detect_delimiter(body_text))
    rows = [row for row in reader if any((cell or "").strip() for cell in row)]
    if not rows:
        raise HTTPException(status_code=422, detail="El archivo está vacío")

    header_map: dict[str, int] = {}
    for index, cell in enumerate(rows[0]):
        key = HEADER_ALIASES.get(_norm(cell))
        if key and key not in header_map:
            header_map[key] = index
    if "name" in header_map:
        data_rows = rows[1:]
        first_line = 2
    else:
        # Sin cabecera: orden de la plantilla (nombre, cantidad, ubicación, caduca)
        header_map = {"name": 0, "quantity": 1, "location": 2, "expires": 3}
        data_rows = rows
        first_line = 1
    if not data_rows:
        raise HTTPException(status_code=422, detail="No hay productos en el archivo")
    if len(data_rows) > MAX_IMPORT_ROWS:
        raise HTTPException(
            status_code=422,
            detail=f"Máximo {MAX_IMPORT_ROWS} productos por importación",
        )

    parsed: list[dict] = []
    errors: list[str] = []
    for offset, row in enumerate(data_rows):
        line_no = first_line + offset

        def cell(key: str) -> str:
            index = header_map.get(key)
            if index is None or index >= len(row):
                return ""
            return (row[index] or "").strip()

        name = cell("name")
        if not name:
            errors.append(f"Fila {line_no}: falta el nombre")
            continue
        if len(name) > 120:
            errors.append(f"Fila {line_no}: el nombre es demasiado largo (máximo 120)")
            continue

        location_raw = cell("location")
        if location_raw:
            location = LOCATION_ALIASES.get(_norm(location_raw))
            if not location:
                errors.append(
                    f"Fila {line_no}: ubicación «{location_raw}» no válida "
                    "(usa Despensa, Nevera o Congelador)"
                )
                continue
        else:
            location = "Despensa"

        try:
            expires = _parse_date(cell("expires"), line_no)
        except ValueError as exc:
            errors.append(str(exc))
            continue

        parsed.append(
            {
                "name": name,
                "quantity": cell("quantity")[:80],
                "location": location,
                "expires": expires,
            }
        )
    return parsed, errors

PANTRY_MEDIA_DIR = DATA_DIR / "media" / "pantry"
PANTRY_MEDIA_DIR.mkdir(parents=True, exist_ok=True)


class PantryInput(BaseModel):
    name: str
    location: str = "Despensa"
    quantity: str = ""
    expires: date | None = None

    @field_validator("location")
    @classmethod
    def valid_location(cls, v: str) -> str:
        if v not in LOCATIONS:
            raise ValueError("Ubicación inválida")
        return v


class ConsumeInput(BaseModel):
    member_id: int | None = None


def _image_url(filename: str) -> str:
    return f"/api/media/pantry/{filename}" if filename else ""


def _serialize(item: PantryItem) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "location": item.location,
        "quantity": item.quantity,
        "expires": item.expires.isoformat() if item.expires else None,
        "image": _image_url(item.image),
    }


def _serialize_consumption(record: PantryConsumption, session) -> dict:
    member = session.get(Member, record.member_id)
    return {
        "id": record.id,
        "name": record.name,
        "location": record.location,
        "quantity": record.quantity,
        "image": _image_url(record.image),
        "member_id": record.member_id,
        "member_name": full_name(member) if member else "",
        "member_color": member.color if member else None,
        "member_avatar": media_url(member.avatar) if member else "",
        "consumed_at": record.consumed_at.isoformat() if record.consumed_at else None,
    }


def _remove_file(filename: str) -> None:
    if not filename:
        return
    (PANTRY_MEDIA_DIR / filename).unlink(missing_ok=True)


@router.get("/template.csv")
def pantry_template(_: CurrentMember) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(TEMPLATE_HEADERS)
    writer.writerows(TEMPLATE_ROWS)
    content = "\ufeff" + buf.getvalue()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="plantilla-despensa.csv"'
        },
    )


@router.post("/import")
async def import_pantry(
    session: SessionDep,
    member: CurrentMember,
    file: UploadFile = File(...),
) -> dict:
    raw = await file.read()
    parsed, errors = _parse_import(raw)
    created: list[PantryItem] = []
    for row in parsed:
        item = PantryItem(
            name=row["name"],
            location=row["location"],
            quantity=row["quantity"],
            expires=row["expires"],
            member_id=member.id,
        )
        session.add(item)
        created.append(item)
    data: list[dict] = []
    if created:
        session.commit()
        for item in created:
            session.refresh(item)
        data = [_serialize(item) for item in created]
        await manager.broadcast("pantry.imported", {"items": data})
    return {
        "created": data,
        "created_count": len(data),
        "errors": errors,
        "total": len(parsed) + len(errors),
    }


@router.get("")
def list_pantry(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(PantryItem).order_by(PantryItem.location, PantryItem.name)).all()
    return [_serialize(i) for i in rows]


@router.get("/history")
def list_history(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(
        select(PantryConsumption).order_by(
            PantryConsumption.consumed_at.desc(), PantryConsumption.id.desc()
        )
    ).all()
    return [_serialize_consumption(r, session) for r in rows]


@router.delete("/history/{record_id}")
async def delete_history(
    record_id: int, session: SessionDep, _: CurrentMember
) -> dict:
    record = session.get(PantryConsumption, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    filename = record.image
    session.delete(record)
    session.commit()
    _remove_file(filename)
    await manager.broadcast("pantry.history", {"id": record_id, "deleted": True})
    return {"ok": True}


@router.post("")
async def create_item(
    body: PantryInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.name.strip():
        raise HTTPException(status_code=422, detail="El nombre es obligatorio")
    item = PantryItem(
        name=body.name.strip(),
        location=body.location,
        quantity=body.quantity.strip(),
        expires=body.expires,
        member_id=member.id,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item)
    await manager.broadcast("pantry.created", data)
    return data


@router.post("/{item_id}/photo")
async def upload_photo(
    item_id: int,
    session: SessionDep,
    _: CurrentMember,
    file: UploadFile = File(...),
) -> dict:
    item = session.get(PantryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    try:
        raw = await file.read()
        with Image.open(io.BytesIO(raw)) as img:
            img = img.convert("RGB")
            img.thumbnail((900, 900))
            filename = f"pantry_{item_id}_{uuid.uuid4().hex[:8]}.jpg"
            img.save(PANTRY_MEDIA_DIR / filename, "JPEG", quality=85)
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    old = item.image
    if old and old != filename:
        _remove_file(old)
    item.image = filename
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item)
    await manager.broadcast("pantry.updated", data)
    return data


@router.post("/{item_id}/consume")
async def consume_item(
    item_id: int, body: ConsumeInput, session: SessionDep, member: CurrentMember
) -> dict:
    item = session.get(PantryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if body.member_id is None:
        who = member.id
    else:
        target = session.get(Member, body.member_id)
        if target is None:
            raise HTTPException(status_code=404, detail="Miembro no encontrado")
        who = target.id
    record = PantryConsumption(
        name=item.name,
        location=item.location,
        quantity=item.quantity,
        image=item.image,
        member_id=who,
        consumed_at=utcnow(),
    )
    session.add(record)
    session.delete(item)
    session.commit()
    session.refresh(record)
    await manager.broadcast("pantry.deleted", {"id": item_id})
    data = _serialize_consumption(record, session)
    await manager.broadcast("pantry.consumed", data)
    return data


@router.patch("/{item_id}")
async def update_item(
    item_id: int, body: PantryInput, session: SessionDep, _: CurrentMember
) -> dict:
    item = session.get(PantryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    item.name = body.name.strip()
    item.location = body.location
    item.quantity = body.quantity.strip()
    item.expires = body.expires
    session.add(item)
    session.commit()
    session.refresh(item)
    data = _serialize(item)
    await manager.broadcast("pantry.updated", data)
    return data


@router.delete("/{item_id}")
async def delete_item(item_id: int, session: SessionDep, _: CurrentMember) -> dict:
    item = session.get(PantryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    filename = item.image
    session.delete(item)
    session.commit()
    _remove_file(filename)
    await manager.broadcast("pantry.deleted", {"id": item_id})
    return {"ok": True}
