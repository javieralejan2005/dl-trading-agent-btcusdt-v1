"""Riesgo determinista (veto vinculante) y tamaño de posición — docs/ESTRATEGIA.md §5–§6.

Nada de este módulo es accesible para la IA: los agentes solo producen votos; este módulo decide.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from app.config import RAIZ
from app.ejecucion.motor import estimar_bracket
from app.ejecucion.tipos import Costos, Operacion, ReglasPar, TipoOrden
from app.metricas import wilson


class ConfigRiesgoFinal(BaseModel):
    capital_inicial: float = Field(default=50_000, gt=0)
    apalancamiento: bool = False
    ventas_en_corto: bool = False
    max_exposicion_pct: float = Field(default=100, gt=0, le=100)
    posiciones_max: int = Field(default=1, ge=1, le=1)
    riesgo_fijo_pct: float = Field(default=0.5, gt=0, le=5)
    kelly_fraccion: float = Field(default=0.5, gt=0, le=0.5)
    kelly_min_operaciones: int = Field(default=30, ge=10)
    riesgo_max_pct: float = Field(default=2.0, gt=0, le=5)
    perdida_diaria_max_pct: float = Field(default=5, gt=0)
    drawdown_max_pct: float = Field(default=20, gt=0)
    racha_perdidas_max: int = Field(default=4, ge=1)
    pausa_racha_velas: int = Field(default=5, ge=0)
    antiguedad_max_velas: float = Field(default=1.5, gt=0)
    kill_switch_cierra_posiciones: bool = False
    # kelly = operativa (si Kelly ≤ 0 no se opera); fijo = medición de la ventaja de la señal con riesgo constante
    modo_tamano: Literal["kelly", "fijo"] = "kelly"
    paso_cantidad: float = 0.000001
    tick_precio: float = 0.01
    monto_minimo_usdt: float = 1.0
    monto_maximo_usdt: float = 4_000_000

    def reglas(self) -> ReglasPar:
        return ReglasPar(self.paso_cantidad, self.tick_precio, self.monto_minimo_usdt, self.monto_maximo_usdt)


def cargar_config_riesgo() -> ConfigRiesgoFinal:
    datos = yaml.safe_load((RAIZ / "config" / "risk.yaml").read_text(encoding="utf-8"))
    cfg = ConfigRiesgoFinal.model_validate(datos)
    if cfg.apalancamiento or cfg.ventas_en_corto:
        raise ValueError(
            "config/risk.yaml: apalancamiento y ventas en corto deben ser false (MEXC spot, Paper)."
        )
    return cfg


@dataclass
class EstadoRiesgo:
    patrimonio: float
    pico: float
    patrimonio_inicio_dia: float
    racha_perdidas: int
    pausa_hasta_vela: int  # índice de vela hasta el que dura la pausa por racha
    indice_vela: int
    kill_switch: bool
    pausa_drawdown: bool
    posiciones_abiertas: int
    edad_dato_velas: float


@dataclass
class Chequeo:
    nombre: str
    ok: bool
    detalle: str


@dataclass
class Veredicto:
    aprobado: bool
    chequeos: list[Chequeo] = field(default_factory=list)

    @property
    def motivos(self) -> list[str]:
        return [c.detalle for c in self.chequeos if not c.ok]


def evaluar_estado(est: EstadoRiesgo, cfg: ConfigRiesgoFinal) -> Veredicto:
    """Chequeos de cuenta/estado previos a cualquier entrada. Todos deben pasar."""
    dd = est.patrimonio / est.pico - 1 if est.pico > 0 else 0.0
    dia = est.patrimonio / est.patrimonio_inicio_dia - 1 if est.patrimonio_inicio_dia > 0 else 0.0
    ch = [
        Chequeo(
            "kill_switch",
            not est.kill_switch,
            "Kill switch activado: entradas bloqueadas hasta rearme humano.",
        ),
        Chequeo(
            "pausa_drawdown",
            not est.pausa_drawdown and dd > -cfg.drawdown_max_pct / 100,
            f"Drawdown {dd:.2%} (máx. −{cfg.drawdown_max_pct:g} %): entradas pausadas hasta rearme humano.",
        ),
        Chequeo(
            "perdida_diaria",
            dia > -cfg.perdida_diaria_max_pct / 100,
            f"Pérdida del día {dia:.2%} (máx. −{cfg.perdida_diaria_max_pct:g} %).",
        ),
        Chequeo(
            "racha",
            est.indice_vela >= est.pausa_hasta_vela,
            f"Pausa por racha de {cfg.racha_perdidas_max} pérdidas hasta la vela {est.pausa_hasta_vela}.",
        ),
        Chequeo(
            "posiciones_max",
            est.posiciones_abiertas < cfg.posiciones_max,
            f"Ya hay {est.posiciones_abiertas} posición(es) (máx. {cfg.posiciones_max}).",
        ),
        Chequeo(
            "antiguedad_dato",
            est.edad_dato_velas <= cfg.antiguedad_max_velas,
            f"Dato atrasado: {est.edad_dato_velas:.2f} velas (máx. {cfg.antiguedad_max_velas:g}).",
        ),
    ]
    for c in ch:
        if c.ok:
            c.detalle = "ok"
    return Veredicto(all(c.ok for c in ch), ch)


@dataclass
class Tamano:
    cantidad: float
    riesgo_pct: float
    metodo: str  # fijo | kelly | cero
    detalle: str
    bracket: dict[str, float] = field(default_factory=dict)


def fraccion_riesgo(ops: Sequence[Operacion], cfg: ConfigRiesgoFinal) -> tuple[float, str, str]:
    """% del patrimonio a arriesgar: fijo hasta N operaciones; después Kelly fraccional sobre la cota inferior de Wilson."""
    n = len(ops)
    if cfg.modo_tamano == "fijo":
        return cfg.riesgo_fijo_pct, "fijo", f"Modo medición: riesgo fijo {cfg.riesgo_fijo_pct:g} %."
    if n < cfg.kelly_min_operaciones:
        return (
            cfg.riesgo_fijo_pct,
            "fijo",
            f"{n} operaciones previas < {cfg.kelly_min_operaciones}: riesgo fijo {cfg.riesgo_fijo_pct:g} %.",
        )
    gan = [o.pnl_neto for o in ops if o.pnl_neto > 0]
    per = [-o.pnl_neto for o in ops if o.pnl_neto <= 0]
    w_inf, _ = wilson(len(gan), n)
    if not gan or not per:
        return (
            cfg.riesgo_fijo_pct,
            "fijo",
            "Sin ganadoras o sin perdedoras: no se puede estimar R; riesgo fijo.",
        )
    r = (sum(gan) / len(gan)) / (sum(per) / len(per))
    kelly = w_inf - (1 - w_inf) / r
    f = max(0.0, min(cfg.kelly_fraccion * kelly * 100, cfg.riesgo_max_pct))
    return (
        f,
        ("kelly" if f > 0 else "cero"),
        f"Kelly: W_inf={w_inf:.3f}, R={r:.2f}, f*={kelly:.3f} → {f:.2f} % (×{cfg.kelly_fraccion}).",
    )


def calcular_tamano(
    patrimonio: float,
    efectivo: float,
    entrada_ref: float,
    sl: float,
    tp: float,
    ops: Sequence[Operacion],
    cfg: ConfigRiesgoFinal,
    costos: Costos,
    tipo: TipoOrden = TipoOrden.MERCADO,
) -> Tamano:
    """Cantidad = riesgo_USDT / pérdida neta por unidad hasta el SL, con topes de exposición, efectivo y monto."""
    pct, metodo, det = fraccion_riesgo(ops, cfg)
    if pct <= 0:
        return Tamano(0.0, 0.0, "cero", det + " No se opera.")
    reglas = cfg.reglas()
    por_unidad = estimar_bracket(entrada_ref, sl, tp, 1.0, costos, tipo)
    if por_unidad["perdida_sl"] <= 0:
        return Tamano(0.0, pct, "cero", "Distancia al stop no positiva.")
    q = patrimonio * pct / 100 / por_unidad["perdida_sl"]
    precio_ent = por_unidad["entrada_estimada"]
    tasa = costos.taker if tipo == TipoOrden.MERCADO else costos.maker
    topes = {
        "exposicion": patrimonio * cfg.max_exposicion_pct / 100 / precio_ent,
        "efectivo": efectivo / (precio_ent * (1 + tasa)),
        "monto_maximo": reglas.monto_maximo / precio_ent,
    }
    limite = min(q, *topes.values())
    cant = reglas.cantidad_abajo(limite)
    if cant * precio_ent < reglas.monto_minimo:
        return Tamano(0.0, pct, "cero", det + " Tamaño por debajo del mínimo del par (1 USDT).")
    acotado = [k for k, v in topes.items() if v < q]
    det += f" Cantidad {cant:.6f} BTC" + (f" (acotada por {', '.join(acotado)})" if acotado else "") + "."
    return Tamano(cant, pct, metodo, det, estimar_bracket(entrada_ref, sl, tp, cant, costos, tipo))
