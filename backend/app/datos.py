"""Fixtures OHLCV locales (modo demo/replay sin internet) y utilidades de series. Todas las horas en UTC."""

from __future__ import annotations

import csv
from pathlib import Path

from app.config import RAIZ
from app.mexc import Vela

DIR_FIXTURES = RAIZ / "fixtures" / "ohlcv"


def cargar_csv(ruta: Path) -> list[Vela]:
    """Lee un CSV de velas cerradas tal cual (sin rellenar huecos)."""
    try:
        with ruta.open(encoding="utf-8") as f:
            return [
                Vela(
                    int(r["open_time"]),
                    float(r["open"]),
                    float(r["high"]),
                    float(r["low"]),
                    float(r["close"]),
                    float(r["volume"]),
                    int(r["close_time"]),
                )
                for r in csv.DictReader(f)
            ]
    except FileNotFoundError as e:
        raise FileNotFoundError(
            f"No existe {ruta}. Genera las fixtures con scripts/descargar_velas.py <tf>."
        ) from e


def fixture(temporalidad: str) -> list[Vela]:
    return cargar_csv(DIR_FIXTURES / f"btcusdt_{temporalidad}.csv")
