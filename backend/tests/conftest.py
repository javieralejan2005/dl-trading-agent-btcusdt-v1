from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pytest

from app import modelo as mod
from app.agente import Agente, FuenteReplay
from app.config import ConfigAgente, ConfigRiesgo
from app.db import BaseDatos
from app.llm import ErrorLLM, PropuestaLLM, ResultadoLLM
from app.mexc import Vela
from tests.fakes import filas_klines


def velas_sinteticas(n: int = 120) -> list[Vela]:
    return [
        Vela(
            int(str(f[0])),
            float(str(f[1])),
            float(str(f[2])),
            float(str(f[3])),
            float(str(f[4])),
            1.0,
            int(str(f[6])),
        )
        for f in filas_klines(n)
    ]


@dataclass
class LLMFalso:
    """Proponente simulado: por defecto sigue la señal del modelo."""

    modo: str = "seguir"  # seguir | comprar | json_invalido | caido
    llamadas: list[dict[str, object]] = field(default_factory=list)

    def proponer(self, datos: dict[str, object], fecha_vela: str) -> ResultadoLLM:
        self.llamadas.append(datos)
        if self.modo == "caido":
            raise ErrorLLM("ollama_no_disponible", "Ollama no está disponible. Inícialo con 'ollama serve'.")
        if self.modo == "json_invalido":
            p = PropuestaLLM(
                accion="mantener",
                simbolo="BTCUSDT",
                fecha_vela=date.fromisoformat(fecha_vela),
                justificacion="seguro",
            )
            return ResultadoLLM(p, False, 3, 5.0, "falso", "json_invalido", ["a", "b", "c"])
        if self.modo == "comprar":
            accion = "comprar"
        else:
            accion = (
                "comprar"
                if datos["senal_modelo"] == "comprar"
                else ("vender" if float(str(datos["posicion_btc"])) > 0 else "mantener")
            )
        p = PropuestaLLM(
            accion=accion, simbolo="BTCUSDT", fecha_vela=date.fromisoformat(fecha_vela), justificacion="ok"
        )  # type: ignore[arg-type]
        return ResultadoLLM(p, True, 1, 5.0, "falso")


class Reloj:
    def __init__(self, ms: int) -> None:
        self.ms = ms

    def __call__(self) -> int:
        return self.ms


def velas_reales(n: int = 120) -> list[Vela]:
    """Tramo real de la instantánea de MEXC (2024-12-01 en adelante): señales mixtas del modelo."""
    from app.servicio import CSV_REPLAY

    return [v for v in FuenteReplay.desde_csv(CSV_REPLAY).velas if v.fecha >= "2024-12-01"][:n]


@pytest.fixture
def velas() -> list[Vela]:
    return velas_reales()


def hacer_agente(
    velas: list[Vela],
    llm: LLMFalso | None,
    db: BaseDatos | None = None,
    riesgo: ConfigRiesgo | None = None,
    reloj: Reloj | None = None,
) -> tuple[Agente, Reloj]:
    reloj = reloj or Reloj(velas[30].close_time + 300_000)
    rsg = riesgo or ConfigRiesgo()
    db = db or BaseDatos(":memory:", "replay", rsg.capital_inicial)
    return Agente(db, FuenteReplay(velas), mod.cargar(), llm, ConfigAgente(), rsg, reloj_ms=reloj), reloj
