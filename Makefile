# Atajos del proyecto.
# Requisitos: Python >= 3.11 y Node 22 LTS (o >= 24.12). Node 23 NO es compatible con jsdom/vitest.
.PHONY: up help setup setup-backend setup-frontend test test-backend test-frontend lint lint-backend lint-frontend check-node dev-backend dev-frontend versions ml setup-ml replay demo comparar demo-ollama demo-errors capturas openapi

PYTHON ?= python3.12
VENV   ?= .venv
PY     := $(VENV)/bin/python
NPM    ?= npm

up:              ## UN comando: instala si falta, compila la UI y arranca TODO en http://127.0.0.1:8000 (replay sin internet ni claves)
	@test -x $(PY) || $(MAKE) setup-backend
	@test -d frontend/node_modules || $(MAKE) setup-frontend
	cd frontend && $(NPM) run build-only
	cd backend && ../$(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000

help:
	@echo "make up        -> TODO en un comando: http://127.0.0.1:8000 (modo replay, sin internet ni claves)"
	@echo "make setup     -> crea .venv e instala dependencias backend + frontend"
	@echo "make test      -> pruebas backend (pytest) + frontend (vitest)"
	@echo "make lint      -> ruff + mypy en backend/, oxlint + eslint + vue-tsc en frontend/"
	@echo "make versions  -> actualiza la tabla de versiones del README (usa el Node del PATH)"
	@echo "make replay | demo-ollama | demo-errors | evaluar | capturas | openapi -> demos y evidencia"

setup: setup-backend setup-frontend
setup-backend:
	@test -x $(PY) || $(PYTHON) -m venv $(VENV)
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -e "backend[dev]"
setup-frontend: check-node
	cd frontend && $(NPM) ci

check-node:
	@node -e 'const [M,m]=process.versions.node.split(".").map(Number); if(!((M===22&&m>=18)||(M===24&&m>=12)||M>24)){console.error("Node "+process.versions.node+" no es compatible. Usa Node 22 LTS (>=22.18) o >=24.12 (ver frontend/.nvmrc)."); process.exit(1)}'

test: test-backend test-frontend
test-backend:
	cd backend && ../$(PY) -m pytest
test-frontend: check-node
	cd frontend && $(NPM) test

lint: lint-backend lint-frontend
lint-backend:
	cd backend && ../$(PY) -m ruff check . ../ml && ../$(PY) -m ruff format --check . ../ml && ../$(PY) -m mypy
lint-frontend: check-node
	cd frontend && $(NPM) run lint:check && $(NPM) run type-check

dev-backend:
	cd backend && ../$(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app
dev-frontend: check-node
	cd frontend && $(NPM) run dev

versions: check-node
	$(PY) scripts/versions.py

replay:          ## ≥ 20 ciclos en modo REPLAY (etiquetado) con Ollama local → docs/evidencia/replay_ciclos.md
	$(PY) scripts/replay.py --ciclos 60 --inicio 2025-06-01

demo:            ## prepara la demo en vivo de 10 min (ver docs/DEMO.md)
	bash scripts/preparar_demo.sh

comparar:        ## (a) sin LLM, (b) con LLM, (c) comprar y mantener con el pipeline completo
	$(PY) scripts/comparar_llm.py

demo-ollama:     ## consulta real a Ollama local y evidencia
	$(PY) scripts/demo_ollama_local.py

openapi:         ## exporta el OpenAPI y regenera los tipos TS del frontend
	$(PY) scripts/exportar_openapi.py
	cd frontend && npx openapi-typescript openapi.json -o src/api/schema.d.ts

capturas:        ## capturas de la UI con Playwright (replay + Ollama local)
	PATH=/usr/local/bin:$$PATH bash scripts/capturas.sh

demo-errors:     ## los 9 escenarios de error con evidencia (esperas reales)
	$(PY) scripts/demo_errors.py


setup-ml:        ## dependencias de entrenamiento (PyTorch, matplotlib)
	$(PY) -m pip install -q -e "backend[ml]"

ml:              ## pipeline ML completo y reproducible (semillas fijas) → docs/MODELO.md, ml/registro/, models/final/
	$(PY) -m ml.entrenar
