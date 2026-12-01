"""Motor de riesgo DETERMINISTA. Siempre decide en última instancia; el LLM solo propone.

Entradas: propuesta (comprar/mantener/vender), señal del modelo, cartera, estado y pérdida del día.
Salida: decisión final, motivo legible y la lista de reglas evaluadas (para auditoría).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.config import ConfigRiesgo


@dataclass(frozen=True)
class Contexto:
    propuesta: str
    senal_modelo: str  # "comprar" | "efectivo"
    efectivo: float
    btc: float
    precio: float  # cierre de t (referencia; se ejecuta a la apertura de t+1)
    perdida_dia_pct: float  # variación del patrimonio en el día (negativa = pérdida), en %
    llm_valido: bool = True


@dataclass
class Decision:
    accion: str  # comprar | mantener | vender
    motivo: str
    rechazada: bool  # True si la propuesta se cambió por una regla
    monto_usdt: float = 0.0  # para compras
    reglas: list[str] = field(default_factory=list)


def evaluar(ctx: Contexto, cfg: ConfigRiesgo) -> Decision:
    reglas: list[str] = []
    valor_btc = ctx.btc * ctx.precio
    patrimonio = ctx.efectivo + valor_btc
    exposicion_pct = 100 * valor_btc / patrimonio if patrimonio > 0 else 0.0

    def rechazo(motivo: str) -> Decision:
        reglas.append(f"RECHAZO: {motivo}")
        return Decision("mantener", motivo, True, 0.0, reglas)

    if ctx.propuesta not in {"comprar", "mantener", "vender"}:
        return rechazo(f"Acción '{ctx.propuesta}' fuera de la lista blanca.")

    if not ctx.llm_valido:
        reglas.append("LLM sin JSON válido → mantener seguro")

    if ctx.propuesta == "mantener":
        reglas.append("Propuesta 'mantener': sin orden")
        return Decision("mantener", "Se mantiene la posición actual.", False, 0.0, reglas)

    if ctx.propuesta == "vender":
        if ctx.btc < cfg.tamano_minimo_btc:
            return rechazo("No hay BTC que vender y no se permiten ventas en corto.")
        reglas.append("Venta: cierra toda la posición (sin cortos)")
        return Decision("vender", "Se cierra la posición larga.", False, 0.0, reglas)

    # comprar
    if ctx.senal_modelo != "comprar" and not cfg.llm_puede_contradecir_compra:
        return rechazo("El LLM propuso comprar pero la señal del modelo no es de compra (ŷ ≤ δ).")
    reglas.append("Señal del modelo coherente con la compra")
    if ctx.perdida_dia_pct <= -cfg.perdida_diaria_max_pct:
        return rechazo(
            f"Pérdida del día {ctx.perdida_dia_pct:.2f} % alcanza el máximo de {cfg.perdida_diaria_max_pct:g} %: "
            "se bloquean nuevas compras."
        )
    reglas.append(f"Pérdida del día {ctx.perdida_dia_pct:.2f} % dentro del límite")
    disponible = min(
        ctx.efectivo, patrimonio * cfg.max_exposicion_pct / 100 - valor_btc
    )  # sin apalancamiento
    minimo = max(cfg.monto_minimo_usdt, cfg.tamano_minimo_btc * ctx.precio)
    if ctx.btc >= cfg.tamano_minimo_btc and disponible < minimo:
        reglas.append(f"Exposición {exposicion_pct:.2f} %: posición ya abierta al máximo permitido")
        return Decision("mantener", "Ya hay posición abierta al máximo de exposición.", False, 0.0, reglas)
    if disponible < minimo:
        return rechazo(
            f"Saldo insuficiente: {ctx.efectivo:.2f} USDT disponibles (mínimo {cfg.monto_minimo_usdt:g})."
        )
    reglas.append(
        f"Compra por {disponible:.2f} USDT (exposición máx. {cfg.max_exposicion_pct:g} %, sin apalancamiento)"
    )
    return Decision("comprar", "Señal de compra aprobada por el riesgo.", False, disponible, reglas)
