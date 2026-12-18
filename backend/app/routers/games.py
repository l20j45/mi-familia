"""Juegos de mesa: inventario, jugadores, partidas e histórico.

Incluye búsqueda/ficha en BoardGameGeek (proxy backend para evitar CORS) y
fotos locales de juegos y partidas en DATA_DIR/media/games.
"""
import asyncio
import csv
import html
import io
import json
import os
import re
import uuid
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone

import httpx
from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from PIL import Image
from pydantic import BaseModel
from sqlmodel import select

from app.database import DATA_DIR
from app.deps import CurrentMember, SessionDep
from app.models import (
    BoardGame,
    GamePlayer,
    GameScore,
    GameSession,
    Member,
    full_name,
)
from app.ws import manager

router = APIRouter(prefix="/api/games", tags=["games"])

GAMES_MEDIA_DIR = DATA_DIR / "media" / "games"
GAMES_MEDIA_DIR.mkdir(parents=True, exist_ok=True)

COLLECTIONS = {
    "owned": "En propiedad",
    "other": "No propio",
    "wishlist": "Lista de deseos",
}
WINNER_RULES = ("highest", "lowest")
GUEST_COLOR = "#64748b"
BGG_URL = "https://boardgamegeek.com/xmlapi2"
BGG_ERROR = "No se pudo consultar BoardGameGeek"


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _dt_ts(value: datetime | None) -> float:
    """Timestamp comparable aunque se mezclen datetimes naive y aware."""
    if value is None:
        return float("-inf")
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).timestamp()
    return value.timestamp()


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _local_game_file(url: str) -> str:
    """Devuelve el nombre de fichero si la URL apunta a media local de juegos."""
    if not url or not url.startswith("/api/media/games/"):
        return ""
    return url.rsplit("/", 1)[1]


def _remove_local_file(url: str) -> None:
    filename = _local_game_file(url)
    if not filename:
        return
    # evita rutas con separadores
    safe = filename.replace("\\", "/").rsplit("/", 1)[-1]
    if safe:
        (GAMES_MEDIA_DIR / safe).unlink(missing_ok=True)


def _save_image(raw: bytes, filename: str, max_size: int) -> None:
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img = img.convert("RGB")
            img.thumbnail((max_size, max_size))
            GAMES_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
            img.save(GAMES_MEDIA_DIR / filename, "JPEG", quality=85)
    except Exception:
        (GAMES_MEDIA_DIR / filename).unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")


def _member_maps(session) -> dict[int, Member]:
    return {m.id: m for m in session.exec(select(Member)).all()}


# ---------------------------------------------------------------------------
# Juegos (inventario)
# ---------------------------------------------------------------------------

class GameInput(BaseModel):
    title: str = ""
    bgg_id: int | None = None
    year: int | None = None
    image: str = ""
    thumbnail: str = ""
    min_players: int = 0
    max_players: int = 0
    playing_time: int = 0
    collection: str = "owned"
    score_sheet: str = ""
    cost: float | None = None
    new_value: float | None = None
    notes: str = ""


class GamePatch(BaseModel):
    title: str | None = None
    bgg_id: int | None = None
    year: int | None = None
    image: str | None = None
    thumbnail: str | None = None
    min_players: int | None = None
    max_players: int | None = None
    playing_time: int | None = None
    collection: str | None = None
    score_sheet: str | None = None
    cost: float | None = None
    new_value: float | None = None
    notes: str | None = None


def _validate_game(
    title: str,
    collection: str,
    min_players: int,
    max_players: int,
    playing_time: int,
) -> str:
    title = (title or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    if collection not in COLLECTIONS:
        raise HTTPException(status_code=422, detail="Colección inválida")
    if min_players < 0 or max_players < 0 or playing_time < 0:
        raise HTTPException(status_code=422, detail="Los números no pueden ser negativos")
    return title


def _validate_price(value: float | None, label: str) -> float | None:
    if value is None:
        return None
    if value < 0:
        raise HTTPException(status_code=422, detail=f"{label} no puede ser negativo")
    return round(float(value), 2)


def _serialize_game(
    game: BoardGame,
    sessions_count: int = 0,
    last_played: datetime | None = None,
) -> dict:
    return {
        "id": game.id,
        "title": game.title,
        "bgg_id": game.bgg_id,
        "year": game.year,
        "image": game.image or "",
        "thumbnail": game.thumbnail or "",
        "min_players": game.min_players,
        "max_players": game.max_players,
        "playing_time": game.playing_time,
        "collection": game.collection,
        "collection_label": COLLECTIONS.get(game.collection, "En propiedad"),
        "score_sheet": game.score_sheet or "",
        "cost": game.cost,
        "new_value": game.new_value,
        "notes": game.notes or "",
        "created_at": _iso(game.created_at),
        "sessions_count": sessions_count,
        "last_played": _iso(last_played),
        "is_local_image": bool(game.image) and game.image.startswith("/api/media/"),
    }


def _game_summary(session, game_id: int) -> tuple[int, datetime | None]:
    rows = session.exec(
        select(GameSession).where(GameSession.game_id == game_id)
    ).all()
    if not rows:
        return 0, None
    last = max(rows, key=lambda s: _dt_ts(s.played_at)).played_at
    return len(rows), last


def _serialize_game_full(session, game: BoardGame) -> dict:
    count, last = _game_summary(session, game.id)
    return _serialize_game(game, count, last)


@router.get("")
def list_games(
    session: SessionDep,
    _: CurrentMember,
    sort: str = "title",
) -> list[dict]:
    games = list(session.exec(select(BoardGame)).all())
    rows = session.exec(select(GameSession)).all()
    counts: dict[int, int] = {}
    last: dict[int, datetime] = {}
    for s in rows:
        counts[s.game_id] = counts.get(s.game_id, 0) + 1
        prev = last.get(s.game_id)
        if prev is None or _dt_ts(s.played_at) > _dt_ts(prev):
            last[s.game_id] = s.played_at

    if sort.lower() in ("recent", "last_played", "last", "played"):
        games.sort(
            key=lambda g: (
                _dt_ts(last.get(g.id)),
                (g.title or "").casefold(),
            ),
            reverse=True,
        )
    else:
        games.sort(key=lambda g: (g.title or "").casefold())
    return [
        _serialize_game(g, counts.get(g.id, 0), last.get(g.id))
        for g in games
    ]


@router.post("")
async def create_game(
    body: GameInput, session: SessionDep, member: CurrentMember
) -> dict:
    title = _validate_game(
        body.title, body.collection, body.min_players,
        body.max_players, body.playing_time,
    )
    cost = _validate_price(body.cost, "El costo")
    new_value = _validate_price(body.new_value, "El valor nuevo")
    if body.bgg_id is not None:
        dup = session.exec(
            select(BoardGame).where(BoardGame.bgg_id == body.bgg_id)
        ).first()
        if dup is not None:
            raise HTTPException(status_code=409, detail="Ese juego ya está en la colección")
    game = BoardGame(
        title=title,
        bgg_id=body.bgg_id,
        year=body.year,
        image=body.image or "",
        thumbnail=body.thumbnail or "",
        min_players=body.min_players,
        max_players=body.max_players,
        playing_time=body.playing_time,
        collection=body.collection,
        score_sheet=(body.score_sheet or "").strip()[:50],
        cost=cost,
        new_value=new_value,
        notes=body.notes or "",
        created_by=member.id,
    )
    session.add(game)
    session.commit()
    session.refresh(game)
    data = _serialize_game(game)
    await manager.broadcast("game.created", data)
    return data


@router.patch("/{game_id}")
async def update_game(
    game_id: int, body: GamePatch, session: SessionDep, _: CurrentMember
) -> dict:
    game = session.get(BoardGame, game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Juego no encontrado")
    fields = body.model_fields_set

    title = body.title if "title" in fields else game.title
    collection = body.collection if "collection" in fields else game.collection
    min_players = body.min_players if body.min_players is not None else game.min_players
    max_players = body.max_players if body.max_players is not None else game.max_players
    playing_time = body.playing_time if body.playing_time is not None else game.playing_time
    title = _validate_game(
        title or "", collection or "", min_players, max_players, playing_time
    )

    if "bgg_id" in fields and body.bgg_id is not None:
        dup = session.exec(
            select(BoardGame).where(BoardGame.bgg_id == body.bgg_id)
        ).first()
        if dup is not None and dup.id != game.id:
            raise HTTPException(status_code=409, detail="Ese juego ya está en la colección")

    old_images = {game.image or "", game.thumbnail or ""}

    game.title = title
    game.collection = collection
    game.min_players = min_players
    game.max_players = max_players
    game.playing_time = playing_time
    if "bgg_id" in fields:
        game.bgg_id = body.bgg_id
    if "year" in fields:
        game.year = body.year
    if "image" in fields:
        game.image = (body.image or "").strip()
    if "thumbnail" in fields:
        game.thumbnail = (body.thumbnail or "").strip()
    if "score_sheet" in fields:
        game.score_sheet = (body.score_sheet or "").strip()[:50]
    if "cost" in fields:
        game.cost = _validate_price(body.cost, "El costo")
    if "new_value" in fields:
        game.new_value = _validate_price(body.new_value, "El valor nuevo")
    if "notes" in fields:
        game.notes = body.notes or ""

    session.add(game)
    session.commit()
    session.refresh(game)

    keep = {game.image or "", game.thumbnail or ""}
    for old in old_images:
        if old and old not in keep:
            _remove_local_file(old)

    data = _serialize_game_full(session, game)
    await manager.broadcast("game.updated", data)
    return data


@router.delete("/{game_id}")
async def delete_game(game_id: int, session: SessionDep, _: CurrentMember) -> dict:
    game = session.get(BoardGame, game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Juego no encontrado")

    files_to_remove = {game.image or "", game.thumbnail or ""}

    sessions = session.exec(
        select(GameSession).where(GameSession.game_id == game_id)
    ).all()
    for sess in sessions:
        files_to_remove.add(sess.image or "")
        scores = session.exec(
            select(GameScore).where(GameScore.session_id == sess.id)
        ).all()
        for sc in scores:
            session.delete(sc)
        session.delete(sess)

    session.delete(game)
    session.commit()

    for url in files_to_remove:
        if url:
            _remove_local_file(url)

    await manager.broadcast("game.deleted", {"id": game_id})
    return {"ok": True}


@router.post("/{game_id}/image")
async def upload_game_image(
    game_id: int,
    session: SessionDep,
    _: CurrentMember,
    file: UploadFile = File(...),
) -> dict:
    game = session.get(BoardGame, game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Juego no encontrado")
    try:
        raw = await file.read()
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    filename = f"game_{game_id}_{uuid.uuid4().hex[:8]}.jpg"
    _save_image(raw, filename, 900)
    old = game.image or ""
    url = f"/api/media/games/{filename}"
    if old and old != url and _local_game_file(old):
        _remove_local_file(old)
    game.image = url
    game.thumbnail = url
    session.add(game)
    session.commit()
    session.refresh(game)
    data = _serialize_game_full(session, game)
    await manager.broadcast("game.updated", data)
    return data


# ---------------------------------------------------------------------------
# Importar colección desde CSV de BoardGameGeek (sin token, descargado logueado)
# ---------------------------------------------------------------------------

def _csv_truthy(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "si", "sí"}


def _csv_int(value, default: int = 0) -> int:
    raw = str(value or "").strip()
    if not raw:
        return default
    try:
        return int(float(raw.replace(",", ".")))
    except (TypeError, ValueError):
        return default


def _parse_games_csv(raw: bytes) -> list[dict]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1", errors="replace")
    if not text.strip():
        raise HTTPException(status_code=422, detail="El archivo CSV está vacío")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except Exception:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise HTTPException(status_code=422, detail="El CSV no tiene encabezados")
    field_map = {}
    for name in reader.fieldnames:
        if name:
            field_map[name.strip().lower()] = name

    def cell(row: dict, *names: str) -> str:
        for name in names:
            key = field_map.get(name)
            if key is not None:
                val = row.get(key)
                if val is not None:
                    return str(val).strip()
        return ""

    rows: list[dict] = []
    for row in reader:
        title = cell(row, "objectname", "name", "title", "nombre")
        if not title:
            continue
        bgg_raw = cell(row, "objectid", "bgg_id", "bggid", "id")
        bgg_id = None
        if bgg_raw:
            try:
                bgg_id = int(float(bgg_raw))
            except (TypeError, ValueError):
                bgg_id = None
        year_raw = cell(row, "yearpublished", "year", "año")
        year = None
        if year_raw:
            try:
                year = int(float(year_raw))
            except (TypeError, ValueError):
                year = None
        own = _csv_truthy(cell(row, "own", "owned"))
        previous = _csv_truthy(cell(row, "prevowned", "previouslyowned", "prev_owned"))
        wishlist = any(
            _csv_truthy(cell(row, key))
            for key in ("wishlist", "want", "wanttoplay", "wanttobuy")
        )
        if own:
            collection = "owned"
        elif wishlist:
            collection = "wishlist"
        elif previous:
            collection = "other"
        else:
            collection = "owned"
        playing_time = _csv_int(cell(row, "playingtime", "playing_time"))
        if playing_time <= 0:
            playing_time = _csv_int(cell(row, "maxplaytime"))
        if playing_time <= 0:
            playing_time = _csv_int(cell(row, "minplaytime"))
        rows.append({
            "title": title[:200],
            "bgg_id": bgg_id,
            "year": year,
            "image": cell(row, "image", "imageurl", "image_url")[:500],
            "thumbnail": cell(row, "thumbnail", "thumb", "thumbnailurl")[:500],
            "min_players": max(0, _csv_int(cell(row, "minplayers", "min_players"))),
            "max_players": max(0, _csv_int(cell(row, "maxplayers", "max_players"))),
            "playing_time": max(0, playing_time),
            "collection": collection,
        })
    if not rows:
        raise HTTPException(
            status_code=422,
            detail="No se encontraron juegos en el CSV. Exporta tu colección desde BoardGameGeek.",
        )
    return rows[:5000]


@router.post("/import-csv")
async def import_games_csv(
    session: SessionDep,
    member: CurrentMember,
    file: UploadFile = File(...),
) -> dict:
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="El CSV es demasiado grande (máx. 5 MB)")
    rows = _parse_games_csv(raw)
    existing = session.exec(select(BoardGame)).all()
    seen_ids = {g.bgg_id for g in existing if g.bgg_id is not None}
    seen_titles = {(g.title or "").strip().casefold() for g in existing}
    added: list[BoardGame] = []
    skipped = 0
    for row in rows:
        title_key = row["title"].strip().casefold()
        bgg_id = row["bgg_id"]
        if (bgg_id is not None and bgg_id in seen_ids) or title_key in seen_titles:
            skipped += 1
            continue
        game = BoardGame(
            title=row["title"],
            bgg_id=bgg_id,
            year=row["year"],
            image=row["image"],
            thumbnail=row["thumbnail"],
            min_players=row["min_players"],
            max_players=row["max_players"],
            playing_time=row["playing_time"],
            collection=row["collection"],
            score_sheet="",
            notes="",
            created_by=member.id,
        )
        session.add(game)
        added.append(game)
        if bgg_id is not None:
            seen_ids.add(bgg_id)
        seen_titles.add(title_key)
    session.commit()
    for g in added:
        session.refresh(g)
    data = [_serialize_game(g, 0, None) for g in added]
    await manager.broadcast("game.imported", {"count": len(data)})
    return {"added": len(data), "skipped": skipped, "games": data}


# ---------------------------------------------------------------------------
# BoardGameGeek (proxy)
# ---------------------------------------------------------------------------

async def _fetch_bgg_xml(path: str, params: dict) -> str:
    # Desde 2025 la API XML de BGG exige un token de aplicación aprobada
    # (registro gratuito no comercial en boardgamegeek.com/applications).
    token = (os.environ.get("BGG_API_TOKEN") or "").strip()
    if not token:
        raise HTTPException(
            status_code=503,
            detail=(
                "BoardGameGeek pide un token de aplicación. Configura BGG_API_TOKEN "
                "en el servidor (registro gratuito en boardgamegeek.com/applications) "
                "o añade el juego manualmente."
            ),
        )
    url = f"{BGG_URL}/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/xml",
        "User-Agent": "MiFamilia/1.0 (self-hosted family app)",
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.get(url, params=params, headers=headers)
            if r.status_code == 202:
                await asyncio.sleep(1.0)
                r = await client.get(url, params=params, headers=headers)
            if r.status_code in (401, 403):
                raise HTTPException(
                    status_code=502,
                    detail="El token de BoardGameGeek no es válido o no está aprobado. Revisa BGG_API_TOKEN.",
                )
            if r.status_code != 200:
                raise HTTPException(status_code=502, detail=BGG_ERROR)
            return r.text
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=502, detail=BGG_ERROR)


def _primary_name(item: ET.Element) -> str:
    names = item.findall("name")
    for name in names:
        if name.get("type") == "primary":
            return (name.get("value") or "").strip()
    if names:
        return (names[0].get("value") or "").strip()
    return ""


def _int_value(item: ET.Element, tag: str, default: int = 0) -> int:
    el = item.find(tag)
    if el is None:
        return default
    raw = el.get("value")
    try:
        return int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _year_value(item: ET.Element) -> int | None:
    el = item.find("yearpublished")
    if el is None:
        return None
    raw = el.get("value")
    try:
        return int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _xml_text(item: ET.Element, tag: str) -> str:
    el = item.find(tag)
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _parse_search_xml(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    results: list[dict] = []
    for item in root.findall("item"):
        raw_id = item.get("id")
        try:
            bgg_id = int(raw_id)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        results.append(
            {
                "bgg_id": bgg_id,
                "title": _primary_name(item),
                "year": _year_value(item),
            }
        )
        if len(results) >= 20:
            break
    return results


def _parse_thing_xml(xml_text: str, bgg_id: int) -> dict:
    root = ET.fromstring(xml_text)
    item = root.find("item")
    if item is None and root.tag == "item":
        item = root
    if item is None:
        raise ValueError("sin ficha BGG")
    raw_description = _xml_text(item, "description")
    description = re.sub(r"<[^>]+>", " ", raw_description)
    description = html.unescape(description)
    description = re.sub(r"\s+", " ", description).strip()[:2000]
    raw_id = item.get("id")
    try:
        resolved_id = int(raw_id) if raw_id else int(bgg_id)
    except (TypeError, ValueError):
        resolved_id = int(bgg_id)
    return {
        "bgg_id": resolved_id,
        "title": _primary_name(item),
        "year": _year_value(item),
        "image": _xml_text(item, "image"),
        "thumbnail": _xml_text(item, "thumbnail"),
        "min_players": _int_value(item, "minplayers"),
        "max_players": _int_value(item, "maxplayers"),
        "playing_time": _int_value(item, "playingtime"),
        "description": description,
    }


async def search_bgg(q: str) -> list[dict]:
    xml_text = await _fetch_bgg_xml("search", {"type": "boardgame", "query": q})
    try:
        return _parse_search_xml(xml_text)[:20]
    except Exception:
        raise HTTPException(status_code=502, detail=BGG_ERROR)


async def thing_bgg(bgg_id: int) -> dict:
    xml_text = await _fetch_bgg_xml("thing", {"id": bgg_id})
    try:
        return _parse_thing_xml(xml_text, bgg_id)
    except Exception:
        raise HTTPException(status_code=502, detail=BGG_ERROR)


@router.get("/bgg/search")
async def bgg_search(
    session: SessionDep, _: CurrentMember, q: str = ""
) -> list[dict]:
    del session
    query = q.strip()
    if not query:
        return []
    return await search_bgg(query)


@router.get("/bgg/thing")
async def bgg_thing(
    session: SessionDep, _: CurrentMember, id: int = Query(...)
) -> dict:
    del session
    return await thing_bgg(id)


# ---------------------------------------------------------------------------
# Jugadores
# ---------------------------------------------------------------------------

class PlayerInput(BaseModel):
    name: str = ""


def _ensure_member_players(session) -> None:
    members = session.exec(select(Member).order_by(Member.id)).all()
    players = session.exec(select(GamePlayer)).all()
    by_member: dict[int, GamePlayer] = {}
    for p in players:
        if p.member_id is not None and p.member_id not in by_member:
            by_member[p.member_id] = p

    changed = False
    for m in members:
        name = full_name(m)
        existing = by_member.get(m.id)
        if existing is None:
            session.add(GamePlayer(member_id=m.id, name=name))
            changed = True
        elif existing.name != name:
            existing.name = name
            session.add(existing)
            changed = True
    if changed:
        session.commit()


def _parse_details(raw: str | None) -> dict:
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _has_instant_win(details: dict) -> bool:
    value = details.get("instant_win")
    return bool(value) if value is not None else False


def _winning_player_ids(scores: list[GameScore], winner_rule: str) -> set[int]:
    if not scores:
        return set()
    instant = {
        sc.player_id
        for sc in scores
        if _has_instant_win(_parse_details(sc.details))
    }
    if instant:
        return instant
    values = [float(sc.score) for sc in scores]
    best = min(values) if winner_rule == "lowest" else max(values)
    return {
        sc.player_id
        for sc in scores
        if abs(float(sc.score) - best) <= 1e-6
    }


def _compute_player_stats(session) -> tuple[list[GamePlayer], dict[int, dict]]:
    players = list(session.exec(select(GamePlayer)).all())
    sessions = {s.id: s for s in session.exec(select(GameSession)).all()}
    scores = list(session.exec(select(GameScore)).all())

    by_session: dict[int, list[GameScore]] = {}
    for sc in scores:
        by_session.setdefault(sc.session_id, []).append(sc)

    winners_by_session: dict[int, set[int]] = {}
    for sid, s_scores in by_session.items():
        sess = sessions.get(sid)
        if sess is not None:
            winners_by_session[sid] = _winning_player_ids(s_scores, sess.winner_rule)

    stats: dict[int, dict] = {
        p.id: {"plays": 0, "wins": 0, "last_played": None} for p in players
    }
    for sc in scores:
        st = stats.get(sc.player_id)
        sess = sessions.get(sc.session_id)
        if st is None or sess is None:
            continue
        st["plays"] += 1
        if sc.player_id in winners_by_session.get(sess.id, set()):
            st["wins"] += 1
        prev = st["last_played"]
        if prev is None or _dt_ts(sess.played_at) > _dt_ts(prev):
            st["last_played"] = sess.played_at
    return players, stats


def _serialize_player(
    player: GamePlayer,
    stats: dict[int, dict],
    members: dict[int, Member],
) -> dict:
    member = members.get(player.member_id) if player.member_id is not None else None
    if member is not None:
        name = full_name(member)
        color = member.color
        avatar = f"/api/media/{member.avatar}" if member.avatar else ""
    else:
        name = player.name
        color = GUEST_COLOR
        avatar = ""
    st = stats.get(player.id, {"plays": 0, "wins": 0, "last_played": None})
    return {
        "id": player.id,
        "member_id": player.member_id,
        "name": name,
        "member_color": color,
        "member_avatar": avatar,
        "is_member": player.member_id is not None,
        "plays": st["plays"],
        "wins": st["wins"],
        "last_played": _iso(st["last_played"]),
    }


@router.get("/players")
def list_players(session: SessionDep, _: CurrentMember) -> list[dict]:
    _ensure_member_players(session)
    players, stats = _compute_player_stats(session)
    members = _member_maps(session)
    items = [_serialize_player(p, stats, members) for p in players]
    items.sort(key=lambda p: (-p["wins"], -p["plays"], p["name"].casefold()))
    return items


@router.post("/players")
async def create_player(
    body: PlayerInput, session: SessionDep, _: CurrentMember
) -> dict:
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="El nombre es obligatorio")
    if len(name) > 60:
        raise HTTPException(status_code=422, detail="El nombre es demasiado largo")

    target = name.casefold()
    existing = session.exec(select(GamePlayer)).all()
    if any((p.name or "").strip().casefold() == target for p in existing):
        raise HTTPException(status_code=409, detail="Ese jugador ya existe")
    members = session.exec(select(Member)).all()
    if any(full_name(m).casefold() == target for m in members):
        raise HTTPException(status_code=409, detail="Ese jugador ya existe")

    player = GamePlayer(member_id=None, name=name)
    session.add(player)
    session.commit()
    session.refresh(player)
    data = _serialize_player(player, {}, _member_maps(session))
    await manager.broadcast("game.player.created", data)
    return data


# ---------------------------------------------------------------------------
# Sesiones (partidas)
# ---------------------------------------------------------------------------

class SessionPlayerInput(BaseModel):
    player_id: int | None = None
    member_id: int | None = None
    name: str | None = None
    score: float = 0.0
    details: dict | None = None


class SessionInput(BaseModel):
    game_id: int
    played_at: str | None = None
    location: str = ""
    duration_minutes: int = 0
    notes: str = ""
    winner_rule: str = "highest"
    sheet: str = ""
    players: list[SessionPlayerInput]


def _parse_played_at(value: str | None, fallback: datetime | None = None) -> datetime:
    if value is None or (isinstance(value, str) and not value.strip()):
        return fallback if fallback is not None else datetime.now()
    text = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            d = date.fromisoformat(text)
            return datetime(d.year, d.month, d.day, 12, 0)
        return datetime.fromisoformat(text)
    except ValueError:
        raise HTTPException(status_code=422, detail="Fecha de partida inválida")


def _resolve_session_players(
    session, inputs: list[SessionPlayerInput]
) -> list[tuple[int, float, str]]:
    resolved: list[tuple[int, float, str]] = []
    seen: set[int] = set()

    for item in inputs:
        details = item.details if isinstance(item.details, dict) else {}
        if item.details is not None and not isinstance(item.details, dict):
            raise HTTPException(status_code=422, detail="Detalles de puntuación inválidos")
        try:
            details_json = json.dumps(details, ensure_ascii=False, separators=(",", ":"))
        except Exception:
            raise HTTPException(status_code=422, detail="Detalles de puntuación inválidos")
        if len(details_json) > 4000:
            raise HTTPException(status_code=422, detail="Detalles de puntuación inválidos")
        player: GamePlayer | None = None
        if item.player_id is not None:
            player = session.get(GamePlayer, item.player_id)
            if player is None:
                raise HTTPException(status_code=404, detail="Jugador no encontrado")
        elif item.member_id is not None:
            member = session.get(Member, item.member_id)
            if member is None:
                raise HTTPException(status_code=404, detail="Miembro no encontrado")
            player = session.exec(
                select(GamePlayer).where(GamePlayer.member_id == member.id)
            ).first()
            name = full_name(member)
            if player is None:
                player = GamePlayer(member_id=member.id, name=name)
                session.add(player)
                session.flush()
            elif player.name != name:
                player.name = name
                session.add(player)
        else:
            raw_name = (item.name or "").strip()
            if not raw_name:
                raise HTTPException(status_code=422, detail="Nombre de jugador inválido")
            target = raw_name.casefold()
            for p in session.exec(select(GamePlayer)).all():
                if (p.name or "").strip().casefold() == target:
                    player = p
                    break
            if player is None:
                player = GamePlayer(member_id=None, name=raw_name)
                session.add(player)
                session.flush()

        if player.id in seen:
            raise HTTPException(status_code=422, detail="Jugador repetido")
        seen.add(player.id)
        resolved.append((player.id, float(item.score), details_json))

    return resolved


def _validate_session_body(
    body: SessionInput,
    session,
    fallback_played_at: datetime | None = None,
) -> tuple[datetime, list[tuple[int, float, str]]]:
    game = session.get(BoardGame, body.game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Juego no encontrado")
    if body.winner_rule not in WINNER_RULES:
        raise HTTPException(status_code=422, detail="Regla de ganador inválida")
    if body.duration_minutes < 0:
        raise HTTPException(status_code=422, detail="Duración inválida")
    if not body.players:
        raise HTTPException(status_code=422, detail="Añade al menos un jugador")
    played_at = _parse_played_at(body.played_at, fallback_played_at)
    players = _resolve_session_players(session, body.players)
    return played_at, players


def _serialize_session(session, sess: GameSession) -> dict:
    game = session.get(BoardGame, sess.game_id)
    scores = list(
        session.exec(
            select(GameScore).where(GameScore.session_id == sess.id)
        ).all()
    )
    members = _member_maps(session)
    players_rows: list[dict] = []
    for sc in scores:
        player = session.get(GamePlayer, sc.player_id)
        member_id = player.member_id if player else None
        member = members.get(member_id) if member_id is not None else None
        if member is not None:
            name = full_name(member)
            color = member.color
            avatar = f"/api/media/{member.avatar}" if member.avatar else ""
            resolved_member_id = member.id
        else:
            name = player.name if player else "?"
            color = GUEST_COLOR
            avatar = ""
            resolved_member_id = member_id
        players_rows.append(
            {
                "player_id": sc.player_id,
                "name": name,
                "member_id": resolved_member_id,
                "member_color": color,
                "member_avatar": avatar,
                "score": float(sc.score),
                "details": _parse_details(sc.details),
                "won": False,
            }
        )

    if players_rows:
        instant = {
            p["player_id"]
            for p in players_rows
            if _has_instant_win(p["details"])
        }
        if instant:
            winner_ids = instant
        else:
            values = [p["score"] for p in players_rows]
            best = min(values) if sess.winner_rule == "lowest" else max(values)
            winner_ids = {
                p["player_id"]
                for p in players_rows
                if abs(p["score"] - best) <= 1e-6
            }
        for p in players_rows:
            p["won"] = p["player_id"] in winner_ids

    image = sess.image if (sess.image or "").startswith("/api/media/games/") else ""
    return {
        "id": sess.id,
        "game_id": sess.game_id,
        "game_title": game.title if game else "",
        "game_image": (game.image or "") if game else "",
        "played_at": _iso(sess.played_at),
        "location": sess.location or "",
        "duration_minutes": sess.duration_minutes,
        "notes": sess.notes or "",
        "image": image,
        "winner_rule": sess.winner_rule,
        "sheet": sess.sheet or "",
        "players": players_rows,
        "winners": [p["name"] for p in players_rows if p["won"]],
    }


@router.get("/sessions")
def list_sessions(
    session: SessionDep,
    _: CurrentMember,
    game_id: int | None = None,
    player_id: int | None = None,
) -> list[dict]:
    stmt = select(GameSession)
    if game_id is not None:
        stmt = stmt.where(GameSession.game_id == game_id)
    if player_id is not None:
        session_ids = select(GameScore.session_id).where(
            GameScore.player_id == player_id
        )
        stmt = stmt.where(GameSession.id.in_(session_ids))
    stmt = stmt.order_by(GameSession.played_at.desc(), GameSession.id.desc())
    rows = session.exec(stmt).all()
    return [_serialize_session(session, s) for s in rows]


@router.post("/sessions")
async def create_session(
    body: SessionInput, session: SessionDep, member: CurrentMember
) -> dict:
    played_at, players = _validate_session_body(body, session)
    sheet = (body.sheet or "").strip()[:50]
    sess = GameSession(
        game_id=body.game_id,
        played_at=played_at,
        location=(body.location or "").strip(),
        duration_minutes=body.duration_minutes,
        notes=(body.notes or "").strip(),
        winner_rule=body.winner_rule,
        sheet=sheet,
        created_by=member.id,
    )
    session.add(sess)
    session.commit()
    session.refresh(sess)
    for player_id, score, details in players:
        session.add(
            GameScore(
                session_id=sess.id,
                player_id=player_id,
                score=score,
                details=details,
            )
        )
    session.commit()
    session.refresh(sess)
    data = _serialize_session(session, sess)
    await manager.broadcast("game.session.created", data)
    return data


@router.patch("/sessions/{session_id}")
async def update_session(
    session_id: int, body: SessionInput, session: SessionDep, _: CurrentMember
) -> dict:
    sess = session.get(GameSession, session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    played_at, players = _validate_session_body(
        body, session, fallback_played_at=sess.played_at
    )
    old_scores = session.exec(
        select(GameScore).where(GameScore.session_id == session_id)
    ).all()
    for sc in old_scores:
        session.delete(sc)
    session.flush()

    sess.game_id = body.game_id
    sess.played_at = played_at
    sess.location = (body.location or "").strip()
    sess.duration_minutes = body.duration_minutes
    sess.notes = (body.notes or "").strip()
    sess.winner_rule = body.winner_rule
    sess.sheet = (body.sheet or "").strip()[:50]
    session.add(sess)
    session.flush()

    for player_id, score, details in players:
        session.add(
            GameScore(
                session_id=sess.id,
                player_id=player_id,
                score=score,
                details=details,
            )
        )
    session.commit()
    session.refresh(sess)
    data = _serialize_session(session, sess)
    await manager.broadcast("game.session.updated", data)
    return data


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: int, session: SessionDep, _: CurrentMember
) -> dict:
    sess = session.get(GameSession, session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    image = sess.image or ""
    scores = session.exec(
        select(GameScore).where(GameScore.session_id == session_id)
    ).all()
    for sc in scores:
        session.delete(sc)
    session.delete(sess)
    session.commit()
    if image:
        _remove_local_file(image)
    await manager.broadcast("game.session.deleted", {"id": session_id})
    return {"ok": True}


@router.post("/sessions/{session_id}/image")
async def upload_session_image(
    session_id: int,
    session: SessionDep,
    _: CurrentMember,
    file: UploadFile = File(...),
) -> dict:
    sess = session.get(GameSession, session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    try:
        raw = await file.read()
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    filename = f"session_{session_id}_{uuid.uuid4().hex[:8]}.jpg"
    _save_image(raw, filename, 1400)
    old = sess.image or ""
    url = f"/api/media/games/{filename}"
    if old and old != url:
        _remove_local_file(old)
    sess.image = url
    session.add(sess)
    session.commit()
    session.refresh(sess)
    data = _serialize_session(session, sess)
    await manager.broadcast("game.session.updated", data)
    return data
