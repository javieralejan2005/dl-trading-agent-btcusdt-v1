#!/usr/bin/env bash
# Auditoría de secretos: árbol versionado, TODO el historial de git y el bundle compilado del frontend (lo que llega al navegador).
# No lee ni imprime .env. Sale con código 1 si encuentra algo. Uso: bash scripts/auditar_secretos.sh [--sin-build]
set -uo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"
PATRON='(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY|mx0v[A-Za-z0-9]{10,}|(AGENT_API_KEY|API_KEY|API_SECRET|SECRET_KEY|PASSWORD|TOKEN)[A-Z_]*[[:space:]]*=[[:space:]]*["'"'"']?[A-Za-z0-9_\-]{12,})'
fallos=0
informe() { echo "$1"; }
informe "== 1. Archivos sensibles versionados =="
sens=$(git ls-files | grep -iE '(^|/)\.env($|\.)|\.db$|\.sqlite3?$|\.pem$|\.key$|id_rsa|credentials|clave_demo' | grep -v '^\.env\.example$' || true)
if [ -n "$sens" ]; then echo "$sens"; fallos=1; else informe "ninguno (solo .env.example, sin valores)"; fi
informe "== 2. Patrones de secretos en el árbol versionado =="
arbol=$(git grep -nIE "$PATRON" -- . ':!frontend/package-lock.json' ':!scripts/auditar_secretos.sh' || true)
if [ -n "$arbol" ]; then echo "$arbol"; fallos=1; else informe "sin coincidencias en $(git ls-files | wc -l | tr -d ' ') archivos"; fi
informe "== 3. Patrones en TODO el historial (git log -p --all) =="
hist=$(git log -p --all -- . ':!frontend/package-lock.json' ':!scripts/auditar_secretos.sh' | grep -nIE "$PATRON" || true)
if [ -n "$hist" ]; then echo "$hist" | head -20; fallos=1; else informe "sin coincidencias en $(git rev-list --all | wc -l | tr -d ' ') commits"; fi
informe "== 4. ¿.env alguna vez en el historial? =="
if git log --all --name-only --format= | grep -qE '(^|/)\.env$'; then informe "SÍ"; fallos=1; else informe "nunca"; fi
informe "== 5. Bundle del navegador (frontend/dist) =="
if [ "${1:-}" != "--sin-build" ]; then (cd frontend && npm run build-only > /dev/null 2>&1); fi
if [ -d frontend/dist ]; then
  bundle=$(grep -rnIE "$PATRON|127\.0\.0\.1:11434|mexc\.com|import\.meta\.env\.VITE_" frontend/dist || true)
  if [ -n "$bundle" ]; then echo "$bundle" | cut -c1-200; fallos=1; else informe "sin claves, sin variables del servidor y sin URLs de exchange en $(find frontend/dist -type f | wc -l | tr -d ' ') archivos"; fi
else informe "no hay bundle (frontend/dist)"; fi
informe "== 6. .gitignore cubre lo sensible =="
for f in .env data/x.db logs/x frontend/node_modules/x x.sqlite data/clave_demo.txt; do git check-ignore -q "$f" && echo "ignorado: $f" || { echo "NO ignorado: $f"; fallos=1; }; done
informe "== Resultado: $([ $fallos -eq 0 ] && echo 'LIMPIO' || echo 'REVISAR') =="
exit $fallos
