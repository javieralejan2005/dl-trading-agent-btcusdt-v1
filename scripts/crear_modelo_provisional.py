#!/usr/bin/env python3
"""Crea el modelo PROVISIONAL (solo mientras no estén los artefactos reales de los Avances).

- Descarga TODAS las velas diarias cerradas de BTCUSDT desde MEXC (datos públicos) paginando hacia atrás
  y las guarda en models/provisional/btcusdt_1d.csv (instantánea reproducible).
- Ajusta una regresión lineal (mínimos cuadrados, numpy) sobre 20 rendimientos estandarizados usando
  SOLO datos hasta FIN_ENTRENAMIENTO. Lo posterior queda fuera de muestra para la evaluación (Fase 9).
- δ = 0 (regla: comprar si ŷ > 0). No se optimiza δ para no sobreajustar.

Uso:  .venv/bin/python scripts/crear_modelo_provisional.py [--sin-descarga]
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
from app.mexc import ClienteMexc, Vela  # noqa: E402

DIR = RAIZ / "models" / "provisional"
CSV = DIR / "btcusdt_1d.csv"
FIN_ENTRENAMIENTO = "2024-12-31"
VENTANA = 20


def descargar() -> None:
    c = ClienteMexc()
    velas = c.velas(cantidad=2800)  # MEXC: velas a las 16:00 UTC antes de 2018-08-23 y hueco el 2019-03-20
    DIR.mkdir(parents=True, exist_ok=True)
    with CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["open_time", "open", "high", "low", "close", "volume", "close_time", "fecha"])
        for v in velas:
            w.writerow([v.open_time, v.open, v.high, v.low, v.close, v.volume, v.close_time, v.fecha])
    print(f"{len(velas)} velas cerradas: {velas[0].fecha} → {velas[-1].fecha}")


def leer_csv() -> list[Vela]:
    with CSV.open(encoding="utf-8") as f:
        return [Vela(int(r["open_time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]),
                     float(r["volume"]), int(r["close_time"])) for r in csv.DictReader(f)]


def main() -> None:
    if "--sin-descarga" not in sys.argv:
        descargar()
    velas = [v for v in leer_csv() if v.fecha <= FIN_ENTRENAMIENTO]
    p = np.array([v.close for v in velas])
    r = p[1:] / p[:-1] - 1
    X = np.stack([r[i - VENTANA:i] for i in range(VENTANA, len(r))])
    y = r[VENTANA:]
    media, desv = X.mean(axis=0), X.std(axis=0, ddof=0)
    Z = np.column_stack([(X - media) / desv, np.ones(len(X))])
    beta, *_ = np.linalg.lstsq(Z, y, rcond=None)
    pred = Z @ beta
    mae, rmse = float(np.mean(np.abs(pred - y))), float(np.sqrt(np.mean((pred - y) ** 2)))
    modelo = {
        "tipo": "regresion_lineal_provisional",
        "PROVISIONAL": True,
        "ventana": VENTANA,
        "entrada": "20 rendimientos diarios r_t = P_t/P_{t-1} - 1 (antiguo -> reciente), estandarizados",
        "salida": "y_hat = P_{t+1}/P_t - 1",
        "entrenado_desde": velas[0].fecha,
        "entrenado_hasta": velas[-1].fecha,
        "n_muestras": int(len(y)),
        "mae_entrenamiento": mae,
        "rmse_entrenamiento": rmse,
        "delta": 0.0,
        "creado": datetime.now(UTC).date().isoformat(),
        "media_x": media.tolist(),
        "desv_x": desv.tolist(),
        "coef": beta[:-1].tolist(),
        "intercepto": float(beta[-1]),
    }
    (DIR / "modelo_provisional.json").write_text(json.dumps(modelo, indent=1), encoding="utf-8")
    print(f"Modelo provisional: n={len(y)}, MAE={mae:.5f}, RMSE={rmse:.5f}, hasta {velas[-1].fecha}")


if __name__ == "__main__":
    main()
