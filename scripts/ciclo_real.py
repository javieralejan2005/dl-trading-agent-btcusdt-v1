#!/usr/bin/env python3
"""Un ciclo en modo REAL: velas 4h de MEXC en vivo (datos públicos) + agentes de Ollama local + PaperBroker.

Sigue siendo PAPER: no existe ruta de órdenes reales. BD propia del modo real (temporal por defecto).
Uso: .venv/bin/python scripts/ciclo_real.py [--db data/ciclo_real_final.db]   → docs/evidencia/ciclo_real.md
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from pydantic import SecretStr  # noqa: E402

from app.config import Ajustes  # noqa: E402
from app.servicio import crear_servicio  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/ciclo_real_final.db")
    a = ap.parse_args()
    s = crear_servicio(
        Ajustes(
            _env_file=None,
            run_mode="real",
            agent_api_key=SecretStr("ciclo-real-local"),
            scheduler_activo=False,
        ),  # type: ignore[call-arg]
        ruta_db=RAIZ / a.db,
    )
    ahora = datetime.now(UTC).isoformat(timespec="seconds")
    r = s.orq.ciclo()
    en_curso = s.orq.fuente.en_curso(0)
    d = s.orq.db.q("SELECT registro FROM decisiones ORDER BY open_time DESC LIMIT 1")
    t = json.loads(d[0]["registro"]) if d else {}
    resumen = {k: t.get(k) for k in ("vela", "accion", "motivo", "velas", "lectura", "modelo")}
    texto = (
        "# Evidencia: ciclo en modo REAL (datos de MEXC en vivo, ejecución PAPER)\n\n"
        f"- Ejecutado: {ahora} · resultado: {'OK' if r.ok else 'ERROR'} — {r.mensaje}\n"
        f"- Vela en curso (solo informativa, NO se usa para decidir): {en_curso.fecha_hora if en_curso else '—'}\n"
        f"- La decisión usa la última vela **cerrada**: {t.get('vela')}\n\n```json\n"
        + json.dumps(resumen, indent=1, ensure_ascii=False, default=str)
        + "\n```\n"
    )
    (RAIZ / "docs" / "evidencia" / "ciclo_real.md").write_text(texto, encoding="utf-8")
    print(texto[:1500])
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
