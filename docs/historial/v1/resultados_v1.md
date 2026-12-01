# Resultados de la evaluación (PROVISIONAL)

> ⚠️ **RESULTADOS PROVISIONALES.** Se obtuvieron con el modelo PROVISIONAL (`models/PROVISIONAL.md`), no con el modelo final de los Avances. No se presentan como resultado final.

- **Modo:** REPLAY (velas diarias cerradas de MEXC, instantánea `models/provisional/btcusdt_1d.csv`).
- **Periodo:** 2025-01-01 → 2026-11-30 (699 velas), fuera de la muestra de entrenamiento del modelo provisional.
- **Capital inicial:** 50,000 USDT · **costo base:** 0 % (`config/risk.yaml`) · sensibilidad con 0.05 % (comisión *taker* de MEXC) para (a) y (c) · deslizamiento 0 %.
- **Ejecución:** señal al cierre de *t*, orden Paper ejecutada a la apertura de *t+1*; mismo motor de riesgo para todas.
- **LLM:** qwen2.5:3b vía Ollama local (http://127.0.0.1:11434), Ollama 0.40.16, 3.1B Q4_K_M, hardware: Apple M1 (arm64) · Darwin 27.2.0 · 8 GB RAM.
- **Win Rate:** % de operaciones cerradas (compra → venta) con resultado neto positivo; comprar y mantener no cierra operaciones.
- **Comando:** `.venv/bin/python scripts/evaluar.py`

| Estrategia | Costo | Rend. neto | Drawdown máx. | Win Rate | Op. cerradas | Órdenes | Rechazadas | JSON inválidos | Latencia media | Latencia p95 |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo_sin_llm [PROVISIONAL] | 0 % | -15.93 % | -51.04 % | 54.5 % | 134 | 269 | 9 | 0 | — | — |
| agente_llm [PROVISIONAL] | 0 % | -24.00 % | -56.42 % | 57.8 % | 102 | 205 | 19 | 0 | 3,895 ms | 4,965 ms |
| comprar_y_mantener [PROVISIONAL] | 0 % | -36.98 % | -52.96 % | — | 0 | 1 | 0 | 0 | — | — |
| modelo_sin_llm_costo_0.05pct [PROVISIONAL] | 0.05 % | -26.51 % | -53.74 % | 53.0 % | 134 | 269 | 9 | 0 | — | — |
| comprar_y_mantener_costo_0.05pct [PROVISIONAL] | 0.05 % | -37.02 % | -52.96 % | — | 0 | 1 | 0 | 0 | — | — |

## ¿Aporta valor el LLM?

- Rendimiento neto: con LLM **-24.00 %** vs sin LLM **-15.93 %** (diferencia -8.07 pp) vs comprar y mantener **-36.98 %**.
- Drawdown máximo: -56.42 % (LLM) vs -51.04 % (sin LLM) vs -52.96 % (B&H).
- Órdenes ejecutadas: 205 (LLM) vs 269 (sin LLM).
- Costo operativo del LLM: latencia media 3,895 ms (p95 4,965 ms) por decisión; 0 respuestas JSON inválidas tras reintentos; 19 propuestas cambiadas por el riesgo.
- Cómo se comportó el LLM frente a la regla del modelo (conteo de velas):

  - señal comprar → LLM comprar: 547
  - señal salir → LLM mantener: 42
  - señal salir → LLM vender: 110

**Lectura honesta:** se trata de UNA trayectoria histórica (un solo periodo, sin intervalos de confianza), con un modelo provisional cuyo pronóstico tiene poca capacidad predictiva. Una diferencia de pocos puntos porcentuales entre estrategias no es evidencia estadística de que el LLM aporte (o reste) valor. Lo que sí muestran los datos es *cómo* cambia el comportamiento: el LLM tiende a seguir la regla al salir y añade varios segundos de latencia por decisión. Con el diseño actual el LLM no puede comprar contra el modelo (el riesgo lo rechaza), así que su efecto se limita a retrasar o evitar ventas y a no comprar.

## Archivos
- `docs/resultados/metricas.csv` — tabla anterior.
- `docs/resultados/patrimonio_diario.csv` — patrimonio diario de cada estrategia.
- `docs/resultados/decisiones_agente_llm.csv` — cada decisión del agente con LLM junto a la decisión sin LLM.
