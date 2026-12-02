# Evidencia: 60 ciclos válidos en modo REPLAY (Paper)

> **REPLAY**: velas 4h históricas cerradas de MEXC (`fixtures/ohlcv/btcusdt_4h.csv`), sin internet, BD propia. No se mezcla con el modo real ni representa operaciones reales.

- Comando: `.venv/bin/python scripts/replay.py --ciclos 60 --inicio 2025-06-01`
- LLM: qwen2.5:3b (Ollama local 127.0.0.1) · modelo ML: logistica (usable=False)
- Bitácora: Cadena íntegra: 61 registros. Último hash `dc8c28f0993671fa…`
- Métricas Paper: {"operaciones": 0, "rendimiento_neto": 0.0015587017084408572, "drawdown_max": -0.0014588970943593127}

| Vela (UTC) | Acción | Agentes (voto) | Motivo | Bitácora |
|---|---|---|---|---|
| 2025-06-01T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #1 |
| 2025-06-01T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #2 |
| 2025-06-01T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #3 |
| 2025-06-01T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #4 |
| 2025-06-01T16:00+00:00 | **sin_senal** | — | Régimen no alcista. | #5 |
| 2025-06-01T20:00+00:00 | **sin_senal** | — | Régimen no alcista. | #6 |
| 2025-06-02T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #7 |
| 2025-06-02T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #8 |
| 2025-06-02T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #9 |
| 2025-06-02T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #10 |
| 2025-06-02T16:00+00:00 | **sin_senal** | — | Régimen no alcista. | #11 |
| 2025-06-02T20:00+00:00 | **sin_senal** | — | Régimen no alcista. | #12 |
| 2025-06-03T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #13 |
| 2025-06-03T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #14 |
| 2025-06-03T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #15 |
| 2025-06-03T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #16 |
| 2025-06-03T16:00+00:00 | **sin_senal** | — | Régimen no alcista. | #17 |
| 2025-06-03T20:00+00:00 | **sin_senal** | — | Régimen no alcista. | #18 |
| 2025-06-04T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #19 |
| 2025-06-04T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #20 |
| 2025-06-04T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #21 |
| 2025-06-04T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #22 |
| 2025-06-04T16:00+00:00 | **sin_senal** | — | Régimen no alcista. | #23 |
| 2025-06-04T20:00+00:00 | **sin_senal** | — | Régimen no alcista. | #24 |
| 2025-06-05T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #25 |
| 2025-06-05T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #26 |
| 2025-06-05T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #27 |
| 2025-06-05T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #28 |
| 2025-06-05T16:00+00:00 | **sin_senal** | — | Régimen no alcista. | #29 |
| 2025-06-05T20:00+00:00 | **sin_senal** | — | Régimen no alcista. | #30 |
| 2025-06-06T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #31 |
| 2025-06-06T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #32 |
| 2025-06-06T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #33 |
| 2025-06-06T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #34 |
| 2025-06-06T16:00+00:00 | **sin_senal** | — | Régimen no alcista. | #35 |
| 2025-06-06T20:00+00:00 | **sin_senal** | — | Régimen no alcista. | #36 |
| 2025-06-07T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #37 |
| 2025-06-07T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #38 |
| 2025-06-07T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #39 |
| 2025-06-07T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #40 |
| 2025-06-07T16:00+00:00 | **sin_senal** | — | Régimen no alcista. | #41 |
| 2025-06-07T20:00+00:00 | **sin_senal** | — | Régimen no alcista. | #42 |
| 2025-06-08T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #43 |
| 2025-06-08T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #44 |
| 2025-06-08T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #45 |
| 2025-06-08T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #46 |
| 2025-06-08T16:00+00:00 | **sin_senal** | — | Régimen no alcista. | #47 |
| 2025-06-08T20:00+00:00 | **sin_senal** | — | Régimen no alcista. | #48 |
| 2025-06-09T00:00+00:00 | **sin_senal** | — | Régimen no alcista. | #49 |
| 2025-06-09T04:00+00:00 | **sin_senal** | — | Régimen no alcista. | #50 |
| 2025-06-09T08:00+00:00 | **sin_senal** | — | Régimen no alcista. | #51 |
| 2025-06-09T12:00+00:00 | **sin_senal** | — | Régimen no alcista. | #52 |
| 2025-06-09T16:00+00:00 | **sin_senal** | — | Sin señal de impulso. | #53 |
| 2025-06-09T20:00+00:00 | **sin_senal** | — | Sin señal de impulso. | #54 |
| 2025-06-10T00:00+00:00 | **sin_senal** | — | Sin señal de impulso. | #55 |
| 2025-06-10T04:00+00:00 | **vetada_ia** | tecnico:vetar, riesgo:abstener, analista:abstener, sentimiento:abstener | El decisor (modelo/agentes) vetó la entrada. | #56 |
| 2025-06-10T08:00+00:00 | **entrada_enviada** | tecnico:abstener, riesgo:abstener, analista:abstener, sentimiento:abstener | Entrada enviada al motor Paper (ejecución en la apertura siguiente). | #57 |
| 2025-06-10T12:00+00:00 | **en_posicion** | — | Posición abierta con bracket SL/TP activo. | #58 |
| 2025-06-10T16:00+00:00 | **en_posicion** | — | Posición abierta con bracket SL/TP activo. | #60 |
| 2025-06-10T20:00+00:00 | **en_posicion** | — | Posición abierta con bracket SL/TP activo. | #61 |
