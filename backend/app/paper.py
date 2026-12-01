"""Motor Paper: simula la ejecución con dinero virtual. NUNCA envía órdenes a ningún exchange.

Supuestos (documentados en el README):
- Señal al cierre de t → orden pendiente → se ejecuta al PRECIO DE APERTURA de t+1, cuando esa vela ya
  está cerrada (así solo se usan datos definitivos).
- Deslizamiento: el precio de compra sube y el de venta baja `deslizamiento_supuesto_pct` %.
- Costo: `costo_por_operacion` (fracción) sobre el monto negociado.
- Cantidad redondeada HACIA ABAJO a la precisión del par (6 decimales); mínimo 0.000001 BTC y 1 USDT.
"""

from __future__ import annotations

import math
import sqlite3

from app.config import ConfigRiesgo
from app.db import BaseDatos, ahora_iso
from app.mexc import Vela


def redondear_abajo(x: float, decimales: int) -> float:
    f = 10**decimales
    return float(math.floor(x * f + 1e-9) / f)


def crear_orden(
    con: sqlite3.Connection,
    clave: str,
    lado: str,
    ejecutar_open_time: int,
    origen_open_time: int | None,
    monto_objetivo: float | None,
) -> bool:
    """Crea una orden pendiente. Devuelve False si ya existía (idempotencia por `clave`)."""
    cur = con.execute(
        "INSERT OR IGNORE INTO ordenes_paper (clave, lado, estado, creada, origen_open_time, ejecutar_open_time,"
        " monto_objetivo_usdt) VALUES (?, ?, 'pendiente', ?, ?, ?, ?)",
        (clave, lado, ahora_iso(), origen_open_time, ejecutar_open_time, monto_objetivo),
    )
    return cur.rowcount == 1


def ejecutar_pendientes(db: BaseDatos, vela: Vela, cfg: ConfigRiesgo) -> list[dict[str, object]]:
    """Ejecuta (o rechaza) las órdenes pendientes cuyo turno es la apertura de `vela` (ya cerrada)."""
    resultados: list[dict[str, object]] = []
    with db.tx() as con:
        pendientes = con.execute(
            "SELECT * FROM ordenes_paper WHERE estado='pendiente' AND ejecutar_open_time<=? ORDER BY id",
            (vela.open_time,),
        ).fetchall()
        for o in pendientes:
            fila = con.execute("SELECT efectivo, btc FROM cartera WHERE id=1").fetchone()
            efectivo, btc = float(fila["efectivo"]), float(fila["btc"])
            slip = cfg.deslizamiento_supuesto_pct / 100
            if o["lado"] == "comprar":
                precio = vela.open * (1 + slip)
                monto = min(float(o["monto_objetivo_usdt"] or efectivo), efectivo)
                cantidad = redondear_abajo(
                    monto / (precio * (1 + cfg.costo_por_operacion)), cfg.precision_btc
                )
                nocional = cantidad * precio
                costo = nocional * cfg.costo_por_operacion
                if (
                    cantidad < cfg.tamano_minimo_btc
                    or nocional < cfg.monto_minimo_usdt
                    or nocional + costo > efectivo + 1e-9
                ):
                    motivo = (
                        f"Saldo insuficiente al ejecutar: {efectivo:.2f} USDT no cubren el mínimo "
                        f"({cfg.tamano_minimo_btc:g} BTC / {cfg.monto_minimo_usdt:g} USDT)."
                    )
                    _rechazar(con, o["id"], motivo)
                    resultados.append({"id": o["id"], "estado": "rechazada", "motivo": motivo})
                    continue
                efectivo, btc = efectivo - nocional - costo, btc + cantidad
            else:
                precio = vela.open * (1 - slip)
                cantidad = redondear_abajo(btc, cfg.precision_btc)
                if cantidad < cfg.tamano_minimo_btc:
                    motivo = "No hay BTC que vender (sin cortos)."
                    _rechazar(con, o["id"], motivo)
                    resultados.append({"id": o["id"], "estado": "rechazada", "motivo": motivo})
                    continue
                nocional = cantidad * precio
                costo = nocional * cfg.costo_por_operacion
                efectivo, btc = efectivo + nocional - costo, btc - cantidad
            con.execute("UPDATE cartera SET efectivo=?, btc=? WHERE id=1", (efectivo, max(btc, 0.0)))
            con.execute(
                "UPDATE ordenes_paper SET estado='ejecutada', ejecutada=?, precio=?, cantidad_btc=?, monto_usdt=?,"
                " costo_usdt=?, motivo=? WHERE id=?",
                (
                    ahora_iso(),
                    precio,
                    cantidad,
                    nocional,
                    costo,
                    f"Ejecutada a la apertura de {vela.fecha}",
                    o["id"],
                ),
            )
            con.execute(
                "INSERT INTO costos (orden_id, concepto, monto_usdt) VALUES (?, 'comision', ?)",
                (o["id"], costo),
            )
            if slip:
                con.execute(
                    "INSERT INTO costos (orden_id, concepto, monto_usdt) VALUES (?, 'deslizamiento', ?)",
                    (o["id"], cantidad * vela.open * slip),
                )
            resultados.append(
                {"id": o["id"], "estado": "ejecutada", "lado": o["lado"], "precio": precio, "btc": cantidad}
            )
    return resultados


def _rechazar(con: sqlite3.Connection, orden_id: int, motivo: str) -> None:
    con.execute(
        "UPDATE ordenes_paper SET estado='rechazada', ejecutada=?, motivo=? WHERE id=?",
        (ahora_iso(), motivo, orden_id),
    )
    con.execute(
        "INSERT INTO errores (ts, codigo, mensaje, detalle) VALUES (?, 'saldo_insuficiente', ?, ?)",
        (ahora_iso(), motivo, f"orden {orden_id}"),
    )


def marcar_patrimonio(db: BaseDatos, vela: Vela) -> float:
    """Valora la cartera al cierre de `vela` (idempotente por open_time)."""
    efectivo, btc = db.cartera()
    total = efectivo + btc * vela.close
    with db.tx() as con:
        con.execute(
            "INSERT INTO patrimonio VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(open_time) DO UPDATE SET "
            "efectivo=excluded.efectivo, btc=excluded.btc, precio_cierre=excluded.precio_cierre, patrimonio=excluded.patrimonio",
            (vela.open_time, vela.fecha, efectivo, btc, vela.close, total),
        )
    return total
