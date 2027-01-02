import asyncio
import logging
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.database import DATA_DIR, get_session, init_db
from app.deps import ws_current_member
from app.routers import (
    activity, admin, app_update, auth, board, budget, calendar, chat, contacts, coupons, debts, documents,
    events, finance, gallery, games, gamification, home, lists, maintenance, medical, pantry, plan,
    papra, points, prefs, reports as reports_router, schedule, map as map_router, reminders,
    push, recipes, search, settings, transcribe,
)
from app.medical_calendar import sync_all_medical_events
from app.reminders import check_reminders
from app.ws import manager


async def _reminder_loop() -> None:
    """Comprueba vencimientos al arrancar y cada 6 horas."""
    await asyncio.sleep(15)
    while True:
        try:
            await asyncio.to_thread(check_reminders)
        except Exception:
            pass  # nunca tumba el servidor por un aviso
        await asyncio.sleep(6 * 3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    try:
        await sync_all_medical_events()
    except Exception:
        pass  # el calendario no debe impedir que arranque la app
    task = asyncio.create_task(_reminder_loop())
    # Whisper tarda ~50 s en cargar en la Pi: se precarga en segundo plano para
    # que el primer dictado responda enseguida.
    from app.routers import transcribe as transcribe_router

    threading.Thread(target=transcribe_router.preload_model, name="whisper-preload", daemon=True).start()
    try:
        yield
    finally:
        task.cancel()


class _RedactTokens(logging.Filter):
    """Oculta tokens de sesión y de calendario en el log de acceso de uvicorn."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple):
            record.args = tuple(
                re.sub(r"token=[^&\s\"]+", "token=***", a) if isinstance(a, str) else a
                for a in args
            )
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactTokens())

app = FastAPI(title="Family Wall Self-Hosted", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # same-origin behind the proxy in production
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def revalidate_media(request, call_next):
    """Las fotos de /api/media se reemplazan a veces con el mismo nombre
    (avatar, despensa, casa…): obliga al navegador a revalidar con ETag en vez
    de reutilizar una copia vieja de su caché."""
    response = await call_next(request)
    if request.url.path.startswith("/api/media/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.include_router(auth.router)
app.include_router(events.router)
app.include_router(lists.router)
app.include_router(points.router)
app.include_router(coupons.router)
app.include_router(gamification.router)
app.include_router(recipes.router)
app.include_router(plan.router)
app.include_router(chat.router)
app.include_router(gallery.router)
app.include_router(games.router)
app.include_router(budget.router)
app.include_router(finance.router)
app.include_router(contacts.router)
app.include_router(documents.router)
app.include_router(activity.router)
app.include_router(settings.router)
app.include_router(prefs.router)
app.include_router(board.router)
app.include_router(admin.router)
app.include_router(pantry.router)
app.include_router(debts.router)
app.include_router(maintenance.router)
app.include_router(push.router)
app.include_router(app_update.router)
app.include_router(search.router)
app.include_router(calendar.router)
app.include_router(transcribe.router)
app.include_router(medical.router)
app.include_router(home.router)
app.include_router(papra.router)
app.include_router(schedule.router)
app.include_router(map_router.router)
app.include_router(reminders.router)
app.include_router(reports_router.router)

# Las fotos de citas médicas solo se sirven desde /api/medical/photos (con comprobación).
@app.get("/api/media/appointments/{path:path}")
def appointment_media_blocked(path: str):
    raise HTTPException(status_code=404, detail="No encontrado")


INLINE_MEDIA_TYPES = ("image/png", "image/jpeg", "image/webp", "image/gif", "image/avif")


class PublicMedia(StaticFiles):
    """Medios sin sesión. Las fotos médicas nunca salen por aquí, aunque la
    ruta llegue con barras repetidas, codificada o con '..'."""

    async def get_response(self, path, scope):
        parts = [p.lower() for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
        if ".." in parts or "appointments" in parts:
            raise HTTPException(status_code=404, detail="No encontrado")
        return await super().get_response(path, scope)


class FamilyFiles(StaticFiles):
    """Documentos de la familia: nunca se ejecutan en el origen de la app."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        media_type = (response.media_type or "").split(";")[0]
        if media_type not in INLINE_MEDIA_TYPES:
            name = Path(path).name.replace('"', "")
            response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        return response


# Media files are served without auth: fine on a private LAN, put the app
# behind a proxy with basic auth if you ever expose it to the internet.
(DATA_DIR / "media").mkdir(parents=True, exist_ok=True)
app.mount("/api/media", PublicMedia(directory=DATA_DIR / "media"), name="media")

# Family documents (same policy as media).
(DATA_DIR / "files").mkdir(parents=True, exist_ok=True)
app.mount("/api/files", FamilyFiles(directory=DATA_DIR / "files"), name="files")


@app.get("/api/manifest", include_in_schema=False)
def pwa_manifest():
    """Dynamic PWA manifest carrying the family name (no auth needed)."""
    import json

    from sqlmodel import select

    from app.models import Setting

    with next(get_session()) as session:
        s = session.exec(select(Setting)).first()
        family_name = s.family_name if s else "Mi Familia"
    manifest = {
        "name": family_name,
        "short_name": family_name,
        "description": "Organizador familiar auto-alojado",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#101010",
        "theme_color": "#101010",
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/icon-512-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    return Response(content=json.dumps(manifest), media_type="application/manifest+json")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/health", include_in_schema=False)
def health_alias():
    """Alias for uptime monitors that probe /health directly."""
    return {"ok": True}


@app.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket):
    with next(get_session()) as session:
        member = await ws_current_member(websocket, session, websocket.query_params.get("token", ""))
    if member is None:
        await websocket.close(code=4001)
        return
    await manager.connect(websocket, member.id)
    try:
        while True:
            await websocket.receive_text()  # keepalive / ignore client pings
    except WebSocketDisconnect:
        manager.disconnect(websocket)
