#!/usr/bin/env python3
"""≥ 20 ciclos válidos en modo REPLAY (etiquetado) con el pipeline completo y los agentes de Ollama local.

Uso: .venv/bin/python scripts/replay.py [--ciclos 60] [--inicio 2025-06-01] [--db data/demo_replay.db]
Salida: docs/evidencia/replay_ciclos.md. La BD queda para `scripts/reconstruir_decision.py --db ...`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from pydantic import SecretStr  # noqa: E402

from app.config import Ajustes  # noqa: E402
from app.servicio import crear_servicio  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ciclos", type=int, default=60)
    ap.add_argument("--inicio", default="2025-06-01")
    ap.add_argument("--db", default="data/demo_replay.db")
    a = ap.parse_args()
    ruta = RAIZ / a.db
    for suf in ("", "-wal", "-shm"):
        Path(str(ruta) + suf).unlink(missing_ok=True)
    s = crear_servicio(
        Ajustes(
            _env_file=None,
            run_mode="replay",
            agent_api_key=SecretStr("replay-local"),
            scheduler_activo=False,  # type: ignore[call-arg]
            replay_inicio=a.inicio,
        ),
        ruta_db=ruta,
    )
    validos = 0
    for _ in range(a.ciclos):
        r = s.ciclo_manual()
        validos += int(r.ok and not r.duplicado)
        print(("OK " if r.ok else "ERR") + " " + r.mensaje, flush=True)
    dec = s.orq.db.q(
        "SELECT open_time, fecha, accion, motivo, bitacora_seq, registro FROM decisiones ORDER BY open_time"
    )
    v = s.orq.db.bitacora.verificar()
    lineas = [
        f"# Evidencia: {validos} ciclos válidos en modo REPLAY (Paper)",
        "",
        "> **REPLAY**: velas 4h históricas cerradas de MEXC (`fixtures/ohlcv/btcusdt_4h.csv`), sin internet, BD propia. "
        "No se mezcla con el modo real ni representa operaciones reales.",
        "",
        f"- Comando: `.venv/bin/python scripts/replay.py --ciclos {a.ciclos} --inicio {a.inicio}`",
        f"- LLM: {getattr(s.orq.llm, 'modelo', None)} (Ollama local 127.0.0.1) · modelo ML: {s.orq.modelo.nombre} (usable={s.orq.modelo.usable})",
        f"- Bitácora: {v.detalle} Último hash `{v.ultimo_hash[:16]}…`",
        f"- Métricas Paper: {json.dumps({k: s.orq.metricas()[k] for k in ('operaciones', 'rendimiento_neto', 'drawdown_max')})}",
        "",
        "| Vela (UTC) | Acción | Agentes (voto) | Motivo | Bitácora |",
        "|---|---|---|---|---|",
    ]
    for d in dec:
        t = json.loads(d["registro"])
        votos = ", ".join(f"{x['rol']}:{x['voto']}" for x in (t.get("voto") or {}).get("agentes", [])) or "—"
        lineas.append(
            f"| {d['fecha']} | **{d['accion']}** | {votos} | {d['motivo'][:90]} | #{d['bitacora_seq']} |"
        )
    (RAIZ / "docs" / "evidencia" / "replay_ciclos.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"\n{validos} ciclos válidos → docs/evidencia/replay_ciclos.md · BD {a.db}")
    return 0 if validos >= 20 else 1


if __name__ == "__main__":
    sys.exit(main())
