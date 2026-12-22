# Mi Familia

**English** | [Español](README.es.md)

A self-hosted family organizer in the spirit of FamilyWall, made to run on your
own server (a Raspberry Pi is plenty): shared calendar and weekly schedule,
lists, chat, photo gallery, meal planning and recipes, budget and debts, health
records, home inventory and maintenance, pantry, contacts, documents, board
games and a live family map — all in one app, with no third-party cloud.

- **Mobile-first PWA** (Android install, Share Target, push notifications, offline queue).
- **Android app** (Capacitor) and **desktop app** (Tauri 2, Windows installer in Releases).
  Both ask for your server address on first launch, so the same build works with any instance.
- **Backend**: FastAPI + SQLModel + SQLite + WebSockets.
- **Frontend**: Svelte 5 + Vite.
- **Deploy**: Docker Compose (nginx + uvicorn).

> The interface is in Spanish. Code and docs are bilingual (English / Español).

## Features

- **Dashboard ("Muro")**: family activity feed with type filters and text search
  (accent-insensitive, also matches comments), configurable widgets, quick
  posts with photos, push notification to the author when someone comments on
  their post, and a Spanish voice/text assistant that understands
  expenses, list items, tasks, events (with natural dates and recurrence),
  medical appointments, medical records, debts and pantry items.
- **Calendar**: shared events with per-member colours, recurrences, birthdays,
  and a weekly **schedule** with A/B weeks.
- **Lists**: custom categories (shopping, tasks…), manual order, search,
  "turn rotation" assignment between members, convert an item into a task or
  calendar reminder, undo deletes instead of confirmations, "clear done",
  push notification when someone adds to a shopping list, and a reminder when a
  shopping list has been idle for 5 days.
- **Chat**: family chat and private one-to-one threads, real time over WebSockets.
- **Gallery**: photos and videos with multiple upload and captions.
- **Meals & recipes**: recipe book with ingredients, steps and photos; weekly
  meal plan (breakfast / lunch / dinner × 7 days); send recipe ingredients to a
  shopping list.
- **Budget & finance**: expenses and income by category and member, monthly
  limits per category, balance and annual income vs. expense chart.
- **Debts**: family and external people, types (family, loan, credit card,
  installments), partial payments and per-member balance.
- **Health**: medical appointments, per-person record (allergies, conditions,
  medication with dose/schedule/end date, vaccines), vitals with charts
  (weight, height, blood pressure, glucose, temperature, pulse, oxygen) and
  scanned studies stored in Papra with OCR.
- **Home**: inventory, vehicles (service history), subscriptions (renewals),
  warranties/policies and pets, with photos and per-category detail; maintenance
  tasks with recurrence, cost and history.
- **Pantry**: locations, quantities, expiry dates and photos.
- **Contacts**: clickable phone/email; on Android, share a vCard or text from
  any app and it lands in Contacts.
- **Documents**: optional self-hosted [Papra](https://github.com/papra-hq/papra)
  integration (upload, download, delete, full-text search with OCR).
- **Games**: board game collection (BoardGameGeek search or CSV import),
  players (family + guests), sessions, scores, scoring sheets (7 Wonders Duel
  included), stats and winner ranking, collection value.
- **Map**: members share their location on demand or periodically; OpenStreetMap
  view with avatar, place name (reverse geocoding) and the time it was sent.
- **Family & settings**: admin-managed members and registration switch, profile
  photo, dark theme, push notifications, server address (native apps), global
  search (including Papra full-text search), Android app updates and an admin
  **server status card** (version, disk, data usage, last backup, Papra, members
  and push devices).
- **Resilient mobile UX**: optimistic updates everywhere, offline queue for
  writes (replayed when back online), "new version available" banner, Android
  back button handling, safe areas and bottom navigation.

## Quick start (Docker Compose)

Requirements: Docker with the Compose plugin (Docker Desktop on Windows/macOS,
Docker Engine + compose on Linux / Raspberry Pi).

```bash
git clone https://github.com/l20j45/mi-familia.git
cd mi-familia

cp .env.example .env
# Edit .env and set SECRET_KEY. Generate one with:
#   python3 -c "import secrets; print(secrets.token_hex(32))"

docker compose up -d --build
```

Open <http://localhost:9040> (or `http://<server-ip>:9040` from any device on
your network):

1. Register the first account — it becomes the **family admin**.
2. Add the rest of the family in **Familia → Miembros**.
3. Registration is **closed by default**; the admin can open it with the
   "Inscripciones" toggle in **Familia**.

Data (SQLite database `app.db`, media files, VAPID keys, downloaded Whisper
model) lives in the Docker volume `backend-data` (`/app/data` in the backend
container). Back up that volume — a reference script is in
[`scripts/backup-app.sh`](scripts/backup-app.sh).

To change the exposed port, edit `ports:` in `docker-compose.yml`
(default `9040:80`).

### HTTPS

Plain HTTP is fine on your LAN, but **push notifications, microphone (voice
dictation), geolocation and PWA installation require HTTPS** (except on
`localhost`). Put a reverse proxy with TLS in front of the `frontend` container
(Caddy, Traefik, nginx, Cloudflare Tunnel…). With Caddy it is just:

```caddyfile
familia.example.com {
    reverse_proxy localhost:9040
}
```

WebSockets (`/api/ws`) and the `/api/` prefix are proxied by the frontend nginx
container; only port 9040 (HTTP) needs to be exposed.

## Configuration

All configuration is done through environment variables in `.env` next to
`docker-compose.yml` (see [`.env.example`](.env.example)):

| Variable | Required | Description |
| --- | --- | --- |
| `SECRET_KEY` | Yes | Secret used to sign login tokens (JWT). Generate a long random hex string. Changing it invalidates open sessions. |
| `PAPRA_URL` | No | Base URL of your Papra instance (reachable from the backend container), e.g. `http://papra:1221`. |
| `PAPRA_API_KEY` | No | Papra API key (Papra → account menu → API keys). Lives only in the backend. |
| `PAPRA_ORG_ID` | No | Papra organization id. Defaults to the first organization of the API key. |
| `GEOCODE_URL` | No | Nominatim reverse-geocoding endpoint for placing names on the map. Defaults to OpenStreetMap's public instance. Set it to an empty value to disable place names. |
| `BGG_API_TOKEN` | No | BoardGameGeek application token for game search. Without it, games can be added manually or imported from a BGG CSV export. |
| `FIREBASE_SERVICE_ACCOUNT` | No | Path (inside the container) to a Firebase service-account JSON, e.g. `/app/data/firebase-service-account.json`, for Android push via FCM. |
| `WHISPER_MODEL` | No | faster-whisper model for voice dictation (`tiny`, `base`, `small`…). Default `base`; downloaded lazily to `/app/data/whisper` on first use. |
| `LLM_API_KEY` | No | API key for an OpenAI-compatible LLM (OpenAI, OpenRouter, Groq, DeepSeek…). Enables the **Rellenar con IA** button in the first-aid kit and AI recipe suggestions in Diet. Key lives only in the backend; the medicine name or ingredient is sent to the provider. |
| `LLM_BASE_URL` | No | OpenAI-compatible base URL. Default `https://api.openai.com/v1`. |
| `LLM_MODEL` | No | Model name for the LLM lookup. Default `gpt-4o-mini`. |
| `LLM_REASONING` | No | Optional: `off` disables reasoning (recommended with OpenRouter `:free` models such as Nemotron), or `minimal`/`low`/`medium`/`high`. |
| `LLM_FALLBACK_MODELS` | No | Comma-separated alternative models tried if the main one fails (e.g. 429 or 404). |
| `LLM_DAILY_LIMIT` | No | Daily AI request cap to avoid exhausting the free quota. Default 45; 0 = unlimited. |
| `BACKUPS_DIR` | No | Host folder mounted read-only at `/backups` (default `./backups`). The admin card in Ajustes shows the newest backup file found there. |

Never commit `.env`, `backend/data/` or any key. For local backend development
you can also create `backend/.env` and start uvicorn with `--env-file .env`.

### Optional integrations

**Papra (documents).** Mi Familia proxies all document operations through the
backend using `PAPRA_URL` + `PAPRA_API_KEY`. Uploads from the app are tagged
`family` (plus an optional extra tag), and every list/search only returns
documents tagged `family`; documents uploaded directly in Papra without that
tag stay invisible to the app. If Papra is not configured, the **Documentos**
section simply shows as disconnected and everything else works. For Papra's
ingestion folder, tag incoming files with `family` (e.g. with an automatic
tagging rule) so the app can see them.

**Push notifications.** Web Push (PWA / browser) works out of the box over
HTTPS: VAPID keys are generated automatically in `/app/data/vapid.json`. In the
native Android app, notifications can use either the in-app foreground
connection to your server (no extra services) or Firebase Cloud Messaging
(place `google-services.json` in `frontend/android/app/` at build time and the
service-account JSON in the backend data volume, then set
`FIREBASE_SERVICE_ACCOUNT`).

**BoardGameGeek.** The XML API requires an application token from
<https://boardgamegeek.com/applications>. Without a token the app warns you and
you can add games by hand or import your collection's CSV export from BGG.

**Map place names.** The backend asks OpenStreetMap Nominatim for a short place
name (road + number, district, city) when a location is shared, with an
in-memory cache. The map, photos and timestamps work even without internet
(only the map tiles need it); place names are blank if geocoding fails.

## Apps

### PWA (Android, iOS, desktop browsers)

Open your instance in Chrome/Edge and choose **Install app** / **Add to Home
screen**. On Android the PWA is a Share Target: sharing a contact (vCard) or
text from another app opens Mi Familia and imports it into Contacts.

### Android app (Capacitor)

Every [release](https://github.com/l20j45/mi-familia/releases) includes a
prebuilt APK (`MiFamilia-<version>-android.apk`) that bundles the web app and
asks for your server address on first launch (changeable later in
Ajustes → Servidor). It is distributed outside Google Play, so allow installing
apps from unknown sources when Android prompts you. If an older install was
signed with a different key, uninstall it first; your data lives on your server.

To build your own release APK from source:

```bash
cd frontend
pnpm install
pnpm android:sync     # build web + sync Capacitor project
pnpm android:debug    # debug APK → android/app/build/outputs/apk/debug/app-debug.apk
# or, for a signed release:
pnpm android:release  # release APK → android/app/build/outputs/apk/release/
```

Requirements: JDK 21 and the Android SDK (set `ANDROID_HOME` / `JAVA_HOME`).
Release signing reads an optional `frontend/android/keystore.properties`
(ignored by git) with `storeFile`, `storePassword`, `keyAlias` and
`keyPassword`; without it the release APK is unsigned — use the debug APK or
configure your own keystore.

**Self-hosted app updates**: the app asks your server at
`GET /api/app/version` and can download the new APK from `GET /api/app/apk`.
If you build a release APK, publish it to your server with
`scripts/publish-android.sh` (it copies the APK and `app-version.json` into the
running containers; adapt the host to your deployment).

### Desktop app (Tauri 2, no Electron)

- **Windows**: download the Windows installer (`MiFamilia-<version>-x64-setup.exe`)
  from [Releases](https://github.com/l20j45/mi-familia/releases). It needs WebView2
  (preinstalled on Windows 11 and updated Windows 10). The installer is not
  code-signed, so SmartScreen may warn ("More info → Run anyway").
- **macOS (Apple Silicon)**: download the DMG installer
  (`MiFamilia-<version>-macos-arm64.dmg`) from Releases. It is signed ad hoc: if
  macOS warns, right-click the app → Open and drag it to Applications.
- **macOS (Intel) / Linux**: build from source with Rust and the platform toolchain:

```bash
cd frontend
pnpm install
pnpm desktop:build      # macOS: .app + .dmg; Linux: deb/AppImage/rpm; Windows: msi+nsis
pnpm desktop:build:win  # Windows NSIS installer (x64) only
```

Like the Android app, it asks for the server address on first launch and you
can change it later in Ajustes → Servidor. **Ajustes → Inicio automático** has a
toggle to open Mi Familia when you sign in; the executable is named
`MiFamilia.exe` so it is easy to spot in Task Manager and the Startup tab.

**Automatic updates (Windows and macOS)**: from version 1.7.13 (Windows) and
1.7.18 (macOS Apple Silicon) the desktop app includes the Tauri updater. In
**Ajustes → Actualizaciones** you can check for a new version, download it
from the GitHub release, verify its signature and install it without fetching
the installer manually. Older versions did not include the updater, so they
need the new installer installed once by hand. On macOS, keep the app in
`/Applications` so the updater can replace it. Every release publishes
`MiFamilia-<version>-x64-setup.exe` (Windows), `MiFamilia-<version>-macos-arm64.dmg`,
`MiFamilia-<version>-macos-arm64.app.tar.gz` with its `.sig`, `latest.json`
for Windows and `latest-macos.json` for macOS (`darwin-aarch64`). The Windows
asset and manifest come from `.github/workflows/desktop-release.yml`; the
macOS build is produced by `scripts/release.sh` when run on macOS. Signing requires the
repository secret `TAURI_SIGNING_PRIVATE_KEY` (and
`TAURI_SIGNING_PRIVATE_KEY_PASSWORD` if it has a password), generated with
`pnpm tauri signer generate -w ~/.tauri/mi-familia.key`; the public key lives
in `frontend/src-tauri/tauri.conf.json`. **Keep the private key safe**: if it
is lost, existing installs cannot auto-update and must be reinstalled manually.

## Development

Two terminals (or double-click `dev.bat` on Windows, which sets everything up
and starts both; `stop.bat` stops them):

```bash
# Backend — http://localhost:8000
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
# optional: create backend/.env and add --env-file .env for Papra/SECRET_KEY
# (in development a secret is generated automatically at backend/data/secret.key)

# Frontend — http://localhost:5173 (proxies /api and WebSockets to :8000)
cd frontend
pnpm install
pnpm dev
```

Before sending a change, run the checks (they must be green):

```bash
cd frontend && pnpm check && pnpm build
cd backend && .venv/Scripts/python -m pytest tests -q   # Windows
cd backend && python -m pytest tests -q                 # Linux / macOS
```

The backend test suite uses a temporary database and does not need Papra,
Firebase or network access.

## Project structure

```text
backend/
  app/
    main.py          # FastAPI app, routers, /api/files and /api/media
    models.py        # SQLModel tables (one main table per module)
    database.py      # engine + create_all + lightweight _migrate()
    security.py      # JWT + password hashing (SECRET_KEY: env > data/secret.key)
    deps.py, ws.py   # session dependencies + WebSocket manager
    routers/         # auth, events, lists, chat, gallery, budget, finance,
                     # debts, documents, papra, contacts, pantry, medical,
                     # home, plan, recipes, calendar, maintenance, push,
                     # search, settings, activity, games, schedule, map…
    tests/           # pytest API tests
  smoke_test_*.py    # smoke scripts against a running backend

frontend/
  src/
    App.svelte        # shell: login, sidebar (groups/submenus), WS, notices
    lib/              # api (JWT fetch), realtime (shared WS), optimistic,
                      # outbox (offline queue), assistant, voice, overlay…
    components/       # one view per tab + *_Modal.svelte dialogs
  public/             # manifest.json (PWA + share_target), sw.js
  android/            # Capacitor Android project
  src-tauri/          # Tauri 2 desktop project
  scripts/            # small test helpers (assistant parser)

scripts/              # deploy-pi.ps1, publish-android.sh, backup-app.sh
docker-compose.yml    # backend + frontend (nginx) on port 9040
.env.example          # environment template
```

UI conventions: Svelte 5 runes, optimistic updates (change the UI before the
`await`, reconcile on response, roll back and show an error if rejected), all
visible changes broadcast over WebSockets (`<module>.<action>`), Spanish copy.
See [`AGENTS.md`](AGENTS.md) for the full contributor/agent guide (in Spanish).

## Roadmap / ideas

- Monthly PDF reports.
- Push reminders for home due dates (warranties, subscriptions, maintenance).
- Per-tablet kiosk mode.
- Read-only guest mode.
- English interface (i18n) — today the UI is Spanish-only.

## Contributing

Issues and pull requests are welcome, in English or Spanish. Please run the
checks above before opening a PR and keep changes focused; screenshots or a
short description of the UX change help a lot. By contributing you agree that
your changes are released under the MIT license.

## License

[MIT](LICENSE) © 2026 l20j45
