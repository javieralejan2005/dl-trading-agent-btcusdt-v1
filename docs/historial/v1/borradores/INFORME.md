# Informe — Agente de trading BTC/USDT en Paper con LLM local

**Proyecto final de Deep Learning para Finanzas · v1.0.0 · Autor: Javier Ramírez González**

> Solo simulación con dinero virtual; no es asesoría financiera. Los resultados usan un modelo **PROVISIONAL**.

## 1. Objetivo y alcance
Construir un agente que, una vez al día y tras el cierre UTC, observe la última vela diaria **cerrada** de BTC/USDT en MEXC,
calcule las variables del modelo de los Avances, obtenga un pronóstico, pida a un LLM **local** una propuesta en JSON, la someta
a **controles de riesgo deterministas** y simule la ejecución en **Paper**, con persistencia, UI y evidencia de los errores.
Quedan fuera de alcance las órdenes reales (nunca), el entrenamiento de nuevos modelos, otros activos y el despliegue en la nube.

## 2. Arquitectura
Vue 3 + TS (UI) → FastAPI con `X-API-Key` → {cliente MEXC de solo lectura, variables + modelo, gateway Ollama, riesgo, Paper}
→ SQLite. El ciclo de 7 pasos está en `backend/app/agente.py`; el diagrama, en `docs/ARQUITECTURA.md`.

**Decisiones principales**
- **Paginado MEXC.** Al verificar la API real (2026-12-01) se encontró que `endTime` **se ignora si no va con `startTime`**: siempre
  devuelve las 500 velas más recientes. El cliente pide ventanas `[endTime − 500 velas, endTime]` y retrocede con
  `endTime = vela más antigua − 1 ms`. La API simulada de las pruebas reproduce ese comportamiento. El validador de series
  detectó además que antes del 2018-08-23 MEXC cerraba las velas a las 16:00 UTC y que falta la vela del 2019-03-20.
- **Ejecución sin mirar al futuro.** La señal se calcula al cierre de *t*. La orden queda pendiente y se ejecuta al precio de
  apertura de *t+1* solo cuando esa vela ya está cerrada (siguiente ciclo), de modo que el agente nunca usa una vela abierta.
- **Idempotencia.** La decisión y su orden se guardan en una sola transacción con clave única por `open_time`. Reintentos,
  reinicios o clics repetidos no duplican operaciones.
- **El LLM solo propone.** Recibe un JSON con números y fechas (sin texto externo); la salida se valida con Pydantic y, si falla,
  se aplica «mantener». El riesgo determinista decide: no hay cortos ni apalancamiento, el LLM **no puede comprar contra la
  señal del modelo** y una pérdida diaria ≥ 5 % bloquea compras. El LLM sí puede ser más prudente (no comprar, o mantener en vez de vender).
- **Real y replay separados.** Usan archivos SQLite distintos y la tabla `meta` impide abrir uno con el modo equivocado.
  El replay usa un reloj simulado persistido y la UI lo etiqueta en todo momento.
- **Modelo provisional.** Sin los artefactos reales de los Avances, se usa una regresión lineal (numpy) sobre 20 rendimientos
  entrenada hasta el 2024-12-31, con δ = 0. No carga TensorFlow. El cargador prioriza automáticamente los artefactos reales.
- **LLM local.** Se usa `qwen2.5:3b` (Q4_K_M) en un MacBook Air M1 con 8 GB, escuchando solo en 127.0.0.1. El cliente rechaza
  hosts remotos y modelos `*-cloud`.

## 3. Verificación
- Más de 100 pruebas en pytest y vitest, más lint estricto (ruff, mypy `--strict`, eslint, vue-tsc), en local y en GitHub Actions.
- **9 escenarios de error** reproducidos con componentes reales (`docs/evidencia/errores.md`). En todos hay mensaje útil,
  evento registrado y ninguna operación indebida; los fallos de MEXC y de Ollama pausan nuevas decisiones tras reintentos de 1, 2, 4 y 8 s.
- **≥ 20 ciclos** en replay con Ollama real (`docs/evidencia/replay_ciclos.md`) y un ciclo en modo real con datos en vivo
  (`docs/evidencia/ciclo_real.md`).
- Una prueba demuestra que **no existe ruta de órdenes reales** (`backend/tests/test_sin_ordenes_reales.py`).

## 4. Resultados (PROVISIONALES)
<!-- RESULTADOS:START -->
<!-- RESULTADOS:END -->

## 5. Limitaciones
- El modelo es **provisional** y su capacidad predictiva es baja: los resultados no evalúan el modelo final del curso.
- La evaluación es una sola trayectoria (2025-01-01 → 2026-11-30) de un periodo bajista, sin intervalos de confianza.
- El LLM es pequeño (3B). Sus justificaciones son plausibles pero genéricas, y su latencia (segundos por decisión) es irrelevante
  con frecuencia diaria pero no lo sería con frecuencias altas.
- El simulador supone liquidez completa a la apertura y deslizamiento 0 % (configurable). El costo base es 0 %, aunque MEXC cobra
  0.05 % *taker*; se reporta la sensibilidad.
- El scheduler no se ha dejado operando varios días seguidos en modo real.

## 6. Pendientes
Copiar los artefactos reales a `models/`, escribir `MODEL_CARD.md` y repetir `make evaluar`; confirmar con el profesor Vue frente
a React; operar varios días en modo real; evaluar en varias ventanas (*walk-forward*) para obtener una distribución del resultado.
