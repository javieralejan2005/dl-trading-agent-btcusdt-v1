#!/usr/bin/env bash
# Capturas de la UI con Playwright → docs/capturas/. Backend en REPLAY (BD temporal propia) sirviendo la UI compilada,
# N velas avanzadas con los agentes de Ollama local (si está), y navegador headless en escritorio y móvil.
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
CICLOS="${CICLOS:-150}"
CLAVE="$("$RAIZ/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))')"  # temporal, no se guarda
DB="$RAIZ/data/capturas_replay.db"
rm -f "$DB" "$DB-wal" "$DB-shm"
(cd "$RAIZ/frontend" && npm run build-only > /dev/null)
cd "$RAIZ/backend"
AGENT_API_KEY="$CLAVE" RUN_MODE=replay SCHEDULER_ACTIVO=false \
  ../.venv/bin/python -c "
import uvicorn
from pathlib import Path
from app.config import Ajustes
from app.main import create_app
from app.servicio import crear_servicio
uvicorn.run(create_app(lambda a: crear_servicio(a, ruta_db=Path('$DB'))), host='127.0.0.1', port=8000, log_level='warning')
" &
BE=$!
trap 'kill $BE 2>/dev/null || true' EXIT
for _ in $(seq 60); do curl -sf http://127.0.0.1:8000/api/salud > /dev/null && break; sleep 1; done
for i in $(seq "$CICLOS"); do
  curl -sf -X POST -H "X-API-Key: $CLAVE" http://127.0.0.1:8000/api/ciclo > /dev/null
done
curl -s -o /dev/null -H "X-API-Key: incorrecta" http://127.0.0.1:8000/api/estado
curl -s -o /dev/null -X POST -H "X-API-Key: $CLAVE" -H 'Content-Type: application/json' -d '{"modo":"real"}' http://127.0.0.1:8000/api/modo
cd "$RAIZ/frontend" && CAPTURA_URL=http://127.0.0.1:8000 CAPTURA_API_KEY="$CLAVE" node scripts/capturas.mjs
