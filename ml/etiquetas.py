"""Etiquetado de triple barrera alineado con la regla de trading (docs/ESTRATEGIA.md §3–§4).

Para cada vela t: SL = cierre_t − sl_atr·ATR_t, TP = cierre_t + tp_atr·ATR_t (mismos niveles que el motor).
Se recorre t+1 … t+H: si mínimo ≤ SL → 0 (prioridad SL, también en la misma vela que TP; gap → SL); si máximo ≥ TP → 1.
Si no se toca ninguna (barrera vertical) → 0. La etiqueta de t se conoce al cierre de t+H (por eso embargo ≥ H).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from app.mexc import Vela


def triple_barrera(
    velas: list[Vela], atr: NDArray[np.float64], sl_atr: float, tp_atr: float, h: int
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Devuelve (etiqueta 0/1 con NaN si no hay datos, velas hasta la resolución)."""
    n = len(velas)
    hi = np.array([v.high for v in velas])
    lo = np.array([v.low for v in velas])
    c = np.array([v.close for v in velas])
    y = np.full(n, np.nan)
    dur = np.full(n, np.nan)
    for t in range(n - h):
        if np.isnan(atr[t]):
            continue
        sl, tp = c[t] - sl_atr * atr[t], c[t] + tp_atr * atr[t]
        res, k = 0.0, h
        for j in range(1, h + 1):
            if lo[t + j] <= sl:
                res, k = 0.0, j
                break
            if hi[t + j] >= tp:
                res, k = 1.0, j
                break
        y[t], dur[t] = res, k
    return y, dur
