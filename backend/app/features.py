"""Features del modelo (las MISMAS en entrenamiento `ml/` y en inferencia en la app). Solo información pasada.

Cada fila t usa únicamente velas ≤ t. Se calculan sobre la serie completa (entrenamiento) o sobre la ventana fija
de la app (inferencia); tras el calentamiento la diferencia es < 1e-8 (prueba `test_features_ventana_vs_serie`).

| Feature | Definición | Por qué |
|---|---|---|
| r1, r5, r20 | rendimientos de 1, 5 y 20 velas | impulso de corto/medio plazo |
| ret_lineal_curso | pronóstico ŷ del modelo lineal del curso (20 rendimientos; referencia del Avance) | conserva el modelo del curso como feature |
| rsi | RSI14 de Wilder / 100 | sobrecompra/impulso |
| macd_hist_atr | histograma MACD / ATR | impulso normalizado por volatilidad |
| atr_rel | ATR14 / cierre | volatilidad relativa |
| adx | ADX14 / 100 | fuerza de tendencia (régimen) |
| dist_sma20, dist_sma50 | cierre / SMA − 1 | posición frente a las tendencias |
| pend_sma50 | SMA50_t / SMA50_{t−10} − 1 | pendiente de la tendencia |
| bb_pct | (cierre − BB_inf) / (BB_sup − BB_inf) | posición en las bandas |
| dist_vwap | cierre / VWAP20 − 1 | precio frente al precio medio ponderado por volumen |
| vol_z | z-score del log-volumen en 20 velas | participación anómala |
| regimen, senal | reglas de la estrategia (0/1) | contexto de la regla de trading |
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from app import indicadores as I
from app.mexc import Vela

NOMBRES = [
    "r1",
    "r5",
    "r20",
    "ret_lineal_curso",
    "rsi",
    "macd_hist_atr",
    "atr_rel",
    "adx",
    "dist_sma20",
    "dist_sma50",
    "pend_sma50",
    "bb_pct",
    "dist_vwap",
    "vol_z",
    "regimen",
    "senal",
]


def _ret(c: NDArray[np.float64], k: int) -> NDArray[np.float64]:
    out = np.full(c.shape, np.nan)
    out[k:] = c[k:] / c[:-k] - 1
    return out


def matriz(
    velas: list[Vela],
    coef_curso: tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], float] | None = None,
) -> NDArray[np.float64]:
    """Matriz [n, len(NOMBRES)] con NaN donde falta historia. `coef_curso` = (media, desv, coef, intercepto)."""
    h = np.array([v.high for v in velas])
    l = np.array([v.low for v in velas])
    c = np.array([v.close for v in velas])
    vol = np.array([v.volume for v in velas])
    sma20, sma50 = I.sma(c, 20), I.sma(c, 50)
    rsi = I.rsi(c, 14)
    hist = I.macd(c)[2]
    atr = I.atr(h, l, c, 14)
    adx = I.adx(h, l, c, 14)
    bb_inf, _, bb_sup = I.bollinger(c, 20, 2)
    vw = I.vwap(h, l, c, vol, 20)
    lv = np.log(np.maximum(vol, 1e-12))
    m20 = I.sma(lv, 20)
    sd20 = np.full(c.shape, np.nan)
    if len(c) >= 20:
        from numpy.lib.stride_tricks import sliding_window_view

        sd20[19:] = np.std(sliding_window_view(lv, 20), axis=1, ddof=1)
    pend = np.full(c.shape, np.nan)
    pend[10:] = sma50[10:] / sma50[:-10] - 1
    r1 = _ret(c, 1)
    lineal = np.full(c.shape, np.nan)
    if coef_curso is not None and len(c) > 21:
        media, desv, coef, b = coef_curso
        from numpy.lib.stride_tricks import sliding_window_view

        ventanas = sliding_window_view(r1[1:], 20)  # filas: r_{t-19..t}
        lineal[20:] = ((ventanas - media) / desv) @ coef + b
    regimen = (c > sma50) & (pend > 0) & (adx >= 20)
    senal = regimen & (hist > 0) & (rsi >= 50) & (rsi <= 70) & (c > sma20)
    with np.errstate(divide="ignore", invalid="ignore"):
        cols = [
            r1,
            _ret(c, 5),
            _ret(c, 20),
            lineal,
            rsi / 100,
            hist / atr,
            atr / c,
            adx / 100,
            c / sma20 - 1,
            c / sma50 - 1,
            pend,
            (c - bb_inf) / (bb_sup - bb_inf),
            c / vw - 1,
            (lv - m20) / sd20,
            np.where(np.isnan(adx) | np.isnan(pend), np.nan, regimen.astype(float)),
            np.where(np.isnan(adx) | np.isnan(pend) | np.isnan(rsi), np.nan, senal.astype(float)),
        ]
    return np.column_stack(cols)
