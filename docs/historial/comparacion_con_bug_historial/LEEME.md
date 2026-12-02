# Corrida descartada: comparación con LLM afectada por un error de diseño (2026-12-01)

En esta corrida los agentes vetaron 306 de 307 entradas. El análisis de votos (`votos_agentes.json`, `scripts/analizar_votos.py`)
mostró la causa: el «acierto histórico de la regla» que se enviaba a los agentes se calculaba con las operaciones del propio
paper en cuanto existía una; tras la primera pérdida valía **0.0 con n = 1**, los agentes de riesgo y analista vetaban con
confianza 0.85 y la muestra nunca crecía (círculo vicioso). Además, `drawdown_actual_pct: -0.65` (−0.65 %) se leía como 65 %.

Corrección (commit «fix: historial de la regla…»): hasta tener ≥ 30 operaciones paper se usa el backtest de desarrollo
(anterior a la prueba sellada) con n y fuente explícitos, y el drawdown se envía con unidades. Prueba de regresión:
`test_historial_de_la_regla_no_usa_muestras_diminutas_del_paper`. El resultado de esta corrida (−0.50 % con 1 operación) **no
se usa** como evaluación del LLM; se conserva solo como evidencia del diagnóstico.
