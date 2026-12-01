#!/usr/bin/env python3
"""Ejecuta N ciclos en modo REPLAY (etiquetado) con el agente completo y deja evidencia.

Usa las velas históricas cerradas de la instantánea de MEXC, un archivo SQLite propio del replay
(nunca el del modo real) y el LLM local (Ollama) salvo `--sin-llm`.

Uso:  .venv/bin/python scripts/replay.py --ciclos 25 --inicio 2025-01-01 [--sin-llm] [--db data/replay.db]
Salida: docs/evidencia/replay_ciclos.md
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from app.config import Ajustes  # noqa: E402
from app.servicio import crear_servicio  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ciclos", type=int, default=25)
    ap.add_argument("--inicio", default="2025-01-01")
    ap.add_argument("--sin-llm", action="store_true")
    ap.add_argument("--db", default="data/replay_demo.db")
    ap.add_argument("--salida", default="docs/evidencia/replay_ciclos.md")
    a = ap.parse_args()
    ruta = RAIZ / a.db
    if ruta.exists():
        ruta.unlink()  # demo reproducible desde cero (solo archivos de replay)
    aj = Ajustes(run_mode="replay", scheduler_activo=False)
    s = crear_servicio(aj, usar_llm=not a.sin_llm, replay_inicio=a.inicio, ruta_db=ruta)
    validos = 0
    for _ in range(a.ciclos):
        r = s.ciclo_manual()
        print(("OK " if r.ok else "ERR") + f" {r.mensaje}")
        validos += int(r.ok and not r.duplicado)
        if not r.ok:
            break
    dec = s.db.q("SELECT * FROM decisiones ORDER BY open_time")
    ords = s.db.q("SELECT * FROM ordenes_paper ORDER BY id")
    pat = s.db.q("SELECT * FROM patrimonio ORDER BY open_time")
    efectivo, btc = s.db.cartera()
    prov = " — MODELO PROVISIONAL" if s.predictor.provisional else ""
    lineas = [
        f"# Evidencia: {validos} ciclos válidos en modo REPLAY (Paper){prov}\n",
        "> **REPLAY**: velas históricas cerradas de MEXC (instantánea `models/provisional/btcusdt_1d.csv`), "
        "base de datos propia del replay. No se mezcla con el modo real ni representa operaciones reales.\n",
        f"- Comando: `.venv/bin/python scripts/replay.py --ciclos {a.ciclos} --inicio {a.inicio}"
        + (" --sin-llm" if a.sin_llm else "") + "`",
        f"- LLM: {s.llm.modelo + ' (Ollama local 127.0.0.1)' if s.llm else 'sin LLM (regla del modelo)'}",
        f"- Modelo: {s.predictor.nombre} {s.predictor.version} · δ = {s.predictor.delta}",
        f"- Ciclos válidos: **{validos}** · órdenes: {len(ords)} "
        f"(ejecutadas {sum(o['estado'] == 'ejecutada' for o in ords)}, rechazadas {sum(o['estado'] == 'rechazada' for o in ords)}, "
        f"pendientes {sum(o['estado'] == 'pendiente' for o in ords)})",
        f"- Cartera final: {efectivo:,.2f} USDT + {btc:.6f} BTC · patrimonio {pat[-1]['patrimonio']:,.2f} USDT\n" if pat else "",
        "| Vela (t) | Cierre | ŷ | Señal | Propuesta | Final | JSON ok | Latencia ms | Motivo |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for d in dec:
        lat = f"{d['llm_latencia_ms']:.0f}" if d["llm_latencia_ms"] is not None else "—"
        lineas.append(
            f"| {d['fecha_vela']} | {d['cierre']:,.2f} | {d['pronostico']:+.4%} | {d['senal_modelo']} | {d['propuesta']} | "
            f"**{d['decision_final']}** | {'sí' if d['llm_valido'] else 'no'} | {lat} | {d['motivo']} |"
        )
    lineas += ["", "## Órdenes Paper (ejecución a la apertura de t+1)", "",
               "| # | Lado | Estado | Precio | BTC | Motivo |", "|---|---|---|---|---|---|"]
    for o in ords:
        precio = f"{o['precio']:,.2f}" if o["precio"] else "—"
        cant = f"{o['cantidad_btc']:.6f}" if o["cantidad_btc"] else "—"
        lineas.append(f"| {o['id']} | {o['lado']} | {o['estado']} | {precio} | {cant} | {o['motivo'] or ''} |")
    (RAIZ / a.salida).write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"\n{validos} ciclos válidos → {a.salida}")
    return 0 if validos >= min(20, a.ciclos) else 1


if __name__ == "__main__":
    sys.exit(main())
