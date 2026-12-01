#!/usr/bin/env python3
"""Descarga velas CERRADAS de BTCUSDT (datos públicos de MEXC) a fixtures/ohlcv/btcusdt_<tf>.csv.

Pagina hacia atrás (≤ 500 por petición). Los huecos se DETECTAN y se informan, nunca se rellenan.
Uso: .venv/bin/python scripts/descargar_velas.py 4h --desde 2019-04-02
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from app.mexc import INTERVALOS_MS, ClienteMexc, detectar_huecos  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("temporalidad", choices=sorted(INTERVALOS_MS))
    ap.add_argument("--desde", default="2019-04-02")
    a = ap.parse_args()
    inicio = int(datetime.fromisoformat(a.desde).replace(tzinfo=UTC).timestamp() * 1000)
    ahora = int(datetime.now(UTC).timestamp() * 1000)
    cantidad = (ahora - inicio) // INTERVALOS_MS[a.temporalidad] + 2
    velas = [v for v in ClienteMexc().velas("BTCUSDT", a.temporalidad, cantidad, validar=False) if v.open_time >= inicio]
    destino = RAIZ / "fixtures" / "ohlcv" / f"btcusdt_{a.temporalidad}.csv"
    with destino.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["open_time", "open", "high", "low", "close", "volume", "close_time", "fecha_utc"])
        for v in velas:
            w.writerow([v.open_time, v.open, v.high, v.low, v.close, v.volume, v.close_time, v.fecha_hora])
    huecos = detectar_huecos(velas, a.temporalidad)
    print(f"{len(velas)} velas {a.temporalidad}: {velas[0].fecha_hora} → {velas[-1].fecha_hora} UTC · {len(huecos)} huecos")
    for h in huecos[:20]:
        print("  hueco:", h)
    return 0


if __name__ == "__main__":
    sys.exit(main())
