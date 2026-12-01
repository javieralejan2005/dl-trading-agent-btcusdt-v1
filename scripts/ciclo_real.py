#!/usr/bin/env python3
"""Un ciclo en modo REAL (velas de MEXC en vivo + Ollama local + Paper) y evidencia.

Uso: .venv/bin/python scripts/ciclo_real.py [--db data/agent.db]
Salida: docs/evidencia/ciclo_real.md. Sigue siendo PAPER: no se envía ninguna orden a MEXC.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from app.config import Ajustes  # noqa: E402
from app.servicio import crear_servicio  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/ciclo_real_demo.db")
    a = ap.parse_args()
    s = crear_servicio(Ajustes(run_mode="real", scheduler_activo=False), ruta_db=RAIZ / a.db)
    ahora = datetime.now(UTC).isoformat(timespec="seconds")
    r = s.agente.ciclo()
    d = r.decision or {}
    campos = ["fecha_vela", "cierre", "pronostico", "senal_modelo", "distancia_sma20", "volatilidad_20", "propuesta",
              "justificacion", "llm_valido", "llm_latencia_ms", "llm_modelo", "decision_final", "motivo", "reglas", "provisional"]
    texto = (
        "# Evidencia: ciclo en modo REAL (datos de MEXC en vivo, ejecución Paper)\n\n"
        f"- Ejecutado: {ahora} · resultado: {'OK' if r.ok else 'ERROR'} — {r.mensaje}\n"
        f"- Modelo: {s.predictor.nombre} ({'PROVISIONAL' if s.predictor.provisional else 'final'}) · LLM: {s.llm.modelo if s.llm else '—'}\n"
        "- La vela abierta del día se descarta: la decisión usa la última vela **cerrada**.\n\n"
        "```json\n" + json.dumps({k: d.get(k) for k in campos}, indent=2, ensure_ascii=False) + "\n```\n"
    )
    (RAIZ / "docs" / "evidencia" / "ciclo_real.md").write_text(texto, encoding="utf-8")
    print(texto)
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
