# Modelo predictivo — P(TP antes que SL) · 4h

> Generado por `python -m ml.entrenar` (registro `ml/registro/246bf151fd.json`, 2026-12-01T20:55:19+00:00). No editar a mano.
> Hardware: arm64 Darwin 27.2.0 · Python 3.12.14 (CPU; PyTorch determinista). Duración total: 145 s.

## 1. Problema y objetivo
Objetivo **alineado con la regla de trading** (`docs/ESTRATEGIA.md`): para cada vela cerrada *t*, ¿se toca el **TP**
(cierre + 3·ATR) **antes** que el **SL** (cierre − 2·ATR) en las siguientes **H = 20 velas**?
Etiquetado de **triple barrera** (`ml/etiquetas.py`): SL tiene prioridad si ambos se tocan en la misma vela; la barrera
vertical cuenta como «no TP». Tasa base en desarrollo: **0.282**. El acierto que hace falta para no
perder con costos realistas es **0.423**: el modelo solo sirve si encuentra zonas donde la probabilidad calibrada lo supere.
El modelo de rendimiento del curso (20 rendimientos → ŷ) se conserva como feature (`ret_lineal_curso`).

## 2. Datos y features
- Fuente: velas **cerradas** 4h de BTCUSDT (MEXC, datos públicos), `fixtures/ohlcv/btcusdt_4h.csv` (sha256 05a31e8f3c6b4eae…),
  2019-04-02 → 2026-12-01 UTC. Hueco real detectado (2022-01-09) **sin rellenar**: las ventanas que lo contienen no se usan.
- 16 features, solo con información pasada (`backend/app/features.py`, las mismas que usa la app):
  `r1`, `r5`, `r20`, `ret_lineal_curso`, `rsi`, `macd_hist_atr`, `atr_rel`, `adx`, `dist_sma20`, `dist_sma50`, `pend_sma50`, `bb_pct`, `dist_vwap`, `vol_z`, `regimen`, `senal`.
- Escalado **dentro de cada pliegue** (solo con su entrenamiento); calibración en un tramo posterior separado por embargo.
- Muestras: desarrollo 13190 · prueba final 3273.

## 3. Validación
- **Walk-forward expansivo** de 5 pliegues sobre el desarrollo, con **embargo de 20 velas ≥ H**
  entre entrenamiento → calibración → prueba (purga de etiquetas que se solapan). Nunca se mezcla al azar.
- **Prueba final sellada** desde **2025-06-01** (con embargo previo): se usa UNA vez, con el modelo y el umbral
  ya fijados en desarrollo.
- **Contaminación declarada:** al elegir la temporalidad (1d vs 4h, `docs/ESTRATEGIA.md`) se vieron el **número de operaciones y las
  métricas agregadas de la regla técnica sobre toda la historia** (incluido el periodo final). No se ajustó ningún parámetro de
  trading ni del modelo con esa información; los parámetros de la estrategia se fijaron antes.

## 4. Modelos (fuera de muestra en desarrollo)
| Modelo | Brier (OOS) | Log loss | AUC | Costo (s, 5 pliegues) |
|---|---|---|---|---|
| logistica **(elegido)** | 0.1990 | 0.5934 | 0.552 | 0.1 |
| gbm | 0.1990 | 0.6134 | 0.546 | 1.2 |
| lstm | 0.1997 | 0.5975 | 0.538 | 10.9 |

Brier de la **tasa base** (predecir siempre la frecuencia del entrenamiento): 0.1994.
Elegido: **logistica** (menor Brier; desempate por costo). *Brier skill score* frente a la tasa base: **0.18%**
(criterio a priori para considerar que mejora: ≥ 1 %) → **NO mejora de forma relevante**.
LSTM: 32 velas × 16 features, 32 unidades, early stopping temporal; no había checkpoints del curso en `models/`.

## 5. Calibración y umbral
Calibración **isotónica** dentro del pliegue (regla a priori: isotónica si hay ≥ 1000 muestras de calibración).

![Fiabilidad](figuras/fiabilidad_4h.png)

**Umbral:** la menor probabilidad de la rejilla 0.30–0.70 tal que (a) la tasa observada de las predicciones por encima
supere el acierto de equilibrio realista (0.423) + 0.02, (b) todos los tramos de la curva por encima lo superen y (c) haya ≥ 50 casos.
Resultado: **ninguno cumple → el modelo no se usa para decidir**.

Prueba final: Brier 0.1946 (tasa base 0.1953), AUC 0.536.

## 6. Del modelo al PnL (mismo motor que el paper; métricas con costos)
Riesgo fijo por operación (modo medición, `docs/ESTRATEGIA.md` §5). Líneas base con la MISMA gestión de salida, riesgo y costos.
p vs azar = proporción de las semillas al azar con rendimiento ≥ al de la estrategia (permutación).

### Prueba final sellada — costos realistas
| Estrategia | Ops | Win rate [Wilson 95 %] | Expectativa (R) [IC 95 % bootstrap] | PF | RR neto | Acierto equilibrio | DD máx. | Sharpe | Rend. neto | p vs azar (rend.) |
|---|---|---|---|---|---|---|---|---|---|---|
| Regla técnica + riesgo | 54 | 35.2 % [23.8 %, 48.5 %] | -0.133 [-0.382, 0.125] | 0.72 | 1.33 | 43.0 % | -4.4 % | -0.85 | -3.6 % | 0.816 |
| Regla + modelo (logistica, p > —) | — | — | — | — | — | — | — | — | — | — |
| Cruce de medias (línea base) | 35 | 42.9 % [28.0 %, 59.1 %] | 0.065 [-0.218, 0.352] | 1.20 | 1.60 | 38.5 % | -2.9 % | 0.35 | 1.1 % | 0.140 |
| Comprar y mantener (línea base) | 1 | — | — | — | — | — | -54.8 % | — | -42.1 % | — |
| Azar (1000 semillas; mediana, p95) | 61 | — | media -0.047, p95 0.087 | — | — | — | — | — | -1.5 % (p95 2.5 %) | — |

### Prueba final sellada — costos del curso (0 %)
| Estrategia | Ops | Win rate [Wilson 95 %] | Expectativa (R) [IC 95 % bootstrap] | PF | RR neto | Acierto equilibrio | DD máx. | Sharpe | Rend. neto | p vs azar (rend.) |
|---|---|---|---|---|---|---|---|---|---|---|
| Regla técnica + riesgo | 54 | 37.0 % [25.4 %, 50.4 %] | -0.077 [-0.331, 0.193] | 0.83 | 1.42 | 41.4 % | -3.2 % | -0.46 | -2.1 % | 0.838 |
| Regla + modelo (logistica, p > —) | — | — | — | — | — | — | — | — | — | — |
| Cruce de medias (línea base) | 35 | 45.7 % [30.5 %, 61.8 %] | 0.131 [-0.159, 0.441] | 1.42 | 1.69 | 37.2 % | -2.8 % | 0.66 | 2.3 % | 0.220 |
| Comprar y mantener (línea base) | 1 | — | — | — | — | — | -54.8 % | — | -42.0 % | — |
| Azar (1000 semillas; mediana, p95) | 61 | — | media 0.013, p95 0.152 | — | — | — | — | — | 0.3 % (p95 4.7 %) | — |

### Desarrollo (predicciones walk-forward) — costos realistas
| Estrategia | Ops | Win rate [Wilson 95 %] | Expectativa (R) [IC 95 % bootstrap] | PF | RR neto | Acierto equilibrio | DD máx. | Sharpe | Rend. neto | p vs azar (rend.) |
|---|---|---|---|---|---|---|---|---|---|---|
| Regla técnica + riesgo | 133 | 35.3 % [27.7 %, 43.8 %] | -0.141 [-0.300, 0.019] | 0.71 | 1.30 | 43.4 % | -12.3 % | -0.90 | -9.1 % | 0.958 |
| Regla + modelo (logistica, p > —) | — | — | — | — | — | — | — | — | — | — |
| Cruce de medias (línea base) | 84 | 39.3 % [29.5 %, 50.0 %] | -0.003 [-0.206, 0.201] | 0.99 | 1.52 | 39.6 % | -4.4 % | -0.02 | -0.2 % | 0.233 |
| Comprar y mantener (línea base) | 1 | — | — | — | — | — | -77.0 % | — | 77.3 % | — |
| Azar (1000 semillas; mediana, p95) | 142 | — | media -0.039, p95 0.050 | — | — | — | — | — | -2.7 % (p95 3.4 %) | — |

## 7. Conclusión (honesta)
**El modelo NO supera de forma demostrable a las tres líneas base fuera de muestra** (o no hay umbral útil / pocas operaciones / el intervalo de la diferencia incluye 0). Se reporta tal cual: el pipeline queda en modo **«regla técnica + riesgo (el modelo NO se usa para decidir)»**, y el modelo se registra en la bitácora solo como información (no decide). No se siguió ajustando hasta «que salga».
- Regla técnica en la prueba final (realista): 54 operaciones, expectativa -0.133 R, rendimiento -3.6 %.

## 8. Tesis por régimen (tasa de «TP antes que SL», sin costos, todas las velas)
| Periodo | Grupo | n | Tasa TP primero |
|---|---|---|---|
| desarrollo | régimen alcista | 4356 | 30.5 % |
| desarrollo | fuera de régimen | 8834 | 27.0 % |
| desarrollo | régimen + señal de impulso | 1274 | 31.0 % |
| prueba_final | régimen alcista | 764 | 26.6 % |
| prueba_final | fuera de régimen | 2509 | 26.5 % |
| prueba_final | régimen + señal de impulso | 314 | 20.4 % |

Si la tesis de tendencia fuera cierta, la tasa en «régimen + señal» debería superar claramente a «fuera de régimen» y acercarse
al acierto de equilibrio (42.3%). Esta tabla permite comprobarlo con números.

## 9. Monitoreo de deriva y reentrenamiento
| Desde | PSI de la probabilidad | Brier | Brier tasa base |
|---|---|---|---|
| 2025-06-01 | 0.004 | 0.2090 | 0.2087 |
| 2025-08-30 | 0.136 | 0.1995 | 0.2063 |
| 2025-11-28 | 0.159 | 0.1668 | 0.1699 |
| 2026-02-26 | 0.003 | 0.2420 | 0.2330 |
| 2026-05-27 | 0.094 | 0.1842 | 0.1869 |
| 2026-08-25 | 0.144 | 0.1737 | 0.1731 |

**Regla de reentrenamiento:** reentrenar (con el mismo pipeline y una nueva prueba sellada) si (a) el PSI de la probabilidad
supera **0.25** en un trimestre, (b) el Brier trimestral es peor que el de la tasa base dos trimestres seguidos, o (c) cada 6 meses.
La app registra la probabilidad de cada decisión en la bitácora para calcular esta deriva en paper.

## 10. Reproducir
```bash
.venv/bin/pip install -e 'backend[ml]'   # scikit-learn, PyTorch, matplotlib
make ml                                   # = .venv/bin/python -m ml.entrenar
```
