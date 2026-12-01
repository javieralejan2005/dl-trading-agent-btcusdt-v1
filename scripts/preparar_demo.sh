#!/usr/bin/env bash
# Prepara y arranca la DEMO EN VIVO (10 min, PAPER) descrita en docs/DEMO.md.
# - BD limpia propia (data/demo_vivo.db), modo REPLAY etiquetado, sin internet ni claves de exchange.
# - El replay empieza unas velas antes de una entrada conocida (2025-06-10 08:00 UTC) para trazarla de punta a punta.
# - Comprueba Ollama (127.0.0.1); si no está, la demo sigue con abstención + respaldo determinista (también es demostrable).
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"
rm -f data/demo_vivo.db data/demo_vivo.db-wal data/demo_vivo.db-shm
if curl -sf http://127.0.0.1:11434/api/version > /dev/null; then echo "Ollama local OK (127.0.0.1:11434)"; else
  echo "AVISO: Ollama no responde en 127.0.0.1:11434 → los agentes se abstendrán (respaldo determinista)."; fi
test -x .venv/bin/python || make setup-backend
test -d frontend/node_modules || make setup-frontend
(cd frontend && npm run build-only > /dev/null)
echo "Arrancando en http://127.0.0.1:8000 (Ctrl+C para terminar)…"
cd backend
RUN_MODE=replay REPLAY_INICIO=2025-06-09 DB_PATH="$RAIZ/data/demo_vivo.db" SCHEDULER_ACTIVO=false AGENT_API_KEY="" \
  exec ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
