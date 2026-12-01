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
    r = subprocess.run([lsof, "-nP", "-iTCP:11434", "-sTCP:LISTEN"], capture_output=True, text=True, check=False)
    return r.stdout.strip() or "(nadie escucha en 11434)"


def main() -> int:
    c = ClienteOllama(modelo=MODELO, timeout_s=120)
    try:
        info = c.info()
        datos = {
            "simbolo": "BTCUSDT", "fecha_vela": "2025-01-21", "cierre": 106143.82,
            "pronostico_rendimiento": 0.0042, "umbral": 0.0, "senal_modelo": "comprar",
            "distancia_sma20": 0.0763, "volatilidad_20": 0.0254, "posicion_btc": 0.0, "efectivo_usdt": 50000.0,
        }
        r = c.proponer(datos, "2025-01-21")
    except ErrorLLM as e:
        print(f"ERROR [{e.codigo}]: {e.mensaje}")
        return 1
    out = RAIZ / "docs" / "evidencia" / "ollama_local.md"
    out.write_text(
        "# Evidencia: Ollama realmente local\n\n"
        f"Generado: {datetime.now(UTC).isoformat(timespec='seconds')} con `scripts/demo_ollama_local.py`.\n\n"
        "## Dirección de escucha (lsof)\n```\n" + escucha() + "\n```\n\n"
        "## Información del modelo\n```json\n" + json.dumps(info, indent=2, ensure_ascii=False) + "\n```\n\n"
        "## Consulta real\n"
        f"- Latencia: **{r.latencia_ms:.0f} ms** · intentos: {r.intentos} · JSON válido: {r.valida}\n"
        "- Datos enviados (estructurados):\n```json\n" + json.dumps(datos, indent=2) + "\n```\n"
        "- Propuesta validada con Pydantic:\n```json\n" + r.propuesta.model_dump_json(indent=2) + "\n```\n\n"
        "El cliente rechaza cualquier `OLLAMA_HOST` que no sea loopback y los modelos `*-cloud` "
        "(pruebas `test_rechaza_hosts_no_locales` y `test_rechaza_modelos_cloud`).\n",
        encoding="utf-8",
    )
    print(f"OK: {r.propuesta.accion} en {r.latencia_ms:.0f} ms → {out.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
