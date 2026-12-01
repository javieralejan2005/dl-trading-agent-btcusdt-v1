#!/usr/bin/env python3
"""Exporta el OpenAPI del backend a frontend/openapi.json (fuente de los tipos TypeScript).

Uso: make openapi   (exporta y regenera frontend/src/api/schema.d.ts con openapi-typescript)
Una prueba (backend/tests/test_openapi_sincronizado.py) falla si el archivo queda desactualizado.
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from app.main import create_app  # noqa: E402

destino = RAIZ / "frontend" / "openapi.json"
destino.write_text(json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"OpenAPI exportado a {destino.relative_to(RAIZ)}")
