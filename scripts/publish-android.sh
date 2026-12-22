#!/usr/bin/env bash
# Publica en la Raspberry la APK release ya compilada para que la app Android
# pueda actualizarse desde Ajustes → Actualizaciones.
#
# Uso:
#   scripts/publish-android.sh [usuario@host] ["Notas de la versión"]
#
# Antes hay que compilar la release:
#   cd frontend && pnpm android:release
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOST="${1:-l20j45@192.168.50.149}"
NOTES="${2:-Mejoras de la app.}"
PORT="${PI_PORT:-22}"
GRADLE="$ROOT/frontend/android/app/build.gradle"
APK="$ROOT/frontend/android/app/build/outputs/apk/release/app-release.apk"

if [ ! -f "$APK" ]; then
  echo "Falta la APK release: $APK (ejecuta antes: cd frontend && pnpm android:release)" >&2
  exit 1
fi

VERSION_CODE="$(sed -n 's/^[[:space:]]*versionCode[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$GRADLE" | head -1)"
VERSION_NAME="$(sed -n 's/.*versionName[[:space:]]*"\([^"]*\)".*/\1/p' "$GRADLE" | head -1)"
if [ -z "$VERSION_CODE" ] || [ -z "$VERSION_NAME" ]; then
  echo "No se pudo leer versionCode/versionName de $GRADLE" >&2
  exit 1
fi

SHA="$(shasum -a 256 "$APK" | awk '{print $1}')"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
python3 - "$TMP/app-version.json" "$VERSION_CODE" "$VERSION_NAME" "$NOTES" "$SHA" <<'PY'
import json, sys
path, code, name, notes, sha = sys.argv[1:6]
with open(path, "w", encoding="utf-8") as f:
    json.dump(
        {"versionCode": int(code), "versionName": name, "notes": notes, "sha256": sha},
        f,
        ensure_ascii=False,
        indent=2,
    )
    f.write("\n")
PY

echo "Publicando Mi Familia $VERSION_NAME ($VERSION_CODE) en $HOST..."
scp -P "$PORT" "$APK" "$TMP/app-version.json" "$HOST:/tmp/"

ssh -p "$PORT" "$HOST" "
set -e
docker cp /tmp/app-release.apk mi-familia-backend-1:/app/data/mi-familia.apk
docker cp /tmp/app-version.json mi-familia-backend-1:/app/data/app-version.json
docker exec mi-familia-backend-1 chmod 644 /app/data/mi-familia.apk /app/data/app-version.json
docker cp /tmp/app-release.apk mi-familia-frontend-1:/usr/share/nginx/html/mi-familia.apk
docker cp /tmp/app-release.apk mi-familia-frontend-1:/usr/share/nginx/html/mi-familia-$VERSION_NAME.apk
rm -f /tmp/app-release.apk /tmp/app-version.json
"

echo "Publicada. SHA-256: $SHA"
echo "Comprueba: curl -s https://familia.l20j45.us/api/app/version"
