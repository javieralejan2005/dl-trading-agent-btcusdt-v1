#!/usr/bin/env bash
# Genera docs/capturas/*.png: backend en REPLAY (BD propia), N ciclos con Ollama local, Vite y Playwright.
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
CICLOS="${CICLOS:-30}"
CLAVE="$("$RAIZ/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))')"  # temporal, no se guarda
DB="data/replay_capturas.db"
rm -f "$RAIZ/$DB"
cd "$RAIZ/backend"
AGENT_API_KEY="$CLAVE" RUN_MODE=replay DB_PATH="$DB" SCHEDULER_ACTIVO=false \
  ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > /dev/null 2>&1 &
BE=$!
cd "$RAIZ/frontend"; npx vite --port 5173 --strictPort > /dev/null 2>&1 &
FE=$!
trap 'kill $BE $FE 2>/dev/null || true' EXIT
for _ in $(seq 60); do curl -sf http://127.0.0.1:8000/api/salud > /dev/null && curl -sf http://localhost:5173 > /dev/null && break; sleep 1; done
for _ in $(seq "$CICLOS"); do
  curl -sf -X POST -H "X-API-Key: $CLAVE" http://127.0.0.1:8000/api/ciclo | "$RAIZ/.venv/bin/python" -c 'import json,sys; print(json.load(sys.stdin)["mensaje"])'
done
curl -s -o /dev/null -H "X-API-Key: incorrecta" http://127.0.0.1:8000/api/estado  # deja un evento auth_incorrecta visible
CAPTURA_API_KEY="$CLAVE" node scripts/capturas.mjs
