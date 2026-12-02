# Informe — Agente de trading BTC/USDT (Paper) con IA local

**Proyecto final de Deep Learning para Finanzas · v1.0.0 · Autor: Javier Ramírez González**

> Solo simulación con dinero virtual; no es asesoría financiera. No existe ninguna ruta de órdenes reales.

## 1. Objetivo y alcance
Agente **solo long** sobre velas **cerradas** de BTC/USDT que, en cada cierre, aplica una regla técnica con filtro de régimen,
calcula SL/TP y tamaño **antes** de entrar, consulta un modelo calibrado y 4 agentes de IA locales que **solo confirman o vetan**,
somete todo a un **riesgo determinista con veto vinculante** y simula la ejecución con un **PaperBroker** que comparte el motor con
el backtest. Cada decisión queda en una **bitácora inmutable** reconstruible. Fuera de alcance: órdenes reales (nunca), short,
apalancamiento, otros activos y despliegue en la nube.

## 2. Arquitectura y decisiones (detalle en `docs/ARQUITECTURA.md` y `PLAN_FINAL.md`)
- **Capas:** navegador (Vue 3 + TS) ↔ gateway FastAPI (REST + WebSocket, `X-API-Key`, errores uniformes) ↔ orquestador ↔ dominio
  determinista / IA / broker. El navegador solo habla con `/api` y `/ws`; una prueba verifica las dependencias entre capas.
- **Datos:** la API REST de MEXC **ignora `endTime` sin `startTime`** (verificado contra la API real); el cliente pagina hacia
  atrás con ventanas de ≤ 500 velas. Se detectaron huecos reales (velas a las 16:00 UTC antes de 2018-08-23, 2019-03-20 y 2022-01-09);
  no se rellenan y no se decide con una ventana que los contenga. El WebSocket público de MEXC transmite en protobuf: se eligió REST
  con sondeo, decisión documentada.
- **Temporalidad:** con la regla y riesgo fijo, **1d** daba 51 operaciones en 6.5 años (11 desde 2025). Siguiendo el criterio
  acordado, la evaluación principal es **4h** con los mismos parámetros en velas.
- **Costos:** escenario **curso** (0 %) y **realista** (maker 0 %, taker 0.05 % según `exchangeInfo`, spread 0.005 % y
  deslizamiento 0.02 %, conservadores frente a lo medido). Todas las métricas se publican en ambos, con el acierto de equilibrio.
- **Un solo motor** (bracket OCO; SL tiene prioridad si SL y TP caen en la misma vela; gap → apertura; entradas límite con
  expiración y ejecuciones parciales) para backtest y paper. Dan **las mismas 54 operaciones** sobre la prueba sellada.
- **Tamaño:** riesgo fijo 0.5 % hasta 30 operaciones; después **Kelly ½ sobre la cota inferior de Wilson**, con topes. Si Kelly ≤ 0,
  no se opera (no hay ventaja demostrada).
- **IA:** 4 agentes de rol único (técnico, riesgo, analista, sentimiento como *proxy* de precio y volumen). Salida
  `{voto, confianza, razon, evidencia[]}` validada, temperatura 0 y semilla fija, prompts versionados con hash, datos delimitados y
  filtro de inyección. Un coordinador determinista con pesos (piso 0.10, ajuste por Wilson tras 20 operaciones) y respaldo
  determinista si todos se abstienen.
- **Trazabilidad:** bitácora SQLite con *triggers* contra UPDATE y DELETE y hash SHA-256 encadenado. `scripts/reconstruir_decision.py`
  recalcula los hashes de velas y features de cualquier decisión.

## 3. Modelo (detalle en `docs/MODELO.md`)
Objetivo alineado con la regla: **P(TP antes que SL en 20 velas)** con triple barrera; 16 features solo con pasado (incluido el
pronóstico del modelo lineal del curso); walk-forward de 5 pliegues con **embargo de 20 velas** y **prueba final sellada** desde
2025-06-01. Regresión logística, gradient boosting y LSTM (PyTorch, CPU de un M1), con calibración isotónica dentro del pliegue.
**Resultado:** el mejor (logística) mejora el Brier de la tasa base solo en un 0.18 % (criterio a priori ≥ 1 %), AUC ≈ 0.55, y
**ningún umbral** cumple el criterio de la curva de fiabilidad. La app opera en **«regla técnica + riesgo»**.

## 4. Resultados (prueba sellada, 4h, costos realistas; detalle en `docs/resultados.md`)
<!-- INFORME:START -->
<!-- INFORME:END -->

## 5. Validación y calidad
Más de 170 pruebas en pytest y vitest, más lint estricto (ruff, mypy `--strict`, eslint, vue-tsc), en local y en GitHub Actions
(backend, frontend con build y auditoría de secretos de árbol, historial y bundle). Hay **9 escenarios de error** con prueba y
evidencia; ≥ 20 ciclos con Ollama real; un ciclo con datos reales de MEXC; `make up` verificado desde un clon limpio, sin internet
ni claves.

## 6. Limitaciones y lecciones
- **Ni el modelo ni la regla tienen ventaja demostrable** fuera de muestra; la tesis de tendencia no se sostiene en la prueba
  sellada (tasa de TP del 20.4 % con régimen + señal, frente al 26.5 % fuera de régimen). Repetir la búsqueda sobre la misma
  prueba la contaminaría: cualquier nueva tesis necesita un periodo sellado nuevo.
- **El LLM pequeño (3B)** razona de forma genérica y a veces se equivoca leyendo números (llama «sobrecompra» a un RSI de 55). Lo que
  sí aporta con seguridad es el diseño: solo puede vetar, y su caída no detiene el sistema.
- **Error detectado y corregido:** en la primera comparación los agentes recibían el acierto de la regla calculado con n = 1
  operación paper (0 %) y vetaban siempre. Se corrigió (backtest de desarrollo hasta 30 operaciones, unidades explícitas) con una
  prueba de regresión; la corrida afectada se archivó como diagnóstico.
- Faltan: los artefactos del curso (checkpoints de T4), varios días de paper en vivo (deslizamiento real frente al supuesto) y la
  confirmación de Vue frente a React con el profesor.

## 7. Cómo reproducir
`make up` (demo sin claves) · `make test && make lint` · `make demo-errors` · `make replay` · `make setup-ml && make ml` ·
`make comparar` · `make demo` (guion en `docs/DEMO.md`).
