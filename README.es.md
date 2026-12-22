# Mi Familia

[English](README.md) | **Español**

Organizador familiar autoalojado al estilo de FamilyWall, pensado para correr en
tu propio servidor (con una Raspberry Pi sobra): calendario compartido y horario
semanal, listas, chat, galería de fotos, plan de comidas y recetas, presupuesto
y deudas, salud, casa e inventario, mantenimiento, despensa, contactos,
documentos, juegos de mesa y mapa familiar en directo — todo en una app y sin
nube de terceros.

- **PWA mobile-first** (instalable en Android, Share Target, notificaciones push, cola offline).
- **App Android** (Capacitor) y **app de escritorio** (Tauri 2, instalable de Windows en Releases).
  Ambas piden la dirección de tu servidor al abrirse, así que la misma compilación sirve para cualquier instancia.
- **Backend**: FastAPI + SQLModel + SQLite + WebSockets.
- **Frontend**: Svelte 5 + Vite.
- **Despliegue**: Docker Compose (nginx + uvicorn).

> La interfaz está en español. El código y la documentación son bilingües (english / español).

## Funciones

- **Muro**: actividad de la familia con filtros por tipo y buscador (sin
  distinguir mayúsculas ni tildes, también busca en comentarios), aviso push al
  autor cuando alguien comenta su publicación, widgets configurables,
  publicaciones rápidas con foto y asistente de voz/texto en español que
  entiende gastos, ítems de lista, tareas, eventos (fechas naturales y
  recurrencias), citas médicas, expediente médico, deudas y despensa.
- **Calendario**: eventos compartidos con color por miembro, recurrencias,
  cumpleaños y un **horario** semanal con semanas A/B.
- **Listas**: categorías personalizables (compra, tareas…), orden manual,
  buscador, asignación por turnos entre miembros, convertir un ítem en tarea o
  recordatorio del calendario, deshacer borrados en lugar de confirmar, "vaciar
  hechos", push al añadir algo a una lista de compra y recordatorio si una lista
  de compra lleva 5 días parada.
- **Chat**: chat familiar e hilos privados uno a uno, en tiempo real por WebSocket.
- **Galería**: fotos y vídeos con subida múltiple y pies de foto.
- **Comidas y recetas**: recetario con ingredientes, preparación y fotos; plan de
  comidas semanal (desayuno / comida / cena × 7 días); enviar los ingredientes de
  una receta a la lista de la compra.
- **Presupuesto y finanzas**: gastos e ingresos por categoría y miembro, límite
  mensual por categoría, balance y gráfica anual de ingresos frente a gastos.
- **Deudas**: familiares y personas externas, tipos (familiar, préstamo, tarjeta
  de crédito, meses sin intereses), abonos parciales y balance por miembro.
- **Salud**: citas médicas, expediente por persona (alergias, condiciones,
  medicación con dosis/pauta/fin, vacunas), signos vitales con gráficas (peso,
  talla, tensión, glucosa, temperatura, pulso, saturación) y estudios guardados
  en Papra con OCR.
- **Casa**: inventario, vehículos (historial de servicios), suscripciones
  (renovaciones), pólizas/garantías y mascotas, con fotos y detalle por
  categoría; tareas de mantenimiento con recurrencia, coste e historial.
- **Despensa**: ubicaciones, cantidades, caducidades y fotos.
- **Contactos**: teléfono/email clicables; en Android, comparte una vCard o un
  texto desde otra app y aterriza en Contactos.
- **Documentos**: integración opcional con [Papra](https://github.com/papra-hq/papra)
  autoalojado (subir, descargar, borrar y búsqueda a texto completo con OCR).
- **Juegos**: colección de juegos de mesa (búsqueda en BoardGameGeek o importar
  CSV), jugadores (familia e invitados), partidas, puntuaciones, hojas de puntos
  (incluye 7 Wonders Duel), estadísticas y ranking de victorias, valor de la
  colección.
- **Mapa**: los miembros comparten su ubicación cuando quieren o cada cierto
  tiempo; vista OpenStreetMap con avatar, nombre del lugar (geocodificación
  inversa) y la hora en que se envió.
- **Familia y ajustes**: gestión de miembros por el admin con interruptor de
  inscripciones, foto de perfil, tema oscuro, notificaciones push, dirección del
  servidor (apps nativas), buscador global (incluye búsqueda en Papra),
  actualizaciones de la app Android y una **tarjeta de estado del servidor** para
  el admin (versión, disco, uso de datos, última copia, Papra, miembros y
  dispositivos push).
- **Móvil resistente**: actualizaciones optimistas en toda la app, cola offline
  para las escrituras (se reenvían al volver la red), aviso de "versión nueva",
  botón atrás de Android, áreas seguras y barra inferior.

## Inicio rápido (Docker Compose)

Requisitos: Docker con el plugin de Compose (Docker Desktop en Windows/macOS,
Docker Engine + compose en Linux / Raspberry Pi).

```bash
git clone https://github.com/l20j45/mi-familia.git
cd mi-familia

cp .env.example .env
# Edita .env y pon SECRET_KEY. Genera una con:
#   python3 -c "import secrets; print(secrets.token_hex(32))"

docker compose up -d --build
```

Abre <http://localhost:9040> (o `http://<ip-del-servidor>:9040` desde cualquier
dispositivo de tu red):

1. Registra la primera cuenta — será el **administrador de la familia**.
2. Añade al resto de la familia en **Familia → Miembros**.
3. El registro está **cerrado por defecto**; el admin puede abrirlo con el
   interruptor de "Inscripciones" en **Familia**.

Los datos (base SQLite `app.db`, fotos y archivos, claves VAPID, modelo de
Whisper descargado) viven en el volumen Docker `backend-data` (`/app/data` en el
contenedor del backend). Haz copia de ese volumen — tienes un script de
referencia en [`scripts/backup-app.sh`](scripts/backup-app.sh).

Para cambiar el puerto publicado, edita `ports:` en `docker-compose.yml`
(por defecto `9040:80`).

### HTTPS

HTTP normal sirve en tu red local, pero **las notificaciones push, el micrófono
(dictado por voz), la geolocalización y la instalación como PWA necesitan
HTTPS** (salvo en `localhost`). Pon un proxy inverso con TLS delante del
contenedor `frontend` (Caddy, Traefik, nginx, Cloudflare Tunnel…). Con Caddy es
solo esto:

```caddyfile
familia.ejemplo.com {
    reverse_proxy localhost:9040
}
```

El nginx del frontend ya proxya `/api/` y los WebSockets (`/api/ws`); solo hace
falta exponer el puerto 9040 (HTTP).

## Configuración

Todo se configura con variables de entorno en el `.env` junto a
`docker-compose.yml` (mira [`.env.example`](.env.example)):

| Variable | Obligatoria | Descripción |
| --- | --- | --- |
| `SECRET_KEY` | Sí | Clave para firmar las sesiones (JWT). Genera una cadena hex aleatoria larga. Si la cambias, se cierran las sesiones abiertas. |
| `PAPRA_URL` | No | URL base de tu instancia de Papra (accesible desde el contenedor del backend), p. ej. `http://papra:1221`. |
| `PAPRA_API_KEY` | No | Clave de API de Papra (menú de la cuenta → API keys). Vive solo en el backend. |
| `PAPRA_ORG_ID` | No | Id de organización de Papra. Por defecto, la primera organización de la clave. |
| `GEOCODE_URL` | No | Endpoint de geocodificación inversa (Nominatim) para poner nombre al sitio en el mapa. Por defecto usa la instancia pública de OpenStreetMap. Vacío = desactivar los nombres de lugar. |
| `BGG_API_TOKEN` | No | Token de aplicación de BoardGameGeek para buscar juegos. Sin él se pueden añadir a mano o importar el CSV de tu colección de BGG. |
| `FIREBASE_SERVICE_ACCOUNT` | No | Ruta (dentro del contenedor) al JSON de cuenta de servicio de Firebase, p. ej. `/app/data/firebase-service-account.json`, para push Android por FCM. |
| `WHISPER_MODEL` | No | Modelo de faster-whisper para dictar (`tiny`, `base`, `small`…). Por defecto `base`; se descarga en `/app/data/whisper` la primera vez que se usa. |
| `LLM_API_KEY` | No | Clave de API de un LLM compatible con OpenAI (OpenAI, OpenRouter, Groq, DeepSeek…). Activa el botón **Rellenar con IA** del botiquín y las recetas sugeridas por IA en Dieta. Vive solo en el backend; el nombre del medicamento o el ingrediente se envía al proveedor. |
| `LLM_BASE_URL` | No | URL base compatible con OpenAI. Por defecto `https://api.openai.com/v1`. |
| `LLM_MODEL` | No | Modelo usado en la búsqueda con LLM. Por defecto `gpt-4o-mini`. |
| `LLM_REASONING` | No | Opcional: `off` desactiva el razonamiento (recomendado con modelos `:free` de OpenRouter como Nemotron), o `minimal`/`low`/`medium`/`high`. |
| `LLM_FALLBACK_MODELS` | No | Modelos alternativos separados por coma si el principal falla (por ejemplo 429 o 404). |
| `LLM_DAILY_LIMIT` | No | Tope de peticiones de IA por día para no agotar la cuota gratuita. Por defecto 45; 0 = sin límite. |
| `BACKUPS_DIR` | No | Carpeta del host montada en lectura en `/backups` (por defecto `./backups`). La tarjeta de administración de Ajustes muestra la copia más reciente que encuentre ahí. |

Nunca subas `.env`, `backend/data/` ni ninguna clave. En desarrollo local
también puedes crear `backend/.env` y arrancar uvicorn con `--env-file .env`.

### Integraciones opcionales

**Papra (documentos).** Mi Familia proxya todas las operaciones de documentos a
través del backend con `PAPRA_URL` + `PAPRA_API_KEY`. Lo que se sube desde la
app se etiqueta con `family` (más una etiqueta extra opcional), y todo listado o
búsqueda devuelve solo documentos con la etiqueta `family`; lo que subas directo
en Papra sin esa etiqueta queda invisible para la app. Si Papra no está
configurado, la sección **Documentos** aparece desconectada y el resto funciona
igual. En la carpeta de ingesta de Papra conviene etiquetar automáticamente con
`family` para que la app también los vea.

**Notificaciones push.** Web Push (PWA / navegador) funciona sin configurar nada
por HTTPS: las claves VAPID se generan solas en `/app/data/vapid.json`. En la app
Android nativa se puede usar la conexión en primer plano al servidor (sin
servicios extra) o Firebase Cloud Messaging (coloca `google-services.json` en
`frontend/android/app/` al compilar y el JSON de cuenta de servicio en el
volumen del backend, con `FIREBASE_SERVICE_ACCOUNT` apuntando a él).

**BoardGameGeek.** La API XML exige un token de aplicación desde
<https://boardgamegeek.com/applications>. Sin token la app avisa y puedes añadir
juegos a mano o importar el CSV de tu colección de BGG.

**Nombres de lugar en el mapa.** El backend pregunta a OpenStreetMap Nominatim
por un nombre corto (calle y número, barrio, ciudad) al recibir una ubicación,
con caché en memoria. El mapa, las fotos y la hora funcionan aunque no haya
internet (solo las teselas del mapa lo necesitan); si la geocodificación falla,
el nombre del lugar queda vacío.

## Apps

### PWA (Android, iOS, navegador de escritorio)

Abre tu instancia en Chrome/Edge y elige **Instalar app** / **Añadir a pantalla
de inicio**. En Android la PWA es Share Target: si compartes un contacto (vCard)
o un texto desde otra app, se abre Mi Familia y lo importa en Contactos.

### App Android (Capacitor)

Cada [release](https://github.com/l20j45/mi-familia/releases) incluye una APK ya
compilada (`MiFamilia-<versión>-android.apk`) que empaqueta la web y pide la
dirección de tu servidor al abrirse por primera vez (se cambia luego en
Ajustes → Servidor). Se distribuye fuera de Google Play, así que permite instalar
apps de orígenes desconocidos cuando Android lo pregunte. Si una instalación
anterior estaba firmada con otra clave, desinstálala primero; tus datos viven en
tu servidor.

Para compilar tu propia APK release desde el código:

```bash
cd frontend
pnpm install
pnpm android:sync     # compila la web + sincroniza el proyecto Capacitor
pnpm android:debug    # APK debug → android/app/build/outputs/apk/debug/app-debug.apk
# o, para una release firmada:
pnpm android:release  # APK release → android/app/build/outputs/apk/release/
```

Requisitos: JDK 21 y Android SDK (define `ANDROID_HOME` / `JAVA_HOME`). La firma
de la release lee un `frontend/android/keystore.properties` opcional (ignorado
por git) con `storeFile`, `storePassword`, `keyAlias` y `keyPassword`; sin él la
APK release sale sin firmar — usa la APK debug o configura tu propio keystore.

**Actualizaciones propias**: la app pregunta a tu servidor en
`GET /api/app/version` y puede descargar la nueva APK desde `GET /api/app/apk`.
Si compilas una APK release, publícala en tu servidor con
`scripts/publish-android.sh` (copia la APK y `app-version.json` a los
contenedores; adapta el host a tu despliegue).

### App de escritorio (Tauri 2, sin Electron)

- **Windows**: descarga el instalador de Windows (`MiFamilia-<versión>-x64-setup.exe`)
  en [Releases](https://github.com/l20j45/mi-familia/releases). Necesita WebView2
  (viene en Windows 11 y Windows 10 actualizado). El instalador no está firmado,
  así que SmartScreen puede avisar ("Más información → Ejecutar de todas formas").
- **macOS (Apple Silicon)**: descarga el instalador DMG
  (`MiFamilia-<versión>-macos-arm64.dmg`) en Releases. Está firmado ad hoc: si
  macOS avisa, clic derecho sobre la app → Abrir y arrástrala a Aplicaciones.
- **macOS (Intel) / Linux**: compila desde el código con Rust y las herramientas
  de la plataforma:

```bash
cd frontend
pnpm install
pnpm desktop:build      # macOS: .app + .dmg; Linux: deb/AppImage/rpm; Windows: msi+nsis
pnpm desktop:build:win  # solo instalador NSIS de Windows (x64)
```

Igual que la app Android, pide la dirección del servidor al abrirse y puedes
cambiarla después en Ajustes → Servidor. **Ajustes → Inicio automático** tiene
un interruptor para abrir Mi Familia al iniciar sesión; el ejecutable se llama
`MiFamilia.exe`, fácil de reconocer en el Administrador de tareas y en la
pestaña Inicio.

**Actualizaciones automáticas (Windows y macOS)**: desde la versión 1.7.13
(Windows) y 1.7.18 (macOS Apple Silicon) la app de escritorio incluye el
actualizador de Tauri. En **Ajustes → Actualizaciones** puedes buscar la nueva
versión, descargarla desde la release de GitHub, verificar su firma e
instalarla sin buscar el instalador. Las versiones anteriores no traían
actualizador, así que necesitan instalar el instalador nuevo una vez a mano.
En macOS, ten la app en `/Applications` para que el actualizador pueda
reemplazarla. Cada release publica `MiFamilia-<versión>-x64-setup.exe` (Windows),
`MiFamilia-<versión>-macos-arm64.dmg`,
`MiFamilia-<versión>-macos-arm64.app.tar.gz` con su `.sig`, `latest.json` para
Windows y `latest-macos.json` para macOS (`darwin-aarch64`). El instalador de
Windows y su manifiesto salen de `.github/workflows/desktop-release.yml`; la
compilación de macOS la hace `scripts/release.sh` al ejecutarse en macOS. Para firmar hace
falta el secreto de repositorio `TAURI_SIGNING_PRIVATE_KEY` (y
`TAURI_SIGNING_PRIVATE_KEY_PASSWORD` si tiene contraseña), con una clave
generada con `pnpm tauri signer generate -w ~/.tauri/mi-familia.key`; la clave
pública está en `frontend/src-tauri/tauri.conf.json`. **Guarda la clave privada
en un lugar seguro**: si se pierde, las instalaciones existentes no podrán
actualizarse automáticamente y habrá que reinstalar a mano.

## Desarrollo

Dos terminales (o doble clic en `dev.bat` en Windows, que prepara el entorno y
arranca ambos; `stop.bat` los para):

```bash
# Backend — http://localhost:8000
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
# opcional: crea backend/.env y añade --env-file .env para Papra/SECRET_KEY
# (en desarrollo la clave se genera sola en backend/data/secret.key)

# Frontend — http://localhost:5173 (proxya /api y WebSockets al :8000)
cd frontend
pnpm install
pnpm dev
```

Antes de enviar un cambio, pasa las comprobaciones (tienen que estar en verde):

```bash
cd frontend && pnpm check && pnpm build
cd backend && .venv/Scripts/python -m pytest tests -q   # Windows
cd backend && python -m pytest tests -q                 # Linux / macOS
```

La batería de pruebas del backend usa una base temporal y no necesita Papra,
Firebase ni internet.

## Estructura del proyecto

```text
backend/
  app/
    main.py          # app FastAPI, routers, /api/files y /api/media
    models.py        # tablas SQLModel (una tabla principal por módulo)
    database.py      # engine + create_all + _migrate() ligero
    security.py      # JWT + hash de contraseñas (SECRET_KEY: env > data/secret.key)
    deps.py, ws.py   # dependencias de sesión + gestor de WebSockets
    routers/         # auth, events, lists, chat, gallery, budget, finance,
                     # debts, documents, papra, contacts, pantry, medical,
                     # home, plan, recipes, calendar, maintenance, push,
                     # search, settings, activity, games, schedule, map…
    tests/           # pruebas de API con pytest
  smoke_test_*.py    # scripts de humo contra un backend vivo

frontend/
  src/
    App.svelte        # shell: login, menú lateral (grupos/submenús), WS, avisos
    lib/              # api (fetch con JWT), realtime (WS compartido), optimistic,
                      # outbox (cola offline), assistant, voice, overlay…
    components/       # una vista por pestaña + modales *_Modal.svelte
  public/             # manifest.json (PWA + share_target), sw.js
  android/            # proyecto Android (Capacitor)
  src-tauri/          # proyecto de escritorio (Tauri 2)
  scripts/            # helpers de prueba (parser del asistente)

scripts/              # deploy-pi.ps1, publish-android.sh, backup-app.sh
docker-compose.yml    # backend + frontend (nginx) en el puerto 9040
.env.example          # plantilla de variables de entorno
```

Convenciones de UI: runes de Svelte 5, actualizaciones optimistas (cambia la
interfaz antes del `await`, reconcilia al responder, haz rollback y muestra el
error si rechazan), todos los cambios visibles se difunden por WebSocket
(`<modulo>.<accion>`) y los textos en español. Tienes la guía completa en
[`AGENTS.md`](AGENTS.md).

## Roadmap / ideas

- Reportes mensuales en PDF.
- Recordatorios push de vencimientos del hogar (garantías, suscripciones, mantenimiento).
- Modo kiosco por tablet.
- Modo invitado de solo lectura.
- Interfaz en inglés (i18n) — hoy la UI solo está en español.

## Contribuir

Las issues y pull requests son bienvenidas, en inglés o español. Antes de abrir
una PR pasa las comprobaciones de arriba y mantén los cambios centrados; una
captura o una descripción breve del cambio de UX ayuda mucho. Al contribuir
aceptas que tus cambios se publican bajo la licencia MIT.

## Licencia

[MIT](LICENSE) © 2026 l20j45
