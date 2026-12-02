"""Orquestador del agente (capa de servicio): une datos → bucle común → agentes → broker Paper → bitácora.

Por cada vela CERRADA nueva (idempotente por open_time; tras un reinicio procesa las que falten, en orden):
  1. velas cerradas validadas (activo, temporalidad, orden, huecos, antigüedad)
  2. lectura de indicadores y features (mismas definiciones que el entrenamiento)
  3. regla técnica + riesgo determinista proponen y limitan; tamaño fijo/Kelly; SL/TP antes de entrar
  4. agentes de IA: solo confirman / vetan / se abstienen (respaldo determinista si fallan)
  5. riesgo con veto vinculante y validación de la orden
  6. PaperBroker (motor compartido con el backtest) + persistencia del estado
  7. registro completo en la bitácora con hash encadenado (reconstruible con scripts/reconstruir_decision.py)
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, Protocol

import numpy as np

from app.agentes import ROLES, ConfigAgentes, PanelAgentes, ajustar_pesos
from app.almacen import Almacen
from app.bitacora import canonico, sha256
from app.broker import PaperBroker, crear_broker
from app.config import RAIZ
from app.ejecucion.bucle import ContextoEntrada, RegistroPaso, Sesion, VotoDecisor, confirmar_siempre
from app.ejecucion.tipos import Costos
from app.estrategia import ConfigEstrategia
from app.features import NOMBRES, matriz
from app.llm import ClienteOllama, ErrorLLM
from app.metricas import resumir, wilson
from app.mexc import INTERVALOS_MS, ClienteMexc, ErrorDatos, Vela, detectar_huecos, validar_antiguedad
from app.riesgo_final import ConfigRiesgoFinal

log = logging.getLogger(__name__)
ERRORES_INFRA = {"api_no_disponible", "limite_tasa", "sin_datos"}
CAMPOS_SESION = [
    "ultimo_open_time",
    "indice",
    "pico",
    "dia_actual",
    "patrimonio_inicio_dia",
    "racha",
    "pausa_hasta",
    "pausa_drawdown",
    "kill_switch",
    "pausado",
]


class FuenteVelas(Protocol):
    descripcion: str

    def cerradas(self, ahora_ms: int, cantidad: int) -> list[Vela]: ...
    def en_curso(self, ahora_ms: int) -> Vela | None: ...


class FuenteMexcVivo:
    descripcion = "MEXC REST (datos públicos, sondeo)"

    def __init__(self, cliente: ClienteMexc, temporalidad: str) -> None:
        self.cliente, self.tf = cliente, temporalidad

    def cerradas(self, ahora_ms: int, cantidad: int) -> list[Vela]:
        return self.cliente.velas("BTCUSDT", self.tf, cantidad, validar=False)

    def en_curso(self, ahora_ms: int) -> Vela | None:
        return self.cliente.vela_en_curso("BTCUSDT", self.tf)


class FuenteHistorica:
    """Replay/demo: velas históricas (fixtures locales, sin internet). Solo entrega las cerradas antes del reloj simulado."""

    descripcion = "fixtures locales (REPLAY, sin internet)"

    def __init__(self, velas: list[Vela]) -> None:
        self.velas = velas
        self._t = [v.close_time for v in velas]

    def cerradas(self, ahora_ms: int, cantidad: int) -> list[Vela]:
        import bisect

        k = bisect.bisect_right(self._t, ahora_ms)
        return self.velas[max(0, k - cantidad) : k]

    def en_curso(self, ahora_ms: int) -> Vela | None:
        return None


@dataclass
class InfoModelo:
    nombre: str
    version: str
    usable: bool
    umbral: float | None
    temporalidad: str
    predictor: Any = None  # ml.modelos.ModeloEntrenado (solo lectura de probabilidades)


def cargar_modelo(tf: str) -> InfoModelo:
    meta_p = RAIZ / "models" / "final" / f"modelo_{tf}.json"
    if not meta_p.exists():
        return InfoModelo("ninguno", "—", False, None, tf)
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    pred = None
    art = RAIZ / "models" / "final" / f"modelo_{tf}.joblib"
    if art.exists():
        if str(RAIZ) not in sys.path:
            sys.path.insert(0, str(RAIZ))  # el artefacto referencia clases de ml.modelos
        import joblib

        try:
            pred = joblib.load(art)["modelo"]
        except (ImportError, ModuleNotFoundError, KeyError, EOFError) as e:
            log.warning("No se pudo cargar %s (%s); el modelo queda solo como metadato.", art.name, e)
    return InfoModelo(meta["modelo"], meta["registro"], bool(meta["usable"]), meta["umbral"], tf, pred)


def coef_curso() -> tuple[Any, Any, Any, float] | None:
    p = RAIZ / "models" / "provisional" / "modelo_provisional.json"
    if not p.exists():
        return None
    m = json.loads(p.read_text(encoding="utf-8"))
    return np.array(m["media_x"]), np.array(m["desv_x"]), np.array(m["coef"]), float(m["intercepto"])


def hash_config() -> str:
    h = hashlib.sha256()
    for n in ("estrategia.yaml", "risk.yaml", "costos.yaml", "agentes.yaml"):
        p = RAIZ / "config" / n
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def hash_velas(velas: list[Vela]) -> str:
    return sha256(canonico([[v.open_time, v.open, v.high, v.low, v.close, v.volume] for v in velas]))


@dataclass
class ResultadoCiclo:
    ok: bool
    mensaje: str
    procesadas: list[str]
    duplicado: bool = False


class Orquestador:
    def __init__(
        self,
        almacen: Almacen,
        fuente: FuenteVelas,
        est: ConfigEstrategia,
        rsg: ConfigRiesgoFinal,
        costos: tuple[str, Costos],
        cfg_agentes: ConfigAgentes,
        llm: Any | None,
        modelo: InfoModelo,
        reloj_ms: Callable[[], int] = lambda: int(time.time() * 1000),
        fallos_para_pausar: int = 3,
    ) -> None:
        self.db, self.fuente, self.est, self.rsg = almacen, fuente, est, rsg
        self.escenario_costos, self.costos = costos
        self.cfg_ag, self.llm, self.modelo, self.reloj_ms = cfg_agentes, llm, modelo, reloj_ms
        self.fallos_para_pausar = fallos_para_pausar
        self.paso_ms = INTERVALOS_MS[est.temporalidad]
        self._lock = (
            threading.RLock()
        )  # reentrante: el ciclo puede pausar (control) sin bloquearse a sí mismo
        self.coef = coef_curso()
        self.config_hash = hash_config()
        self.oyentes: list[Callable[[str, dict[str, Any]], None]] = []
        self.broker: PaperBroker = crear_broker(
            "paper",
            rsg.capital_inicial,
            self.costos,
            rsg.reglas(),
            participacion_max=est.participacion_max_volumen,
            rr_neto_min=est.rr_neto_min,
        )
        if (m := self.db.get("motor")) is not None:
            self.broker.cargar_dict(m)
        self.pesos: dict[str, float] = self.db.get("pesos", dict(cfg_agentes.pesos_iniciales))
        self.panel = PanelAgentes(llm if cfg_agentes.activo else None, cfg_agentes, self.pesos)
        self.sesion = Sesion(self.broker, est, rsg, self.costos, decisor=self._decidir)
        self.sesion.pausado = False
        for k, v in (self.db.get("sesion") or {}).items():
            setattr(self.sesion, k, v)
        self.sesion.curva = [tuple(x) for x in self.db.get("curva", [])]
        self._ultimo_detalle: dict[str, Any] | None = None
        self._ventana: list[Vela] = []

    # ------------------------------------------------------------------ notificaciones (WebSocket)
    def _emitir(self, tipo: str, datos: dict[str, Any]) -> None:
        for f in list(self.oyentes):
            try:
                f(tipo, datos)
            except RuntimeError as e:  # un oyente caído no detiene el ciclo
                log.warning("Oyente de eventos falló: %s", e)

    # ------------------------------------------------------------------ estado
    @property
    def estado(self) -> str:
        if self.sesion.kill_switch:
            return "kill_switch"
        if getattr(self.sesion, "pausado", False):
            return "pausado"
        return "activo"

    def _guardar(self, con: Any) -> None:
        self.db.set(
            con,
            motor=self.broker.a_dict(),
            sesion={k: getattr(self.sesion, k) for k in CAMPOS_SESION},
            curva=self.sesion.curva[-5000:],
            pesos=self.pesos,
        )

    # ------------------------------------------------------------------ controles humanos (bitácora)
    def control(self, accion: str, origen: str = "humano") -> str:
        with self._lock:
            if accion == "pausar":
                self.sesion.pausado = True
                msg = "Agente pausado: no abrirá nuevas posiciones; las abiertas conservan su SL/TP."
            elif accion == "reanudar":
                self.sesion.pausado = False
                self.db.set(fallos_consecutivos=0)
                msg = "Agente reanudado: volverá a evaluar entradas en la próxima vela cerrada."
            elif accion == "kill_switch":
                msg = self.sesion.activar_kill_switch()
            elif accion == "rearmar":
                msg = self.sesion.rearmar()
            else:
                raise ValueError(f"Acción de control desconocida: {accion}")
            with self.db.tx() as con:
                self._guardar(con)
            self.db.bitacora.registrar(
                "control", {"accion": accion, "origen": origen, "mensaje": msg, "estado": self.estado}
            )
        self._emitir("estado", {"estado": self.estado, "mensaje": msg})
        return msg

    def intento_prohibido(self, que: str, origen: str) -> None:
        msg = f"Intento de {que} BLOQUEADO: la app solo opera en PAPER y no existe ruta de órdenes reales."
        self.db.error("modo_real_bloqueado", msg, origen)
        self.db.bitacora.registrar("intento_prohibido", {"que": que, "origen": origen})

    # ------------------------------------------------------------------ decisor (modelo + agentes)
    def _stats_regla(self) -> dict[str, Any]:
        """Acierto histórico de la regla que se muestra a los agentes.

        Con pocas operaciones paper el acierto observado es ruido (n = 1 → 0 % o 100 %) y, si los agentes vetan por él, la
        muestra nunca crece (círculo vicioso detectado en la evaluación). Por eso se usa el backtest de DESARROLLO (anterior a
        la prueba sellada) hasta tener ≥ kelly_min_operaciones operaciones paper cerradas, el mismo mínimo que usa Kelly.
        """
        ops = self.broker.e.operaciones
        if len(ops) >= self.rsg.kelly_min_operaciones:
            g = sum(o.pnl_neto > 0 for o in ops)
            return {
                "acierto": round(g / len(ops), 3),
                "wilson95": [round(x, 3) for x in wilson(g, len(ops))],
                "n_operaciones": len(ops),
                "fuente": "operaciones paper cerradas",
            }
        reg = sorted((RAIZ / "ml" / "registro").glob("*.json")) if (RAIZ / "ml" / "registro").exists() else []
        for r in reg:
            if r.name.startswith("rapido_"):
                continue
            d = json.loads(r.read_text(encoding="utf-8"))
            bt = d.get("backtests", {}).get("desarrollo_oos/realista", {}).get("regla_tecnica")
            if bt:
                return {
                    "acierto": round(bt["win_rate"], 3),
                    "wilson95": [round(bt["wilson_inf"], 3), round(bt["wilson_sup"], 3)],
                    "n_operaciones": bt["operaciones"],
                    "fuente": "backtest de desarrollo (anterior a la prueba sellada)",
                }
        return {"acierto": None, "wilson95": None, "n_operaciones": 0, "fuente": "sin historial"}

    def probabilidad_modelo(self, velas: list[Vela]) -> tuple[float | None, list[float], str]:
        X = matriz(velas, self.coef)
        fila = X[-1]
        h = sha256(canonico([None if not np.isfinite(x) else round(float(x), 12) for x in fila]))
        if self.modelo.predictor is None or not np.all(np.isfinite(fila)):
            return None, fila.tolist(), h
        p = float(self.modelo.predictor.predecir(X, np.array([len(X) - 1]))[0])
        return p, fila.tolist(), h

    def _decidir(self, ctx: ContextoEntrada) -> VotoDecisor:
        p, _, _ = self.probabilidad_modelo(ctx.velas)
        if self.modelo.usable and self.modelo.umbral is not None and (p is None or p <= self.modelo.umbral):
            return VotoDecisor(False, p, {"modo": "modelo", "motivo": f"p={p} ≤ umbral {self.modelo.umbral}"})
        historial = self._stats_regla()
        curva = self.sesion.curva
        dd = 100 * (curva[-1][1] / self.sesion.pico - 1) if curva else 0.0
        self.panel.extra = {
            "temporalidad": self.est.temporalidad,
            "fecha_vela": ctx.velas[-1].fecha_hora,
            "p_modelo": p,
            "modelo_usable": self.modelo.usable,
            "historial_regla": historial,
            "drawdown_actual": f"{dd:.2f} % desde el máximo de patrimonio",
            "racha": self.sesion.racha,
        }
        self.panel.pesos = self.pesos
        voto = self.panel(ctx) if self.cfg_ag.activo else confirmar_siempre(ctx)
        voto.detalle["modelo"] = {
            "nombre": self.modelo.nombre,
            "version": self.modelo.version,
            "usable": self.modelo.usable,
            "umbral": self.modelo.umbral,
            "p": p,
        }
        return voto

    # ------------------------------------------------------------------ ciclo
    def ciclo(self) -> ResultadoCiclo:
        if not self._lock.acquire(blocking=False):
            return ResultadoCiclo(
                False, "Ya hay un ciclo en curso; la petición duplicada se ignora.", [], True
            )
        try:
            return self._ciclo()
        finally:
            self._lock.release()

    def _fallo(self, codigo: str, mensaje: str) -> ResultadoCiclo:
        self.db.error(codigo, mensaje)
        fallos = int(self.db.get("fallos_consecutivos", 0)) + 1
        self.db.set(fallos_consecutivos=fallos)
        if not getattr(self.sesion, "pausado", False) and (
            codigo in ERRORES_INFRA or fallos >= self.fallos_para_pausar
        ):
            self.sesion.pausado = True
            with self.db.tx() as con:
                self._guardar(con)
            self.db.bitacora.registrar(
                "control", {"accion": "pausar", "origen": "automatico", "motivo": mensaje}
            )
            mensaje += " Nuevas entradas PAUSADAS; reanuda desde la UI cuando se resuelva."
        self._emitir("error", {"codigo": codigo, "mensaje": mensaje})
        return ResultadoCiclo(False, mensaje, [])

    def _ciclo(self) -> ResultadoCiclo:
        ahora = self.reloj_ms()
        try:
            velas = self.fuente.cerradas(ahora, self.est.ventana_indicadores + 60)
            if not velas:
                raise ErrorDatos("sin_datos", "La fuente no devolvió velas cerradas.")
            validar_antiguedad(velas[-1], ahora, self.rsg.antiguedad_max_velas * self.paso_ms / 3_600_000)
        except ErrorDatos as e:
            return self._fallo(e.codigo, e.mensaje)
        for h in detectar_huecos(velas, self.est.temporalidad)[-3:]:
            self.db.error(
                "hueco_datos", f"Hueco en los datos sin rellenar: {h[2]} vela(s) entre {h[0]} y {h[1]}."
            )
        self.db.guardar_velas(velas)
        ultimo = self.sesion.ultimo_open_time
        nuevas = [i for i, v in enumerate(velas) if ultimo is None or v.open_time > ultimo]
        if ultimo is None:
            nuevas = nuevas[-1:]  # primer arranque: empieza en la última vela cerrada
        if not nuevas:
            self.db.error(
                "evento_duplicado",
                f"Ciclo repetido: la vela {velas[-1].fecha_hora} ya fue procesada (idempotente).",
            )
            return ResultadoCiclo(
                True, f"La vela {velas[-1].fecha_hora} ya fue procesada; no se duplica.", [], True
            )
        procesadas = []
        for i in nuevas:
            ventana = velas[max(0, i + 1 - self.est.ventana_indicadores) : i + 1]
            reg = self.sesion.paso(ventana, ahora)
            self._registrar(reg, ventana)
            procesadas.append(reg.fecha)
        self.db.set(fallos_consecutivos=0)
        self._emitir("ciclo", {"procesadas": procesadas})
        return ResultadoCiclo(
            True, f"Procesadas {len(procesadas)} vela(s): {', '.join(procesadas[-3:])}.", procesadas
        )

    def _registrar(self, reg: RegistroPaso, ventana: list[Vela]) -> None:
        p: float | None = None
        feats: list[float] = []
        fh = ""
        if reg.lectura is not None:
            p, feats, fh = self.probabilidad_modelo(ventana)
        agentes = (reg.voto or {}).get("agentes") or []
        todos_fallan = bool(agentes) and all(
            not a["valido"] and a.get("error") != "LLM desactivado" for a in agentes
        )
        traza = {
            "open_time": reg.open_time,
            "vela": reg.fecha,
            "accion": reg.accion,
            "motivo": reg.motivo,
            "modo": self.db.modo,
            "temporalidad": self.est.temporalidad,
            "config_sha256_16": self.config_hash,
            "costos": {"escenario": self.escenario_costos, **self.costos.model_dump()},
            "velas": {
                "desde": ventana[0].fecha_hora,
                "hasta": ventana[-1].fecha_hora,
                "n": len(ventana),
                "sha256": hash_velas(ventana),
                "regla": "solo velas cerradas; ventana fija contigua",
            },
            "lectura": reg.lectura,
            "features": {
                "nombres": NOMBRES,
                "valores": [None if x is None or not np.isfinite(x) else x for x in feats],
                "sha256": fh,
            },
            "modelo": {
                "nombre": self.modelo.nombre,
                "version": self.modelo.version,
                "usable": self.modelo.usable,
                "umbral": self.modelo.umbral,
                "p": p,
            },
            "pesos_agentes": dict(self.pesos),
            "voto": reg.voto,
            "chequeos_riesgo": reg.chequeos_riesgo,
            "tamano": reg.tamano,
            "orden": reg.orden,
            "eventos": reg.eventos,
            "patrimonio": reg.patrimonio,
        }
        with self.db.tx() as con:
            r = self.db.bitacora.registrar("decision", traza)
            for e in reg.eventos:
                self.db.bitacora.registrar("orden", {"vela": reg.fecha, **e})
            con.execute(
                "INSERT OR IGNORE INTO decisiones VALUES (?, ?, ?, ?, ?, ?)",
                (reg.open_time, reg.fecha, reg.accion, reg.motivo, r.seq, canonico(traza)),
            )
            self._guardar(con)
        if todos_fallan:
            fallos_llm = int(self.db.get("fallos_llm", 0)) + 1
            self.db.set(fallos_llm=fallos_llm)
            self.db.error(
                "llm_sin_respuesta_valida",
                "Todos los agentes se abstuvieron por fallo del LLM: se aplicó la decisión determinista de respaldo.",
                agentes[0].get("error") or "",
            )
            if fallos_llm >= self.fallos_para_pausar and not getattr(self.sesion, "pausado", False):
                self.control("pausar", origen=f"automatico: {fallos_llm} decisiones seguidas sin LLM")
        elif agentes:
            self.db.set(fallos_llm=0)
        if any(e["tipo"] == "salida" for e in reg.eventos):
            self._auditar_pesos()
        if reg.accion in {"vetada_riesgo"} and any(
            not c["ok"] and c["nombre"] == "antiguedad_dato" for c in reg.chequeos_riesgo
        ):
            self.db.error("dato_atrasado", reg.motivo)
        for e in reg.eventos:
            if e["tipo"] == "entrada_rechazada":
                self.db.error("saldo_insuficiente", str(e.get("motivo")))
        self._emitir(
            "decision",
            {"open_time": reg.open_time, "vela": reg.fecha, "accion": reg.accion, "motivo": reg.motivo},
        )

    def _auditar_pesos(self) -> None:
        """Acierto por agente en operaciones CERRADAS: confirmar y PnL > 0, o vetar y PnL ≤ 0."""
        decisiones = {
            d["open_time"]: json.loads(d["registro"])
            for d in self.db.q("SELECT open_time, registro FROM decisiones WHERE accion='entrada_enviada'")
        }
        auditoria: dict[str, list[int]] = {r: [0, 0] for r in ROLES}
        for op in self.broker.e.operaciones:
            t = int(op.clave.split(":")[1]) if op.clave.startswith("ent:") else None
            d = decisiones.get(t) if t is not None else None
            for a in ((d or {}).get("voto") or {}).get("agentes") or []:
                if a["voto"] == "abstener" or not a["valido"]:
                    continue
                auditoria[a["rol"]][1] += 1
                auditoria[a["rol"]][0] += int((a["voto"] == "confirmar") == (op.pnl_neto > 0))
        nuevos, motivo = ajustar_pesos(
            {r: (v[0], v[1]) for r, v in auditoria.items()}, self.pesos, self.cfg_ag
        )
        self.db.set(auditoria_agentes=auditoria)
        if nuevos != self.pesos:
            self.db.bitacora.registrar(
                "pesos", {"antes": self.pesos, "despues": nuevos, "auditoria": auditoria, "regla": motivo}
            )
            self.pesos = nuevos
            with self.db.tx() as con:
                self._guardar(con)

    # ------------------------------------------------------------------ consultas para la API
    def metricas(self) -> dict[str, Any]:
        r = resumir(
            self.broker.e.operaciones,
            [p for _, p in self.sesion.curva],
            self.rsg.capital_inicial,
            self.est.temporalidad,
        )
        return {"escenario_costos": self.escenario_costos, **r.a_dict()}

    def posicion(self) -> dict[str, Any] | None:
        p = self.broker.e.posicion
        return None if p is None else {**asdict(p), "lado": p.lado.value}

    def pendiente(self) -> dict[str, Any] | None:
        s = self.broker.e.pendiente
        return None if s is None else {**asdict(s), "lado": s.lado.value, "tipo": s.tipo.value}


def crear_llm(host: str, modelo: str, timeout_s: float) -> ClienteOllama | None:
    try:
        return ClienteOllama(host, modelo, timeout_s=timeout_s, reintentos=0, reintentos_conexion=1)
    except ErrorLLM as e:
        log.error("LLM desactivado: %s", e.mensaje)
        return None
