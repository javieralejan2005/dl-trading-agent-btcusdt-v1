#!/usr/bin/env python3
"""Analiza los votos de los agentes en una BD de la app (p. ej. la corrida con LLM de scripts/comparar_llm.py).

Uso: .venv/bin/python scripts/analizar_votos.py data/comparacion_con_llm.db  → JSON en docs/resultados/votos_agentes.json
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from app.almacen import Almacen  # noqa: E402


def main() -> int:
    db = Almacen(
        Path(sys.argv[1]), "replay", permitir_esquema_previo=True
    )  # solo lectura
    votos: Counter[str] = Counter()
    fuerte: Counter[str] = Counter()
    puntuaciones = []
    ejemplos = []
    for d in db.q(
        "SELECT registro FROM decisiones WHERE accion IN ('vetada_ia','entrada_enviada')"
    ):
        t = json.loads(d["registro"])
        v = t["voto"]
        for a in v["agentes"]:
            votos[f"{a['rol']}:{a['voto']}"] += 1
        fuerte[str(v["coordinacion"]["veto_fuerte"])] += 1
        puntuaciones.append(v["coordinacion"]["puntuacion"])
        if (
            len(ejemplos) < 3
            and t["accion"] == "vetada_ia"
            and len(puntuaciones) % 50 == 0
        ):
            ejemplos.append(
                {
                    "vela": t["vela"],
                    "agentes": [
                        {k: a[k] for k in ("rol", "voto", "confianza", "razon")}
                        for a in v["agentes"]
                    ],
                    "datos_riesgo": v["datos_por_rol"]["riesgo"],
                }
            )
    res = {
        "votos": dict(sorted(votos.items())),
        "veto_fuerte_por": dict(fuerte),
        "candidatas": len(puntuaciones),
        "S_media": statistics.fmean(puntuaciones) if puntuaciones else None,
        "S_no_negativa": sum(s >= 0 for s in puntuaciones),
        "ejemplos": ejemplos,
    }
    (RAIZ / "docs" / "resultados" / "votos_agentes.json").write_text(
        json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    print(
        json.dumps(
            {k: v for k, v in res.items() if k != "ejemplos"},
            indent=1,
            ensure_ascii=False,
        )
    )
    for e in res["ejemplos"][:1]:
        for a in e["agentes"]:
            print(a["rol"], a["voto"], a["confianza"], "|", a["razon"][:170])
        print(e["datos_riesgo"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
