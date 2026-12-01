"""Tipos del motor de ejecución (compartido por backtest y paper). Sin dependencias de red ni de exchange."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum

import yaml
from pydantic import BaseModel, Field

from app.config import RAIZ


class Lado(StrEnum):
    LARGO = "LARGO"
    CORTO = "CORTO"  # diseño simétrico, DESHABILITADO: MEXC spot no admite short (docs/ESTRATEGIA.md §7)


class TipoOrden(StrEnum):
    MERCADO = "mercado"
    LIMITE = "limite"


class ErrorOrden(ValueError):
    """Orden inválida. `motivos` explica cada regla incumplida."""

    def __init__(self, motivos: list[str]) -> None:
        super().__init__("; ".join(motivos))
        self.motivos = motivos


class Costos(BaseModel):
    maker: float = Field(ge=0, lt=0.01)
    taker: float = Field(ge=0, lt=0.01)
    medio_spread: float = Field(ge=0, lt=0.01)
    deslizamiento: float = Field(ge=0, lt=0.05)

    def precio_compra_mercado(self, ref: float) -> float:
        return ref * (1 + self.medio_spread + self.deslizamiento)

    def precio_venta_mercado(self, ref: float) -> float:
        return ref * (1 - self.medio_spread - self.deslizamiento)


def cargar_costos(escenario: str | None = None) -> tuple[str, Costos]:
    datos = yaml.safe_load((RAIZ / "config" / "costos.yaml").read_text(encoding="utf-8"))
    nombre = escenario or datos["escenario_activo"]
    if nombre not in datos["escenarios"]:
        raise ValueError(
            f"Escenario de costos '{nombre}' inexistente; opciones: {sorted(datos['escenarios'])}."
        )
    return nombre, Costos.model_validate(datos["escenarios"][nombre])


@dataclass(frozen=True)
class ReglasPar:
    """Reglas de BTCUSDT según exchangeInfo de MEXC (2026-12-01)."""

    paso_cantidad: float = 0.000001
    tick_precio: float = 0.01
    monto_minimo: float = 1.0
    monto_maximo: float = 4_000_000.0

    @property
    def decimales_cantidad(self) -> int:
        return max(0, round(-math.log10(self.paso_cantidad)))

    def cantidad_abajo(self, q: float) -> float:
        return math.floor(q / self.paso_cantidad + 1e-9) * self.paso_cantidad

    def precio_tick(self, p: float, hacia: str = "cercano") -> float:
        n = p / self.tick_precio
        k = (
            math.floor(n + 1e-9)
            if hacia == "abajo"
            else math.ceil(n - 1e-9)
            if hacia == "arriba"
            else round(n)
        )
        return round(k * self.tick_precio, 10)

    def es_multiplo_paso(self, q: float) -> bool:
        return abs(q / self.paso_cantidad - round(q / self.paso_cantidad)) < 1e-6


@dataclass(frozen=True)
class SolicitudEntrada:
    """Entrada con bracket. SL, TP y cantidad se calculan ANTES de enviarla (si faltan, se rechaza)."""

    clave: str  # idempotencia (p. ej. 'ent:<open_time>')
    lado: Lado
    tipo: TipoOrden
    cantidad: float
    sl: float
    tp: float
    precio_referencia: float  # cierre de t (para validar y estimar costos)
    origen_open_time: int
    horizonte_velas: int
    precio_limite: float | None = None
    expiracion_velas: int = 1


@dataclass
class Posicion:
    clave: str
    lado: Lado
    cantidad: float
    precio_entrada: float
    comision_entrada: float
    sl: float
    tp: float
    abierta_open_time: int
    horizonte_velas: int
    velas: int = 0  # velas cerradas transcurridas desde la entrada (incluida la de entrada)


@dataclass(frozen=True)
class Operacion:
    clave: str
    lado: Lado
    cantidad: float
    entrada_open_time: int
    salida_open_time: int
    precio_entrada: float
    precio_salida: float
    sl: float
    tp: float
    comisiones: float
    pnl_neto: float
    riesgo_inicial: float  # pérdida neta si se hubiera tocado el SL (USDT)
    motivo_salida: str  # sl | tp | senal | tiempo | kill_switch

    @property
    def r_multiple(self) -> float:
        return self.pnl_neto / self.riesgo_inicial if self.riesgo_inicial > 0 else 0.0


@dataclass
class Evento:
    open_time: int
    tipo: str  # entrada_ejecutada | entrada_parcial | entrada_expirada | entrada_rechazada | salida | ...
    detalle: dict[str, object] = field(default_factory=dict)
