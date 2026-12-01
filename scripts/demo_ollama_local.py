#!/usr/bin/env python3
"""Evidencia: consulta REAL a Ollama local (127.0.0.1), sin inferencia en la nube.

Escribe docs/evidencia/ollama_local.md con: dirección de escucha de Ollama (lsof), modelo, versión,
hardware, latencia y la propuesta JSON validada. Uso: .venv/bin/python scripts/demo_ollama_local.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from app.llm import ClienteOllama, ErrorLLM  # noqa: E402

MODELO = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")


def escucha() -> str:
    lsof = shutil.which("lsof")
    if not lsof:
        return "(lsof no disponible)"
    r = subprocess.run(
        [lsof, "-nP", "-iTCP:11434", "-sTCP:LISTEN"], capture_output=True, text=True, check=False
    )  # noqa: S603 - argumentos fijos
    return r.stdout.strip() or "(nadie escucha en 11434)"


def main() -> int:
    from app.agentes import PanelAgentes, cargar_config_agentes
    from app.datos import fixture
    from app.ejecucion.bucle import ContextoEntrada
    from app.estrategia import cargar_estrategia, leer

    c = ClienteOllama(modelo=MODELO, timeout_s=120)
    try:
        info = c.info()
    except ErrorLLM as e:
        print(f"ERROR [{e.codigo}]: {e.mensaje}")
        return 1
    est = cargar_estrategia(temporalidad="4h")
    velas = fixture("4h")
    i = next(
        i
        for i in range(len(velas) - 1, 1000, -1)
        if (lec := leer(velas[i - 399 : i + 1], est)) and lec.senal_entrada
    )
    lec = leer(velas[i - 399 : i + 1], est)
    assert lec is not None  # noqa: S101
    ctx = ContextoEntrada(
        velas[i - 399 : i + 1],
        lec,
        round(lec.cierre - 2 * lec.atr, 2),
        round(lec.cierre + 3 * lec.atr, 2),
        0.01,
        {"rr_neto": 1.33, "acierto_equilibrio": 0.43},
    )
    voto = PanelAgentes(
        c, cargar_config_agentes(), extra={"temporalidad": "4h", "fecha_vela": velas[i].fecha_hora}
    )(ctx)
    filas = "\n".join(
        f"| {a['rol']} | {a['voto']} | {a['confianza']:.2f} | {a['valido']} | {a['latencia_ms'] or 0:.0f} | {a['razon'][:90]} |"
        for a in voto.detalle["agentes"]
    )
    out = RAIZ / "docs" / "evidencia" / "ollama_local.md"
    out.write_text(
        "# Evidencia: Ollama realmente local (sin inferencia en la nube)\n\n"
        f"Generado: {datetime.now(UTC).isoformat(timespec='seconds')} con `scripts/demo_ollama_local.py`.\n\n"
        "## Dirección de escucha (lsof)\n```\n" + escucha() + "\n```\n\n"
        "## Modelo y hardware\n```json\n" + json.dumps(info, indent=2, ensure_ascii=False) + "\n```\n\n"
        f"## Consulta real: 4 agentes sobre la vela {velas[i].fecha_hora} (señal de entrada)\n"
        "Temperatura 0 y semilla 42; salida JSON validada con Pydantic (`{voto, confianza, razon, evidencia[]}`).\n\n"
        "| Agente | Voto | Confianza | JSON válido | Latencia ms | Razón |\n|---|---|---|---|---|---|\n"
        + filas
        + "\n\n"
        f"Coordinador: {voto.detalle['coordinacion']['explicacion']}\n\n"
        "El cliente rechaza cualquier `OLLAMA_HOST` que no sea loopback y los modelos `*-cloud` "
        "(pruebas `test_rechaza_hosts_no_locales` y `test_rechaza_modelos_cloud`).\n",
        encoding="utf-8",
    )
    print(
        f"OK: {len(voto.detalle['agentes'])} agentes en {voto.detalle['segundos']} s → {out.relative_to(RAIZ)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
