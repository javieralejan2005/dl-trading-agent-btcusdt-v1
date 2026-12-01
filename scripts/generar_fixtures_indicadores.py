#!/usr/bin/env python3
"""Genera backend/tests/fixtures/indicadores_ref.json con la librería de referencia `ta` (SOLO desarrollo).

Las pruebas comparan nuestros indicadores con estos valores sin necesitar `ta` en CI.
Uso: .venv/bin/pip install ta pandas && .venv/bin/python scripts/generar_fixtures_indicadores.py
"""
import csv
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
import ta

RAIZ = Path(__file__).resolve().parents[1]
filas = list(csv.DictReader((RAIZ / "models/provisional/btcusdt_1d.csv").open(encoding="utf-8")))[:400]
df = pd.DataFrame({k: [float(r[k]) for r in filas] for k in ("open", "high", "low", "close", "volume")})
m = ta.trend.MACD(df.close, 26, 12, 9)
b = ta.volatility.BollingerBands(df.close, 20, 2)


def lista(s: pd.Series) -> list:
    return [None if np.isnan(x) else float(x) for x in s.to_numpy()]


salida = {
    "fuente": f"ta {version('ta')} (bukosabino) sobre models/provisional/btcusdt_1d.csv, primeras 400 velas",
    "nota": "RSI/ATR/MACD de `ta` se siembran con EWM desde el primer dato; los nuestros con la media simple de Wilder. "
            "Se comparan desde el índice 300 (tras el calentamiento).",
    "ohlcv": {k: df[k].tolist() for k in df},
    "rsi14": lista(ta.momentum.RSIIndicator(df.close, 14).rsi()),
    "atr14": lista(ta.volatility.AverageTrueRange(df.high, df.low, df.close, 14).average_true_range()),
    "macd": lista(m.macd()), "macd_senal": lista(m.macd_signal()), "macd_hist": lista(m.macd_diff()),
    "bb_inf": lista(b.bollinger_lband()), "bb_media": lista(b.bollinger_mavg()), "bb_sup": lista(b.bollinger_hband()),
    "vwap20": lista(ta.volume.VolumeWeightedAveragePrice(df.high, df.low, df.close, df.volume, 20).volume_weighted_average_price()),
    "adx14": lista(ta.trend.ADXIndicator(df.high, df.low, df.close, 14).adx()),
}
(RAIZ / "backend/tests/fixtures/indicadores_ref.json").write_text(json.dumps(salida), encoding="utf-8")
print("fixtures escritos")
