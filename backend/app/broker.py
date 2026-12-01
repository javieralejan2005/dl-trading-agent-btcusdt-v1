"""Capa de broker. ÚNICA implementación: `PaperBroker` (simulación). NO existe adaptador de broker real.

MEXC es solo fuente de datos públicos. `crear_broker` rechaza cualquier modo distinto de "paper" y el intento
queda registrado por quien lo llama (la API lo guarda en la bitácora y en `errores`).
"""

from __future__ import annotations

from typing import Protocol

from app.ejecucion.motor import Motor
from app.ejecucion.tipos import Costos, Evento, ReglasPar, SolicitudEntrada
from app.mexc import Vela

MODOS_PERMITIDOS = frozenset({"paper"})


class ErrorModoReal(PermissionError):
    """Intento de usar un broker real: prohibido en esta aplicación."""


class Broker(Protocol):
    modo: str

    def enviar(self, s: SolicitudEntrada) -> dict[str, float]: ...
    def cancelar_pendiente(self) -> bool: ...
    def solicitar_salida(self, motivo: str) -> bool: ...
    def procesar_vela(self, v: Vela) -> list[Evento]: ...
    def patrimonio(self, precio: float) -> float: ...


class PaperBroker(Motor):
    """Broker simulado: usa el motor de ejecución compartido con el backtest."""

    modo = "paper"


def crear_broker(
    modo: str,
    efectivo: float,
    costos: Costos,
    reglas: ReglasPar,
    *,
    participacion_max: float = 0.10,
    rr_neto_min: float = 1.0,
) -> PaperBroker:
    if modo not in MODOS_PERMITIDOS:
        raise ErrorModoReal(
            f"Modo de broker '{modo}' rechazado: esta aplicación solo opera en PAPER y no contiene ningún adaptador de "
            "órdenes reales."
        )
    return PaperBroker(efectivo, costos, reglas, participacion_max=participacion_max, rr_neto_min=rr_neto_min)
