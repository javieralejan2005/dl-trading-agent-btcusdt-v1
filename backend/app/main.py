"""API FastAPI del agente.

Modo único de ejecución: PAPER. Este backend NO contiene ninguna ruta ni cliente de órdenes reales
(lo demuestra tests/test_sin_ordenes_reales.py). Todas las rutas salvo /api/salud exigen X-API-Key.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from typing import Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel

from app import __version__
from app.config import Ajustes, ajustes
from app.llm import ErrorLLM
from app.seguridad import crear_dependencia
from app.servicio import Servicio, bucle_diario, crear_servicio

MODO = "PAPER"
log = logging.getLogger(__name__)


# ------------------------- modelos de respuesta (OpenAPI → tipos del frontend) -------------------------
class Cartera(BaseModel):
    efectivo_usdt: float
    btc: float
    precio_ref: float | None
    patrimonio_usdt: float | None
    capital_inicial: float
    rendimiento_pct: float | None


class Decision(BaseModel):
    open_time: int
    fecha_vela: str
    creado: str
    estrategia: str
    cierre: float
    pronostico: float
    umbral: float
    senal_modelo: str
    distancia_sma20: float
    volatilidad_20: float
    propuesta: str
    justificacion: str
    llm_valido: bool
    llm_latencia_ms: float | None
    llm_modelo: str | None
    decision_final: str
    motivo: str
    rechazada: bool
    reglas: str
    modelo_version: str
    provisional: bool


class ErrorRegistrado(BaseModel):
    id: int
    ts: str
    codigo: str
    mensaje: str
    detalle: str


class PuntoPatrimonio(BaseModel):
    fecha: str
    patrimonio: float
    efectivo: float
    btc: float
    precio_cierre: float


class VelaApi(BaseModel):
    fecha: str
    open: float
    high: float
    low: float
    close: float


class Orden(BaseModel):
    id: int
    lado: str
    estado: str
    creada: str
    ejecutar_open_time: int
    precio: float | None
    cantidad_btc: float | None
    monto_usdt: float | None
    costo_usdt: float | None
    motivo: str | None


class RiesgoResumen(BaseModel):
    max_exposicion_pct: float
    perdida_diaria_max_pct: float
    antiguedad_max_dato_horas: float
    costo_por_operacion: float
    stop_policy: str
    fallos_consecutivos: int


class ModeloInfo(BaseModel):
    nombre: str
    version: str
    delta: float
    provisional: bool


class Estado(BaseModel):
    modo: Literal["PAPER"]
    modo_datos: Literal["real", "replay"]
    simbolo: str
    estado: str
    motivo_estado: str
    ultima_vela: str | None
    proxima_ejecucion: str | None
    replay_reloj: str | None
    cartera: Cartera
    riesgo: RiesgoResumen
    modelo: ModeloInfo
    llm_modelo: str | None
    ultima_decision: Decision | None


class RespuestaCiclo(BaseModel):
    ok: bool
    mensaje: str
    fecha_vela: str | None
    duplicado: bool
    decision: Decision | None


class Control(BaseModel):
    accion: Literal["iniciar", "pausar", "detener"]
    confirmar: bool = False


class RespuestaControl(BaseModel):
    estado: str
    mensaje: str


def _decision(f: dict[str, Any] | None) -> Decision | None:
    return Decision.model_validate(f) if f else None


def create_app(
    fabrica: Callable[[Ajustes], Servicio] | None = None, ajustes_: Ajustes | None = None
) -> FastAPI:
    cfg = ajustes_ or ajustes()
    estado_app: dict[str, Servicio] = {}

    @asynccontextmanager
    async def ciclo_vida(_: FastAPI) -> AsyncIterator[None]:
        s = (fabrica or crear_servicio)(cfg)
        estado_app["s"] = s
        if s.modo == "real" and cfg.scheduler_activo:
            s.tareas.append(asyncio.create_task(bucle_diario(s)))
        yield
        for t in s.tareas:
            t.cancel()
            with suppress(asyncio.CancelledError):
                await t
        s.db.close()

    app = FastAPI(title="Agente BTC/USDT (Paper)", version=__version__, lifespan=ciclo_vida)

    def srv() -> Servicio:
        if "s" not in estado_app:
            raise HTTPException(503, "El servicio aún no ha arrancado.")
        return estado_app["s"]

    def registrar(codigo: str, mensaje: str, detalle: str) -> None:
        if "s" in estado_app:
            estado_app["s"].db.registrar_error(codigo, mensaje, detalle)
        log.warning("%s: %s (%s)", codigo, mensaje, detalle)

    auth = crear_dependencia(lambda: cfg.agent_api_key.get_secret_value(), registrar)

    @app.get("/api/salud")
    def salud() -> dict[str, str]:
        """Comprobación de vida pública (no expone datos sensibles)."""
        return {"estado": "ok", "modo": MODO, "version": __version__}

    r = APIRouter(prefix="/api", dependencies=[Depends(auth)])

    @r.get("/estado", response_model=Estado)
    def estado() -> Estado:
        s = srv()
        efectivo, btc = s.db.cartera()
        ult = s.db.uno("SELECT * FROM patrimonio ORDER BY open_time DESC LIMIT 1")
        precio = float(ult["precio_cierre"]) if ult else None
        total = efectivo + btc * precio if precio is not None else (efectivo if btc == 0 else None)
        reloj = s.reloj_replay() if s.modo == "replay" else None
        from datetime import UTC, datetime

        return Estado(
            modo="PAPER",
            modo_datos=s.modo,  # type: ignore[arg-type]
            simbolo=s.cfg.simbolo,
            estado=s.db.estado("estado", "activo"),
            motivo_estado=s.db.estado("motivo", ""),
            ultima_vela=ult["fecha"] if ult else None,
            proxima_ejecucion=s.proxima_ejecucion,
            replay_reloj=datetime.fromtimestamp(reloj / 1000, UTC).isoformat(timespec="minutes")
            if reloj
            else None,
            cartera=Cartera(
                efectivo_usdt=efectivo,
                btc=btc,
                precio_ref=precio,
                patrimonio_usdt=total,
                capital_inicial=s.riesgo.capital_inicial,
                rendimiento_pct=100 * (total / s.riesgo.capital_inicial - 1) if total is not None else None,
            ),
            riesgo=RiesgoResumen(
                max_exposicion_pct=s.riesgo.max_exposicion_pct,
                perdida_diaria_max_pct=s.riesgo.perdida_diaria_max_pct,
                antiguedad_max_dato_horas=s.riesgo.antiguedad_max_dato_horas,
                costo_por_operacion=s.riesgo.costo_por_operacion,
                stop_policy=s.riesgo.stop_policy,
                fallos_consecutivos=int(s.db.estado("fallos_consecutivos", "0") or 0),
            ),
            modelo=ModeloInfo(
                nombre=s.predictor.nombre,
                version=s.predictor.version,
                delta=s.predictor.delta,
                provisional=s.predictor.provisional,
            ),
            llm_modelo=s.llm.modelo if s.llm else None,
            ultima_decision=_decision(s.db.uno("SELECT * FROM decisiones ORDER BY open_time DESC LIMIT 1")),
        )

    @r.get("/decisiones", response_model=list[Decision])
    def decisiones(limite: int = Query(100, ge=1, le=1000)) -> list[Decision]:
        filas = srv().db.q("SELECT * FROM decisiones ORDER BY open_time DESC LIMIT ?", (limite,))
        return [Decision.model_validate(f) for f in filas]

    @r.get("/errores", response_model=list[ErrorRegistrado])
    def errores(limite: int = Query(100, ge=1, le=1000)) -> list[ErrorRegistrado]:
        filas = srv().db.q("SELECT * FROM errores ORDER BY id DESC LIMIT ?", (limite,))
        return [ErrorRegistrado.model_validate(f) for f in filas]

    @r.get("/patrimonio", response_model=list[PuntoPatrimonio])
    def patrimonio() -> list[PuntoPatrimonio]:
        filas = srv().db.q("SELECT * FROM patrimonio ORDER BY open_time")
        return [PuntoPatrimonio.model_validate(f) for f in filas]

    @r.get("/velas", response_model=list[VelaApi])
    def velas(limite: int = Query(120, ge=1, le=2000)) -> list[VelaApi]:
        filas = srv().db.q("SELECT * FROM velas ORDER BY open_time DESC LIMIT ?", (limite,))
        return [VelaApi.model_validate(f) for f in reversed(filas)]

    @r.get("/ordenes", response_model=list[Orden])
    def ordenes(limite: int = Query(100, ge=1, le=1000)) -> list[Orden]:
        filas = srv().db.q("SELECT * FROM ordenes_paper ORDER BY id DESC LIMIT ?", (limite,))
        return [Orden.model_validate(f) for f in filas]

    @r.post("/ciclo", response_model=RespuestaCiclo)
    def ciclo() -> RespuestaCiclo:
        res = srv().ciclo_manual()
        return RespuestaCiclo(
            ok=res.ok,
            mensaje=res.mensaje,
            fecha_vela=res.fecha_vela,
            duplicado=res.duplicado,
            decision=_decision(res.decision),
        )

    @r.post("/control", response_model=RespuestaControl)
    def control(c: Control) -> RespuestaControl:
        s = srv()
        if c.accion in {"pausar", "detener"} and not c.confirmar:
            raise HTTPException(400, f"Confirma la acción '{c.accion}' (confirmar=true).")
        msg = {"iniciar": s.agente.iniciar, "pausar": s.agente.pausar, "detener": s.agente.detener}[
            c.accion
        ]()
        return RespuestaControl(estado=s.agente.estado(), mensaje=msg)

    @r.get("/llm")
    def llm_info() -> dict[str, object]:
        s = srv()
        if s.llm is None:
            return {"modelo": None, "mensaje": "Este servicio corre sin LLM."}
        try:
            return s.llm.info()
        except ErrorLLM as e:
            s.db.registrar_error(e.codigo, e.mensaje)
            raise HTTPException(503, e.mensaje) from e

    app.include_router(r)
    return app


app = create_app()
