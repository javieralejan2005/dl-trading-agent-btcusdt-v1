"""Indicadores técnicos (numpy puro, sin relleno hacia atrás ni datos futuros).

Convenciones comunes:
- Entrada: arreglos en orden cronológico (antiguo → reciente) de velas CERRADAS.
- Salida: arreglo de la misma longitud; las posiciones sin historia suficiente valen NaN (nunca se rellenan).
- El valor en t usa solo datos hasta t.

| Indicador | Por qué se usa | Fórmula | Primer índice válido (0-based) |
|---|---|---|---|
| SMA(n) | tendencia y régimen | media de los últimos n cierres | n−1 |
| EMA(n) | base del MACD | α=2/(n+1), semilla = SMA de los primeros n | n−1 |
| RSI(n) de Wilder | impulso (50–70 = impulso sin sobrecompra) | RS = media de Wilder de ganancias / de pérdidas; RSI = 100 − 100/(1+RS) | n |
| ATR(n) de Wilder | volatilidad para SL/TP y tamaño | TR = max(H−L, |H−C₋₁|, |L−C₋₁|); semilla = media simple de TR[1..n]; luego (ATR₋₁(n−1)+TR)/n | n |
| MACD(r,l,s) | impulso | MACD = EMA_r − EMA_l; señal = EMA_s(MACD); histograma = MACD − señal | l−1 (MACD), l+s−2 (señal) |
| Bollinger(n,k) | volatilidad relativa | SMA_n ± k·desv. estándar POBLACIONAL (ddof=0) | n−1 |
| VWAP(n) móvil | precio medio ponderado por volumen | Σ(TP·V)/ΣV en n velas, TP=(H+L+C)/3 (en 1d no hay sesión que anclar) | n−1 |
| ADX(n) de Wilder | fuerza de tendencia (filtro de régimen) | +DM/−DM, suavizado de Wilder, DX, ADX = Wilder(DX) | 2n−1 |

Casos borde: RSI con pérdida media 0 → 100 (y con ganancia y pérdida 0 → 50); VWAP con volumen 0 en la ventana → NaN;
divisiones por cero en DX → 0.
"""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import ArrayLike, NDArray
from scipy.signal import lfilter

F = NDArray[np.float64]


def _a(x: ArrayLike) -> F:
    a = np.asarray(x, dtype=np.float64)
    if a.ndim != 1:
        raise ValueError("Se esperaba un arreglo 1-D en orden cronológico.")
    return a


def sma(x: ArrayLike, n: int) -> F:
    a = _a(x)
    out = np.full(a.shape, np.nan)
    if len(a) >= n:
        c = np.cumsum(np.insert(a, 0, 0.0))
        out[n - 1 :] = (c[n:] - c[:-n]) / n
    return out


def ema(x: ArrayLike, n: int) -> F:
    """EMA con semilla SMA(n) en el índice n−1; ignora NaN iniciales (se siembra con los primeros n valores válidos)."""
    a = _a(x)
    out = np.full(a.shape, np.nan)
    validos = np.flatnonzero(~np.isnan(a))
    if len(validos) < n:
        return out
    i0 = validos[0]
    alfa = 2.0 / (n + 1)
    semilla = np.mean(a[i0 : i0 + n])
    out[i0 + n - 1] = semilla
    resto = a[i0 + n :]
    if len(resto):
        # recurrencia exacta y[i] = α·x[i] + (1−α)·y[i−1], con y[−1] = semilla (vectorizada en C)
        out[i0 + n :] = lfilter([alfa], [1, -(1 - alfa)], resto, zi=[(1 - alfa) * semilla])[0]
    return out


def _wilder(x: F, n: int, inicio: int) -> F:
    """Suavizado de Wilder: semilla = media simple de x[inicio : inicio+n], luego (prev·(n−1) + x)/n."""
    out = np.full(x.shape, np.nan)
    if len(x) < inicio + n:
        return out
    semilla = np.mean(x[inicio : inicio + n])
    out[inicio + n - 1] = semilla
    resto = x[inicio + n :]
    if len(resto):
        # y[i] = ((n−1)·y[i−1] + x[i]) / n, con y[−1] = semilla
        out[inicio + n :] = lfilter([1 / n], [1, -(n - 1) / n], resto, zi=[(n - 1) / n * semilla])[0]
    return out


def rsi(cierre: ArrayLike, n: int = 14) -> F:
    c = _a(cierre)
    out = np.full(c.shape, np.nan)
    if len(c) <= n:
        return out
    d = np.diff(c, prepend=np.nan)
    gan = np.where(d > 0, d, 0.0)
    per = np.where(d < 0, -d, 0.0)
    ag = _wilder(gan, n, 1)
    ap = _wilder(per, n, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = ag / ap
        r = 100 - 100 / (1 + rs)
    r = np.where((ap == 0) & (ag > 0), 100.0, r)
    r = np.where((ap == 0) & (ag == 0), 50.0, r)
    out[n:] = r[n:]
    return out


def true_range(alto: ArrayLike, bajo: ArrayLike, cierre: ArrayLike) -> F:
    h, l, c = _a(alto), _a(bajo), _a(cierre)
    prev = np.concatenate([[np.nan], c[:-1]])
    tr = np.fmax(h - l, np.fmax(np.abs(h - prev), np.abs(l - prev)))
    tr[0] = h[0] - l[0]
    return np.asarray(tr, dtype=np.float64)


def atr(alto: ArrayLike, bajo: ArrayLike, cierre: ArrayLike, n: int = 14) -> F:
    """ATR de Wilder: semilla = media de TR[1..n] (el primer TR completo necesita el cierre anterior)."""
    return _wilder(true_range(alto, bajo, cierre), n, 1)


def macd(cierre: ArrayLike, rapida: int = 12, lenta: int = 26, senal: int = 9) -> tuple[F, F, F]:
    c = _a(cierre)
    linea = ema(c, rapida) - ema(c, lenta)
    sen = ema(linea, senal)
    return linea, sen, linea - sen


def bollinger(cierre: ArrayLike, n: int = 20, k: float = 2.0) -> tuple[F, F, F]:
    c = _a(cierre)
    media = sma(c, n)
    desv = np.full(c.shape, np.nan)
    if len(c) >= n:
        desv[n - 1 :] = np.std(sliding_window_view(c, n), axis=1, ddof=0)
    return media - k * desv, media, media + k * desv


def vwap(alto: ArrayLike, bajo: ArrayLike, cierre: ArrayLike, volumen: ArrayLike, n: int = 20) -> F:
    tp = (_a(alto) + _a(bajo) + _a(cierre)) / 3
    v = _a(volumen)
    num, den = sma(tp * v, n), sma(v, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, num / den, np.nan)


def adx(alto: ArrayLike, bajo: ArrayLike, cierre: ArrayLike, n: int = 14) -> F:
    h, l = _a(alto), _a(bajo)
    arriba = np.diff(h, prepend=np.nan)
    abajo = -np.diff(l, prepend=np.nan)
    pdm = np.where((arriba > abajo) & (arriba > 0), arriba, 0.0)
    mdm = np.where((abajo > arriba) & (abajo > 0), abajo, 0.0)
    tr = true_range(h, l, cierre)
    atr_w = _wilder(tr, n, 1)
    pdi = 100 * _wilder(pdm, n, 1) / atr_w
    mdi = 100 * _wilder(mdm, n, 1) / atr_w
    with np.errstate(divide="ignore", invalid="ignore"):
        dx = np.where(pdi + mdi > 0, 100 * np.abs(pdi - mdi) / (pdi + mdi), 0.0)
    dx = np.where(np.isnan(pdi), np.nan, dx)
    return _wilder(dx, n, n)
