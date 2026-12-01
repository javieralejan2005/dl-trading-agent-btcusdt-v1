"""Reglas de la estrategia (docs/ESTRATEGIA.md): régimen, señal de entrada, señal contraria y niveles SL/TP.

Los indicadores se calculan SIEMPRE sobre una ventana fija de `ventana` velas cerradas que termina en t, igual en
backtest y en paper; así ambos modos ven exactamente los mismos valores (no depende de cuánta historia se cargó).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import yaml
from pydantic import BaseModel, Field

from app import indicadores as I
from app.config import RAIZ
from app.ejecucion.tipos import ReglasPar, TipoOrden
from app.mexc import INTERVALOS_MS, Vela


class Regimen(BaseModel):
    sma_larga: int = 50
    pendiente_velas: int = 10
    adx_periodo: int = 14
    adx_min: float = 20


class Senal(BaseModel):
    sma_corta: int = 20
    rsi_periodo: int = 14
    rsi_min: float = 50
    rsi_max: float = 70
    macd: tuple[int, int, int] = (12, 26, 9)


class ConfigEstrategia(BaseModel):
    simbolo: Literal["BTCUSDT"] = "BTCUSDT"
    temporalidad: Literal["1h", "4h", "1d"] = "1d"
    regimen: Regimen = Regimen()
    senal: Senal = Senal()
    atr_periodo: int = 14
    sl_atr: float = Field(default=2.0, gt=0)
    tp_atr: float = Field(default=3.0, gt=0)
    horizonte_velas: int = Field(default=20, ge=1)
    tipo_entrada: TipoOrden = TipoOrden.MERCADO
    limite_atr: float = 0.25
    expiracion_velas: int = Field(default=1, ge=1)
    participacion_max_volumen: float = Field(default=0.10, gt=0, le=1)
    rr_neto_min: float = Field(default=1.0, gt=0)
    ventana_indicadores: int = Field(default=400, ge=100)
    calentamiento: int = Field(default=300, ge=50)


def cargar_estrategia(**cambios: object) -> ConfigEstrategia:
    datos = yaml.safe_load((RAIZ / "config" / "estrategia.yaml").read_text(encoding="utf-8"))
    return ConfigEstrategia.model_validate({**datos, **cambios})


@dataclass(frozen=True)
class Lectura:
    """Indicadores y reglas evaluados al cierre de la vela t (la última de la ventana)."""

    open_time: int
    cierre: float
    sma_corta: float
    sma_larga: float
    sma_larga_previa: float
    rsi: float
    macd_hist: float
    atr: float
    adx: float
    bb_inf: float
    bb_sup: float
    vwap: float
    regimen_alcista: bool
    senal_entrada: bool
    senal_salida: bool

    def como_dict(self) -> dict[str, float | bool | int]:
        return dict(self.__dict__)


def leer(velas: list[Vela], cfg: ConfigEstrategia) -> Lectura | None:
    """Lectura en t = velas[-1]. None si no hay ventana completa (no se decide sin calentamiento)."""
    if len(velas) < cfg.ventana_indicadores:
        return None
    w = velas[-cfg.ventana_indicadores :]
    paso = INTERVALOS_MS[cfg.temporalidad]
    if any(b.open_time - a.open_time != paso for a, b in zip(w, w[1:], strict=False)):
        return None  # hueco dentro de la ventana: no se rellena y no se decide
    h = np.array([v.high for v in w])
    l = np.array([v.low for v in w])
    c = np.array([v.close for v in w])
    vol = np.array([v.volume for v in w])
    rg, sn = cfg.regimen, cfg.senal
    sma_l = I.sma(c, rg.sma_larga)
    sma_c = I.sma(c, sn.sma_corta)
    rsi = I.rsi(c, sn.rsi_periodo)
    hist = I.macd(c, *sn.macd)[2]
    atr = I.atr(h, l, c, cfg.atr_periodo)
    adx = I.adx(h, l, c, rg.adx_periodo)
    bb_inf, _, bb_sup = I.bollinger(c, 20, 2)
    vw = I.vwap(h, l, c, vol, 20)
    t = -1
    valores = [sma_l[t], sma_l[t - rg.pendiente_velas], sma_c[t], rsi[t], hist[t], atr[t], adx[t]]
    if any(np.isnan(x) for x in valores):
        return None
    regimen = bool(c[t] > sma_l[t] and sma_l[t] > sma_l[t - rg.pendiente_velas] and adx[t] >= rg.adx_min)
    senal = bool(regimen and hist[t] > 0 and sn.rsi_min <= rsi[t] <= sn.rsi_max and c[t] > sma_c[t])
    return Lectura(
        open_time=w[t].open_time,
        cierre=float(c[t]),
        sma_corta=float(sma_c[t]),
        sma_larga=float(sma_l[t]),
        sma_larga_previa=float(sma_l[t - rg.pendiente_velas]),
        rsi=float(rsi[t]),
        macd_hist=float(hist[t]),
        atr=float(atr[t]),
        adx=float(adx[t]),
        bb_inf=float(bb_inf[t]),
        bb_sup=float(bb_sup[t]),
        vwap=float(vw[t]),
        regimen_alcista=regimen,
        senal_entrada=senal,
        senal_salida=bool(c[t] < sma_l[t]),
    )


def niveles(lectura: Lectura, cfg: ConfigEstrategia, reglas: ReglasPar) -> tuple[float, float, float | None]:
    """SL (redondeado hacia abajo), TP (hacia arriba) y precio límite si la entrada es límite."""
    ref = lectura.cierre
    limite = None
    if cfg.tipo_entrada == TipoOrden.LIMITE:
        limite = reglas.precio_tick(ref - cfg.limite_atr * lectura.atr, "abajo")
        ref = limite
    sl = reglas.precio_tick(ref - cfg.sl_atr * lectura.atr, "abajo")
    tp = reglas.precio_tick(ref + cfg.tp_atr * lectura.atr, "arriba")
    return sl, tp, limite
