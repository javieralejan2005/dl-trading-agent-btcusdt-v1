"""Los tipos del frontend se generan del OpenAPI del backend: este archivo debe estar al día (make openapi)."""

import json
from pathlib import Path

from app.main import create_app

ARCHIVO = Path(__file__).resolve().parents[2] / "frontend" / "openapi.json"


def test_openapi_del_frontend_coincide_con_el_backend() -> None:
    assert json.loads(ARCHIVO.read_text(encoding="utf-8")) == create_app().openapi(), (
        "frontend/openapi.json está desactualizado: ejecuta 'make openapi'."
    )
