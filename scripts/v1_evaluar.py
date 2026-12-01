#!/usr/bin/env python3
"""Evaluación (Fase 9): mismo periodo, mismas velas, mismos costos y mismo motor Paper/riesgo para
(a) estrategia del modelo SIN LLM, (b) agente CON LLM (Ollama local) y (c) comprar y mantener.

Periodo por defecto: 2025-01-01 → última vela de la instantánea (fuera de la muestra de entrenamiento
del modelo provisional, que termina el 2024-12-31). Todo corre en modo REPLAY etiquetado.

Uso:  .venv/bin/python scripts/evaluar.py [--inicio 2025-01-01] [--fin 2026-11-30] [--sin-llm]
La corrida con LLM guarda su BD en data/eval_agente_llm.db y se puede reanudar (el ciclo es idempotente).
Salida: docs/historial/v1/resultados_v1.md y docs/resultados/*.csv
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

from app import modelo as mod  # noqa: E402
from app import paper  # noqa: E402
from app.agente import Agente, FuenteReplay  # noqa: E402
from app.config import ConfigRiesgo, ajustes, cargar_agente, cargar_riesgo  # noqa: E402
from app.db import BaseDatos  # noqa: E402
from app.llm import ClienteOllama  # noqa: E402
from app.mexc import Vela  # noqa: E402
from app.servicio import CSV_REPLAY  # noqa: E402

DIR_RES = RAIZ / "docs" / "historial" / "v1"
MARGEN_MS = 5 * 60_000


@dataclass
class Metricas:
    estrategia: str
    costo_pct: float
    rendimiento_neto_pct: float
    drawdown_max_pct: float
    win_rate_pct: float | None
    operaciones_cerradas: int
    ordenes_ejecutadas: int
    acciones_rechazadas: int
    json_invalidos: int
    latencia_media_ms: float | None
    latencia_p95_ms: float | None
    patrimonio_final: float
    dias: int


def correr_agente(velas: list[Vela], idx: list[int], rsg: ConfigRiesgo, llm: Any, ruta: Path | str, reanudar: bool) -> BaseDatos:
    if not reanudar and isinstance(ruta, Path) and ruta.exists():
        ruta.unlink()
    db = BaseDatos(ruta, "replay", rsg.capital_inicial)
    reloj = [0]
    ag = Agente(db, FuenteReplay(velas), mod.cargar(), llm, cargar_agente(), rsg, reloj_ms=lambda: reloj[0])
    t0 = time.perf_counter()
    for k, i in enumerate(idx):
        reloj[0] = velas[i].close_time + MARGEN_MS
        r = ag.ciclo()
        if not r.ok:
            raise SystemExit(f"Ciclo fallido en {velas[i].fecha}: {r.mensaje}. Corrige y vuelve a ejecutar (se reanuda).")
        if llm is not None and (k + 1) % 25 == 0:
            print(f"  {k + 1}/{len(idx)} velas · {time.perf_counter() - t0:.0f} s", flush=True)
    return db


def comprar_y_mantener(velas: list[Vela], idx: list[int], rsg: ConfigRiesgo) -> BaseDatos:
    """Compra con la señal del primer cierre del periodo, ejecuta en la apertura siguiente y mantiene."""
    db = BaseDatos(":memory:", "replay", rsg.capital_inicial)
    primera = velas[idx[0]]
    with db.tx() as con:
        paper.crear_orden(con, "bh", "comprar", primera.open_time + 86_400_000, primera.open_time, rsg.capital_inicial)
    for i in idx:
        paper.ejecutar_pendientes(db, velas[i], rsg)
        paper.marcar_patrimonio(db, velas[i])
    return db


def metricas(nombre: str, db: BaseDatos, rsg: ConfigRiesgo) -> Metricas:
    pat = [p["patrimonio"] for p in db.q("SELECT patrimonio FROM patrimonio ORDER BY open_time")]
    pico, dd = pat[0], 0.0
    for v in pat:
        pico = max(pico, v)
        dd = min(dd, v / pico - 1)
    ords = db.q("SELECT * FROM ordenes_paper WHERE estado='ejecutada' ORDER BY id")
    # operaciones cerradas: compra → venta; ganadora si lo recibido supera lo pagado (con costos)
    pnl, abierta = [], None
    for o in ords:
        if o["lado"] == "comprar":
            abierta = o["monto_usdt"] + o["costo_usdt"]
        elif abierta is not None:
            pnl.append(o["monto_usdt"] - o["costo_usdt"] - abierta)
            abierta = None
    dec = db.q("SELECT * FROM decisiones")
    lat = sorted(d["llm_latencia_ms"] for d in dec if d["llm_latencia_ms"] is not None)
    rech = sum(d["rechazada"] for d in dec) + db.q("SELECT COUNT(*) AS n FROM ordenes_paper WHERE estado='rechazada'")[0]["n"]
    return Metricas(
        estrategia=nombre,
        costo_pct=rsg.costo_por_operacion * 100,
        rendimiento_neto_pct=100 * (pat[-1] / rsg.capital_inicial - 1),
        drawdown_max_pct=100 * dd,
        win_rate_pct=100 * sum(p > 0 for p in pnl) / len(pnl) if pnl else None,
        operaciones_cerradas=len(pnl),
        ordenes_ejecutadas=len(ords),
        acciones_rechazadas=rech,
        json_invalidos=sum(1 - d["llm_valido"] for d in dec),
        latencia_media_ms=statistics.fmean(lat) if lat else None,
        latencia_p95_ms=lat[int(0.95 * (len(lat) - 1))] if lat else None,
        patrimonio_final=pat[-1],
        dias=len(pat),
    )


def fmt(v: float | None, dec: int = 2, suf: str = "") -> str:
    return "—" if v is None else f"{v:,.{dec}f}{suf}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inicio", default="2025-01-01")
    ap.add_argument("--fin", default="9999-12-31")
    ap.add_argument("--sin-llm", action="store_true", help="omite (b); útil para pruebas rápidas")
    ap.add_argument("--reanudar", action="store_true", help="continúa la corrida con LLM guardada")
    a = ap.parse_args()

    velas = FuenteReplay.desde_csv(CSV_REPLAY).velas
    idx = [i for i, v in enumerate(velas) if a.inicio <= v.fecha <= a.fin]
    rsg = cargar_riesgo()
    predictor = mod.cargar()
    etiqueta = "PROVISIONAL" if predictor.provisional else "FINAL"
    print(f"Periodo {velas[idx[0]].fecha} → {velas[idx[-1]].fecha} ({len(idx)} velas) · modelo {etiqueta}")

    resultados: list[Metricas] = []
    dbs: dict[str, BaseDatos] = {}
    for costo in sorted({rsg.costo_por_operacion, 0.0005}):
        r = rsg.model_copy(update={"costo_por_operacion": costo})
        suf = "" if costo == rsg.costo_por_operacion else f"_costo_{costo * 100:g}pct"
        dbs["modelo_sin_llm" + suf] = correr_agente(velas, idx, r, None, ":memory:", False)
        dbs["comprar_y_mantener" + suf] = comprar_y_mantener(velas, idx, r)
        resultados += [metricas("modelo_sin_llm" + suf, dbs["modelo_sin_llm" + suf], r),
                       metricas("comprar_y_mantener" + suf, dbs["comprar_y_mantener" + suf], r)]
    llm_info: dict[str, object] = {}
    if not a.sin_llm:
        aj = ajustes()
        cli = ClienteOllama(aj.ollama_host, aj.ollama_model, timeout_s=120, reintentos=cargar_agente().llm.reintentos_json)
        llm_info = cli.info()
        print(f"Agente con LLM: {llm_info['modelo']} en {llm_info['hardware']}")
        dbs["agente_llm"] = correr_agente(velas, idx, rsg, cli, RAIZ / "data" / "eval_agente_llm.db", a.reanudar)
        resultados.insert(1, metricas("agente_llm", dbs["agente_llm"], rsg))

    DIR_RES.mkdir(parents=True, exist_ok=True)
    with (DIR_RES / "metricas.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["modelo", *Metricas.__dataclass_fields__])
        for m in resultados:
            w.writerow([etiqueta, *m.__dict__.values()])
    series = {k: {p["fecha"]: p["patrimonio"] for p in db.q("SELECT fecha, patrimonio FROM patrimonio")} for k, db in dbs.items()}
    with (DIR_RES / "patrimonio_diario.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fecha", "cierre_btc", *series])
        for i in idx:
            w.writerow([velas[i].fecha, velas[i].close, *(round(series[k].get(velas[i].fecha, float("nan")), 2) for k in series)])
    comp: dict[str, int] = {}
    if "agente_llm" in dbs:
        sin = {d["fecha_vela"]: d for d in dbs["modelo_sin_llm"].q("SELECT * FROM decisiones")}
        con = dbs["agente_llm"].q("SELECT * FROM decisiones ORDER BY open_time")
        with (DIR_RES / "decisiones_agente_llm.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            campos = ["fecha_vela", "cierre", "pronostico", "senal_modelo", "propuesta", "decision_final", "rechazada", "llm_valido", "llm_latencia_ms", "motivo", "justificacion"]
            w.writerow([*campos, "decision_sin_llm"])
            for d in con:
                w.writerow([*(d[c] for c in campos), sin.get(d["fecha_vela"], {}).get("decision_final", "")])
        for d in con:
            regla = "comprar" if d["senal_modelo"] == "comprar" else "salir"
            clave = f"señal {regla} → LLM {d['propuesta']}"
            comp[clave] = comp.get(clave, 0) + 1

    escribir_md(resultados, etiqueta, velas[idx[0]].fecha, velas[idx[-1]].fecha, len(idx), rsg, llm_info, comp, a)
    for m in resultados:
        print(f"{m.estrategia:32s} {m.rendimiento_neto_pct:+8.2f} %  DD {m.drawdown_max_pct:7.2f} %  órdenes {m.ordenes_ejecutadas}")
    return 0


def escribir_md(res: list[Metricas], etiqueta: str, ini: str, fin: str, n: int, rsg: ConfigRiesgo,
                llm: dict[str, object], comp: dict[str, int], a: argparse.Namespace) -> None:
    aviso = (
        "> ⚠️ **RESULTADOS PROVISIONALES.** Se obtuvieron con el modelo PROVISIONAL (`models/PROVISIONAL.md`), "
        "no con el modelo final de los Avances. No se presentan como resultado final.\n"
        if etiqueta == "PROVISIONAL" else ""
    )
    filas = [
        "| Estrategia | Costo | Rend. neto | Drawdown máx. | Win Rate | Op. cerradas | Órdenes | Rechazadas | JSON inválidos | Latencia media | Latencia p95 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for m in res:
        filas.append(
            f"| {m.estrategia} [{etiqueta}] | {m.costo_pct:g} % | {fmt(m.rendimiento_neto_pct, 2, ' %')} | {fmt(m.drawdown_max_pct, 2, ' %')} | "
            f"{fmt(m.win_rate_pct, 1, ' %')} | {m.operaciones_cerradas} | {m.ordenes_ejecutadas} | {m.acciones_rechazadas} | "
            f"{m.json_invalidos} | {fmt(m.latencia_media_ms, 0, ' ms')} | {fmt(m.latencia_p95_ms, 0, ' ms')} |"
        )
    por = {m.estrategia: m for m in res}
    analisis = []
    if "agente_llm" in por:
        b, s, h = por["agente_llm"], por["modelo_sin_llm"], por["comprar_y_mantener"]
        dif = b.rendimiento_neto_pct - s.rendimiento_neto_pct
        analisis = [
            "## ¿Aporta valor el LLM?",
            "",
            f"- Rendimiento neto: con LLM **{b.rendimiento_neto_pct:+.2f} %** vs sin LLM **{s.rendimiento_neto_pct:+.2f} %** "
            f"(diferencia {dif:+.2f} pp) vs comprar y mantener **{h.rendimiento_neto_pct:+.2f} %**.",
            f"- Drawdown máximo: {b.drawdown_max_pct:.2f} % (LLM) vs {s.drawdown_max_pct:.2f} % (sin LLM) vs {h.drawdown_max_pct:.2f} % (B&H).",
            f"- Órdenes ejecutadas: {b.ordenes_ejecutadas} (LLM) vs {s.ordenes_ejecutadas} (sin LLM).",
            f"- Costo operativo del LLM: latencia media {fmt(b.latencia_media_ms, 0, ' ms')} (p95 {fmt(b.latencia_p95_ms, 0, ' ms')}) por decisión; "
            f"{b.json_invalidos} respuestas JSON inválidas tras reintentos; {b.acciones_rechazadas} propuestas cambiadas por el riesgo.",
            "- Cómo se comportó el LLM frente a la regla del modelo (conteo de velas):",
            "",
            *[f"  - {k}: {v}" for k, v in sorted(comp.items())],
            "",
            "**Lectura honesta:** se trata de UNA trayectoria histórica (un solo periodo, sin intervalos de confianza), "
            "con un modelo provisional cuyo pronóstico tiene poca capacidad predictiva. Una diferencia de pocos puntos "
            "porcentuales entre estrategias no es evidencia estadística de que el LLM aporte (o reste) valor. "
            "Lo que sí muestran los datos es *cómo* cambia el comportamiento: el LLM tiende a "
            + ("ser más conservador al salir (mantiene en vez de vender) " if comp.get("señal salir → LLM mantener", 0) > comp.get("señal salir → LLM vender", 0) else "seguir la regla al salir ")
            + "y añade varios segundos de latencia por decisión. Con el diseño actual el LLM no puede comprar contra el modelo "
            "(el riesgo lo rechaza), así que su efecto se limita a retrasar o evitar ventas y a no comprar.",
            "",
        ]
    texto = "\n".join(
        [
            f"# Resultados de la evaluación ({etiqueta})",
            "",
            aviso,
            f"- **Modo:** REPLAY (velas diarias cerradas de MEXC, instantánea `models/provisional/btcusdt_1d.csv`).",
            f"- **Periodo:** {ini} → {fin} ({n} velas), fuera de la muestra de entrenamiento del modelo provisional.",
            f"- **Capital inicial:** {rsg.capital_inicial:,.0f} USDT · **costo base:** {rsg.costo_por_operacion * 100:g} % "
            f"(`config/risk.yaml`) · sensibilidad con 0.05 % (comisión *taker* de MEXC) para (a) y (c) · "
            f"deslizamiento {rsg.deslizamiento_supuesto_pct:g} %.",
            "- **Ejecución:** señal al cierre de *t*, orden Paper ejecutada a la apertura de *t+1*; mismo motor de riesgo para todas.",
            f"- **LLM:** {llm.get('modelo', '—')} vía Ollama local ({llm.get('host', '—')}), Ollama {llm.get('ollama_version', '—')}, "
            f"{llm.get('parametros', '—')} {llm.get('cuantizacion', '')}, hardware: {llm.get('hardware', '—')}.",
            "- **Win Rate:** % de operaciones cerradas (compra → venta) con resultado neto positivo; "
            "comprar y mantener no cierra operaciones.",
            "- **Comando:** `.venv/bin/python scripts/evaluar.py`" + (" --sin-llm" if a.sin_llm else ""),
            "",
            *filas,
            "",
            *analisis,
            "## Archivos",
            "- `docs/resultados/metricas.csv` — tabla anterior.",
            "- `docs/resultados/patrimonio_diario.csv` — patrimonio diario de cada estrategia.",
            "- `docs/resultados/decisiones_agente_llm.csv` — cada decisión del agente con LLM junto a la decisión sin LLM.",
            "",
        ]
    )
    (RAIZ / "docs" / "resultados.md").write_text(texto, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
