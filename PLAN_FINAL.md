# PLAN_FINAL — Agente BTC/USDT (Paper), versión final

> Reemplaza a `PLAN_V1.md` como plan vigente (2026-12-01). `PLAN_V1.md` se conserva como historial.
> **Manda la rúbrica nueva** (100 pts, 5 criterios, niveles 1–4 → factores 1.00/0.75/0.50/0.25; puntaje del criterio
> = peso × promedio de factores; aprobado ≥ 70). El protocolo del curso aplica solo donde no choca con ella.

## Regla de castigo (prioridad máxima)
Si la app opera sin control de riesgo o **puede** enviar órdenes reales, los criterios 2 y 5 quedan en nivel 1.
- No existe adaptador de broker real. El único broker es `PaperBroker`, detrás de la interfaz `Broker`. MEXC es solo una fuente de datos públicos.
- Intentar activar el modo real o llamar una ruta de órdenes reales **falla y se registra** (lo verifica una prueba automatizada).
- El riesgo determinista tiene **veto vinculante** en todo momento. La IA no puede invocar nada que cree órdenes ni cambie tamaños o límites.

## Qué ya está hecho (v1, commits `0ebb9e0`…`a12a9bb`) y se reutiliza
| Pieza v1 | Estado | Se reutiliza para |
|---|---|---|
| Cliente MEXC `klines` (≤ 500 por petición, ventanas `startTime`/`endTime` hacia atrás, solo velas cerradas, huecos, 429 y backoff 1-2-4-8 s) | ✅ probado | C2 velas/datos (se generaliza a 1h/4h/1d) |
| Instantánea OHLCV 1d (2019-04-02 → 2026-11-30) | ✅ | fixtures offline / demo sin internet |
| Gateway Ollama local (solo loopback, sin `*-cloud`, JSON Pydantic, reintentos, temperatura 0 + semilla) | ✅ probado | C4: se cambia el contrato a voto `confirmar/vetar/abstener` |
| API FastAPI con `X-API-Key` (`hmac.compare_digest`, 401/403 registrados) | ✅ probado | C1 seguridad |
| SQLite idempotente por `open_time`, real/replay separados, recuperación tras reinicio | ✅ probado | C1 persistencia (se añade la bitácora con hash) |
| Riesgo determinista v1 (sin cortos/apalancamiento, pérdida diaria, exposición, stop_policy) | ✅ probado | se amplía (DD máx., racha, kill switch, SL/TP, Kelly) |
| Ciclo de 7 pasos + scheduler + replay etiquetado (≥ 20 ciclos) | ✅ probado | se rehace el paso 3 (agentes que confirman/vetan) |
| 9 escenarios de error (`scripts/demo_errors.py` + prueba) | ✅ | se mantienen y se adaptan |
| UI Vue (acceso con clave en memoria, panel, tablas, controles con confirmación, responsive) | ✅ | C1 frontend (se añaden velas + indicadores, WS y panel «Reflejo») |
| Modelo provisional (regresión lineal de rendimientos) | 🟡 | queda como **referencia/feature**; el objetivo nuevo es la triple barrera |
| Evaluación v1 (sin LLM / con LLM / comprar y mantener) | 🟡 en curso | se rehace con el motor compartido, costos y métricas nuevas |

## Decisiones de reconciliación rúbrica ↔ protocolo
| # | Tema | Decisión |
|---|---|---|
| a | Costos | Dos escenarios en `config/costos.yaml`: **curso** (0 % comisión, spread y deslizamiento 0) y **realista** (maker/taker **verificados en la documentación oficial vigente de MEXC**, más spread y deslizamiento con supuestos documentados). Todas las métricas se publican en ambos, junto con el **acierto de equilibrio** de cada escenario. |
| b | Tamaño | SL/TP definidos al entrar. Tamaño = riesgo / distancia al stop: fijo conservador por % de riesgo hasta N operaciones previas, luego **Kelly fraccional (≤ ½)** sobre la **cota inferior de Wilson**, con topes por orden y por exposición. El all-in queda solo en los notebooks de los Avances. |
| c | LLM | La entrada la propone el **modelo + regla técnica**. Los agentes LLM solo **confirman / vetan / se abstienen**. El coordinador es determinista y el riesgo tiene veto vinculante. |
| d | Objetivo del modelo | **P(tocar TP antes que SL dentro de H velas)**, con etiquetado de triple barrera y ATR. El modelo de rendimiento del curso se conserva como referencia/feature. |
| e | Validación | Walk-forward con **embargo ≥ H** (purga de etiquetas que se solapan) y un **periodo final nunca visto**, sellado por fecha y por hash del conjunto. |
| f | Temporalidad | La principal es **1d**. La infraestructura soporta 1h/4h/1d. Si 1d no da suficientes operaciones para evaluar con rigor (criterio: < 100 operaciones fuera de muestra o un IC de Wilson de ancho > ±10 pp), se evalúa **4h** y se documenta con números. |
| g | Short | **Solo long** (MEXC spot no admite short). Se justifica por escrito en `docs/ESTRATEGIA.md` y en el informe. El diseño (`Lado`, bracket) queda listo para short, deshabilitado y con prueba que lo bloquea. |
| h | UI | Vue 3 + TypeScript (la rúbrica no exige React). Sigue pendiente confirmarlo con el profesor. |
| i | Broker | Interfaz `Broker` con `PaperBroker`; **un solo motor de ejecución** compartido por backtest y paper. Sin adaptador real. |

## Bloques de trabajo (cada uno cierra con `make test` + `make lint` en verde, commits y resumen)
| # | Bloque | Entregables principales |
|---|---|---|
| 1 | Datos + indicadores + costos + riesgo + motor compartido | OHLCV por temporalidad (1h/4h/1d) con UTC explícito; `indicadores.py` (RSI y ATR de Wilder, MACD, Bollinger, VWAP, SMA, ADX) probados contra ejemplos de libro y fixtures de una librería de referencia (solo en desarrollo); `docs/ESTRATEGIA.md` **antes** de implementar; `costos.py` (curso/realista, verificados en la doc. de MEXC); `exchangeInfo` (tick/step/precisión); motor `ejecucion/` (bracket/OCO simulado, entrada límite/mercado con expiración, parciales, prioridad de salidas, redondeo); `Broker`/`PaperBroker`; riesgo ampliado (DD máx., posiciones máx., racha, kill switch, validación de órdenes); métricas con Wilson, expectativa, PF, Sharpe, RR neto y acierto de equilibrio |
| 2 | ML y backtest | Paquete `ml/` (un comando, semillas, registro de experimentos): triple barrera, features solo con pasado, escalado dentro del pliegue, walk-forward con embargo, prueba final sellada; logística + gradient boosting + DL pequeño (LSTM/TCN); calibración (Platt/isotónica) con gráfica de fiabilidad y Brier; umbral elegido con la curva; 3 líneas base (comprar y mantener, azar con muchas semillas, cruce de medias) con bootstrap/permutación; backtest con el MISMO motor; deriva y regla de reentrenamiento; `docs/MODELO.md` (+ notebook) |
| 3 | Agentes + bitácora | Agentes con rol único (técnico, riesgo, analista, sentimiento-**proxy**), salida `{voto, confianza, razon, evidencia[]}`, prompts versionados con hash, filtro de inyección, tiempo máximo y abstención con respaldo determinista; coordinador con pesos y piso mínimo; auditoría de agentes contra el PnL y ajuste de pesos registrado; **bitácora inmutable** con hash encadenado, verificación, exportación JSON/CSV y script que reconstruye cada decisión |
| 4 | Backend / WS / UI | Capas separadas (front ↔ gateway ↔ servicios ↔ broker); validación uniforme de órdenes y errores; WebSocket con reconexión (backoff) y respaldo por sondeo; MEXC WS aguas arriba si la doc. vigente lo permite (si no, REST con sondeo, documentado); UI con velas + SMA/Bollinger/VWAP + paneles RSI/MACD (lightweight-charts), vela «en curso» etiquetada, estado de conexión, métricas, panel «Reflejo», kill switch; tabla de rutas en el README |
| 5 | Errores, demo y documentación | 9 escenarios adaptados + caída/reconexión del WS; ≥ 20 ciclos; comparación sin LLM / con LLM / comprar y mantener; `make up` (un comando) y **modo demo sin claves ni internet** con fixtures; `docs/DEMO.md` (guion de 10 min + script de preparación); arquitectura con diagramas REST/WS y del flujo de decisión |
| 6 | Autoevaluación y publicación | `docs/CHECKLIST_ENTREGA.md` (prueba por casilla), `docs/RUBRICA_CHECK.md` con niveles y puntaje calculado, README con «Cumplimiento de la rúbrica», escáner de secretos (árbol, historial e inspección del bundle), CI verde (build + tipos + lint + pruebas), push, tag y release |

## Indicador de rúbrica → entregable → prueba/evidencia → estado
Estado: ✅ hecho con evidencia · 🟡 parcial · ⏳ pendiente.

### C1 — App frontend y backend (20)
| Indicador | Entregable | Prueba / evidencia | Estado |
|---|---|---|---|
| Arquitectura en capas | `backend/app/{api,servicios,broker,ejecucion,datos}`; diagramas REST/WS + flujo de decisión | prueba de importaciones (la API no importa el broker; el front solo habla con `/api` y `/ws`); `docs/ARQUITECTURA.md` | 🟡 |
| FrontEnd | velas + indicadores, carga/error, responsive, vela en curso etiquetada | vitest + capturas Playwright (escritorio/móvil) | 🟡 |
| BackEnd/API | OpenAPI + tabla de rutas; validación de órdenes; errores uniformes; reintentos | `test_api*`, `test_validacion_ordenes` | 🟡 |
| Tiempo real | WS + reconexión + respaldo por sondeo + indicador | prueba de caída/reconexión (backend y vitest) | ⏳ |
| Seguridad | env del servidor, solo paper, bloqueo del modo real probado y registrado, API key | `test_sin_ordenes_reales`, `test_modo_real_bloqueado`, escáner del bundle | 🟡 |
| Persistencia y trazabilidad | bitácora con hash encadenado, verificación, exportación, reconstrucción | `test_bitacora` (detecta manipulación), `scripts/reconstruir_decision.py` | ⏳ |
| Calidad y entrega | `make up`, demo offline con fixtures, README, CI (build + tipos + lint + pruebas) | clon limpio sin red ni claves; GitHub Actions | 🟡 |

### C2 — Consideraciones financieras (25)
| Indicador | Entregable | Prueba / evidencia | Estado |
|---|---|---|---|
| Velas y datos | OHLCV 1h/4h/1d, UTC, huecos sin relleno, paginado ≤ 500 | `test_mexc` (+ temporalidades) | 🟡 (1d hecho) |
| Análisis técnico | RSI, MACD, Bollinger, VWAP, ATR documentados | `test_indicadores` contra Wilder (libro) y fixtures de referencia | ⏳ |
| Métricas con costos | win rate, expectativa, PF, DD, Sharpe, RR neto, IC de Wilson | `test_metricas`; backtest, paper y UI | ⏳ |
| Costos | maker/taker + spread + deslizamiento; acierto de equilibrio | `test_costos`; tabla de ambos escenarios | ⏳ |
| SL/TP | definidos al entrar (ATR), RR neto ≥ 1 o acierto requerido demostrado | `test_orden_sin_sl_tp_rechazada` | ⏳ |
| Tamaño | Kelly ≤ ½ sobre Wilson inferior, mínimo de operaciones, topes | `test_tamano` | ⏳ |
| Gestión de riesgo | pérdida diaria, DD máx., posiciones máx., racha, kill switch | `test_riesgo*`, `test_kill_switch` | 🟡 |

### C3 — ML/DL y predicciones (20)
| Indicador | Entregable | Prueba / evidencia | Estado |
|---|---|---|---|
| Problema y objetivo | P(TP antes que SL en H) | `docs/MODELO.md`; `test_triple_barrera` | ⏳ |
| Datos y features | solo pasado, escalado dentro del pliegue | `test_sin_fuga` (alterar el futuro no cambia las features) | ⏳ |
| Validación | walk-forward + embargo + prueba final sellada | `test_particion` (embargo ≥ H, sin solape) | ⏳ |
| Modelos | logística, GBM, LSTM/TCN; comparación por costo y desempeño | `ml/registro/*.json` | ⏳ |
| Líneas base | comprar y mantener, azar (muchas semillas), cruce de medias; bootstrap/permutación | `docs/MODELO.md` con IC | ⏳ |
| Calibración | Platt/isotónica en el pliegue, fiabilidad, Brier, umbral desde la curva | figura + tabla | ⏳ |
| Modelo → PnL | backtest con el mismo motor y métricas C2; deriva y reentrenamiento | `docs/resultados.md` | ⏳ |

### C4 — IA como cerebro (15)
| Indicador | Entregable | Prueba / evidencia | Estado |
|---|---|---|---|
| Agentes con rol único + coordinador | técnico, riesgo, analista, sentimiento-proxy; coordinador determinista con pesos | `test_coordinador` | ⏳ |
| Salida estructurada | `{voto, confianza, razon, evidencia[]}`, temperatura 0, semilla | `test_agentes_json` | 🟡 (infraestructura v1) |
| Jerarquía y vetos | veto vinculante del riesgo; la IA no ordena | `test_ia_no_puede_ordenar` | 🟡 |
| Robustez | timeout → abstención → respaldo determinista; Ollama local demostrado | `test_agente_caido`, `docs/evidencia/ollama_local.md` | 🟡 |
| Trazabilidad «Reflejo» | panel en la UI + registro por agente | vitest + captura | ⏳ |
| Aprendizaje de pesos | acierto por agente vs PnL, regla, piso, mínimo de operaciones, bitácora | `test_pesos` | ⏳ |
| Seguridad del prompt | prompts versionados + hash, filtro de inyección, datos delimitados | `test_inyeccion` | 🟡 |

### C5 — Trading: entry, long, short (20)
| Indicador | Entregable | Prueba / evidencia | Estado |
|---|---|---|---|
| Tesis con régimen | `docs/ESTRATEGIA.md` + filtro de régimen medible | `test_regimen`; resultados por régimen | ⏳ |
| Entry | condiciones medibles, precio/zona, tipo de orden, expiración | `test_entrada_expira` | ⏳ |
| Long completo | señal, confirmación, SL bajo el invalidador, TP, tiempo máximo | `test_bracket_long` | ⏳ |
| Short | justificación de solo long; bloqueado con prueba | `test_short_bloqueado` | ⏳ |
| Salidas | TP / SL / tiempo / señal contraria con prioridad | `test_prioridad_salidas` (SL y TP en la misma vela → SL) | ⏳ |
| Ejecución | bracket/OCO, tick/step de `exchangeInfo`, parciales, cancelación, 24/7 | `test_ejecucion_*` | ⏳ |
| Consistencia backtest ↔ paper | un solo motor; diferencias medidas y publicadas | `test_backtest_igual_paper` (mismas velas → mismas operaciones) | ⏳ |

### Protocolo que sigue aplicando
≥ 20 ciclos válidos · 9 escenarios de error · recuperación tras reinicio sin duplicar · comparación sin LLM / con LLM / comprar y mantener
(mismo periodo y costos) → bloque 5. Estado actual: ✅ en v1; hay que repetirlo sobre el diseño final.

## Riesgos y mitigación
- **Pocas operaciones en 1d** → criterio numérico para pasar a 4h (decisión f).
- **Latencia del LLM** (4 agentes × ~3–7 s en un M1 de 8 GB) → irrelevante en 1d; en backtest los agentes se evalúan sobre una muestra o con caché por hash de entrada (documentado). El respaldo determinista cubre los timeouts.
- **El modelo no supera las líneas base** → se reporta tal cual y el pipeline queda en «regla técnica + riesgo».
- **Dependencias pesadas** (DL) → extras opcionales `[ml]`; la app y la demo no las necesitan.
- **Artefactos reales del curso ausentes** → se entrena un LSTM pequeño y se documenta el hardware.

## Reglas de cambio
Todo cambio de alcance se anota aquí con fecha y motivo, y se actualizan `CLAUDE.md` y `docs/ARQUITECTURA.md`.

## Estado al cierre (2026-12-01)
Los 6 bloques están implementados y verificados (`make test` + `make lint` en verde; CI con build, pruebas, lint y auditoría
de secretos). Estado por indicador, evidencia y lo que falta: **`docs/RUBRICA_CHECK.md`** (autoevaluación generada con
`scripts/rubrica.py`). Lista de verificación con prueba por casilla: `docs/CHECKLIST_ENTREGA.md`. Hallazgos que cambian el plan:
- 1d da solo 11 operaciones fuera de muestra → evaluación principal en **4h** (decisión f; números en `docs/ESTRATEGIA.md`).
- El modelo no supera a la tasa base ni a las líneas base → la app opera en **«regla técnica + riesgo»** (`docs/MODELO.md`).
- La API REST de MEXC ignora `endTime` sin `startTime`; su WebSocket es protobuf → REST con sondeo (`docs/ARQUITECTURA.md`).
