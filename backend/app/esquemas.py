"""Esquemas de respuesta del gateway (OpenAPI → tipos TypeScript del frontend con `make openapi`)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class Fuente(BaseModel):
    descripcion: str
    estado: str


class Cartera(BaseModel):
    efectivo: float
    patrimonio: float | None
    capital_inicial: float
    pico: float
    racha_perdidas: int


class Posicion(BaseModel):
    clave: str
    lado: str
    cantidad: float
    precio_entrada: float
    comision_entrada: float
    sl: float
    tp: float
    abierta_open_time: int
    horizonte_velas: int
    velas: int


class Pendiente(BaseModel):
    clave: str
    lado: str
    tipo: str
    cantidad: float
    sl: float
    tp: float
    precio_referencia: float
    precio_limite: float | None
    expiracion_velas: int


class ModeloEstado(BaseModel):
    nombre: str
    version: str
    usable: bool
    umbral: float | None


class AgentesEstado(BaseModel):
    activos: bool
    llm: str | None
    pesos: dict[str, float]
    auditoria: dict[str, list[int]]


class VelaEnCurso(BaseModel):
    fecha: str
    open: float
    high: float
    low: float
    close: float
    en_curso: bool


class Estado(BaseModel):
    modo: Literal["PAPER"]
    modo_datos: Literal["real", "replay"]
    simbolo: str
    temporalidad: str
    estado: Literal["activo", "pausado", "kill_switch"]
    kill_switch: bool
    pausado: bool
    ultima_vela: str | None
    proxima_ejecucion: str | None
    replay_reloj: str | None
    fuente: Fuente
    cartera: Cartera
    posicion: Posicion | None
    pendiente: Pendiente | None
    riesgo: dict[str, Any]
    costos: dict[str, Any]
    modelo: ModeloEstado
    agentes: AgentesEstado
    vela_en_curso: VelaEnCurso | None


class VelaGrafico(BaseModel):
    t: int
    fecha: str
    open: float
    high: float
    low: float
    close: float
    volume: float


class Indicadores(BaseModel):
    sma20: list[float | None]
    sma50: list[float | None]
    bb_inf: list[float | None]
    bb_sup: list[float | None]
    vwap20: list[float | None]
    rsi14: list[float | None]
    macd: list[float | None]
    macd_senal: list[float | None]
    macd_hist: list[float | None]


class RespuestaVelas(BaseModel):
    velas: list[VelaGrafico]
    indicadores: Indicadores
    en_curso: VelaEnCurso | None
    nota: str


class DecisionResumen(BaseModel):
    open_time: int
    fecha: str
    accion: str
    motivo: str
    bitacora_seq: int | None


class DecisionDetalle(DecisionResumen):
    traza: dict[str, Any]


class OperacionCerrada(BaseModel):
    clave: str
    lado: str
    cantidad: float
    entrada_open_time: int
    salida_open_time: int
    precio_entrada: float
    precio_salida: float
    sl: float
    tp: float
    comisiones: float
    pnl_neto: float
    riesgo_inicial: float
    motivo_salida: str
    r: float


class MetricasPaper(BaseModel):
    escenario_costos: str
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


class Metricas(BaseModel):
    paper: MetricasPaper
    backtest: dict[str, Any] | None
    curva: list[tuple[int, float]]


class ErrorRegistrado(BaseModel):
    id: int
    ts: str
    codigo: str
    mensaje: str
    detalle: str


class RegistroBitacora(BaseModel):
    seq: int
    ts: str
    tipo: str
    payload: dict[str, Any]
    prev_hash: str
    hash: str


class VerificacionBitacora(BaseModel):
    ok: bool
    registros: int
    primer_error: int | None
    detalle: str
    ultimo_hash: str
