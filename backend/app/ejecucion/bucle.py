"""Bucle común de decisión y ejecución: el MISMO `Sesion.paso()` corre en backtest y en paper.

Por cada vela cerrada t:
  1. motor.procesar_vela(t): ejecuta lo pendiente a la apertura de t, el bracket OCO dentro de t y el tiempo máximo.
  2. Actualiza el estado de riesgo (pico, día UTC, racha, drawdown).
  3. Señal contraria → salida a mercado en la apertura de t+1.
  4. Si hay señal de entrada: niveles SL/TP → tamaño (fijo/Kelly) → riesgo de estado → decisor (modelo y/o agentes:
     solo confirma o veta) → validación de la orden → envío al motor (ejecución en t+1).
Devuelve un `RegistroPaso` con todo lo necesario para la bitácora y para reconstruir la decisión.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.ejecucion.motor import Motor
from app.ejecucion.tipos import Costos, ErrorOrden, Evento, Lado, SolicitudEntrada
from app.estrategia import ConfigEstrategia, Lectura, leer, niveles
from app.mexc import INTERVALOS_MS, Vela
from app.riesgo_final import ConfigRiesgoFinal, EstadoRiesgo, calcular_tamano, evaluar_estado


@dataclass
class ContextoEntrada:
    """Lo que ve el decisor (modelo/agentes). No contiene ningún objeto que permita ordenar."""

    velas: list[Vela]
    lectura: Lectura
    sl: float
    tp: float
    cantidad: float
    bracket: dict[str, float]


@dataclass
class VotoDecisor:
    confirmar: bool
    probabilidad: float | None = None
    detalle: dict[str, Any] = field(default_factory=dict)


Decisor = Callable[[ContextoEntrada], VotoDecisor]


def confirmar_siempre(_: ContextoEntrada) -> VotoDecisor:
    return VotoDecisor(True, None, {"modo": "regla técnica + riesgo"})


@dataclass
class RegistroPaso:
    open_time: int
    fecha: str
    eventos: list[dict[str, Any]]
    lectura: dict[str, Any] | None
    accion: str  # sin_datos | sin_senal | ya_procesada | salida_programada | entrada_enviada | vetada_riesgo | vetada_ia | rechazada_orden | sin_tamano | en_posicion
    motivo: str
    chequeos_riesgo: list[dict[str, Any]] = field(default_factory=list)
    tamano: dict[str, Any] | None = None
    voto: dict[str, Any] | None = None
    orden: dict[str, Any] | None = None
    patrimonio: float = 0.0


class Sesion:
    def __init__(
        self,
        motor: Motor,
        est: ConfigEstrategia,
        rsg: ConfigRiesgoFinal,
        costos: Costos,
        decisor: Decisor = confirmar_siempre,
        lecturas: dict[int, Lectura | None] | None = None,
        regla_entrada: Callable[[Lectura, Lectura | None], bool] | None = None,
    ) -> None:
        self.motor, self.est, self.rsg, self.costos, self.decisor = motor, est, rsg, costos, decisor
        self.paso_ms = INTERVALOS_MS[est.temporalidad]
        self.ultimo_open_time: int | None = None
        self.indice = 0
        self.pico = motor.e.efectivo
        self.dia_actual: str | None = None
        self.patrimonio_inicio_dia = motor.e.efectivo
        self.racha = 0
        self.pausa_hasta = 0
        self.pausa_drawdown = False
        self.kill_switch = False
        self.pausado = (
            False  # pausa de nuevas entradas (humana o automática); las posiciones siguen gestionándose
        )
        self.curva: list[tuple[int, float]] = []
        self.lecturas = lecturas  # caché opcional (backtest): open_time → misma función leer()
        # Solo para LÍNEAS BASE del backtest (azar, cruce de medias): cambia la regla de entrada, nunca la gestión
        # de salida, el riesgo, el tamaño ni el motor. La app usa siempre la regla de la estrategia.
        self.regla_entrada = regla_entrada
        self.lectura_previa: Lectura | None = None

    # ------------------------------------------------------------------ controles humanos
    def activar_kill_switch(self) -> str:
        self.kill_switch = True
        cancelada = self.motor.cancelar_pendiente()
        msg = "Kill switch ACTIVADO: entradas bloqueadas" + (
            ", entrada pendiente cancelada" if cancelada else ""
        )
        if self.rsg.kill_switch_cierra_posiciones and self.motor.solicitar_salida("kill_switch"):
            msg += ", posición a cerrar en la próxima apertura"
        elif self.motor.e.posicion is not None:
            msg += ", la posición conserva su SL/TP"
        return msg + ". Solo se rearma con una acción humana."

    def rearmar(self) -> str:
        self.kill_switch, self.pausa_drawdown = False, False
        self.pico = self.curva[-1][1] if self.curva else self.pico
        return "Rearmado por acción humana: se permiten nuevas entradas (pico de drawdown reiniciado)."

    # ------------------------------------------------------------------ paso
    def paso(self, velas: list[Vela], ahora_ms: int | None = None) -> RegistroPaso:
        v = velas[-1]
        fecha = datetime.fromtimestamp(v.open_time / 1000, UTC).isoformat(timespec="minutes")
        if self.ultimo_open_time is not None and v.open_time <= self.ultimo_open_time:
            return RegistroPaso(
                v.open_time, fecha, [], None, "ya_procesada", "Vela ya procesada: no se duplica."
            )
        self.ultimo_open_time = v.open_time
        self.indice += 1
        eventos = self.motor.procesar_vela(v)
        self._actualizar_riesgo(v, eventos)
        patrimonio = self.motor.patrimonio(v.close)
        self.curva.append((v.open_time, patrimonio))
        ev = [{"tipo": e.tipo, **e.detalle} for e in eventos]

        def reg(accion: str, motivo: str, **kw: Any) -> RegistroPaso:
            return RegistroPaso(
                v.open_time,
                fecha,
                ev,
                lect.como_dict() if lect else None,
                accion,
                motivo,
                patrimonio=patrimonio,
                **kw,
            )

        lect = (
            self.lecturas[v.open_time]
            if self.lecturas is not None and v.open_time in self.lecturas
            else leer(velas, self.est)
        )
        previa, self.lectura_previa = self.lectura_previa, lect
        if lect is None:
            return reg(
                "sin_datos",
                f"Sin ventana completa y contigua de {self.est.ventana_indicadores} velas cerradas (calentamiento o hueco).",
            )
        if self.motor.e.posicion is not None:
            if lect.senal_salida and self.motor.solicitar_salida("senal"):
                return reg(
                    "salida_programada",
                    "Señal contraria (cierre < SMA50): salida a mercado en la próxima apertura.",
                )
            return reg("en_posicion", "Posición abierta con bracket SL/TP activo.")
        if self.motor.e.pendiente is not None:
            return reg("en_posicion", "Hay una entrada pendiente.")
        senal = self.regla_entrada(lect, previa) if self.regla_entrada else lect.senal_entrada
        if not senal:
            motivo = "Régimen no alcista." if not lect.regimen_alcista else "Sin señal de impulso."
            return reg("sin_senal", motivo)

        if self.pausado:
            return reg("vetada_riesgo", "Agente pausado: no se abren nuevas posiciones hasta reanudar.")
        edad = 0.0 if ahora_ms is None else (ahora_ms - v.close_time) / self.paso_ms
        ver = evaluar_estado(
            EstadoRiesgo(
                patrimonio,
                self.pico,
                self.patrimonio_inicio_dia,
                self.racha,
                self.pausa_hasta,
                self.indice,
                self.kill_switch,
                self.pausa_drawdown,
                0,
                edad,
            ),
            self.rsg,
        )
        chequeos = [asdict(c) for c in ver.chequeos]
        if not ver.aprobado:
            return reg("vetada_riesgo", "; ".join(ver.motivos), chequeos_riesgo=chequeos)

        sl, tp, limite = niveles(lect, self.est, self.rsg.reglas())
        ref = limite or lect.cierre
        tam = calcular_tamano(
            patrimonio,
            self.motor.e.efectivo,
            ref,
            sl,
            tp,
            self.motor.e.operaciones,
            self.rsg,
            self.costos,
            self.est.tipo_entrada,
        )
        tam_d = {
            "cantidad": tam.cantidad,
            "riesgo_pct": tam.riesgo_pct,
            "metodo": tam.metodo,
            "detalle": tam.detalle,
            "sl": sl,
            "tp": tp,
            "limite": limite,
            **tam.bracket,
        }
        if tam.cantidad <= 0:
            return reg("sin_tamano", tam.detalle, chequeos_riesgo=chequeos, tamano=tam_d)

        voto = self.decisor(ContextoEntrada(velas, lect, sl, tp, tam.cantidad, tam.bracket))
        voto_d = {"confirmar": voto.confirmar, "probabilidad": voto.probabilidad, **voto.detalle}
        if not voto.confirmar:
            return reg(
                "vetada_ia",
                "El decisor (modelo/agentes) vetó la entrada.",
                chequeos_riesgo=chequeos,
                tamano=tam_d,
                voto=voto_d,
            )

        sol = SolicitudEntrada(
            clave=f"ent:{v.open_time}",
            lado=Lado.LARGO,
            tipo=self.est.tipo_entrada,
            cantidad=tam.cantidad,
            sl=sl,
            tp=tp,
            precio_referencia=lect.cierre,
            origen_open_time=v.open_time,
            horizonte_velas=self.est.horizonte_velas,
            precio_limite=limite,
            expiracion_velas=self.est.expiracion_velas,
        )
        try:
            est = self.motor.enviar(sol)
        except ErrorOrden as e:
            return reg(
                "rechazada_orden", "; ".join(e.motivos), chequeos_riesgo=chequeos, tamano=tam_d, voto=voto_d
            )
        orden = {**asdict(sol), "lado": sol.lado.value, "tipo": sol.tipo.value, **est}
        return reg(
            "entrada_enviada",
            "Entrada enviada al motor Paper (ejecución en la apertura siguiente).",
            chequeos_riesgo=chequeos,
            tamano=tam_d,
            voto=voto_d,
            orden=orden,
        )

    def _actualizar_riesgo(self, v: Vela, eventos: list[Evento]) -> None:
        dia = datetime.fromtimestamp(v.open_time / 1000, UTC).date().isoformat()
        previo = self.curva[-1][1] if self.curva else self.motor.e.efectivo
        if dia != self.dia_actual:
            self.dia_actual, self.patrimonio_inicio_dia = dia, previo
        for e in eventos:
            if e.tipo == "salida":
                pnl = float(e.detalle["pnl_neto"])  # type: ignore[arg-type]
                self.racha = self.racha + 1 if pnl <= 0 else 0
                if self.racha >= self.rsg.racha_perdidas_max:
                    self.pausa_hasta = self.indice + self.rsg.pausa_racha_velas
                    self.racha = 0
        patrimonio = self.motor.patrimonio(v.close)
        self.pico = max(self.pico, patrimonio)
        if patrimonio / self.pico - 1 <= -self.rsg.drawdown_max_pct / 100:
            self.pausa_drawdown = True


def precalcular_lecturas(velas: list[Vela], est: ConfigEstrategia) -> dict[int, Lectura | None]:
    """Lecturas por vela con la MISMA función `leer` (ventana fija), para reutilizarlas en varias corridas."""
    w = est.ventana_indicadores
    return {v.open_time: leer(velas[max(0, i + 1 - w) : i + 1], est) for i, v in enumerate(velas)}


def backtest(velas: list[Vela], sesion: Sesion) -> list[RegistroPaso]:
    """Recorre las velas con el MISMO paso que usa el paper (sin red, sin reloj real)."""
    w = sesion.est.ventana_indicadores
    return [sesion.paso(velas[max(0, i + 1 - w) : i + 1]) for i in range(len(velas))]
