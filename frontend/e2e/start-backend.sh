#!/usr/bin/env bash
# Backend aislado para las pruebas E2E: base de datos temporal y sin integraciones.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DATA="$(mktemp -d "${TMPDIR:-/tmp}/mi-familia-e2e.XXXXXX")"
export FAMILYWALL_DATA_DIR="$DATA"
export FAMILYWALL_DB="sqlite:///$DATA/e2e.db"
export PAPRA_API_KEY=""
export GEOCODE_URL=""
export LLM_API_KEY=""
export LLM_FALLBACK_MODELS=""
PY="$ROOT/backend/.venv/bin/python"
[ -x "$PY" ] || PY="python3"
cd "$ROOT/backend"
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "${E2E_BACKEND_PORT:-8010}"
