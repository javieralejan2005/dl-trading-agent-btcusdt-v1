# Evidencia: 25 ciclos válidos en modo REPLAY (Paper) — MODELO PROVISIONAL

> **REPLAY**: velas históricas cerradas de MEXC (instantánea `models/provisional/btcusdt_1d.csv`), base de datos propia del replay. No se mezcla con el modo real ni representa operaciones reales.

- Comando: `.venv/bin/python scripts/replay.py --ciclos 25 --inicio 2025-01-01`
- LLM: qwen2.5:3b (Ollama local 127.0.0.1)
- Modelo: regresion_lineal_provisional provisional-055d89e3dcf4 · δ = 0.0
- Ciclos válidos: **25** · órdenes: 1 (ejecutadas 1, rechazadas 0, pendientes 0)
- Cartera final: 0.01 USDT + 0.528587 BTC · patrimonio 55,367.84 USDT

| Vela (t) | Cierre | ŷ | Señal | Propuesta | Final | JSON ok | Latencia ms | Motivo |
|---|---|---|---|---|---|---|---|---|
| 2025-01-01 | 94,591.79 | +0.0073% | comprar | comprar | **comprar** | sí | 3510 | Señal de compra aprobada por el riesgo. |
| 2025-01-02 | 96,984.79 | +0.1003% | comprar | comprar | **mantener** | sí | 3178 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-03 | 98,174.18 | -0.0715% | efectivo | mantener | **mantener** | sí | 3783 | Se mantiene la posición actual. |
| 2025-01-04 | 98,220.51 | +0.1473% | comprar | comprar | **mantener** | sí | 3520 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-05 | 98,363.61 | +0.6804% | comprar | comprar | **mantener** | sí | 3176 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-06 | 102,235.60 | +0.2475% | comprar | comprar | **mantener** | sí | 3179 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-07 | 96,954.60 | +0.5263% | comprar | comprar | **mantener** | sí | 3220 | Pérdida del día -5.17 % alcanza el máximo de 5 %: se bloquean nuevas compras. |
| 2025-01-08 | 95,068.15 | +0.0097% | comprar | comprar | **mantener** | sí | 3476 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-09 | 92,552.49 | +0.5223% | comprar | comprar | **mantener** | sí | 3463 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-10 | 94,726.10 | -0.3374% | efectivo | mantener | **mantener** | sí | 3451 | Se mantiene la posición actual. |
| 2025-01-11 | 94,599.99 | +0.0466% | comprar | comprar | **mantener** | sí | 3420 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-12 | 94,545.06 | -0.0359% | efectivo | mantener | **mantener** | sí | 3339 | Se mantiene la posición actual. |
| 2025-01-13 | 94,536.10 | +0.2725% | comprar | comprar | **mantener** | sí | 3225 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-14 | 96,560.86 | +0.5579% | comprar | comprar | **mantener** | sí | 3187 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-15 | 100,497.35 | +0.1983% | comprar | comprar | **mantener** | sí | 3185 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-16 | 99,987.29 | +0.3761% | comprar | comprar | **mantener** | sí | 3131 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-17 | 104,077.47 | -0.0940% | efectivo | mantener | **mantener** | sí | 4350 | Se mantiene la posición actual. |
| 2025-01-18 | 104,556.22 | +0.7182% | comprar | comprar | **mantener** | sí | 3114 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-19 | 101,311.29 | +0.2392% | comprar | comprar | **mantener** | sí | 3124 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-20 | 102,260.00 | -0.0023% | efectivo | comprar | **mantener** | sí | 3618 | El LLM propuso comprar pero la señal del modelo no es de compra (ŷ ≤ δ). |
| 2025-01-21 | 106,143.82 | -0.3061% | efectivo | mantener | **mantener** | sí | 3651 | Se mantiene la posición actual. |
| 2025-01-22 | 103,706.66 | +0.2839% | comprar | comprar | **mantener** | sí | 3819 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-23 | 103,910.34 | -0.0081% | efectivo | mantener | **mantener** | sí | 3588 | Se mantiene la posición actual. |
| 2025-01-24 | 104,871.16 | +0.2750% | comprar | comprar | **mantener** | sí | 3735 | Ya hay posición abierta al máximo de exposición. |
| 2025-01-25 | 104,746.86 | +0.2505% | comprar | comprar | **mantener** | sí | 3246 | Ya hay posición abierta al máximo de exposición. |

## Órdenes Paper (ejecución a la apertura de t+1)

| # | Lado | Estado | Precio | BTC | Motivo |
|---|---|---|---|---|---|
| 1 | comprar | ejecutada | 94,591.79 | 0.528587 | Ejecutada a la apertura de 2025-01-02 |
