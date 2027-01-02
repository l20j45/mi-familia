# AGENTS.md — Guía para agentes IA (y humanos) en este repo

**Mi Familia** — organizador familiar auto-alojado tipo FamilyWall, preparado
para Raspberry Pi con Docker Compose. UI y contenido **en español**.
El usuario usa la app principalmente **desde Android** (PWA): al añadir
funciones, considerar integración Android (Share Target, push, offline).

## Stack

| Capa       | Tecnología                                        |
| ---------- | ------------------------------------------------- |
| Backend    | FastAPI + SQLModel + SQLite + WebSockets (Python) |
| Frontend   | Svelte 5 (runes) + Vite (PWA, Android y escritorio Tauri) |
| Documentos | Papra self-hosted (OCR + full-text), proxy `/api/papra/*` |
| Deploy     | Docker Compose (nginx + uvicorn)                  |

## Estructura

```
backend/
  app/
    main.py          # crea la app, monta routers, /api/files y /api/media
    models.py        # modelos SQLModel (una tabla por módulo)
    database.py      # engine + create_all + _migrate() (ALTERs ligeros)
    security.py      # JWT + hashing; SECRET_KEY: env > data/secret.key
    deps.py          # SessionDep / CurrentMember
    ws.py            # connection manager (broadcast "modulo.accion")
    routers/         # auth, events, lists, chat, gallery, budget, finance,
                     # debts, documents, papra (proxy Papra), contacts,
                     # pantry, medical, home, plan, recipes, calendar,
                     # maintenance, push, search, settings, activity
  smoke_test_*.py    # pruebas de humo con requests contra un backend vivo
frontend/
  android/           # proyecto Android (Capacitor 9; webDir ../dist)
  src-tauri/         # app de escritorio nativa (Tauri 2, sin Electron)
  capacitor.config.json
  src/
    App.svelte       # shell: login, menú lateral con grupos/submenús, WS
    lib/
      api.svelte.js  # fetch wrapper con JWT + sesión reactiva + postForm
      realtime.js    # on(type, handler) sobre un único WebSocket compartido
      assistant.js   # parser de intents en español (comandos de voz del muro)
      voice.js       # grabación → /api/transcribe (Whisper local)
    components/      # una vista por pestaña + modales *_Modal.svelte
  public/
    manifest.json    # PWA con share_target (vCard/texto → Contactos)
    sw.js            # push, offline, handler POST /share (buzón en cache)
docker-compose.yml
```

## Comandos

```bash
# Windows (doble clic)
dev.bat            # arranca API (8000) + web (5173) y abre el navegador
stop.bat           # para ambos (mata el arbol de uvicorn/vite)

# Backend (Windows; backend/.env carga PAPRA_* y SECRET_KEY)
cd backend &amp;&amp; uvicorn app.main:app --reload --env-file .env

# Frontend
cd frontend &amp;&amp; pnpm dev        # http://localhost:5173 → proxy /api → 8000
cd frontend &amp;&amp; pnpm desktop:dev    # app de escritorio Tauri en desarrollo
cd frontend &amp;&amp; pnpm desktop:build  # .app y .dmg en src-tauri/target/release/bundle

# Verificación rápida
cd frontend &amp;&amp; pnpm build       # debe compilar sin errores
cd frontend &amp;&amp; pnpm check       # svelte-check: 0 errores (detecta nombres no declarados)
cd backend &amp;&amp; .venv/Scripts/python -m pytest tests -q   # 21 pruebas de API
python backend/smoke_test_home.py  # backend de prueba en :8001 (mirar el script)
```

## Convenciones importantes

1. **Svelte 5 con runes**: `$state`, `$derived`, `$effect`, `$props()`, snippets
   `{#snippet}/{@render}`. NO usar `export let`, `on:` ni `$:`.
2. **API**: `api.get/post/patch/del/postForm` de `lib/api.svelte.js` — gestiona
   JWT y el 401 global. Nunca `fetch` directo (excepción: multipart ya cubierto
   por `postForm`).
3. **Tiempo real**: todo cambio visible debe hacer
   `await manager.broadcast("<modulo>.<accion>", data)` en el router. El
   frontend escucha con `on('<tipo>', …)` o `on('*', …)`. Al actualizar por WS,
   **dedupe por id** si además hay update optimista local.
4. **Todo optimista**: la interfaz cambia **antes** del `await` y la petición va
   por detrás. Usa `lib/optimistic.js` (`tempId`, `reconcile`, `takeById`,
   `insertAt`, `patchById`, `isTemp`): fila temporal para creates, reconcile al
   responder (absorbe el WS que llegue antes), rollback y mensaje de error si el
   servidor rechaza. Nunca envíes un id temporal al backend. El WS sigue siendo
   la fuente para los cambios de otros.
5. **Routers**: patrón consistente — `prefix="/api/<modulo>"`, modelos Pydantic
   de entrada, serialización explícita a dict, broadcast al final. Registrar el
   router en `main.py`.
6. **DB**: SQLModel + `create_all` sin migraciones formales. Tablas/columnas
   nuevas para instalaciones viejas se añaden en `database.py::_migrate()`
   (ALTER TABLE guardado por PRAGMA). Dar siempre defaults a los campos nuevos.
7. **Papra** (`routers/papra.py`): los documentos se gestionan en la instancia
   Papra (Pi, https://documentos.l20j45.us) vía proxy. `PAPRA_API_KEY` vive SOLO
   en el backend (`.env`). Detalles de la API de Papra: listado con
   `pageIndex`/`pageSize` (máx 100) y `searchQuery` (FTS5, incluye OCR);
   upload devuelve `{document: …}`; duplicado por nombre → HTTP 409 (devolver
   el existente); etiquetar doc responde 204; **el MIME debe deducirse por
   extensión** (`mimetypes`) o Papra no indexa el texto. Política de tags:
   todo lo subido por la app lleva `family` (+ tag opcional) y TODO
   listado/búsqueda se filtra al tag `family`. Las reglas de etiquetado de
   Papra no aceptan API keys (solo sesión) — la regla `ingesta → family` está
   insertada directo en su SQLite.
8. **Vistas a pantalla completa** (p. ej. `Kiosk`) necesitan recibir su callback
   de salida (`onexit`) — sin él, el botón de volver no funciona.
9. **Filtros por grupo real**: cuando varias categorías comparten etiqueta (p.
   ej. Inventario = electrodoméstico + mueble), el chip filtra por grupo
   (`FILTER_CATS` en Casa.svelte), no por una categoría sola.
10. **UI en español** siempre (textos, errores, alerts, toasts).
11. **Secretos y datos**: nunca commit de `backend/data/`, `.env`, API keys o
    tokens. `SECRET_KEY` real solo en el `.env` del servidor.
12. **Android primero**: si la función implica compartir/entrar datos desde
    fuera de la app, usar el Share Target (`sw.js` POST `/share` + buzón en
    cache `share-inbox` → App.svelte lo consume y aterriza en la vista).

## Estado funcional (resumen)

- Asistente de voz: además de gastos y deudas reconoce ingresos
  (`assistantParse.js` + `executeIntent` → `/api/finance/incomes`), con
  importes en formato español (`10.000` → 10000, `1.250,75` → 1250.75) para
  ingresos, gastos y deudas.
- Fases 1–6 completas: calendario (recurrencias), listas con categorías
  dinámicas + conversión a tarea/calendario, chat familiar + privado, galería,
  finanzas (gastos, ingresos, límites por categoría, balance, anual), deudas con
  abonos parciales, despensa, salud (citas, expediente con dosis/pauta/fin,
  signos vitales con gráficas, estudios escaneados a Papra), casa con mini-perfiles por categoría
  (vehículos/inventario/suscripciones/pólizas/mascotas), mantenimiento con
  historial y costes, contactos, documentos en Papra, buscador global (incluye
  Papra FTS), muro con widgets configurables, asistente de voz, PWA Android
  (share target, push), registro controlado por admin (interruptor de
  inscripciones en Familia; el primer usuario es el administrador).
- App de escritorio nativa con Tauri 2 (sin Electron) para macOS/Windows/Linux,
  configurada con el servidor configurable, micrófono y firma ad hoc.
- Dictado: faster-whisper instalado en la imagen Docker de la Pi (ARM64) con
  modelo en el volumen de datos; `WHISPER_MODEL` configurable por entorno y
  `WHISPER_COMPUTE_TYPE` (por defecto `int8`). El modelo se precarga en segundo
  plano al arrancar (`WHISPER_PRELOAD=0` lo desactiva en pruebas), la carga va
  protegida con lock, `cpu_threads=4` (`WHISPER_CPU_THREADS`), se transcribe con
  `beam_size=1`, `without_timestamps=True`, `condition_on_previous_text=False`
  y un `initial_prompt` en español con vocabulario de la app y los nombres de
  los miembros (`WHISPER_INITIAL_PROMPT` lo sobrescribe), archivo temporal
  seguro y se registra duración/texto en `app.transcribe`. El frontend deduce la
  extensión del audio por MIME, muestra segundos transcurridos, avisa si no se
  detectó voz y corta a los 120 s.

- Móvil: menú lateral como drawer con grupos plegados, barra inferior de
  accesos (Inicio, Calendario, Listas, Chat, Más), botón atrás de Android
  cierra menú/buscador/modales (`lib/overlay.js` + acción `backguard`), si no
  hay capas vuelve al muro desde cualquier sección y solo sale de la app si ya
  está en él (`lib/native.js` + `lib/back.js`); en navegador/PWA el historial
  de vistas mantiene el muro como entrada base (`App.svelte`, `overlay.js`). El
  drawer se cierra deslizando a la izquierda y se abre deslizando desde el
  borde izquierdo; «Colapsar todo / Desplegar todo» abre o cierra todos los
  grupos y refleja su estado. «Inicio» estando en el muro sube arriba. En
  móvil los filtros del muro usan un `<select>` compacto en vez de los chips.
  Sin scroll de fondo y con áreas seguras (`env(safe-area-inset-*)`).
- Listas: orden manual persistido (`position` + `PATCH /api/lists/order`),
  buscador, deshacer borrados y "vaciar hechos". Los elementos tienen fecha
  límite opcional (`ListItem.due_date`, editable en cada fila y visible en
  kanban y en el tablero). Al añadir a la compra se avisa por push a los demás;
  si una lista lleva 5 días parada se recuerda una vez al día.
- PWA: aviso de "versión nueva" con recarga (`SKIP_WAITING`) y cola offline
  (`lib/outbox.svelte.js`) que guarda las escrituras y las reenvía al volver la red.
- Offline-first (`lib/localdb.js`, `lib/offline.svelte.js`, `api.svelte.js`):
  copia local en SQLite embebida (sql.js WASM guardada como blob en IndexedDB
  `fw_localdb` → `kv`/`sqlite`). Las respuestas GET se guardan por ruta exacta
  y se sirven si falla la red o el SW responde 503 con `X-FW-Offline: 1`;
  las escrituras JSON sin red van al outbox. `prefetchOffline` precarga las
  rutas que piden las vistas (respetando `fw_feed_limit`, semana lunes-ISO de
  Meals, ventana de eventos de App y variantes `include_inactive` del admin);
  `resetOfflinePrefetch` corta la tanda al cambiar de sesión. `clearSession`
  limpia outbox y copia local; nunca se cachean `/api/auth/sessions` ni
  `/api/calendar/token`. Las subidas multipart (fotos y PDFs de salud, dieta,
  documentos Papra, galería, casa, despensa, recetas, juegos…) también se
  encolan si falla la red o se agotan 120 s: los metadatos van en `fw_outbox`
  y los blobs en IndexedDB (`fw_upload_queue`/`files`); al reenviar se sustituye
  el id temporal por el real del registro creado antes, y si `navigator.onLine`
  sigue en true se reintenta a los 4 s.
- Juegos de mesa (`routers/games.py`, `Games.svelte`): inventario con BGG o
  manual, jugadores (familia + invitados), partidas con puntuaciones, ganador e
  histórico; API BGG con `BGG_API_TOKEN` (sin token se añade a mano). Vive en el
  grupo de menú «Ocio».
- Vistas bajo demanda: `App.svelte` importa cada sección con `import()`
  dinámico al abrirla (`VIEW_LOADERS`, fallback de error y reintento al volver
  la red) y precarga en segundo plano los trozos visibles para que funcionen sin
  conexión; el Service Worker los cachea. El menú agrupa Juegos en «Ocio» y
  Tablero es un acceso fijo arriba del todo, fuera de «Día a día».
- Registro de cambios y aviso de versión: `lib/changelog.json` guarda las
  novedades (el release añade la entrada nueva a partir de las notas);
  `Changelog.svelte` es la sección «Novedades» (grupo Más). Al abrir la app,
  `App.svelte` compara `APP_VERSION` con `fw_last_seen_version` y con
  `/api/app/version`: si hay una versión nueva muestra `VersionModal` (cambios,
  «Ver registro de cambios» y, en Android, descarga de la APK) y un aviso
  persistente mientras haya actualización pendiente.
- Secciones visibles por miembro (`routers/prefs.py`, `HiddenView`,
  `GET/PUT /api/prefs/views`): cada miembro oculta o muestra secciones en
  Ajustes → «Secciones visibles» (Inicio y Ajustes siempre quedan). El estado
  vive en el servidor, viaja por WS (`views.updated`, solo a ese miembro) y
  filtra menú, barra inferior, widgets del muro, buscador y accesos directos
  (`switchView` redirige a Inicio si la sección está oculta).
- Tablero de foco personal (`routers/board.py`, `Board.svelte`, modelos
  `Board`, `BoardShare`, `BoardPin`): varios tableros por miembro, pines de nota
  (`title`/`body` propios), lista, receta de cocina, evento, cumpleaños, enlace
  (`title`/`body` como URL, editable), foto de la galería (`ref_key` = `uid` de
  `/api/gallery`), tarea con fecha límite (`ListItem.due_date`), documento de
  Papra (`ref_key`, `title`, descarga con `api.download`), seguimiento médico
  (recetas, controles, consultas y tratamientos), cita médica, estudio médico,
  medicación activa del expediente, contacto, elemento del botiquín, pendiente
  médico y dieta. Enlazan al registro original y el servidor resuelve la vista
  previa respetando la privacidad (listas, seguimientos, citas, medicación y
  estudios privados); si la fuente desaparece el pin queda «no disponible». El
  dueño edita y comparte con miembros concretos en solo lectura
  (`PUT /api/board/boards/{id}/shares`); WS `board.changed` solo a los
  implicados. Añadir/editar/borrar pines es optimista con cola offline; desde el
  pin de lista/tarea se abren y marcan hechos, y la lista se abre en Listas
  (`focusListId`). Las notas usan `MarkdownEditor.svelte` (barra de formato,
  atajos y vista previa con `lib/markdown.js`, que escapa el HTML crudo) y se
  renderizan en la tarjeta; las imágenes de las tarjetas (receta, seguimiento,
  foto de galería y botiquín) son clickables y abren el visor `photoZoom`.
  Las direcciones y lugares (tarjetas, contactos, seguimientos, citas y
  pendientes) enlazan a Google Maps con `lib/maps.js` (respeta una URL de Maps
  existente o busca la dirección). Ruta `#board` en la caché offline; al abrir
  el tablero se pinta al instante desde la copia local (`cacheGet` de
  SQLite/IndexedDB) y se actualiza por detrás. `prefetchOffline` guarda también
  el detalle de cada tablero, y `get_board` reutiliza una sola recopilación de
  la galería para todos los pines de foto.
- Documentos (`Documents.svelte`, `DocumentModal.svelte`,
  `routers/papra.py`): subida con barra de progreso real por archivo
  (`api.postForm(..., { onProgress })` con XHR), estados y error con
  «Reintentar»/«Quitar»; los fallos JSON 502/503/504 del backend se muestran
  como error (no se encolan como si no hubiera red). La lista se actualiza en
  vivo con los avisos WS `document.created`, `document.updated` y
  `document.deleted` (también al desencolar una subida). Etiquetas múltiples
  al subir (separadas por coma, campos `tag` repetidos) y editables en el
  modal de vista previa (PDF, imagen o texto); `PATCH
  /api/papra/documents/{id}/tags` sustituye las extra, crea las nuevas y
  conserva siempre `family`; `GET /api/papra/tags` da sugerencias (solo de
  documentos visibles) y los chips filtran la lista. Los avisos de estudios
  médicos privados se envían únicamente a su dueño. El modal vive en la pila
  de overlays (`backguard`).
- Deudas con personas externas y tipos tarjeta de crédito / meses sin intereses
  (pago mensual y progreso).
- Informe mensual en PDF (`app/reports.py`, `routers/reports.py`,
  `GET /api/reports/monthly?month=AAAA-MM`): resumen de finanzas, presupuesto
  por categoría, tareas, puntos/logros/retos/cupones/regalos, mantenimiento,
  vencimientos del hogar, citas médicas y abonos de deudas; respeta la
  privacidad (listas, citas y seguimientos privados solo para su autor). Se
  descarga desde Ajustes → Informe mensual (`api.download`). Usa `fpdf2`.
- Recordatorios push (`app/reminders.py`): además de pólizas, botiquín,
  despensa, citas y compra parada, avisa de suscripciones recurrentes, fin de
  garantía/póliza calculado, mantenimiento recurrente y deudas con fecha de
  vencimiento (solo a los miembros implicados). `pending_reminders` los lista.
- Modo kiosco por tablet (`Kiosk.svelte`): modos Cocina, Recibidor, Dormitorio,
  Salud, Finanzas y Puntos; cada tablet recuerda su modo (`fw_kiosk_mode`),
  refresco por WS y wake lock. Etiqueta de menú: «Kiosco».
- Despensa con carga rápida (`routers/pantry.py`, `Pantry.svelte`): plantilla
  CSV descargable (`GET /api/pantry/template.csv`, separador `;` con BOM) e
  importación masiva (`POST /api/pantry/import`) que acepta `;` o `,`, cabeceras
  con o sin tilde, fechas AAAA-MM-DD o DD/MM/AAAA y sinónimos de ubicación;
  devuelve filas con error y emite `pantry.imported` por WS.
- Ajustes por secciones (Familia, Avisos, Secciones visibles, Datos y
  calendario, Este dispositivo, Administración) en tarjetas con cabecera e
  icono; el admin gestiona en
  Familia los datos, las inscripciones y el alta de miembros (con broadcast
  `members.updated`), y el cambio de contraseña propia vive en Tu familia →
  Mi perfil junto a los datos del perfil.
- Perfil y sesiones (`AuthSession`, JWT con `jti`): cada miembro cambia su
  nombre de usuario (único, `[a-z0-9._-]` 3-30), ve sus sesiones activas con
  dispositivo y última actividad, y puede cerrar una o todas las demás; cambiar
  o resetear la contraseña cierra las sesiones afectadas (la actual se conserva
  al cambiarla uno mismo). Los tokens antiguos sin `jti` se adoptan como
  «Sesión anterior» para poder revocarlos. `api.logout()` revoca la sesión actual.
- Muro: en la configuración de widgets hay botones «Mostrar todo» y «Ocultar
  todo» (persistidos en `fw_widgets`). El número de entradas del muro es
  configurable (20, 50, 100 o Todo; `fw_feed_limit`): `GET /api/activity` acepta
  `limit` y `offset` con orden estable, y en modo «Todo» las páginas de 50 se
  cargan solas al acercarse al final (IntersectionObserver + botón de respaldo).
- Muro — reacciones y agrupación: `POST /api/activity/{activity_key}/reactions`
  hace toggle por `(activity_key, member_id, emoji)` (respuesta `created` con
  `reaction` o `deleted` con id), emite `activity.reaction` por WS y cada item
  del feed incluye `reactions: []`. `Dashboard.svelte` agrupa ráfagas del mismo
  miembro y categoría dentro de 5 min estrictos desde el primer elemento
  (umbral 2 en `list_item`, 3 en el resto; `photo` nunca se agrupa); el grupo se
  despliega con «Ver detalle · N». Pulsar el resumen abre `ActivityModal` con
  filas de datos, reacciones (`ReactionBar`), comentarios, enlace directo a la
  sección y «En calendario» si procede.
- Salud y calendario: citas médicas y seguimientos con siguiente cita
  sincronizan un evento (`calendar_event_id` / `calendar_event_start` en los
  serializadores y en los items `medical`/`event` del muro). Las filas de
  Salud/Seguimiento muestran un chip «Ver en calendario» y los modales avisan
  con «Ver en calendario»; `goto('calendar', { eventId })` llega a `Calendar`,
  que con `focusEventId` abre `EventModal` una sola vez. Al cerrar un modal y
  navegar en el mismo clic se usa `whenOverlaysClosed` (`lib/overlay.js`) para
  no apilar otra capa antes de que termine el `history.back()` del anterior.
- Estados médicos y contactos: seguimientos (`pending`, `done`, `missed`,
  `rescheduled`, `cancelled` → Pendiente, Asistido, No asistido, Reagendado,
  Cancelado) y citas (`scheduled`, `done`, `missed`, `rescheduled`,
  `cancelled` → Programada, Asistida, No asistida, Reagendada, Cancelada).
  Las filas de Seguimiento y Citas tienen acciones rápidas «Asistí / No asistí
  / Reagendar»; reagendar en seguimiento exige «Siguiente cita» y en citas
  cambia fecha/hora; ambos actualizan el evento de calendario (no se crea si
  está cancelada o no asistida). `DoctorField.svelte` se usa en cita,
  seguimiento, pendiente médico y estudios: sugiere contactos existentes
  (rellena doctor y lugar/dirección) y guarda como contacto «Médico» o
  «Laboratorio» si el nombre no existe. Los modales con scroll usan
  `.modal > * { flex-shrink: 0 }` para que textareas y campos no se aplasten.
- Avisos de ubicación: `POST /api/map/me` avisa siempre aunque el otro miembro
  esté mirando el mapa (`bypass_presence=True`); `push.py` registra los envíos
  y rechazos de FCM/WebPush en los logs (`app.push`).
- Gamificación (`app/gamification.py`, `routers/gamification.py`):
  puntos por tareas (`points.py`), cupones con catálogo y reembolsos
  (`coupons.py`), logros automáticos con recompensa única, retos familiares
  con meta/fechas y regalos de puntos entre miembros. La evaluación se lanza
  al completar tareas, usar cupones o regalar; el muro publica logros, retos
  y regalos.

## Seguridad (reglas vigentes)

- `/api/files` (documentos) sirve con `nosniff`, `Content-Security-Policy: sandbox` y
  descarga forzada salvo imágenes; las subidas solo admiten la lista blanca de
  `documents.py` (nunca HTML, SVG ni scripts).
- Las fotos de citas médicas no salen por `/api/media` (`PublicMedia` las bloquea en
  cualquier forma de ruta); se sirven con sesión desde `/api/medical/photos`.
- El enlace del calendario (`/api/calendar.ics?token=`) usa el `calendar_token` del
  miembro, nunca el JWT; se regenera con `POST /api/calendar/token/rotate`.
- El límite de login se cuenta por IP real (`CF-Connecting-IP`) + usuario, con un
  tope global por usuario de 20 intentos.
- nginx no registra peticiones con `token=`; el log de acceso de uvicorn las enmascara.
- El backend corre como usuario `app` (UID 1001); `docker-entrypoint.sh` corrige el
  dueño de `/app/data` y luego cambia de usuario.
- Zona horaria del contenedor: `Europe/Madrid` (`ENV TZ` en el Dockerfile).

## Verificación obligatoria

- `pnpm build` (frontend compila)
- `pnpm check` (svelte-check, 0 errores: pilla identificadores no declarados en
  plantillas, que el build deja pasar y fallan en runtime)
- `from app.main import app` (backend importa, routers registrados)

## App de escritorio (Tauri, sin Electron)

- `frontend/src-tauri/`: ventana propia (WKWebView/WebView2/WebKitGTK) con el mismo frontend; pide la dirección del servidor igual que Android (`ServerSetup`).
- macOS: `src-tauri/Info.plist` lleva `NSMicrophoneUsageDescription` y `Entitlements.plist` el permiso `com.apple.security.device.audio-input`; se firma ad hoc (`signingIdentity: "-"`). Para distribución pública habría que firmar/notarizar con Apple.
- Actualizador integrado (Tauri updater): al abrir la app de escritorio se comprueba la release (`latest.json` en Windows, `latest-macos.json` en macOS) y, si hay versión nueva, sale el mismo aviso/modal que en Android con botón «Descargar e instalar»/«Actualizar»; descarga e instala en la app y reinicia. Ajustes → Actualizaciones mantiene la comprobación manual. `desktop-release.yml` publica el instalador Windows, su firma y `latest.json` (con las notas del release) tras cada release.
- Build: `cd frontend && pnpm desktop:build` (requiere Rust y, en macOS, Xcode CLT).

## Transcripción de voz (Whisper)

- `faster-whisper` (ctranslate2) se instala también en la imagen Docker de la Pi; requiere `libgomp1` y `av==16.1.0` (PyAV 17+ rompe faster-whisper 1.2.1).
- Modelo perezoso en el volumen `/app/data/whisper`; se elige con `WHISPER_MODEL` (por defecto `base`).

## Despliegue (Raspberry Pi 192.168.50.149)

```bash
docker compose up -d --build     # app en :9040, SQLite en volumen backend-data
```

- Acceso actual (red local): `ssh l20j45@192.168.50.149` (puerto 22; host key
  nueva aceptada). Los proxies `proxy111.r3proxy.com:30610` y
  `proxy112.r3proxy.com:32801` no responden; si se usa uno, indicar
  `RELEASE_HOST` y `PI_PORT`. Publicación completa:
  `RELEASE_HOST=l20j45@192.168.50.149 PI_PORT=22 RUN_E2E=1 ./scripts/release.sh X.Y.Z "Notas"`.
- APK: `PI_PORT=22 ./scripts/publish-android.sh l20j45@192.168.50.149 "Notas"`.

- `.env` junto al compose: `SECRET_KEY`, `PAPRA_URL`, `PAPRA_API_KEY`, `PAPRA_ORG_ID`
- Papra corre en la misma Pi (`documentos`, :1221, https://documentos.l20j45.us)
  con backup diario (`/home/l20j45/papra-backup.sh`, cron 3:35, 14 días)

## Roadmap

7. Completada: horario semanal (semana A/B) y mapa con ubicaciones compartidas.
8. Completada: informe mensual en PDF, recordatorios push de vencimientos del
   hogar (suscripciones, garantías, mantenimiento y deudas) y modos kiosco por
   tablet.

<!-- graphicle:start (added by graphicle setup; graphicle disconnect removes it) -->
## Graphicle
Use the `graphicle` MCP server for where or how something works, for questions across files or history, and before changing unfamiliar code: `recall_project` or `query_graph` with the question, then `get_node` and `get_neighbors` for one symbol; answers cite file and lines. For an exact identifier you already know, grep is enough.
Without the server, run `graphicle context "<question>"` in a terminal.
<!-- graphicle:end -->

## Skills del agente (copias en `docs/skills/`)

- **project-bootstrap** — iniciar un proyecto con el stack estándar
  (FastAPI + SQLModel/SQLite + Svelte 5, o Tauri solo si hace falta hardware o
  escritorio real). Incluye estructura, mínimos de backend/frontend, infra y
  verificación antes de dar algo por terminado.
- **graphicle-setup** — instalar y conectar Graphicle en cada proyecto: grafo de
  código, hooks de git, MCP en OpenCode, AGENTS.md y verificación.
- **human-commit** — commit por cada iteración terminada: verificar build,
  revisar `git status`, mensaje en español con asunto imperativo, sin rastro de
  IA, push y confirmación.
- **unslop-anything** — detector determinista (45 reglas, sin modelo) y revisión
  de UI: botones movidos, features de IA en medio, números que mienten, emojis
  como iconos, divs clicables, foco eliminado. Skill de Erkam Yaman, MIT,
  https://github.com/erkamyaman/unslop-anything. Instalada en
  `~/.config/opencode/skills/unslop-anything/`.
  - Escanear: `node ~/.config/opencode/skills/unslop-anything/scripts/detect.js frontend/src`
  - Decisiones aceptadas (emojis de contenido, puntos de miembro, overlays) en
    `.unslop-anything/chart.md`.

## Dirección visual del proyecto

Diseño **VoltAgent** — seguir `DESIGN.md` en la raíz del repositorio para
color, tipografía, espaciado, formas y componentes. Tokens CSS en
`frontend/src/design-tokens.css` (importados desde `app.css`); usar `var(--…)`,
nunca hex, px o fuentes sueltas.

- **Lienzo oscuro único**: `#101010` (`--color-canvas`); no hay tema claro.
- **Un solo acento**: verde eléctrico `#00d992` (`--color-primary`) para la
  acción primaria, la selección y los estados; texto sobre el acento `#101010`.
  El color rico se reserva a los datos (calendario, gráficas, avatares).
- **Superficies con hairline**: tarjetas con borde de 1 px (`#3d3a39`), sin
  sombras; inputs y superficies suaves `#1a1a1a`; radios de 6 px en controles y
  8 px en tarjetas.
- **Tipografía**: Inter (local vía `@fontsource-variable/inter`) + JetBrains
  Mono (local) para importes, contadores y código. Titulares con tracking
  negativo y peso tranquilo; eyebrows de sección en mayúsculas espaciadas.
- **Iconos**: `lucide-svelte` con trazo 1.5 en navegación, títulos y controles.
  Los emojis solo se usan como contenido de datos del usuario (categorías de
  Casa, tipos de estudio, tipos de deuda), nunca en la navegación ni en títulos.
- **Copy**: sentence case (salvo eyebrows), sin exclamaciones ni emojis
  decorativos, títulos de contexto (la fecha en el muro) en vez de saludos.
- **Movimiento**: entradas suaves y breves (modales, vistas, avisos, kiosco)
  definidas en `app.css`; siempre respetar `prefers-reduced-motion`.

### Design system (getdesign.md)

- Follow `DESIGN.md` at the repository root for color, type, spacing, shapes and components. Use its tokens through the exported theme (CSS variables); never hard-code hex, px or font values. If a font is not available, pick one substitute and write it into `DESIGN.md`, so every page uses the same one.
- If the project already has finished pages, read one before building another and reuse its logo, fonts, header, footer, buttons, drawings of the product and facts (names, prices, opening hours) exactly. Where a finished page and `DESIGN.md` differ, the finished page wins.
- What a page shows, and in which order, comes from this product and the request: `DESIGN.md` was made from another company's site, so do not reuse its page story, pictures or copy. Show the product itself on the first screen with the main action beside it. Where `DESIGN.md` gets in the way of the request or the audience, keep its colors and type, and change the sizes and the layout.
- Before finishing UI work, check the result against `DESIGN.md`, the finished pages and the request.

Las skills viven en `~/.config/opencode/skills/<id>/SKILL.md`; en el repo se
guardan copias en `docs/skills/` como respaldo.
