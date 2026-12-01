"""Ciclo del agente (7 pasos) y controles humanos.

1. Velas cerradas y validación (activo, frecuencia, orden, antigüedad)
2. Variables con la definición del entrenamiento → pronóstico
3. Propuesta del LLM con datos estructurados (o la regla del modelo en la estrategia "sin LLM")
4. JSON validado (Pydantic, en app.llm)
5. Riesgo determinista
6. Ejecución Paper idempotente por open_time (orden pendiente → apertura de t+1)
7. Estado disponible para la UI

Si el agente está pausado o detenido se siguen liquidando órdenes pendientes y valorando la cartera,
pero NO se toman nuevas decisiones.
"""

from __future__ import annotations

import csv
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app import modelo as mod
from app import paper, riesgo, variables
from app.config import ConfigAgente, ConfigRiesgo
from app.db import BaseDatos, ahora_iso
from app.llm import ErrorLLM, ResultadoLLM
from app.mexc import ClienteMexc, ErrorDatos, Vela, validar_antiguedad, validar_serie
from app.variables import ErrorVariables

log = logging.getLogger(__name__)

HISTORIA = 60  # velas cerradas que se piden por ciclo (≥ 21 para 20 rendimientos)
ERRORES_INFRA = {
    "api_no_disponible",
    "limite_tasa",
    "ollama_no_disponible",
    "ollama_timeout",
    "modelo_no_descargado",
}


class FuenteVelas(Protocol):
    def cerradas(self, ahora_ms: int, cantidad: int) -> list[Vela]: ...


class FuenteMexc:
    def __init__(self, cliente: ClienteMexc, simbolo: str = "BTCUSDT", intervalo: str = "1d") -> None:
        self.cliente, self.simbolo, self.intervalo = cliente, simbolo, intervalo

    def cerradas(self, ahora_ms: int, cantidad: int) -> list[Vela]:
        return self.cliente.velas(self.simbolo, self.intervalo, cantidad)


class FuenteReplay:
    """Velas históricas (CSV). Solo entrega las cerradas antes del reloj simulado."""

    def __init__(self, velas: list[Vela]) -> None:
        validar_serie(velas)
        self.velas = velas

    @classmethod
    def desde_csv(cls, ruta: Path) -> FuenteReplay:
        with ruta.open(encoding="utf-8") as f:
            return cls(
                [
                    Vela(
                        int(r["open_time"]),
                        float(r["open"]),
                        float(r["high"]),
                        float(r["low"]),
                        float(r["close"]),
                        float(r["volume"]),
                        int(r["close_time"]),
                    )
                    for r in csv.DictReader(f)
                ]
            )

    def cerradas(self, ahora_ms: int, cantidad: int) -> list[Vela]:
        return [v for v in self.velas if v.close_time <= ahora_ms][-cantidad:]


class Proponente(Protocol):
    def proponer(self, datos: dict[str, object], fecha_vela: str) -> ResultadoLLM: ...


@dataclass
class ResultadoCiclo:
    ok: bool
    mensaje: str
    fecha_vela: str | None = None
    decision: dict[str, Any] | None = None
    ejecuciones: list[dict[str, object]] | None = None
    duplicado: bool = False


class Agente:
    def __init__(
        self,
        db: BaseDatos,
        fuente: FuenteVelas,
        predictor: mod.Predictor,
        llm: Proponente | None,
        cfg_agente: ConfigAgente,
        cfg_riesgo: ConfigRiesgo,
        *,
        reloj_ms: Callable[[], int] = lambda: int(time.time() * 1000),
        estrategia: str = "agente_llm",
    ) -> None:
        self.db, self.fuente, self.predictor, self.llm = db, fuente, predictor, llm
        self.cfg, self.riesgo = cfg_agente, cfg_riesgo
        self.reloj_ms = reloj_ms
        self.estrategia = estrategia if llm is not None else "modelo_sin_llm"
        self._lock = threading.Lock()  # un ciclo a la vez

    # ---------------- controles humanos ----------------
    def estado(self) -> str:
        return self.db.estado("estado", "activo")

    def iniciar(self) -> str:
        self.db.fijar_estado(
            estado="activo", motivo="Iniciado/reanudado por el usuario", fallos_consecutivos="0"
        )
        return "Agente activo: tomará nuevas decisiones en el próximo ciclo."

    def pausar(self, motivo: str = "Pausado por el usuario") -> str:
        self.db.fijar_estado(estado="pausado", motivo=motivo)
        return "Agente pausado: no tomará nuevas decisiones (las órdenes pendientes se mantienen)."

    def detener(self) -> str:
        """Detiene el agente, cancela órdenes pendientes y aplica stop_policy (hold | liquidate)."""
        with self.db.tx() as con:
            canceladas = con.execute(
                "UPDATE ordenes_paper SET estado='cancelada', motivo='Cancelada por Detener' WHERE estado='pendiente'"
            ).rowcount
            self.db.fijar_estado(
                con,
                estado="detenido",
                motivo=f"Detenido por el usuario (stop_policy={self.riesgo.stop_policy})",
            )
            msg = f"Agente detenido. {canceladas} orden(es) pendiente(s) cancelada(s)."
            btc = float(con.execute("SELECT btc FROM cartera WHERE id=1").fetchone()["btc"])
            if self.riesgo.stop_policy == "liquidate" and btc >= self.riesgo.tamano_minimo_btc:
                ultima = con.execute("SELECT MAX(open_time) AS t FROM velas").fetchone()["t"]
                if ultima is not None:
                    paper.crear_orden(
                        con, f"stop:{ultima}", "vender", int(ultima) + 86_400_000, int(ultima), None
                    )
                    msg += " Se liquidará la posición a la apertura de la siguiente vela (stop_policy=liquidate)."
            else:
                msg += " La posición se mantiene (stop_policy=hold)."
        return msg

    # ---------------- ciclo ----------------
    def ciclo(self) -> ResultadoCiclo:
        if not self._lock.acquire(blocking=False):
            return ResultadoCiclo(
                False, "Ya hay un ciclo en curso; se ignora la petición duplicada.", duplicado=True
            )
        try:
            return self._ciclo()
        finally:
            self._lock.release()

    def _fallo(self, codigo: str, mensaje: str, detalle: str = "") -> ResultadoCiclo:
        self.db.registrar_error(codigo, mensaje, detalle)
        fallos = int(self.db.estado("fallos_consecutivos", "0") or 0) + 1
        self.db.fijar_estado(fallos_consecutivos=str(fallos))
        if self.estado() == "activo" and (codigo in ERRORES_INFRA or fallos >= self.cfg.fallos_para_pausar):
            self.pausar(f"Pausa automática: {mensaje}")
            mensaje += " Nuevas decisiones PAUSADAS; reanuda desde la UI cuando se resuelva."
        return ResultadoCiclo(False, mensaje)

    def _ciclo(self) -> ResultadoCiclo:
        ahora = self.reloj_ms()
        # 1. velas cerradas + validación
        try:
            velas = self.fuente.cerradas(ahora, HISTORIA)
            if not velas:
                raise ErrorDatos("sin_datos", "La fuente no devolvió velas cerradas.")
            validar_serie(velas)
            validar_antiguedad(velas[-1], ahora, self.riesgo.antiguedad_max_dato_horas)
        except ErrorDatos as e:
            return self._fallo(e.codigo, e.mensaje)
        self.db.guardar_velas(velas)
        t = velas[-1]

        # 6a. liquidar órdenes pendientes cuyo turno ya llegó (apertura de una vela ya cerrada) y valorar
        ejecuciones: list[dict[str, object]] = []
        for v in velas:
            pend = self.db.uno(
                "SELECT 1 AS x FROM ordenes_paper WHERE estado='pendiente' AND ejecutar_open_time<=?",
                (v.open_time,),
            )
            if pend:
                ejecuciones += paper.ejecutar_pendientes(self.db, v, self.riesgo)
        patrimonio = paper.marcar_patrimonio(self.db, t)

        if self.estado() != "activo":
            return ResultadoCiclo(
                True,
                f"Agente {self.estado()}: se liquidaron pendientes y se valoró la cartera, sin nuevas decisiones.",
                t.fecha,
                None,
                ejecuciones,
            )

        # idempotencia: una decisión por vela
        previa = self.db.uno("SELECT * FROM decisiones WHERE open_time=?", (t.open_time,))
        if previa is not None:
            self.db.registrar_error(
                "evento_duplicado", f"Ciclo repetido para la vela {t.fecha}: se ignora (idempotente)."
            )
            return ResultadoCiclo(
                True,
                f"La vela {t.fecha} ya fue procesada; no se duplica.",
                t.fecha,
                previa,
                ejecuciones,
                True,
            )

        # 2. variables y pronóstico
        try:
            x = variables.calcular([v.close for v in velas], self.cfg.ventana_rendimientos)
            y_hat = self.predictor.predecir(x.rendimientos)
        except (ErrorVariables, mod.ErrorModelo) as e:
            return self._fallo("variables_modelo", str(e))
        senal = mod.senal(y_hat, self.predictor.delta)
        efectivo, btc = self.db.cartera()
        anterior = self.db.uno(
            "SELECT patrimonio FROM patrimonio WHERE open_time<? ORDER BY open_time DESC LIMIT 1",
            (t.open_time,),
        )
        perdida_dia = 100 * (patrimonio / float(anterior["patrimonio"]) - 1) if anterior else 0.0

        # 3-4. propuesta (LLM con JSON validado, o regla del modelo)
        if self.llm is None:
            accion = "comprar" if senal == "comprar" else "vender" if btc > 0 else "mantener"
            prop = {
                "accion": accion,
                "justificacion": f"Regla del modelo: ŷ={y_hat:+.4%} vs δ={self.predictor.delta:+.4%}.",
            }
            llm_valido, latencia, modelo_llm, intentos = True, None, None, None
        else:
            datos = {
                "simbolo": "BTCUSDT",
                "fecha_vela": t.fecha,
                "cierre": round(t.close, 2),
                "pronostico_rendimiento": round(y_hat, 6),
                "umbral": self.predictor.delta,
                "senal_modelo": senal,
                "distancia_sma20": round(x.distancia_sma20, 6),
                "volatilidad_20": round(x.volatilidad_20, 6),
                "posicion_btc": round(btc, 6),
                "efectivo_usdt": round(efectivo, 2),
            }
            try:
                r = self.llm.proponer(datos, t.fecha)
            except ErrorLLM as e:
                return self._fallo(e.codigo, e.mensaje)
            prop = {"accion": r.propuesta.accion, "justificacion": r.propuesta.justificacion}
            llm_valido, latencia, modelo_llm, intentos = r.valida, r.latencia_ms, r.modelo, r.intentos
            if not r.valida:
                self.db.registrar_error(
                    "json_invalido",
                    "El LLM no devolvió JSON válido; se aplicó 'mantener' seguro.",
                    "; ".join(r.errores_intento),
                )

        # 5. riesgo determinista
        d = riesgo.evaluar(
            riesgo.Contexto(str(prop["accion"]), senal, efectivo, btc, t.close, perdida_dia, llm_valido),
            self.riesgo,
        )

        # 6b. decisión + orden pendiente en UNA transacción (idempotente por open_time)
        fila = {
            "open_time": t.open_time,
            "fecha_vela": t.fecha,
            "creado": ahora_iso(),
            "estrategia": self.estrategia,
            "cierre": t.close,
            "pronostico": y_hat,
            "umbral": self.predictor.delta,
            "senal_modelo": senal,
            "distancia_sma20": x.distancia_sma20,
            "volatilidad_20": x.volatilidad_20,
            "propuesta": prop["accion"],
            "justificacion": prop["justificacion"],
            "llm_valido": int(llm_valido),
            "llm_latencia_ms": latencia,
            "llm_modelo": modelo_llm,
            "llm_intentos": intentos,
            "decision_final": d.accion,
            "motivo": d.motivo,
            "rechazada": int(d.rechazada),
            "reglas": " | ".join(d.reglas),
            "modelo_version": self.predictor.version,
            "provisional": int(self.predictor.provisional),
        }
        with self.db.tx() as con:
            cur = con.execute(
                # columnas = claves fijas del código (no entrada externa); los valores van parametrizados
                f"INSERT OR IGNORE INTO decisiones ({', '.join(fila)}) VALUES ({', '.join('?' * len(fila))})",  # noqa: S608
                tuple(fila.values()),
            )
            if cur.rowcount == 0:
                return ResultadoCiclo(
                    True,
                    f"La vela {t.fecha} ya fue procesada; no se duplica.",
                    t.fecha,
                    None,
                    ejecuciones,
                    True,
                )
            if d.accion in {"comprar", "vender"}:
                paper.crear_orden(
                    con,
                    f"dec:{t.open_time}",
                    d.accion,
                    t.open_time + 86_400_000,
                    t.open_time,
                    d.monto_usdt or None,
                )
            self.db.fijar_estado(con, fallos_consecutivos="0", ultima_vela=t.fecha, ultimo_ciclo=ahora_iso())
        return ResultadoCiclo(
            True, f"Ciclo completado para la vela {t.fecha}: {d.accion}.", t.fecha, fila, ejecuciones
        )
