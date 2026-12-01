# Evidencia: ciclo en modo REAL (datos de MEXC en vivo, ejecución Paper)

- Ejecutado: 2026-12-01T20:05:10+00:00 · resultado: OK — Ciclo completado para la vela 2026-11-30: comprar.
- Modelo: regresion_lineal_provisional (PROVISIONAL) · LLM: qwen2.5:3b
- La vela abierta del día se descarta: la decisión usa la última vela **cerrada**.

```json
{
  "fecha_vela": "2026-11-30",
  "cierre": 59607.11,
  "pronostico": 0.0029848444330197507,
  "senal_modelo": "comprar",
  "distancia_sma20": -0.0535802741133351,
  "volatilidad_20": 0.02343393767498395,
  "propuesta": "comprar",
  "justificacion": "La señal del modelo es comprar y el pronóstico de rendimiento es positivo, lo que justifica abrir una posición larga.",
  "llm_valido": 1,
  "llm_latencia_ms": 6847.569124991423,
  "llm_modelo": "qwen2.5:3b",
  "decision_final": "comprar",
  "motivo": "Señal de compra aprobada por el riesgo.",
  "reglas": "Señal del modelo coherente con la compra | Pérdida del día 0.00 % dentro del límite | Compra por 50000.00 USDT (exposición máx. 100 %, sin apalancamiento)",
  "provisional": 1
}
```
