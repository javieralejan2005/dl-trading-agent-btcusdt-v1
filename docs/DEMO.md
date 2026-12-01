# Demo en vivo (PAPER) — guion de 10 minutos

> Solo simulación (Paper). No es asesoría financiera. La demo usa el modo **REPLAY** (velas 4h históricas cerradas,
> sin internet ni claves de exchange) para que una decisión completa ocurra en minutos y no en horas. El minuto 8 muestra
> además un ciclo en **datos reales** de MEXC.

## Preparación (una vez, antes de presentar)
```bash
make setup                                   # dependencias (si es un clon nuevo)
OLLAMA_HOST=127.0.0.1:11434 ollama serve     # en otra terminal (opcional: sin Ollama → abstención + respaldo)
ollama pull qwen2.5:3b
make demo                                    # = scripts/preparar_demo.sh → http://127.0.0.1:8000
```
`make demo` crea una BD limpia (`data/demo_vivo.db`), arranca el replay el **2025-06-09** (unas velas antes de una entrada
conocida, el **2025-06-10 08:00 UTC**) e imprime la **clave efímera** con la que se entra a la UI.

## Guion
| Min | Qué se muestra | Dónde |
|---|---|---|
| 0–1 | Qué es y qué NO es: etiquetas **PAPER** y **REPLAY**, aviso «modo regla técnica + riesgo» (el modelo no superó a las líneas base) | Encabezado y avisos |
| 1–2 | **Seguridad**: entrar con una clave equivocada (403 registrado) y luego con la correcta; la clave solo vive en memoria | Pantalla de acceso; tabla de errores |
| 2–3 | **Tiempo real**: indicador «● En vivo (WebSocket)»; gráfico de velas cerradas con SMA20/50, Bollinger, VWAP, RSI y MACD | Panel |
| 3–6 | **Una decisión de punta a punta**: pulsar «Avanzar una vela (replay)» hasta la vela **2025-06-10 08:00**. En la tabla de candidatas aparece `entrada_enviada`; en **Reflejo**: velas usadas (hash), lectura, votos de los 4 agentes (con evidencia, prompt y hash), coordinador (S, pesos, acuerdos/conflictos), los 6 chequeos del riesgo, tamaño (riesgo fijo 0.5 %, SL/TP por ATR, RR neto, acierto de equilibrio) y la orden Paper | «Decisiones candidatas» → «Reflejo» |
| 6–7 | **Ejecución**: avanzar una vela más → la orden se ejecuta a la **apertura de t+1** (tarjeta «Posición (bracket)» con SL/TP); la bitácora suma registros `decision` y `orden` | Tarjetas y bitácora |
| 7–8 | **Bitácora inmutable**: «✓ Cadena íntegra». En una terminal: `.venv/bin/python scripts/reconstruir_decision.py --db data/demo_vivo.db` reconstruye la decisión y verifica hashes de velas y features | Terminal |
| 8–9 | **Control humano y bloqueo real**: Kill switch (con confirmación) → las candidatas se vetan; Rearmar. En otra terminal: `curl -X POST -H "X-API-Key: <clave>" -H 'Content-Type: application/json' -d '{"modo":"real"}' http://127.0.0.1:8000/api/modo` → **403** y registro `intento_prohibido` | Panel / terminal |
| 9–10 | **Datos reales**: `.venv/bin/python scripts/ciclo_real.py` (velas de MEXC en vivo; la vela en curso se muestra pero no decide). Cierre con `docs/MODELO.md`: resultados honestos y líneas base | Terminal / docs |

## Si algo falla durante la demo
- **Ollama caído**: los agentes se abstienen y el coordinador aplica el respaldo determinista (se ve en «Reflejo»); tras 3
  decisiones seguidas sin LLM, el agente se pausa. Es el escenario 3 de `docs/evidencia/errores.md`.
- **Sin internet**: todo el replay funciona igual (fixtures locales); solo el minuto 9 necesita red.
- **Reiniciar desde cero**: volver a ejecutar `make demo` (borra solo `data/demo_vivo.db`).
