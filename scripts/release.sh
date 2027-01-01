#!/usr/bin/env bash
# Publica una nueva versión de Mi Familia en un solo paso:
#   1) sube la versión en todos los archivos (Android, Tauri, backend)
#   2) ejecuta pruebas y compilación del frontend
#   3) compila la APK release de Android y (en macOS) la app + DMG de escritorio
#   4) hace commit, push y tag
#   5) despliega en la Raspberry Pi y publica la APK en su servidor
#   6) crea la release de GitHub con APK, DMG de macOS, actualizador y latest-macos.json
#
# Uso:
#   scripts/release.sh [version] ["Notas de la versión"]
#
# Requiere el árbol de git limpio, gh autenticado y acceso ssh/scp a la Pi.
# Variables opcionales:
#   PI_HOST / RELEASE_HOST   (por defecto l20j45@192.168.50.149)
#   PI_PORT                  (por defecto 22; p. ej. 30644 si se usa un proxy SSH)
#   RELEASE_DEST             (por defecto /home/l20j45/mi-familia)
#   RUN_E2E=1                ejecuta también las pruebas Playwright
#   SKIP_DEPLOY=1            omite el despliegue en la Raspberry
#   SKIP_GITHUB=1            omite la release de GitHub
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

HOST="${RELEASE_HOST:-${PI_HOST:-l20j45@192.168.50.149}}"
DEST="${RELEASE_DEST:-/home/l20j45/mi-familia}"
PORT="${PI_PORT:-22}"
REPO_URL="$(git remote get-url origin)"
REPO_PATH="$(printf '%s' "$REPO_URL" | sed -E 's#^https://github.com/##; s#^git@github.com:##; s#\.git$##')"
[ -n "$REPO_PATH" ] || REPO_PATH="l20j45/mi-familia"

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
fi

if [ -n "$(git status --porcelain)" ]; then
  echo "Hay cambios sin commitear. Haz commit antes de publicar una versión." >&2
  git status --short >&2
  exit 1
fi

CURRENT="$(sed -n 's/^APP_VERSION = "\([^"]*\)"/\1/p' backend/app/routers/admin.py | head -1)"
VERSION="${1:-}"
if [ -z "$VERSION" ]; then
  IFS=. read -r MA MI PA <<< "$CURRENT"
  VERSION="$MA.$MI.$((PA + 1))"
fi
if ! [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Versión inválida: '$VERSION' (formato X.Y.Z)" >&2
  exit 1
fi
NOTES="${2:-Mejoras de la app.}"

CODE_CUR="$(sed -n 's/^[[:space:]]*versionCode[[:space:]]*\([0-9][0-9]*\).*/\1/p' frontend/android/app/build.gradle | head -1)"
NEW_CODE=$((CODE_CUR + 1))

echo "== Versión $CURRENT -> $VERSION (versionCode $NEW_CODE) =="
VERSION="$VERSION" NEW_CODE="$NEW_CODE" NOTES="$NOTES" python3 - <<'PY'
import os, re, json
from pathlib import Path

version = os.environ["VERSION"]
code = os.environ["NEW_CODE"]
notes = os.environ.get("NOTES", "")

def rep(path, pattern, replacement, count=1):
    p = Path(path); s = p.read_text()
    s2, n = re.subn(pattern, replacement, s, count=count, flags=re.M)
    assert n >= 1, f"No se encontró el patrón en {path}: {pattern}"
    p.write_text(s2)

rep("backend/app/routers/admin.py", r'^APP_VERSION = "[^"]*"', f'APP_VERSION = "{version}"')
rep("frontend/android/app/build.gradle", r'versionCode \d+', f'versionCode {code}')
rep("frontend/android/app/build.gradle", r'versionName "[^"]*"', f'versionName "{version}"')
p = Path("frontend/package.json"); d = json.loads(p.read_text()); d["version"] = version
p.write_text(json.dumps(d, indent=2) + "\n")
p = Path("frontend/src-tauri/tauri.conf.json"); d = json.loads(p.read_text()); d["version"] = version
p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n")
rep("frontend/src-tauri/Cargo.toml", r'^version = "[^"]*"', f'version = "{version}"')
rep("frontend/src-tauri/Cargo.lock", r'(name = "app"\nversion = )"[^"]*"', rf'\1"{version}"')

# Registro de cambios visible en la app (Novedades / aviso de versión nueva).
changelog_path = Path("frontend/src/lib/changelog.json")
if changelog_path.exists():
    entries = json.loads(changelog_path.read_text())
    if not any(e.get("version") == version for e in entries):
        changes = []
        for line in notes.replace("\r\n", "\n").split("\n"):
            line = line.strip()
            m = re.match(r"^(?:[-*•]|\d+[.)])\s+(.+)$", line)
            if m:
                changes.append(m.group(1).strip())
        if not changes:
            changes = [line.strip() for line in notes.splitlines() if line.strip()]
        from datetime import date
        entries.insert(0, {
            "version": version,
            "date": date.today().isoformat(),
            "changes": changes or ["Mejoras y correcciones."],
        })
        changelog_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n")
PY

echo "== Pruebas y comprobaciones =="
PYBIN="$ROOT/backend/.venv/bin/python"
[ -x "$PYBIN" ] || PYBIN="python3"
( cd backend && "$PYBIN" -m pytest tests -q )
( cd frontend && pnpm check && pnpm build && pnpm test:assistant )
if [ "${RUN_E2E:-0}" = "1" ]; then
  ( cd frontend && pnpm test:e2e )
fi

echo "== APK release =="
if [ -z "${JAVA_HOME:-}" ] && [ -d /opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home ]; then
  export JAVA_HOME=/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home
fi
if [ -z "${ANDROID_HOME:-}" ] && [ -d "$HOME/Library/Android/sdk" ]; then
  export ANDROID_HOME="$HOME/Library/Android/sdk"
fi
( cd frontend && pnpm android:release )
APK="$ROOT/frontend/android/app/build/outputs/apk/release/app-release.apk"
[ -f "$APK" ] || { echo "No se generó la APK: $APK" >&2; exit 1; }
SHA="$(shasum -a 256 "$APK" | awk '{print $1}')"
echo "SHA-256: $SHA"

MAC_STAGE=""
MAC_DMG_NAME=""
MAC_UPD_NAME=""
MAC_ROW=""
if [ "$(uname -s)" = "Darwin" ]; then
  echo "== App de escritorio macOS =="
  if [ -z "${TAURI_SIGNING_PRIVATE_KEY:-}" ] && [ -f "$HOME/.tauri/mi-familia.key" ]; then
    export TAURI_SIGNING_PRIVATE_KEY="$HOME/.tauri/mi-familia.key"
  fi
  if [ -z "${TAURI_SIGNING_PRIVATE_KEY:-}" ]; then
    echo "Aviso: sin TAURI_SIGNING_PRIVATE_KEY; se omite la app de macOS." >&2
  else
    ( cd frontend && pnpm tauri build --bundles app )
    ARCH="$(uname -m)"
    if [ "$ARCH" = "arm64" ]; then
      MAC_ARCH="arm64"
      MAC_PLATFORM="darwin-aarch64"
    else
      MAC_ARCH="x64"
      MAC_PLATFORM="darwin-x86_64"
    fi
    # DMG propio sin montar el volumen: bundle_dmg.sh (Tauri) falla al desmontar
    # con hdiutil en las versiones recientes de macOS.
    APP_SRC="frontend/src-tauri/target/release/bundle/macos/Mi Familia.app"
    DMG_SRC="frontend/src-tauri/target/release/bundle/dmg/MiFamilia-$VERSION-$MAC_ARCH.dmg"
    if [ -d "$APP_SRC" ]; then
      DMG_TMP="$(mktemp -d /private/tmp/mifamilia-dmg-XXXXXX)"
      DMG_STAGE="$DMG_TMP/root"
      mkdir "$DMG_STAGE"
      cp -R "$APP_SRC" "$DMG_STAGE/Mi Familia.app"
      ln -s /Applications "$DMG_STAGE/Applications"
      rm -f "$DMG_SRC"
      hdiutil makehybrid -quiet -hfs -hfs-volume-name "Mi Familia" -o "$DMG_TMP/raw.dmg" "$DMG_STAGE"
      hdiutil convert "$DMG_TMP/raw.dmg" -format UDZO -o "$DMG_SRC" >/dev/null 2>&1
      rm -rf "$DMG_TMP"
    else
      DMG_SRC=""
    fi
    UPD_SRC="frontend/src-tauri/target/release/bundle/macos/Mi Familia.app.tar.gz"
    SIG_SRC="$UPD_SRC.sig"
    if [ -n "$DMG_SRC" ] && [ -f "$DMG_SRC" ] && [ -f "$UPD_SRC" ] && [ -f "$SIG_SRC" ]; then
      MAC_STAGE="$(mktemp -d "${TMPDIR:-/tmp}/mifamilia-mac-XXXXXX")"
      MAC_DMG_NAME="MiFamilia-$VERSION-macos-$MAC_ARCH.dmg"
      MAC_UPD_NAME="MiFamilia-$VERSION-macos-$MAC_ARCH.app.tar.gz"
      cp "$DMG_SRC" "$MAC_STAGE/$MAC_DMG_NAME"
      cp "$UPD_SRC" "$MAC_STAGE/$MAC_UPD_NAME"
      cp "$SIG_SRC" "$MAC_STAGE/$MAC_UPD_NAME.sig"
      python3 scripts/make-latest-json.py \
        --version "$VERSION" \
        --platform "$MAC_PLATFORM" \
        --signature-file "$MAC_STAGE/$MAC_UPD_NAME.sig" \
        --url "https://github.com/${REPO_PATH}/releases/download/v$VERSION/$MAC_UPD_NAME" \
        --notes "$NOTES" \
        --out "$MAC_STAGE/latest-macos.json"
      MAC_SHA="$(shasum -a 256 "$MAC_STAGE/$MAC_DMG_NAME" | awk '{print $1}')"
      MAC_ROW="| macOS ($MAC_ARCH) | \`$MAC_DMG_NAME\` (SHA-256 \`$MAC_SHA\`) | Instalador DMG con actualización automática. Firmado ad hoc: clic derecho → Abrir si macOS avisa. |"
    else
      echo "Aviso: no se encontraron los artefactos de macOS (DMG / app.tar.gz / firma)." >&2
    fi
  fi
fi

echo "== Commit, push y tag =="
git add -A
git commit -m "Publicar versión $VERSION"
git tag "v$VERSION"
GH_TOKEN="$(gh auth token 2>/dev/null || true)"
if [ -n "$GH_TOKEN" ] && [ -n "$REPO_PATH" ]; then
  # Evita que el credential helper del sistema (osxkeychain) se quede esperando.
  GIT_TERMINAL_PROMPT=0 git -c credential.helper= push "https://x-access-token:${GH_TOKEN}@github.com/${REPO_PATH}.git" main "v$VERSION"
else
  GIT_TERMINAL_PROMPT=0 git push origin main
  GIT_TERMINAL_PROMPT=0 git push origin "v$VERSION"
fi

if [ "${SKIP_DEPLOY:-0}" != "1" ]; then
  echo "== Despliegue en $HOST =="
  TGZ="$(mktemp "${TMPDIR:-/tmp}/mi-familia-release.XXXXXX.tgz")"
  trap 'rm -f "$TGZ"' EXIT
  COPYFILE_DISABLE=1 tar --no-xattrs -czf "$TGZ" \
    --exclude='./.git' \
    --exclude='./frontend/node_modules' \
    --exclude='./frontend/dist' \
    --exclude='./frontend/android' \
    --exclude='./frontend/src-tauri/target' \
    --exclude='./frontend/test-results' \
    --exclude='./frontend/playwright-report' \
    --exclude='./backend/.venv' \
    --exclude='./backend/data' \
    --exclude='./.unslop-anything' \
    --exclude='./dev-log.txt' \
    --exclude='./.env' \
    --exclude='./backend/.env' \
    --exclude='./.mcp.json' \
    --exclude='./backups' \
    --exclude='*/__pycache__' \
    --exclude='*.pyc' \
    .
  scp -P "$PORT" -q "$TGZ" "$HOST:/tmp/mi-familia.tgz"
  rm -f "$TGZ"; trap - EXIT
  ssh -p "$PORT" "$HOST" "mkdir -p $DEST && tar -xzf /tmp/mi-familia.tgz -C $DEST && rm /tmp/mi-familia.tgz && chmod +x $DEST/scripts/*.sh && cd $DEST && docker compose up -d --build 2>&1 | tail -20 && for i in \$(seq 1 30); do if curl -sf http://localhost:9040/api/health >/dev/null; then echo 'Salud OK'; exit 0; fi; sleep 2; done; echo 'La API no respondio a tiempo' >&2; exit 1"

  echo "== Publicar APK en el servidor =="
  PI_PORT="$PORT" ./scripts/publish-android.sh "$HOST" "$NOTES"
fi

if [ "${SKIP_GITHUB:-0}" != "1" ]; then
  echo "== Release de GitHub =="
  TMPDIR_APK="$(mktemp -d "${TMPDIR:-/tmp}/mifamilia-release-XXXXXX")"
  TMPAPK="$TMPDIR_APK/MiFamilia-$VERSION-android.apk"
  RELNOTES="$(mktemp "${TMPDIR:-/tmp}/relnotes-XXXXXX.md")"
  cp "$APK" "$TMPAPK"
  ASSETS=("$TMPAPK")
  if [ -n "$MAC_STAGE" ]; then
    ASSETS+=("$MAC_STAGE/$MAC_DMG_NAME" "$MAC_STAGE/$MAC_UPD_NAME" "$MAC_STAGE/$MAC_UPD_NAME.sig" "$MAC_STAGE/latest-macos.json")
  fi
  cat > "$RELNOTES" <<MD
# Mi Familia $VERSION

## Descargas

| Plataforma | Archivo | Notas |
| --- | --- | --- |
| Android | \`MiFamilia-$VERSION-android.apk\` (SHA-256 \`$SHA\`) | APK de Capacitor, versionCode $NEW_CODE, Android 8.0+. Con FCM. Misma clave de firma que versiones anteriores. |
$MAC_ROW
| Escritorio Windows | \`MiFamilia-$VERSION-x64-setup.exe\` | Instalador NSIS con actualización automática (generado por GitHub Actions al publicar la release). |

## Novedades

$NOTES

## Notas

- La APK también está en **Ajustes → Actualizaciones** y en la web del servidor.
- El instalador de Windows y \`latest.json\` se publican al terminar GitHub Actions; el actualizador de macOS usa \`latest-macos.json\`. Ambas apps se actualizan desde Ajustes → Actualizaciones.
MD
  gh release create "v$VERSION" "${ASSETS[@]}" --title "Mi Familia $VERSION" --notes-file "$RELNOTES" --latest
  rm -rf "$TMPDIR_APK" "$RELNOTES"
  [ -z "$MAC_STAGE" ] || rm -rf "$MAC_STAGE"
fi

echo "Listo: $VERSION (versionCode $NEW_CODE) · SHA-256 $SHA"
