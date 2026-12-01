"""Gateway HTTP/WebSocket (FastAPI). Capa de API: no importa el broker ni el motor; habla solo con el servicio.

- Modo único de ejecución: PAPER. No existe ninguna ruta ni cliente de órdenes reales; intentar activarlos (POST /api/modo
  con un modo distinto de "paper" o rutas tipo /real, /live, /api/v3/order) devuelve 403 y queda registrado.
- Todas las rutas salvo /api/salud exigen X-API-Key (comparación en tiempo constante). El WebSocket /ws se autentica con
  el primer mensaje {"tipo": "auth", "clave": ...}.
- Errores uniformes: {"error": {"codigo", "mensaje", "detalle"}}.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from typing import Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app import __version__
from app import indicadores as I
from app.config import RAIZ, Ajustes, ajustes
from app.ejecucion.tipos import ErrorOrden, Lado, SolicitudEntrada, TipoOrden
from app.esquemas import (
    DecisionDetalle,
    DecisionResumen,
    ErrorRegistrado,
    Estado,
    Metricas,
    OperacionCerrada,
    RegistroBitacora,
    RespuestaVelas,
    VerificacionBitacora,
)
from app.seguridad import crear_dependencia
from app.servicio import Servicio, bucle_programado, bucle_vela_en_curso, crear_servicio

MODO = "PAPER"
log = logging.getLogger(__name__)
RUTAS_PROHIBIDAS = re.compile(r"(/real\b|/live\b|/api/v3/order|/ordenes/real|/broker/real)", re.IGNORECASE)


class ErrorApi(BaseModel):
    codigo: str
    mensaje: str
    detalle: Any = None


class Salud(BaseModel):
    estado: str
    modo: Literal["PAPER"]
    version: str


class Control(BaseModel):
    accion: Literal["pausar", "reanudar", "kill_switch", "rearmar"]
    confirmar: bool = False


class SolicitudModo(BaseModel):
    modo: str


class OrdenManual(BaseModel):
    """Entrada Paper manual (humana). Pasa por la MISMA validación y el MISMO riesgo que las del agente."""

    simbolo: str = Field(examples=["BTCUSDT"])
    lado: str = Field(examples=["LARGO"])
    tipo: Literal["mercado", "limite"] = "mercado"
    cantidad: float = Field(gt=0)
    sl: float = Field(gt=0)
    tp: float = Field(gt=0)
    precio_limite: float | None = None


class RespuestaSimple(BaseModel):
    ok: bool
    mensaje: str
    estado: str | None = None


class Conexiones:
    """WebSocket: clientes autenticados; los eventos del orquestador (hilo) se reenvían al bucle asyncio."""

    def __init__(self) -> None:
        self.clientes: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def publicar(self, tipo: str, datos: dict[str, Any]) -> None:
        if self.loop is None:
            return
        msg = json.dumps({"tipo": tipo, "datos": datos}, default=str)
        for ws in list(self.clientes):
            asyncio.run_coroutine_threadsafe(self._enviar(ws, msg), self.loop)

    async def _enviar(self, ws: WebSocket, msg: str) -> None:
        try:
            await ws.send_text(msg)
        except (WebSocketDisconnect, RuntimeError):
            self.clientes.discard(ws)


def create_app(
    fabrica: Callable[[Ajustes], Servicio] | None = None, ajustes_: Ajustes | None = None
) -> FastAPI:
    cfg = ajustes_ or ajustes()
    estado_app: dict[str, Servicio] = {}
    conexiones = Conexiones()

    @asynccontextmanager
    async def ciclo_vida(_: FastAPI) -> AsyncIterator[None]:
        s = (fabrica or crear_servicio)(cfg)
        estado_app["s"] = s
        conexiones.loop = asyncio.get_running_loop()
        s.orq.oyentes.append(conexiones.publicar)
        if s.clave_efimera:
            # clave local, efímera y solo de replay (no protege nada real): se muestra para poder entrar a la demo
            print(
                "\n=== MODO REPLAY SIN CLAVES ===\nAbre http://127.0.0.1:8000 y entra con la clave efímera de esta sesión:\n"
                f"    {s.clave}\n(también en data/clave_demo.txt; cambia en cada arranque; nunca se versiona)\n",
                flush=True,
            )
        if s.modo == "real" and cfg.scheduler_activo:
            s.tareas += [
                asyncio.create_task(bucle_programado(s)),
                asyncio.create_task(bucle_vela_en_curso(s)),
            ]
        yield
        for t in s.tareas:
            t.cancel()
            with suppress(asyncio.CancelledError):
                await t
        s.orq.db.close()

    app = FastAPI(
        title="Agente BTC/USDT (Paper)",
        version=__version__,
        lifespan=ciclo_vida,
        description="Gateway del agente. Solo PAPER: no existe ninguna ruta de órdenes reales.",
    )

    def srv() -> Servicio:
        if "s" not in estado_app:
            raise HTTPException(503, "El servicio aún no ha arrancado.")
        return estado_app["s"]

    def registrar(codigo: str, mensaje: str, detalle: str) -> None:
        if "s" in estado_app:
            estado_app["s"].orq.db.error(codigo, mensaje, detalle)

    auth = crear_dependencia(
        lambda: srv().clave if "s" in estado_app else cfg.agent_api_key.get_secret_value(), registrar
    )

    # ------------------------------------------------------------------ errores uniformes
    @app.exception_handler(HTTPException)
    async def _http(_: Request, e: HTTPException) -> JSONResponse:
        codigos = {
            400: "peticion_invalida",
            401: "auth_ausente",
            403: "prohibido",
            404: "no_encontrado",
            409: "conflicto",
            422: "validacion",
            503: "no_disponible",
        }
        return JSONResponse(
            {
                "error": {
                    "codigo": codigos.get(e.status_code, "error"),
                    "mensaje": str(e.detail),
                    "detalle": None,
                }
            },
            status_code=e.status_code,
            headers=getattr(e, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _val(_: Request, e: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "codigo": "validacion",
                    "mensaje": "Datos de entrada inválidos.",
                    "detalle": json.loads(json.dumps(e.errors(), default=str)),
                }
            },
            status_code=422,
        )

    @app.middleware("http")
    async def bloquear_rutas_reales(request: Request, call_next: Callable[[Request], Any]) -> Any:
        if RUTAS_PROHIBIDAS.search(request.url.path):
            if "s" in estado_app:
                estado_app["s"].orq.intento_prohibido(
                    f"{request.method} {request.url.path}", request.client.host if request.client else "?"
                )
            return JSONResponse(
                {
                    "error": {
                        "codigo": "modo_real_bloqueado",
                        "mensaje": "Ruta de órdenes reales inexistente y bloqueada: esta app solo opera en PAPER.",
                        "detalle": None,
                    }
                },
                status_code=403,
            )
        return await call_next(request)

    @app.get("/api/salud", response_model=Salud)
    def salud() -> Salud:
        """Comprobación de vida pública (no expone datos sensibles)."""
        return Salud(estado="ok", modo="PAPER", version=__version__)

    r = APIRouter(prefix="/api", dependencies=[Depends(auth)])

    @r.get("/estado", response_model=Estado)
    def estado() -> dict[str, Any]:
        """Estado del agente, cartera, posición con su bracket, riesgo, modelo, agentes y fuente de datos."""
        s = srv()
        o = s.orq
        curva = o.sesion.curva
        precio = curva[-1][1] if curva else None
        reloj = s.reloj_replay() if s.modo == "replay" else None
        from datetime import UTC, datetime

        return {
            "modo": MODO,
            "modo_datos": s.modo,
            "simbolo": "BTCUSDT",
            "temporalidad": s.temporalidad,
            "estado": o.estado,
            "kill_switch": o.sesion.kill_switch,
            "pausado": getattr(o.sesion, "pausado", False),
            "ultima_vela": o.db.q("SELECT fecha FROM decisiones ORDER BY open_time DESC LIMIT 1")[0]["fecha"]
            if o.sesion.ultimo_open_time
            else None,
            "proxima_ejecucion": s.proxima_ejecucion,
            "replay_reloj": datetime.fromtimestamp(reloj / 1000, UTC).isoformat(timespec="minutes")
            if reloj
            else None,
            "fuente": {"descripcion": o.fuente.descripcion, "estado": s.estado_fuente},
            "cartera": {
                "efectivo": o.broker.e.efectivo,
                "patrimonio": precio,
                "capital_inicial": o.rsg.capital_inicial,
                "pico": o.sesion.pico,
                "racha_perdidas": o.sesion.racha,
            },
            "posicion": o.posicion(),
            "pendiente": o.pendiente(),
            "riesgo": o.rsg.model_dump(),
            "costos": {"escenario": o.escenario_costos, **o.costos.model_dump()},
            "modelo": {
                "nombre": o.modelo.nombre,
                "version": o.modelo.version,
                "usable": o.modelo.usable,
                "umbral": o.modelo.umbral,
            },
            "agentes": {
                "activos": o.cfg_ag.activo,
                "llm": getattr(o.llm, "modelo", None),
                "pesos": o.pesos,
                "auditoria": o.db.get("auditoria_agentes", {}),
            },
            "vela_en_curso": s.vela_en_curso,
        }

    @r.get("/velas", response_model=RespuestaVelas)
    def velas(limite: int = Query(300, ge=50, le=2000)) -> dict[str, Any]:
        """Velas CERRADAS con indicadores (SMA20/50, Bollinger, VWAP20, RSI14, MACD) y la vela en curso etiquetada."""
        s = srv()
        filas = list(
            reversed(s.orq.db.q("SELECT * FROM velas ORDER BY open_time DESC LIMIT ?", (limite + 400,)))
        )
        h, l, c, v = ([f[k] for f in filas] for k in ("high", "low", "close", "volume"))
        bb_i, _, bb_s = I.bollinger(c, 20, 2)
        m, sg, hi = I.macd(c)
        series = {
            "sma20": I.sma(c, 20),
            "sma50": I.sma(c, 50),
            "bb_inf": bb_i,
            "bb_sup": bb_s,
            "vwap20": I.vwap(h, l, c, v, 20),
            "rsi14": I.rsi(c, 14),
            "macd": m,
            "macd_senal": sg,
            "macd_hist": hi,
        }
        k0 = max(0, len(filas) - limite)

        def lim(a: Any) -> list[float | None]:
            return [None if x != x else round(float(x), 4) for x in a[k0:]]

        return {
            "velas": [
                {
                    "t": f["open_time"] // 1000,
                    "fecha": f["fecha"],
                    "open": f["open"],
                    "high": f["high"],
                    "low": f["low"],
                    "close": f["close"],
                    "volume": f["volume"],
                }
                for f in filas[k0:]
            ],
            "indicadores": {k: lim(a) for k, a in series.items()},
            "en_curso": s.vela_en_curso,
            "nota": "Solo velas cerradas deciden; la vela en curso se muestra etiquetada y nunca se usa para decidir.",
        }

    @r.get("/decisiones", response_model=list[DecisionResumen])
    def decisiones(
        limite: int = Query(100, ge=1, le=1000), solo_candidatas: bool = False
    ) -> list[dict[str, Any]]:
        sql = "SELECT open_time, fecha, accion, motivo, bitacora_seq FROM decisiones"
        sql += " WHERE accion NOT IN ('sin_senal','sin_datos','en_posicion')" if solo_candidatas else ""
        return srv().orq.db.q(sql + " ORDER BY open_time DESC LIMIT ?", (limite,))

    @r.get("/decisiones/{open_time}", response_model=DecisionDetalle)
    def decision(open_time: int) -> dict[str, Any]:
        """Traza completa («Reflejo»): velas, features, modelo, agentes, coordinación, riesgo y orden."""
        f = srv().orq.db.q("SELECT * FROM decisiones WHERE open_time=?", (open_time,))
        if not f:
            raise HTTPException(404, f"No hay decisión para open_time={open_time}.")
        return {
            **{k: f[0][k] for k in ("open_time", "fecha", "accion", "motivo", "bitacora_seq")},
            "traza": json.loads(f[0]["registro"]),
        }

    @r.get("/operaciones", response_model=list[OperacionCerrada])
    def operaciones() -> list[dict[str, Any]]:
        from dataclasses import asdict

        return [
            {**asdict(op), "lado": op.lado.value, "r": op.r_multiple}
            for op in reversed(srv().orq.broker.e.operaciones)
        ]

    @r.get("/metricas", response_model=Metricas)
    def metricas() -> dict[str, Any]:
        """Métricas del paper (con costos) y del backtest/prueba sellada (docs/MODELO.md)."""
        s = srv()
        bt = None
        reg = (
            sorted(p for p in (RAIZ / "ml" / "registro").glob("*.json") if not p.name.startswith("rapido_"))
            if (RAIZ / "ml" / "registro").exists()
            else []
        )
        if reg:
            d = json.loads(reg[-1].read_text(encoding="utf-8"))
            bt = {k: v.get("regla_tecnica") for k, v in d.get("backtests", {}).items()}
        paper = {
            k: (None if isinstance(v, float) and v != v or v in (float("inf"), float("-inf")) else v)
            for k, v in s.orq.metricas().items()
        }
        return {"paper": paper, "backtest": bt, "curva": s.orq.sesion.curva[-2000:]}

    @r.get("/errores", response_model=list[ErrorRegistrado])
    def errores(limite: int = Query(100, ge=1, le=1000)) -> list[dict[str, Any]]:
        return srv().orq.db.q("SELECT * FROM errores ORDER BY id DESC LIMIT ?", (limite,))

    @r.get("/bitacora", response_model=list[RegistroBitacora])
    def bitacora(
        desde: int = Query(1, ge=1), limite: int = Query(100, ge=1, le=1000), tipo: str | None = None
    ) -> list[dict[str, Any]]:
        return [x.__dict__ for x in srv().orq.db.bitacora.registros(desde, tipo, limite)]

    @r.get("/bitacora/verificar", response_model=VerificacionBitacora)
    def bitacora_verificar() -> dict[str, Any]:
        return srv().orq.db.bitacora.verificar().__dict__

    @r.get("/bitacora/exportar")
    def bitacora_exportar(formato: Literal["json", "csv"] = "json") -> PlainTextResponse:
        cuerpo = srv().orq.db.bitacora.exportar(formato)
        return PlainTextResponse(
            cuerpo,
            media_type="application/json" if formato == "json" else "text/csv",
            headers={"Content-Disposition": f"attachment; filename=bitacora.{formato}"},
        )

    @r.post("/ciclo", response_model=RespuestaSimple)
    async def ciclo() -> RespuestaSimple:
        """Ciclo manual (en replay avanza UNA vela histórica cerrada)."""
        res = await asyncio.to_thread(srv().ciclo_manual)
        return RespuestaSimple(ok=res.ok, mensaje=res.mensaje, estado=srv().orq.estado)

    @r.post("/control", response_model=RespuestaSimple)
    def control(c: Control) -> RespuestaSimple:
        """Controles humanos: pausar / reanudar / kill_switch / rearmar. Todos exigen confirmar=true."""
        if not c.confirmar:
            raise HTTPException(400, f"Confirma la acción '{c.accion}' (confirmar=true).")
        msg = srv().orq.control(c.accion)
        return RespuestaSimple(ok=True, mensaje=msg, estado=srv().orq.estado)

    @r.post("/modo", response_model=RespuestaSimple)
    def modo(m: SolicitudModo, request: Request) -> RespuestaSimple:
        """Solo se acepta 'paper'. Cualquier otro modo (real, live…) se rechaza con 403 y queda registrado."""
        if m.modo.strip().lower() != "paper":
            srv().orq.intento_prohibido(
                f"activar modo '{m.modo}'", request.client.host if request.client else "?"
            )
            raise HTTPException(
                403, "Modo real bloqueado: esta app solo opera en PAPER y no tiene adaptador de broker real."
            )
        return RespuestaSimple(
            ok=True, mensaje="La app ya está en modo PAPER (único modo).", estado=srv().orq.estado
        )

    @r.post("/paper/ordenes", response_model=RespuestaSimple)
    def orden_paper(o: OrdenManual) -> RespuestaSimple:
        """Entrada Paper manual con bracket. Valida símbolo, lado, cantidad (paso), tick, SL/TP coherentes y riesgo."""
        s = srv()
        orq = s.orq
        motivos = []
        if o.simbolo != "BTCUSDT":
            motivos.append(f"Símbolo {o.simbolo!r} no permitido (solo BTCUSDT).")
        if o.lado not in {x.value for x in Lado}:
            motivos.append(f"Lado {o.lado!r} inválido (LARGO).")
        if orq.sesion.kill_switch or getattr(orq.sesion, "pausado", False):
            motivos.append("Kill switch o pausa activos: entradas bloqueadas por el riesgo.")
        curva = orq.sesion.curva
        if not curva or orq.sesion.ultimo_open_time is None:
            motivos.append("Aún no hay una vela cerrada procesada como referencia.")
        if motivos:
            orq.db.error("orden_rechazada", "; ".join(motivos), o.model_dump_json())
            raise HTTPException(422, "; ".join(motivos))
        ref = orq.db.q("SELECT close FROM velas WHERE open_time=?", (orq.sesion.ultimo_open_time,))[0][
            "close"
        ]
        sol = SolicitudEntrada(
            f"manual:{orq.sesion.ultimo_open_time}",
            Lado(o.lado),
            TipoOrden(o.tipo),
            o.cantidad,
            o.sl,
            o.tp,
            ref,
            int(orq.sesion.ultimo_open_time or 0),
            orq.est.horizonte_velas,
            o.precio_limite,
            orq.est.expiracion_velas,
        )
        try:
            est = orq.broker.enviar(sol)
        except ErrorOrden as e:
            orq.db.error("orden_rechazada", "; ".join(e.motivos), o.model_dump_json())
            raise HTTPException(422, "; ".join(e.motivos)) from e
        with orq.db.tx() as con:
            orq.db.bitacora.registrar(
                "orden", {"tipo": "entrada_manual_enviada", "orden": o.model_dump(), "estimacion": est}
            )
            orq._guardar(con)
        return RespuestaSimple(
            ok=True,
            mensaje=f"Entrada Paper enviada (RR neto {est['rr_neto']:.2f}); se ejecuta en la próxima apertura.",
            estado=orq.estado,
        )

    app.include_router(r)

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        """Tiempo real backend → navegador. Primer mensaje: {"tipo":"auth","clave":"..."}; luego eventos y latidos."""
        await websocket.accept()
        try:
            primero = json.loads(await asyncio.wait_for(websocket.receive_text(), timeout=5))
        except (TimeoutError, ValueError, WebSocketDisconnect):
            await websocket.close(code=4401)
            return
        clave = str(primero.get("clave", "")) if isinstance(primero, dict) else ""
        if "s" not in estado_app or not hmac.compare_digest(clave.encode(), srv().clave.encode()):
            registrar("auth_incorrecta", "WebSocket con clave ausente o incorrecta rechazado.", "ws")
            await websocket.send_text(json.dumps({"tipo": "error", "datos": {"mensaje": "Clave incorrecta"}}))
            await websocket.close(code=4403)
            return
        conexiones.clientes.add(websocket)
        await websocket.send_text(
            json.dumps({"tipo": "hola", "datos": {"estado": srv().orq.estado, "modo_datos": srv().modo}})
        )
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(websocket.receive_text(), timeout=15)
                    if msg == "ping":
                        await websocket.send_text(json.dumps({"tipo": "pong", "datos": {}}))
                except TimeoutError:
                    await websocket.send_text(
                        json.dumps({"tipo": "latido", "datos": {"estado": srv().orq.estado}})
                    )
        except (WebSocketDisconnect, RuntimeError):
            conexiones.clientes.discard(websocket)

    dist = RAIZ / "frontend" / "dist"
    if dist.exists():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
    return app


app = create_app()
