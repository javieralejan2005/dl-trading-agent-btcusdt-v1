from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Ajustes
from app.llm import ErrorLLM
from app.main import create_app
from app.servicio import Servicio, crear_servicio

CLAVE = "clave-de-prueba-suficientemente-larga"
H = {"X-API-Key": CLAVE}
MARCAS = {
    "ROL: analista TÉCNICO": "tecnico",
    "ROL: revisor de RIESGO": "riesgo",
    "ROL: ANALISTA": "analista",
    "ROL: SENTIMIENTO": "sentimiento",
}


class LLMSimulado:
    """Consultor simulado para pruebas: votos guionados, caída o basura."""

    modelo = "simulado"

    def __init__(self, modo: str = "confirmar") -> None:
        self.modo = modo
        self.llamadas = 0

    def consultar(
        self, sistema: str, usuario: str, esquema: dict[str, object], timeout_s: float, reintentos: int = 0
    ) -> tuple[str, float]:
        self.llamadas += 1
        if self.modo == "caido":
            raise ErrorLLM("ollama_no_disponible", "Ollama no está disponible. Inícialo con 'ollama serve'.")
        if self.modo == "basura":
            return "<html>no json</html>", 3.0
        rol = next((r for m, r in MARCAS.items() if m in sistema), "tecnico")
        voto = "vetar" if self.modo == "vetar" else "confirmar"
        return json.dumps(
            {"voto": voto, "confianza": 0.7, "razon": f"{rol} {voto}", "evidencia": ["dato: 1"]}
        ), 3.0


def ajustes_prueba(**kw: object) -> Ajustes:
    base: dict[str, object] = dict(
        _env_file=None, agent_api_key=SecretStr(CLAVE), run_mode="replay", scheduler_activo=False
    )
    base.update(kw)
    return Ajustes(**base)  # type: ignore[arg-type]


def servicio(tmp: Path, llm: object = None, **kw: object) -> Servicio:
    return crear_servicio(ajustes_prueba(**kw), ruta_db=tmp / "replay.db", llm=llm)


def avanzar(s: Servicio, n: int) -> None:
    for _ in range(n):
        r = s.ciclo_manual()
        assert r.ok, r.mensaje


@pytest.fixture
def cliente(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(
        lambda a: crear_servicio(a, ruta_db=tmp_path / "replay.db", llm=LLMSimulado()), ajustes_prueba()
    )
    with TestClient(app) as c:
        yield c
