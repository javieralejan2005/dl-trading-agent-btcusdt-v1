"""Motor de ejecución ÚNICO para backtest y paper (docs/ESTRATEGIA.md §2–§4, §9).

Ciclo por vela CERRADA `v` (lo llama el bucle común `app.ejecucion.bucle`):
  1. salida a mercado pendiente (señal contraria / tiempo / kill switch) → apertura de `v`
  2. entrada pendiente → mercado a la apertura de `v`, o límite si `mínimo ≤ límite` (participación máx. en el volumen;
     el resto expira). Rechazo si el saldo no alcanza.
  3. bracket OCO: SL (prioridad; gap → apertura) y luego TP; si ambos se tocan en la misma vela se asume SL.
  4. tiempo máximo: al llegar a H velas se programa la salida a la apertura siguiente.
  5. valoración al cierre.
No hay red ni exchange: es una simulación determinista y serializable.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from app.ejecucion.tipos import (
    Costos,
    ErrorOrden,
    Evento,
    Lado,
    Operacion,
    Posicion,
    ReglasPar,
    SolicitudEntrada,
    TipoOrden,
)
from app.mexc import Vela


@dataclass
class EstadoMotor:
    efectivo: float
    posicion: Posicion | None = None
    pendiente: SolicitudEntrada | None = None
    pendiente_velas: int = 0
    salida_pendiente: str | None = None
    operaciones: list[Operacion] = field(default_factory=list)
    claves_vistas: set[str] = field(default_factory=set)


def estimar_bracket(
    sol_precio: float, sl: float, tp: float, cantidad: float, c: Costos, tipo: TipoOrden
) -> dict[str, float]:
    """Ganancia neta en TP, pérdida neta en SL, RR neto y acierto de equilibrio de una entrada (con costos)."""
    entrada = c.precio_compra_mercado(sol_precio) if tipo == TipoOrden.MERCADO else sol_precio
    com_ent = entrada * cantidad * (c.taker if tipo == TipoOrden.MERCADO else c.maker)
    ganancia = (tp - entrada) * cantidad - com_ent - tp * cantidad * c.maker
    sl_ef = c.precio_venta_mercado(sl)
    perdida = (entrada - sl_ef) * cantidad + com_ent + sl_ef * cantidad * c.taker
    return {
        "entrada_estimada": entrada,
        "ganancia_tp": ganancia,
        "perdida_sl": perdida,
        "rr_neto": ganancia / perdida if perdida > 0 else 0.0,
        "acierto_equilibrio": perdida / (ganancia + perdida) if ganancia + perdida > 0 else 1.0,
    }


class Motor:
    def __init__(
        self,
        efectivo: float,
        costos: Costos,
        reglas: ReglasPar | None = None,
        *,
        participacion_max: float = 0.10,
        rr_neto_min: float = 1.0,
        permitir_corto: bool = False,
    ) -> None:
        self.e = EstadoMotor(efectivo)
        self.c = costos
        self.r = reglas or ReglasPar()
        self.participacion_max = participacion_max
        self.rr_neto_min = rr_neto_min
        self.permitir_corto = (
            permitir_corto  # siempre False en esta app (no existe configuración que lo active)
        )

    # ------------------------------------------------------------------ validación
    def validar(self, s: SolicitudEntrada) -> dict[str, float]:
        motivos: list[str] = []
        if s.lado == Lado.CORTO and not self.permitir_corto:
            motivos.append("Short deshabilitado: MEXC spot no admite ventas en corto (solo LARGO).")
        if s.sl is None or s.tp is None or not s.cantidad:
            motivos.append("La entrada debe llevar SL, TP y cantidad calculados antes de enviarse.")
        else:
            if not (0 < s.sl < s.precio_referencia < s.tp):
                motivos.append(
                    f"SL/TP incoherentes para LARGO: SL {s.sl} < precio {s.precio_referencia} < TP {s.tp}."
                )
            if s.cantidad <= 0 or not self.r.es_multiplo_paso(s.cantidad):
                motivos.append(
                    f"Cantidad {s.cantidad} no es múltiplo positivo del paso {self.r.paso_cantidad}."
                )
            for nombre, p in (("SL", s.sl), ("TP", s.tp)):
                if abs(p - self.r.precio_tick(p)) > 1e-9:
                    motivos.append(f"{nombre} {p} no respeta el tick {self.r.tick_precio}.")
            nocional = s.cantidad * s.precio_referencia
            if not (self.r.monto_minimo <= nocional <= self.r.monto_maximo):
                motivos.append(
                    f"Monto {nocional:.2f} USDT fuera de [{self.r.monto_minimo}, {self.r.monto_maximo}]."
                )
        if s.tipo == TipoOrden.LIMITE and (s.precio_limite is None or s.precio_limite <= s.sl):
            motivos.append("Entrada límite sin precio o con precio por debajo del SL.")
        if s.clave in self.e.claves_vistas:
            motivos.append(f"Entrada duplicada ({s.clave}).")
        if self.e.posicion is not None or self.e.pendiente is not None:
            motivos.append("Ya hay una posición o entrada pendiente (posiciones máximas = 1).")
        if motivos:
            raise ErrorOrden(motivos)
        ref = s.precio_limite if s.tipo == TipoOrden.LIMITE and s.precio_limite else s.precio_referencia
        est = estimar_bracket(ref, s.sl, s.tp, s.cantidad, self.c, s.tipo)
        if est["rr_neto"] < self.rr_neto_min:
            raise ErrorOrden([f"RR neto {est['rr_neto']:.2f} < mínimo {self.rr_neto_min} con costos."])
        return est

    def enviar(self, s: SolicitudEntrada) -> dict[str, float]:
        est = self.validar(s)
        self.e.pendiente, self.e.pendiente_velas = s, 0
        self.e.claves_vistas.add(s.clave)
        return est

    def cancelar_pendiente(self) -> bool:
        hubo = self.e.pendiente is not None
        self.e.pendiente = None
        return hubo

    def solicitar_salida(self, motivo: str) -> bool:
        if self.e.posicion is None:
            return False
        self.e.salida_pendiente = self.e.salida_pendiente or motivo
        return True

    # ------------------------------------------------------------------ simulación
    def patrimonio(self, precio: float) -> float:
        p = self.e.posicion
        return self.e.efectivo + (p.cantidad * precio if p else 0.0)

    def procesar_vela(self, v: Vela) -> list[Evento]:
        ev: list[Evento] = []
        e = self.e
        # 1. salida a mercado pendiente
        if e.posicion is not None and e.salida_pendiente:
            ev.append(self._cerrar(v, self.c.precio_venta_mercado(v.open), self.c.taker, e.salida_pendiente))
        # 2. entrada pendiente
        if e.pendiente is not None:
            ev += self._entrada(v)
        # 3. bracket OCO
        p = e.posicion
        if p is not None:
            if v.low <= p.sl:
                ref = min(v.open, p.sl)  # gap por debajo del SL → se ejecuta a la apertura
                ev.append(self._cerrar(v, self.c.precio_venta_mercado(ref), self.c.taker, "sl"))
            elif v.high >= p.tp:
                ev.append(self._cerrar(v, p.tp, self.c.maker, "tp"))
        # 4. tiempo máximo
        p = e.posicion
        if p is not None:
            p.velas += 1
            if p.velas >= p.horizonte_velas:
                e.salida_pendiente = "tiempo"
        return ev

    def _entrada(self, v: Vela) -> list[Evento]:
        e, s = self.e, self.e.pendiente
        assert s is not None  # noqa: S101 - invariante interna
        if s.tipo == TipoOrden.MERCADO:
            precio, comision_tasa, cant = self.c.precio_compra_mercado(v.open), self.c.taker, s.cantidad
        else:
            if s.precio_limite is None or v.low > s.precio_limite:
                e.pendiente_velas += 1
                if e.pendiente_velas >= s.expiracion_velas:
                    e.pendiente = None
                    return [
                        Evento(v.open_time, "entrada_expirada", {"clave": s.clave, "limite": s.precio_limite})
                    ]
                return []
            precio, comision_tasa = s.precio_limite, self.c.maker
            cant = self.r.cantidad_abajo(min(s.cantidad, self.participacion_max * v.volume))
        costo = precio * cant * (1 + comision_tasa)
        e.pendiente = None
        if cant < self.r.paso_cantidad or costo > e.efectivo + 1e-9 or precio * cant < self.r.monto_minimo:
            return [
                Evento(
                    v.open_time,
                    "entrada_rechazada",
                    {
                        "clave": s.clave,
                        "motivo": f"Saldo insuficiente o tamaño mínimo: costo {costo:.2f} > efectivo {e.efectivo:.2f}.",
                    },
                )
            ]
        e.efectivo -= costo
        e.posicion = Posicion(
            s.clave,
            s.lado,
            cant,
            precio,
            precio * cant * comision_tasa,
            s.sl,
            s.tp,
            v.open_time,
            s.horizonte_velas,
        )
        tipo = "entrada_parcial" if cant < s.cantidad else "entrada_ejecutada"
        return [
            Evento(
                v.open_time,
                tipo,
                {
                    "clave": s.clave,
                    "precio": precio,
                    "cantidad": cant,
                    "solicitada": s.cantidad,
                    "precio_referencia": s.precio_referencia,
                    "deslizamiento_real": precio / s.precio_referencia - 1,
                },
            )
        ]

    def _cerrar(self, v: Vela, precio: float, tasa: float, motivo: str) -> Evento:
        e, p = self.e, self.e.posicion
        assert p is not None  # noqa: S101 - invariante interna
        bruto = precio * p.cantidad
        com = bruto * tasa
        e.efectivo += bruto - com
        sl_ef = self.c.precio_venta_mercado(p.sl)
        riesgo = (
            (p.precio_entrada - sl_ef) * p.cantidad + p.comision_entrada + sl_ef * p.cantidad * self.c.taker
        )
        op = Operacion(
            p.clave,
            p.lado,
            p.cantidad,
            p.abierta_open_time,
            v.open_time,
            p.precio_entrada,
            precio,
            p.sl,
            p.tp,
            p.comision_entrada + com,
            bruto - com - p.precio_entrada * p.cantidad - p.comision_entrada,
            riesgo,
            motivo,
        )
        e.operaciones.append(op)
        e.posicion, e.salida_pendiente = None, None
        return Evento(v.open_time, "salida", {**asdict(op), "r": op.r_multiple})

    def a_dict(self) -> dict[str, Any]:
        """Estado serializable (para persistir el paper y reanudar tras un reinicio)."""
        e = self.e
        return {
            "efectivo": e.efectivo,
            "posicion": asdict(e.posicion) if e.posicion else None,
            "pendiente": asdict(e.pendiente) if e.pendiente else None,
            "pendiente_velas": e.pendiente_velas,
            "salida_pendiente": e.salida_pendiente,
            "operaciones": [asdict(o) for o in e.operaciones],
            "claves_vistas": sorted(e.claves_vistas),
        }

    def cargar_dict(self, d: dict[str, Any]) -> None:
        e = self.e
        e.efectivo = float(d["efectivo"])
        e.posicion = (
            Posicion(**{**d["posicion"], "lado": Lado(d["posicion"]["lado"])}) if d["posicion"] else None
        )
        pend = d["pendiente"]
        e.pendiente = (
            SolicitudEntrada(**{**pend, "lado": Lado(pend["lado"]), "tipo": TipoOrden(pend["tipo"])})
            if pend
            else None
        )
        e.pendiente_velas = int(d["pendiente_velas"])
        e.salida_pendiente = d["salida_pendiente"]
        e.operaciones = [Operacion(**{**o, "lado": Lado(o["lado"])}) for o in d["operaciones"]]
        e.claves_vistas = set(d["claves_vistas"])
