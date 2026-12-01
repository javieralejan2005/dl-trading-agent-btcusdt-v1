"""Métricas de desempeño, siempre con costos (las operaciones ya traen PnL neto).

- Win rate con intervalo de confianza de Wilson (95 %).
- Expectativa por operación (USDT y en múltiplos de R), profit factor, RR neto (ganancia media / pérdida media).
- Drawdown máximo y Sharpe (rendimientos por vela del patrimonio, anualizado con √(velas por año)).
- Acierto de equilibrio: p* = 1 / (1 + RR neto).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import numpy as np

from app.ejecucion.tipos import Operacion

VELAS_POR_ANO = {"1d": 365.0, "4h": 365.0 * 6, "1h": 365.0 * 24}


def wilson(exitos: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Intervalo de Wilson para una proporción. n = 0 → (0, 1)."""
    if n <= 0:
        return 0.0, 1.0
    p = exitos / n
    den = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / den
    margen = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centro - margen), min(1.0, centro + margen)


def drawdown_maximo(patrimonio: Sequence[float]) -> float:
    """Drawdown máximo como fracción negativa (−0.25 = −25 %)."""
    if not patrimonio:
        return 0.0
    a = np.asarray(patrimonio, dtype=float)
    pico = np.maximum.accumulate(a)
    return float(np.min(a / pico - 1))


def sharpe(patrimonio: Sequence[float], velas_por_ano: float = 365.0) -> float | None:
    a = np.asarray(patrimonio, dtype=float)
    if len(a) < 3:
        return None
    r = a[1:] / a[:-1] - 1
    sd = float(np.std(r, ddof=1))
    return None if sd == 0 else float(np.mean(r) / sd * math.sqrt(velas_por_ano))


@dataclass
class Resumen:
    operaciones: int
    ganadoras: int
    win_rate: float | None
    wilson_inf: float
    wilson_sup: float
    expectativa_usdt: float | None
    expectativa_r: float | None
    profit_factor: float | None
    rr_neto: float | None
    acierto_equilibrio: float | None
    drawdown_max: float
    sharpe: float | None
    rendimiento_neto: float | None
    comisiones_totales: float

    def a_dict(self) -> dict[str, object]:
        return asdict(self)


def resumir(
    ops: Sequence[Operacion], patrimonio: Sequence[float], capital: float, temporalidad: str = "1d"
) -> Resumen:
    n = len(ops)
    pnl = [o.pnl_neto for o in ops]
    gan = [x for x in pnl if x > 0]
    per = [-x for x in pnl if x <= 0]
    wi, ws = wilson(len(gan), n)
    rr = (np.mean(gan) / np.mean(per)) if gan and per else None
    return Resumen(
        operaciones=n,
        ganadoras=len(gan),
        win_rate=len(gan) / n if n else None,
        wilson_inf=wi,
        wilson_sup=ws,
        expectativa_usdt=float(np.mean(pnl)) if n else None,
        expectativa_r=float(np.mean([o.r_multiple for o in ops])) if n else None,
        profit_factor=(sum(gan) / sum(per)) if per and sum(per) > 0 else (None if not gan else math.inf),
        rr_neto=float(rr) if rr is not None else None,
        acierto_equilibrio=1 / (1 + float(rr)) if rr is not None else None,
        drawdown_max=drawdown_maximo(patrimonio),
        sharpe=sharpe(patrimonio, VELAS_POR_ANO.get(temporalidad, 365.0)),
        rendimiento_neto=(patrimonio[-1] / capital - 1) if patrimonio else None,
        comisiones_totales=float(sum(o.comisiones for o in ops)),
    )
