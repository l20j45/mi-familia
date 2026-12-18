# Mi Familia — organizador familiar auto-alojado

App familiar self-hosted (estilo FamilyWall) preparada para correr en una
Raspberry Pi con Docker Compose. UI y contenido en español, pensada para usarse
desde Android (PWA instalable con Share Target) y desde el navegador.

## Stack

| Capa       | Tecnología                                        |
| ---------- | ------------------------------------------------- |
| Backend    | FastAPI + SQLModel + SQLite + WebSockets (Python) |
| Frontend   | Svelte 5 (runes) + Vite (PWA)                     |
| Documentos | Papra (self-hosted, OCR + búsqueda full-text)     |
| Despliegue | Docker Compose (nginx + uvicorn)                  |

## Fases implementadas

### Fase 1 — Base
- **Calendario familiar** compartido, color por miembro (o "toda la familia")
- **Listas** compartidas con asignación a miembros
- **Tiempo real** (WebSocket): lo que añade uno aparece en el resto
- **Login por miembro** (JWT); el primer registro crea la familia y su admin

### Fase 2 — Cocina
- **Recetario** con ingredientes y preparación, editable por todos
- **Plan de comidas semanal** (Desayuno/Comida/Cena × 7 días, navegación por semanas)
- **Receta → lista de compra** con un clic

### Fase 3 — Comunicación
- **Chat familiar** en tiempo real, avatar y color por miembro, borrado propio/admin
- **Galería** de fotos y vídeos (subida múltiple, visor, pies de foto)
- **Gestión de miembros** por el admin (al eliminar, sus eventos pasan a la familia)

### Fase 4 — Finanzas y hogar
- **Presupuesto**: gastos por mes con categorías, quién pagó y barras
- **Deudas** con tipos (familiar, préstamo, tarjeta, servicio), vencimiento,
  **abonos parciales** con liquidación automática y balance real por miembro
- **Documentos**, **Contactos** (teléfono/email clicables) y **Cumpleaños** (chip 🎂 en calendario)

### Fase 5 — Vida familiar
- **Muro de actividad** (dashboard) estilo red social, con barra lateral de widgets
- **Salud 🩺**: citas médicas, **expediente por persona** (alergias, condiciones,
  medicación con dosis/pauta/fin y vacunas), **signos vitales** (peso, talla,
  presión, glucosa, temperatura, pulso, saturación) con gráficas y mini-perfil, y
  **estudios** (análisis, radiografías, ecografías…) escaneados a Papra con OCR,
  etiquetados por miembro (`family` + `estudio` + `salud-<miembro>`)
- **Perfil de usuario** con foto recortada

### Fase 6 — CRM del hogar
- **Registro del hogar 🏠** con mini-perfiles:
  - **Vehículos**: último servicio, historial de servicios/pagos/multas/seguros con totales
  - **Inventario**: foto, costo, fecha de compra, ubicación, préstamos
  - **Suscripciones**: ciclo mensual/trimestral/anual con renovación calculada automáticamente
  - **Pólizas/garantías**: foto de póliza/ticket/producto, fin de garantía calculado
  - **Mascotas**: mini-perfil con foto, cumpleaños, vacunas, desparasitaciones, seguimientos
- Modal específico por categoría; tarjetas con detalle y filtro por grupo real
- **Tarjeta "Esta semana"** y **buscador global** que indexa Salud, Hogar y Papra (OCR)

### Extras que llegaron por el camino
- **Finanzas ampliadas 💰**: ingresos, presupuesto (límite mensual por categoría con
  alertas de exceso), balance ingresos−gastos y gráfico anual ingresos vs gastos
- **Mantenimiento 🔧**: tareas recurrentes por categoría, historial de realizaciones
  con coste, proveedor, responsable y foto del recibo; reprogramación automática
- **Listas con categorías personalizables** (Compras, Tareas y las que quieras crear),
  alta instantánea, y **convertir un ítem en tarea o recordatorio del calendario** (📅✅)
- **Chat privado** entre miembros (hilos separados del chat familiar)
- **Widgets configurables** del panel (mostrar/ocultar, reordenar, persistidos por usuario)
- **Asistente de comandos** en el muro: entiende gastos, ítems de lista, tareas,
  eventos (fechas naturales y recurrencias), citas médicas, expediente médico,
  deudas ("le debo 20 a Juan") y despensa ("mete 2 litros de leche en la nevera")
- **PWA Android**: Share Target para **compartir contactos (vCard) y textos** desde
  otras apps → se importan en Contactos; instalación como app, notificaciones push
- **Registro controlado por el admin**: cerrado por defecto; si se abre, quien
  tenga la dirección se registra como miembro (sin admin)

## Papra como repositorio central 🗂️

- La pestaña **Documentos** vive en tu instancia de Papra
  (https://documentos.l20j45.us): listar, subir (múltiple), descargar, borrar,
  con búsqueda a texto completo y OCR
- **Política de tags**: todo lo subido desde la app lleva automáticamente el tag
  **`family`** (+ etiqueta opcional al subir); listar y buscar **solo alcanza
  documentos con tag `family`** — lo que subas directo en Papra sin tag queda
  privado e invisible a la app
- **Ingesta por carpeta**: `papra-data/ingestion/<org>/` en la Pi — suelta ahí
  escaneos/archivos y Papra los procesa y les asigna `family` automáticamente
  (regla de etiquetado `ingesta → family`)
- La **API key vive solo en el backend** (`PAPRA_API_KEY` en `.env`); el frontend
  nunca la ve — todo pasa por los proxies `/api/papra/*`
- Backup diario automático en la Pi (`papra-backup.sh`, cron 3:35, retención 14 días)

## Estructura

```
backend/          FastAPI (app/, Dockerfile, requirements.txt)
  app/routers/    auth, events, lists, chat, gallery, budget, finance, debts,
                  documents, papra, contacts, pantry, medical, home, plan,
                  recipes, calendar, maintenance, push, search, settings, activity
  smoke_test_*.py pruebas de humo contra un backend vivo
frontend/         Svelte 5 (src/, Dockerfile, nginx.conf)
  src/components/ una vista por pestaña + modales *_Modal.svelte
  src/lib/        api.svelte.js (fetch+JWT), realtime.js (WS), assistant.js
                  (parser de comandos), voice.js (dictado)
  public/         manifest.json (share_target), sw.js (push/share/offline)
docker-compose.yml
AGENTS.md         guía para agentes IA que trabajen en el repo
```

## Desarrollo local

**Windows, lo rápido:** doble clic en `dev.bat` — prepara el entorno si falta,
libera los puertos 8000/5173, arranca API y web en dos ventanas y abre el
navegador. Para parar: `stop.bat`.

```bash
# Terminal 1 — backend (backend/.env con SECRET_KEY, PAPRA_URL, PAPRA_API_KEY)
cd backend
uvicorn app.main:app --reload            # http://localhost:8000

# Terminal 2 — frontend
cd frontend
pnpm install
pnpm dev                              # http://localhost:5173 (proxyea /api al 8000)
```

Verificación antes de cada commit: `pnpm build` y `pnpm check` (svelte-check,
0 errores: detecta nombres no declarados que el build no ve).

Abre http://localhost:5173, registra el primer usuario (será el admin) y añade miembros.

## Producción (Raspberry Pi / cualquier Docker host)

En la Pi el proyecto vive en `/home/l20j45/mi-familia` con su `.env`:

```env
SECRET_KEY=<32 bytes en hex>
PAPRA_URL=http://192.168.50.149:1221
PAPRA_API_KEY=ppapi_...
PAPRA_ORG_ID=org_...
BGG_API_TOKEN=...  # opcional: token de aplicación de BoardGameGeek (juegos de mesa)
FIREBASE_SERVICE_ACCOUNT=/app/data/firebase-service-account.json  # opcional: push Android con Firebase
```

```bash
docker compose up -d --build
```

- App en `http://192.168.50.149:9040`; API y WebSocket bajo la misma URL vía nginx
- Los datos (SQLite) persisten en el volumen `backend-data`
- **Actualizar desde el PC**: `.\scripts\deploy-pi.ps1` (empaqueta, copia y reconstruye)
- **Backup diario**: `scripts/backup-app.sh` copia `app.db` con `sqlite3 .backup`
  a `/home/l20j45/mi-familia-backups` (14 días)
- La transcripción por voz queda desactivada en la imagen ARM (sin
  `faster-whisper`); `/api/transcribe` responde 501. En local sí funciona.

### Fase 7 — Horario y Mapa
- **Horario semanal 📚**: bloques por día con hora, lugar y miembro, y
  **semanas A / B** (o ambas) para horarios alternos
- **Mapa 🗺️**: cada miembro comparte su ubicación cuando quiere (geolocalización
  del navegador) y se ve en un mapa OpenStreetMap con su color y cuándo fue.
  No hay seguimiento continuo; requiere internet y HTTPS para el GPS
- **Enlaces directos**: #horario… la app acepta #schedule, #map, etc.

### App Android (Capacitor)

La app Android está en `frontend/android` (Capacitor 9 + plugins `@capacitor/app`
y `@capacitor/geolocation`). Empaqueta la web en el APK y al abrir por primera
vez pide la dirección del servidor (p. ej. `https://familia.l20j45.us` o
`http://192.168.50.149:9040`). Se puede cambiar luego en Ajustes → Servidor.

Requisitos para compilar: Android SDK + **JDK 21** (`brew install openjdk@21` en
macOS; en Windows/Linux instala Temurin 21 y apunta `JAVA_HOME`).

```bash
cd frontend
pnpm check
pnpm android:sync    # vite build + cap sync android
pnpm android:debug   # genera android/app/build/outputs/apk/debug/app-debug.apk
# o abre frontend/android en Android Studio para firmar un release
```

El APK de depuración se instala con `adb install -r
frontend/android/app/build/outputs/apk/debug/app-debug.apk` o copiándolo al
móvil. En la app, las URLs `/api/...` y el WebSocket se reescriben al servidor
elegido; en web normal siguen siendo del mismo origen.

**Notificaciones nativas**: en la app Android, Ajustes → Notificaciones permite
dos métodos:
- **Firebase (recomendado)**: FCM HTTP v1 sin SDK pesado en el backend (JWT
  RS256 + `httpx`). Configuración:
  1. Crea un proyecto en https://console.firebase.google.com y registra la app
     Android con paquete `us.l20j45.mifamilia`.
  2. Descarga `google-services.json` y cópialo a
     `frontend/android/app/google-services.json` (ignorado por git); vuelve a
     compilar con `pnpm android:release`.
  3. En Firebase → Configuración del proyecto → Cuentas de servicio genera una
     clave JSON y colócala en el volumen de datos del backend como
     `/app/data/firebase-service-account.json` (o apunta
     `FIREBASE_SERVICE_ACCOUNT` del `.env` al archivo/JSON).
  4. En la app: Ajustes → Notificaciones → *Activar notificaciones (Firebase)*.
- **Conexión propia (sin Firebase ni apps extra)**: servicio en primer plano
  dentro de la app conectado al WebSocket de la Pi; muestra un aviso fijo de
  «Mi Familia conectada» y conviene quitar la optimización de batería.

El backend ya reenvía cada aviso (`push.py` → `ws.py` y FCM). La versión firmada
sale con `pnpm android:release` (requiere `android/keystore.properties`, ignorado
por git) y queda en
`frontend/android/app/build/outputs/apk/release/app-release.apk`.

**Actualizaciones desde la app**: en la app Android, Ajustes → Actualizaciones
consulta `GET /api/app/version`, descarga `GET /api/app/apk` y abre el instalador
de Android (la primera vez pide permitir instalar apps desconocidas). La APK se
sirve además en `https://familia.l20j45.us/api/app/apk` y, con la versión en el
nombre para evitar caché del proxy, en
`https://familia.l20j45.us/mi-familia-<versión>.apk` (p. ej.
`mi-familia-1.4.0.apk`). El script de publicación también actualiza
`/mi-familia.apk`, pero Cloudflare puede tardar unas horas en refrescarlo.

Para publicar una versión nueva: sube `versionCode`/`versionName` en
`frontend/android/app/build.gradle`, compila la release y ejecuta:

```bash
cd frontend && pnpm android:release
scripts/publish-android.sh l20j45@192.168.50.149 "Novedades de la versión"
```

El script copia la APK y `app-version.json` al volumen `/app/data` del backend
(donde los lee `routers/app_update.py`) y actualiza la copia pública del frontend.
Las instalaciones anteriores a la 1.4.0 no tienen aún el botón de actualizar y
necesitan instalar una vez la APK a mano.

### Juegos de mesa

Módulo **Juegos** (menú Día a día → Juegos): inventario con estados de
colección (En propiedad / No propio / Lista de deseos), búsqueda en
BoardGameGeek o alta manual, jugadores de la familia e invitados, partidas con
fecha/hora, localización, duración, foto, puntuaciones, ganador (puntuación más
alta o más baja), resumen de estadísticas y ranking de victorias. Todo se guarda
en la Pi (sin nube). El modal de partida incluye **timer** (registra hora de
inicio y duración automáticamente) y **hojas de puntos** por juego; incluye la
de **7 Wonders Duel** (categorías por color, monedas ÷3 y victorias inmediatas
militar/científica). Las plantillas viven en `frontend/src/lib/scoreSheets.js`
(para añadir otra hoja basta agregar su definición y asignarla al juego).
Cada juego tiene además los campos **Cuánto me costó** y **En cuánto está
nuevo**, visibles en su tarjeta. El resumen muestra **¿Cuánto cuesta mi
colección?** (valor nuevo de los juegos en propiedad) y los juegos aparecen
también en **Casa → Inventario del hogar → pestaña Juegos**.

La API XML de BoardGameGeek exige un **token de aplicación** desde 2025:
regístrala gratis (uso no comercial) en https://boardgamegeek.com/applications y
añade `BGG_API_TOKEN=<token>` al `.env` de la Pi. Sin token, la app avisa y se
pueden añadir los juegos manualmente.

Alternativa sin token: exporta tu colección en **CSV** desde BoardGameGeek (con
tu sesión iniciada) y súbela en Juegos → **Importar CSV de BGG**. Se importan
título, BGG id, año, portada/thumbnail, jugadores, duración y estado de
colección (propiedad / lista de deseos / no propio), omitiendo los que ya
existan.

## Roadmap

7. Ideas abiertas: reportes mensuales en PDF, recordatorios push de vencimientos,
   modo kiosco por tablet y modo invitado de solo lectura.
