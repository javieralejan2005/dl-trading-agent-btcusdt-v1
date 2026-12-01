#!/usr/bin/env python3
"""Comparación del protocolo con el pipeline COMPLETO de la app (orquestador, agentes, riesgo, PaperBroker, bitácora):
(a) regla técnica + riesgo SIN LLM, (b) agente CON LLM (4 agentes que confirman/vetan), (c) comprar y mantener.

Mismo periodo (prueba sellada del modelo, desde 2025-06-01), mismas velas 4h, mismo escenario de costos y tamaño fijo
(modo medición) para que (a) y (b) vean exactamente las mismas entradas candidatas. Modo REPLAY etiquetado.

Uso: .venv/bin/python scripts/comparar_llm.py [--desde 2025-06-01] [--costos realista] [--sin-llm]
Salida: docs/resultados.md (sección de comparación) y docs/resultados/comparacion_llm.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

from pydantic import SecretStr  # noqa: E402

from app.config import Ajustes  # noqa: E402
from app.metricas import drawdown_maximo  # noqa: E402
from app.servicio import Servicio, crear_servicio  # noqa: E402


def correr(nombre: str, desde: str, costos: str, llm: object, db: Path) -> tuple[Servicio, float]:
    for sufijo in ("", "-wal", "-shm"):
        Path(str(db) + sufijo).unlink(missing_ok=True)
    aj = Ajustes(
        _env_file=None,
        run_mode="replay",
        agent_api_key=SecretStr("comparacion-local"),
        scheduler_activo=False,
        replay_inicio=desde,
        escenario_costos=costos,
    )  # type: ignore[call-arg]
    s = crear_servicio(aj, ruta_db=db, llm=llm)
    rsg = s.orq.rsg.model_copy(update={"modo_tamano": "fijo"})
    s.orq.rsg = rsg
    s.orq.sesion.rsg = rsg
    t0 = time.perf_counter()
    n = 0
    while True:
        r = s.ciclo_manual()
        if not r.ok:
            if "Replay terminado" in r.mensaje:
                break
            raise SystemExit(f"{nombre}: ciclo fallido: {r.mensaje}")
        n += 1
        if n % 200 == 0:
            print(f"  {nombre}: {n} velas · {time.perf_counter() - t0:.0f} s", flush=True)
    return s, time.perf_counter() - t0


def resumen(s: Servicio) -> dict[str, object]:
    m = s.orq.metricas()
    dec = [json.loads(d["registro"]) for d in s.orq.db.q("SELECT registro FROM decisiones")]
    candidatas = [d for d in dec if d.get("voto")]
    lat = [a["latencia_ms"] for d in candidatas for a in d["voto"].get("agentes", []) if a.get("latencia_ms")]
    por_dec = [
        sum(a["latencia_ms"] or 0 for a in d["voto"].get("agentes", []))
        for d in candidatas
        if d["voto"].get("agentes")
    ]
    vetadas_ia = sum(d["accion"] == "vetada_ia" for d in dec)
    vetadas_riesgo = sum(d["accion"] == "vetada_riesgo" for d in dec)
    rechazadas = sum(d["accion"] in {"rechazada_orden", "sin_tamano"} for d in dec)
    fallos = sum(
        1
        for d in candidatas
        for a in d["voto"].get("agentes", [])
        if not a["valido"] and a.get("error") != "LLM desactivado"
    )
    return {
        **m,
        "velas": len(dec),
        "candidatas": len(candidatas),
        "vetadas_ia": vetadas_ia,
        "vetadas_riesgo": vetadas_riesgo,
        "rechazadas_orden_o_tamano": rechazadas,
        "agentes_fallidos": fallos,
        "latencia_agente_media_ms": statistics.fmean(lat) if lat else None,
        "latencia_decision_media_s": statistics.fmean(por_dec) / 1000 if por_dec else None,
        "bitacora_integra": s.orq.db.bitacora.verificar().ok,
    }


def comprar_y_mantener(s: Servicio, desde_ms: int) -> dict[str, object]:
    c = s.orq.costos
    velas = [v for v in s.orq.fuente.velas if v.open_time >= desde_ms]  # type: ignore[attr-defined]
    capital = s.orq.rsg.capital_inicial
    q = capital / (c.precio_compra_mercado(velas[0].open) * (1 + c.taker))
    curva = [q * v.close for v in velas]
    curva[-1] = q * c.precio_venta_mercado(velas[-1].close) * (1 - c.taker)
    return {
        "rendimiento_neto": curva[-1] / capital - 1,
        "drawdown_max": drawdown_maximo(curva),
        "operaciones": 1,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2025-06-01")
    ap.add_argument("--costos", default="realista")
    ap.add_argument("--sin-llm", action="store_true")
    a = ap.parse_args()
    filas: dict[str, dict[str, object]] = {}
    s_a, t_a = correr("a_sin_llm", a.desde, a.costos, None, RAIZ / "data" / "comparacion_sin_llm.db")
    filas["(a) regla técnica + riesgo, SIN LLM"] = {**resumen(s_a), "segundos": t_a}
    llm_info: dict[str, object] = {}
    if not a.sin_llm:
        from app.agentes import cargar_config_agentes
        from app.llm import ClienteOllama

        cli = ClienteOllama(timeout_s=cargar_config_agentes().timeout_s, reintentos=0, reintentos_conexion=1)
        llm_info = cli.info()
        s_b, t_b = correr("b_con_llm", a.desde, a.costos, cli, RAIZ / "data" / "comparacion_con_llm.db")
        filas["(b) agente CON LLM (4 agentes confirman/vetan)"] = {**resumen(s_b), "segundos": t_b}
    from datetime import UTC, datetime

    filas["(c) comprar y mantener"] = comprar_y_mantener(
        s_a, int(datetime.fromisoformat(a.desde).replace(tzinfo=UTC).timestamp() * 1000)
    )
    salida = RAIZ / "docs" / "resultados"
    salida.mkdir(parents=True, exist_ok=True)
    campos = sorted({k for f in filas.values() for k in f})
    with (salida / f"comparacion_llm_{a.costos}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["estrategia", *campos])
        for n, fila in filas.items():
            w.writerow([n, *(fila.get(k) for k in campos)])
    (salida / f"comparacion_llm_{a.costos}.json").write_text(
        json.dumps(
            {"desde": a.desde, "costos": a.costos, "llm": llm_info, "filas": filas}, indent=1, default=str
        ),
        encoding="utf-8",
    )
    for n, f_ in filas.items():
        print(
            n,
            {
                k: f_.get(k)
                for k in (
                    "operaciones",
                    "rendimiento_neto",
                    "drawdown_max",
                    "expectativa_r",
                    "vetadas_ia",
                    "latencia_decision_media_s",
                )
            },
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
