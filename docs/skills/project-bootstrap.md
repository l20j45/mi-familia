---
name: project-bootstrap
description: Inicia un proyecto nuevo con el stack estándar Python + FastAPI + SQLModel/SQLite + Svelte 5 (o Tauri si el proyecto necesita app nativa de escritorio/Android). Úsala al arrancar un proyecto desde cero, crear la estructura base o cuando el usuario diga "inicia/crea un proyecto".
---

# Bootstrap de proyecto (FastAPI + Svelte 5)

## 1. Elegir stack

**Por defecto**: FastAPI + SQLModel/SQLite + Svelte 5 (Vite) + Docker Compose.
Es el stack probado, ligero y desplegable en Raspberry Pi.

**Tauri solo si el proyecto necesita hardware o escritorio de verdad**:
- GPS/Bluetooth/cámara continua, acceso a archivos locales del sistema,
  bandeja del sistema, autoarranque, APK Android con acceso real al dispositivo.
- Si una **PWA** basta (instalable, push, share target, offline con service
  worker) → Svelte + Vite sin Tauri. No añadir Tauri "por si acaso".

## 2. Estructura

```
backend/
  app/
    main.py        # app, CORS, health, /api/ws, include_router
    models.py      # SQLModel: Member, Setting + tablas del dominio
    database.py    # engine SQLite, create_all, _migrate() con ALTER guardados
    security.py    # JWT (HS256) + hash de contraseñas (PBKDF2/scrypt)
    deps.py        # SessionDep, CurrentMember (y ws_current_member)
    ws.py          # manager.broadcast("modulo.accion", data)
    routers/       # un archivo por módulo, prefix="/api/<modulo>"
  requirements.txt
  Dockerfile
frontend/
  src/
    App.svelte     # shell: login, navegación, WS
    lib/           # api.svelte.js, realtime.js
    components/    # una vista por pestaña + modales *_Modal.svelte
  public/          # manifest.json, sw.js (si PWA)
  Dockerfile, nginx.conf
docker-compose.yml
.env.example
.gitignore
README.md
AGENTS.md
```

## 3. Backend

```bash
cd backend
uv venv .venv
uv pip install --python .venv fastapi uvicorn[standard] sqlmodel pyjwt python-multipart httpx
# congelar: uv pip freeze --python .venv > requirements.txt
```

Mínimos de `main.py`: `lifespan` que llama `init_db()`, CORS, `GET /api/health`,
WebSocket en `/api/ws`, y un `include_router` por módulo.

`database.py`: `DATA_DIR` configurable por env, `create_engine` con
`check_same_thread=False`, `init_db()` con `create_all` + `_migrate()` que añade
columnas nuevas con `ALTER TABLE` guardado por `PRAGMA table_info`.

`security.py`: `SECRET_KEY` desde env → archivo persistido → generado; nunca
hardcodeada. `create_token(member_id)` y `verify_password`.

Modelos base: `Member` (id, name, username, password_hash, color, is_admin,
birthday, avatar) y `Setting` singleton id=1 (family_name, currency, theme…).

## 4. Frontend

```bash
cd frontend
npm create vite@latest . -- --template svelte
npm install
```

- `vite.config.js`: proxy `/api` → `http://localhost:8000` (y `ws: true`).
- `lib/api.svelte.js`: `session` ($state), `request()` con Bearer + 401 global,
  `api.get/post/patch/del/postForm`, `loadSettings()`, `money()`.
- `lib/realtime.js`: un único WebSocket compartido, `on(type, fn)` y `on('*')`.
- `App.svelte`: si no hay sesión → `<Login />`; si hay → layout + vistas.
- `app.css`: tokens (`--bg`, `--surface`, `--border`, `--primary`, `--muted`).

**Reglas Svelte 5**: `$state`, `$derived`, `$effect`, `$props()`, `{#snippet}`.
Nunca `export let`, `on:` ni `$:`.

## 5. Infra

`docker-compose.yml` con dos servicios: `backend` (volumen `backend-data:/app/data`,
env desde `.env`) y `frontend` (build con nginx, `8080:80`, `depends_on`).
`nginx.conf` debe proxear `/api/` y **el WebSocket** (`proxy_set_header Upgrade`).

`.gitignore`: `backend/.venv/`, `backend/data/`, `__pycache__/`, `*.pyc`,
`frontend/node_modules/`, `frontend/dist/`, `.env`, `*.graphicle-bak`, editores.

`.env.example` con `SECRET_KEY=`, `PAPRA_URL=`, `PAPRA_API_KEY=` (sin valores).

## 6. Documentar y verificar

1. `README.md`: stack, fases/módulos, desarrollo local, despliegue.
2. `AGENTS.md`: convenciones del repo (runes, update optimista, broadcast,
   migraciones, UI en español, secretos, Android/PWA).
3. Verificar **antes** de dar por terminado:
   ```bash
   cd frontend && npm run build          # debe compilar
   cd backend && .venv/Scripts/python -c "from app.main import app; print(len(app.routes))"
   ```
4. Encadenar: **graphicle-setup** (grafo + MCP) y luego **human-commit** (primer commit).

## Errores que evitar

- No añadir dependencias sin congelar `requirements.txt`.
- No crear tablas nuevas sin pensar en `_migrate()` (instalaciones existentes).
- No usar `fetch` directo en el frontend (siempre el wrapper `api`).
- No mezclar la UI en inglés: el producto es en español.
