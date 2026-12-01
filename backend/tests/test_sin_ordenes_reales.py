"""Prueba de que NO existe ninguna ruta de órdenes reales.

1. La API no expone rutas de órdenes hacia un exchange (solo /api/ordenes de LECTURA del Paper).
2. El cliente MEXC solo permite GET /api/v3/klines y no firma peticiones (no hay clave ni secreto).
3. Ningún archivo del backend menciona endpoints privados de MEXC ni firma HMAC con secreto de trading.
4. La configuración no tiene campos de claves de trading.
"""

import re
from pathlib import Path

from app import mexc
from app.config import Ajustes
from app.main import create_app

APP_DIR = Path(__file__).resolve().parents[1] / "app"
PROHIBIDOS = [
    r"/api/v3/order",
    r"/api/v3/account",
    r"/api/v3/myTrades",
    r"/api/v3/openOrders",
    r"X-MEXC-APIKEY",
    r"secretKey",
    r"api_secret",
    r"MEXC_API_SECRET",
    r"MEXC_API_KEY",
    r"signature=",
]


def test_api_no_tiene_rutas_de_ordenes_reales() -> None:
    rutas = {p: set(m) for p, m in create_app().openapi()["paths"].items()}
    assert "/api/estado" in rutas  # la inspección ve también las rutas del router protegido
    for ruta, metodos in rutas.items():
        assert "real" not in ruta.lower()
        if "orden" in ruta.lower() or "order" in ruta.lower():
            assert metodos == {"get"}, f"{ruta} no debe aceptar escrituras"
    # las únicas rutas que escriben solo actúan sobre el Paper local
    escritura = {r for r, m in rutas.items() if m & {"post", "put", "patch", "delete"}}
    assert escritura == {"/api/ciclo", "/api/control"}


def test_cliente_mexc_solo_lectura_publica() -> None:
    assert frozenset({"/api/v3/klines"}) == mexc.RUTAS_PERMITIDAS
    metodos = {m for m in dir(mexc.ClienteMexc) if not m.startswith("__")}
    assert not {m for m in metodos if re.search(r"order|orden|trade|firm|sign", m, re.I)}


def test_codigo_sin_endpoints_privados_ni_firma() -> None:
    for archivo in APP_DIR.rglob("*.py"):
        texto = archivo.read_text(encoding="utf-8")
        for patron in PROHIBIDOS:
            assert not re.search(patron, texto), f"{archivo.name} contiene '{patron}'"


def test_configuracion_sin_claves_de_trading() -> None:
    campos = set(Ajustes.model_fields)
    assert not {c for c in campos if re.search(r"secret|mexc_.*key|trading", c)}
    env_ejemplo = (APP_DIR.parents[1] / ".env.example").read_text(encoding="utf-8")
    assert "MEXC_API_KEY" not in env_ejemplo and "SECRET" not in env_ejemplo
