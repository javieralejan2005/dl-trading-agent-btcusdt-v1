"""Arquitectura en capas verificada: FrontEnd ↔ gateway (API) ↔ servicio/orquestador ↔ broker Paper; datos aparte.

- El gateway (app.main) no importa el broker, el motor ni el cliente de MEXC: habla con el servicio.
- Los agentes de IA no importan nada que pueda crear órdenes (broker, motor, orquestador, API).
- El frontend solo llama a /api y /ws del backend: no contiene URLs de MEXC ni de ningún exchange.
"""

import ast
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src"


def importados(modulo: str) -> set[str]:
    arbol = ast.parse((APP / f"{modulo}.py").read_text(encoding="utf-8"))
    nombres: set[str] = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.ImportFrom) and n.module:
            nombres.add(n.module)
        elif isinstance(n, ast.Import):
            nombres.update(a.name for a in n.names)
    return nombres


def test_gateway_no_importa_broker_motor_ni_mexc() -> None:
    assert not importados("main") & {
        "app.broker",
        "app.ejecucion.motor",
        "app.mexc",
        "app.agentes",
        "app.llm",
    }


def test_agentes_no_pueden_ordenar() -> None:
    for m in ("agentes", "seguridad_prompt", "llm"):
        assert not importados(m) & {
            "app.broker",
            "app.ejecucion.motor",
            "app.orquestador",
            "app.main",
            "app.servicio",
        }, m


def test_broker_y_motor_no_dependen_de_la_api_ni_de_la_ia() -> None:
    for m in ("broker", "ejecucion/motor"):
        imp = importados(m)
        assert not {
            x
            for x in imp
            if x.startswith(("app.main", "app.agentes", "app.llm", "app.orquestador", "fastapi"))
        }, m


def test_frontend_solo_habla_con_el_backend() -> None:
    for f in FRONT.rglob("*.[tv][su]*"):
        if f.name == "schema.d.ts":
            continue
        texto = f.read_text(encoding="utf-8")
        assert not re.search(r"mexc\.com|binance|api/v3/", texto, re.I), f.name
        assert "import.meta.env.VITE_" not in texto, (
            f.name
        )  # ninguna variable VITE_* (llegarían al navegador)
