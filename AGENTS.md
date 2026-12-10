# AGENTS.md — Guía para agentes IA (y humanos) en este repo

**Mi Familia** — organizador familiar auto-alojado tipo FamilyWall, preparado
para Raspberry Pi con Docker Compose. UI y contenido **en español**.

## Stack

| Capa     | Tecnología                                        |
| -------- | ------------------------------------------------- |
| Backend  | FastAPI + SQLModel + SQLite + WebSockets (Python) |
| Frontend | Svelte 5 (runes) + Vite                           |
| Deploy   | Docker Compose (nginx + uvicorn)                  |

## Estructura

```
backend/
  app/
    main.py          # crea la app, monta routers y /ws
    models.py        # modelos SQLModel (una tabla por módulo)
    database.py      # engine + create_all
    security.py      # JWT + hashing
    deps.py          # SessionDep / CurrentMember
    ws.py            # connection manager (broadcast de eventos)
    routers/         # un archivo por módulo (auth, events, lists, chat,
                     # gallery, budget, medical, home, pantry, debts,
                     # papra — proxy al gestor documental Papra…)
  smoke_test_*.py    # pruebas de humo con requests contra el backend vivo
frontend/
  src/
    App.svelte       # shell: login, navegación por pestañas, WebSocket
    lib/
      api.svelte.js  # fetch wrapper con JWT + sesión reactiva
      realtime.js    # helper on(type, handler) para mensajes /ws
      assistant.js   # parser de intents en español (comandos de voz)
      voice.js       # grabación + /api/transcribe
    components/      # un .svelte por pestaña + modales *_Modal.svelte
```

## Comandos

```bash
# Backend (Windows)
cd backend && uvicorn app.main:app --reload        # usa el venv del proyecto

# Frontend
cd frontend && npm run dev                          # http://localhost:5173 → proxy /api → 8000

# Verificación rápida
cd frontend && npm run build                        # debe compilar sin errores
python backend/smoke_test_home.py                   # backend corriendo en :8000
```

## Convenciones importantes

1. **Svelte 5 con runes**: `$state`, `$derived`, `$effect`, `$props()`. No usar
   `export let` ni `on:`/`$:` (sintaxis legacy).
2. **API**: `api.get/post/patch/delete` de `lib/api.svelte.js` — ya gestiona el
   JWT y el 401 global. Nunca usar `fetch` directo.
3. **Tiempo real**: todo cambio que deba reflejarse en otros clientes debe hacer
   `await manager.broadcast("<modulo>.<accion>", data)` en el router, y el
   frontend escucha con `on('*', …)` o `on('event.created', …)`.
4. **Routers**: patrón consistente — router con `prefix="/api/<modulo>"`,
   modelos Pydantic de entrada, serialización explícita a dict, broadcast al
   final. Registrar en `main.py`.
5. **Base de datos**: SQLModel + `create_all` (sin migraciones). Añadir campos
   nuevos con defaults para no romper la SQLite existente (`backend/data/app.db`
   no se sube al repo).
6. **Asistente de voz** (`assistant.js`): intents en español basados en
   reglas; `parseIntent` devuelve `{type, description, …}` (la UI muestra la
   descripción como tarjeta de confirmación) y `executeIntent(members)` ejecuta.
   Probar patrones con frases reales antes de pushear.
7. **UI en español** siempre (textos, mensajes de error, alerts).
8. **Secretos y datos**: nunca commit de `backend/data/`, `.env`, claves API o
   tokens. `SECRET_KEY` real va solo en el `.env`/compose del servidor.
9. **Papra** (`routers/papra.py`): los documentos se gestionan en la instancia
   Papra (Pi, https://documentos.l20j45.us) vía proxy `/api/papra/*`. La
   `PAPRA_API_KEY` vive solo en el backend. Papra lista con
   `pageIndex`/`pageSize` (máx. 100), devuelve `{document: …}` al subir y
   rechaza duplicados por nombre (HTTP 409 → devolver el existente). Política
   de tags: todo lo subido por la app lleva `family` (+ etiqueta opcional) y
   TODO listado/búsqueda se filtra al tag `family`. El MIME se deduce por
   extensión (`mimetypes`) — con `application/octet-stream` Papra no indexa
   texto. Las reglas de etiquetado de Papra NO aceptan API keys (solo sesión);
   la regla `ingesta → family` vive inserta en su SQLite.
10. **Props de vistas**: las vistas que cubren la pantalla (p. ej. `Kiosk`)
    necesitan recibir explícitamente su callback de salida (`onexit`) — si se
    renderizan sin él, el botón de volver deja de funcionar.

## Despliegue (Raspberry Pi)

```bash
docker compose up -d --build     # app en :8080, SQLite en volumen backend-data
```

Servicios relacionados en la Pi (192.168.50.149): Papra (gestor documental,
`documentos`, :1221, https://documentos.l20j45.us).

## Roadmap

Fases 1–6 implementadas (calendario, listas, chat, galería, salud, CRM del
hogar, asistente de voz). Pendiente: fase 7 — Horario semanal recurrente
(semana A/B) y Mapa (Tauri Android con GPS).
