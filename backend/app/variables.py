"""Variables del modelo con EXACTAMENTE el contrato del entrenamiento.

Contrato (models/README.md): 20 rendimientos diarios r_t = P_t / P_{t-1} − 1, del más antiguo
al más reciente, calculados solo con velas CERRADAS hasta t. Sin relleno hacia atrás.

Indicadores informativos (para la UI y el LLM, NO entran al modelo provisional):
- distancia a la SMA de 20 cierres: P_t / SMA20_t − 1
- volatilidad: desviación estándar muestral (ddof=1) de los últimos 20 rendimientos, sin anualizar.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


class ErrorVariables(ValueError):
    """Historia insuficiente o datos no finitos."""


@dataclass(frozen=True)
class Variables:
    rendimientos: NDArray[np.float64]  # forma (ventana,)
    distancia_sma20: float
    volatilidad_20: float
    ultimo_cierre: float


def rendimientos(cierres: list[float]) -> NDArray[np.float64]:
    p = np.asarray(cierres, dtype=np.float64)
    if p.ndim != 1 or len(p) < 2:
        raise ErrorVariables("Se necesitan al menos 2 cierres para calcular rendimientos.")
    if not np.all(np.isfinite(p)) or np.any(p <= 0):
        raise ErrorVariables("Hay cierres no finitos o no positivos; revisa los datos de MEXC.")
    return np.asarray(p[1:] / p[:-1] - 1.0, dtype=np.float64)


def calcular(cierres: list[float], ventana: int = 20) -> Variables:
    """Variables en t usando solo los cierres hasta t (el último de la lista)."""
    necesarios = max(ventana + 1, 20)
    if len(cierres) < necesarios:
        raise ErrorVariables(
            f"Historia insuficiente: hay {len(cierres)} velas cerradas y se necesitan {necesarios}. "
            "No se rellena hacia atrás; espera a tener más historia."
        )
    r = rendimientos(cierres)
    x = r[-ventana:]
    sma20 = float(np.mean(cierres[-20:]))
    vol = float(np.std(r[-20:], ddof=1))
    v = Variables(
        rendimientos=x,
        distancia_sma20=float(cierres[-1]) / sma20 - 1.0,
        volatilidad_20=vol,
        ultimo_cierre=float(cierres[-1]),
    )
    validar(v.rendimientos, ventana)
    if not (math.isfinite(v.distancia_sma20) and math.isfinite(v.volatilidad_20)):
        raise ErrorVariables("Indicadores no finitos.")
    return v


def validar(x: NDArray[np.float64], ventana: int = 20) -> None:
    if x.shape != (ventana,):
        raise ErrorVariables(f"Forma de entrada {x.shape}; el modelo espera ({ventana},).")
    if not np.all(np.isfinite(x)):
        raise ErrorVariables("La entrada del modelo contiene NaN o infinitos.")
