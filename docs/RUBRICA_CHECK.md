# Autoevaluación contra la rúbrica final

Puntaje del criterio = peso × promedio de factores (nivel 4 → 1.00, 3 → 0.75, 2 → 0.50, 1 → 0.25). Regla estricta: sin evidencia, nivel 2 como máximo. **Es una autoevaluación**, no una nota oficial. Generado con `scripts/rubrica.py`.

**Regla de castigo:** la app no puede enviar órdenes reales (no existe adaptador ni ruta; el intento se rechaza y registra) y opera siempre con riesgo determinista con veto vinculante: no aplica la penalización de los criterios 2 y 5.

| Criterio | Peso | Promedio de factores | Puntaje |
|---|---|---|---|
| 1. App frontend y backend | 20 | 0.929 | **18.57** |
| 2. Consideraciones financieras | 25 | 0.964 | **24.11** |
| 3. ML/DL y predicciones | 20 | 0.938 | **18.75** |
| 4. IA como cerebro | 15 | 0.964 | **14.46** |
| 5. Trading: entry, long, short | 20 | 0.929 | **18.57** |
| **Total** | 100 | | **94.46** (aprobado; umbral 70) |

## 1. App frontend y backend (peso 20) — 18.57 pts

| Indicador | Nivel | Evidencia | Qué falta para el siguiente nivel |
|---|---|---|---|
| Arquitectura en capas (front, gateway, broker) con diagramas REST/WS y de decisión | 4 | `docs/ARQUITECTURA.md` (2 diagramas Mermaid + tabla de rutas); `backend/tests/test_capas.py`; `backend/tests/test_broker.py` | — |
| FrontEnd: datos en vivo, velas con indicadores, carga/error, responsive, vela en curso etiquetada | 3 | `frontend/src/components/GraficoVelas.vue` (SMA/Bollinger/VWAP + paneles RSI/MACD); `docs/capturas/03_panel.png`, `05_movil.png` (Playwright falla si hay desbordamiento); vitest `App.spec.ts` | Capturas de la UI en modo REAL con la vela en curso de MEXC (solo se verificó por API: `docs/evidencia/ciclo_real.md`) |
| BackEnd/API: OpenAPI + tabla de rutas, validación de órdenes, errores uniformes, reintentos | 4 | `/docs`, `frontend/openapi.json` (+ `test_openapi_sincronizado.py`); README y ARQUITECTURA; `test_orquestador_api.py::test_errores_uniformes_y_validacion_de_ordenes_manuales`; reintentos 1-2-4-8 s (`test_mexc.py`) | — |
| Tiempo real: WS con reconexión (backoff) + sondeo de respaldo + indicador | 3 | `frontend/src/api/tiempoReal.ts` + `tiempoReal.spec.ts` (caída → sondeo → reconexión 1, 2… s); `test_websocket_autenticacion_eventos_y_reconexion`; indicador «● En vivo (WebSocket)» en `03_panel.png` | Aguas arriba se usa REST con sondeo (el WS de MEXC es protobuf; decisión documentada): falta un consumidor del stream de MEXC |
| Seguridad: claves solo en servidor, solo endpoint paper, bloqueo real probado y registrado, API key | 4 | `test_activar_modo_real_falla_y_se_registra`, `test_rutas_de_ordenes_reales_bloqueadas_y_registradas`, `test_sin_ordenes_reales.py`, `test_seguridad.py`; `scripts/auditar_secretos.sh` (árbol, historial, bundle) en CI | — |
| Persistencia y trazabilidad: bitácora con hash encadenado, verificación, exportación, reconstrucción | 4 | `app/bitacora.py`; `test_bitacora.py` (detecta manipulación); `/api/bitacora/verificar|exportar`; `scripts/reconstruir_decision.py` + `test_cada_decision_se_reconstruye_desde_la_bitacora` | — |
| Calidad y entrega: un comando, modo simulado sin claves ni internet, README, CI (build + tipos + lint + pruebas) | 4 | `make up` (replay con `fixtures/ohlcv/`, clave efímera); `.github/workflows/ci.yml` (backend, frontend con build, secretos); arranque verificado desde un clon limpio | — |

## 2. Consideraciones financieras (peso 25) — 24.11 pts

| Indicador | Nivel | Evidencia | Qué falta para el siguiente nivel |
|---|---|---|---|
| Velas y datos: OHLCV por temporalidad, solo cerradas, UTC, huecos sin rellenar, paginado ≤ 500 con endTime | 4 | `app/mexc.py` (ventanas startTime/endTime: la API ignora endTime solo); `test_mexc.py`; huecos reales detectados (2018-08, 2019-03, 2022-01-09) y `leer()` no decide con huecos | — |
| Análisis técnico probado contra referencia (RSI/ATR de Wilder, MACD, Bollinger, VWAP) | 4 | `app/indicadores.py` (porqué, fórmulas, primer índice válido, convenciones); `test_indicadores.py` (ejemplo de libro a mano + fixtures de `ta` solo de desarrollo) | — |
| Métricas con costos (win rate, expectativa, PF, DD, Sharpe, RR neto, IC de Wilson) en backtest, paper y UI | 4 | `app/metricas.py` + `test_riesgo_estrategia.py::test_wilson_referencia`; `docs/MODELO.md` §6; `/api/metricas`; tarjeta «Métricas Paper (con costos)» en la UI | — |
| Costos maker/taker, spread y deslizamiento en cada cálculo; acierto de equilibrio publicado | 4 | `config/costos.yaml` (exchangeInfo oficial); `test_motor.py`; acierto de equilibrio en `docs/MODELO.md`, `docs/resultados.md` y en cada decisión | — |
| SL/TP definidos al entrar y justificados (ATR), RR neto ≥ 1 | 4 | `docs/ESTRATEGIA.md` §3; motor rechaza RR neto < 1 y SL/TP incoherentes (`test_motor.py::test_validacion_de_ordenes`) | — |
| Tamaño: Kelly ≤ ½ sobre Wilson inferior, mínimo de operaciones, topes; tamaño = f(distancia al stop) | 3 | `app/riesgo_final.py`; `test_riesgo_estrategia.py` (fijo antes de 30 ops, Kelly sobre Wilson, topes, mitad de distancia → doble cantidad) | Kelly no llegó a activarse en una corrida paper real (se necesitan ≥ 30 operaciones cerradas) |
| Gestión de riesgo determinista: pérdida diaria, DD máx., posiciones, racha, kill switch con rearme humano | 4 | `config/risk.yaml`; `test_riesgo_estrategia.py::test_riesgo_de_estado_veta`; `test_kill_switch_bloquea_y_solo_se_rearma_con_accion_humana`; escenario 9 | — |

## 3. ML/DL y predicciones (peso 20) — 18.75 pts

| Indicador | Nivel | Evidencia | Qué falta para el siguiente nivel |
|---|---|---|---|
| Problema y objetivo alineado con la regla (P(TP antes que SL) en H) | 4 | `ml/etiquetas.py`, `docs/MODELO.md` §1, `test_ml.py::test_triple_barrera_*` | — |
| Datos y features: solo pasado, escalado dentro del pliegue, fuente y periodo | 4 | `app/features.py` (las mismas en la app); `test_ml.py::test_features_sin_fuga_*`; `docs/MODELO.md` §2 | — |
| Validación: walk-forward con embargo, prueba final sellada, contaminación declarada | 4 | `ml/validacion.py`; `test_walk_forward_con_embargo_sin_solape`; `docs/MODELO.md` §3 | — |
| Modelos: ML clásico (logística, GBM) y DL (LSTM), comparados por costo y desempeño | 3 | `ml/modelos.py`; `docs/MODELO.md` §4 (Brier, log loss, AUC, segundos) | Sin los checkpoints LSTM del curso (T4); sin búsqueda de hiperparámetros anidada |
| Líneas base: comprar y mantener, azar (1000 semillas), cruce de medias; bootstrap/permutación | 4 | `docs/MODELO.md` §6 (IC 95 % bootstrap y p vs azar) | — |
| Calibración (Platt/isotónica en el pliegue), fiabilidad, Brier y umbral desde la curva | 3 | `docs/figuras/fiabilidad_4h.png`; `test_calibracion_isotonica_*`; umbral por regla a priori | La curva no permite ningún umbral útil (es un resultado, no un fallo del método) |
| Del modelo al PnL con el mismo motor; deriva y regla de reentrenamiento | 4 | `ml/entrenar.py` usa `Sesion`/`Motor` de la app; PSI y Brier trimestral en `docs/MODELO.md` §9 | — |
| Honestidad: si no supera a las líneas base, se reporta y se queda en «regla técnica + riesgo» | 4 | `docs/MODELO.md` §7; `models/final/modelo_4h.json` (`usable=false`); aviso en la UI | — |

## 4. IA como cerebro (peso 15) — 14.46 pts

| Indicador | Nivel | Evidencia | Qué falta para el siguiente nivel |
|---|---|---|---|
| Agentes de rol único + coordinador determinista con pesos; sentimiento como proxy etiquetado | 4 | `app/agentes.py`, `prompts/`; `test_agentes.py::test_coordinador_*` | — |
| Salida estructurada {voto, confianza, razon, evidencia[]} validada; temperatura 0 y semilla | 4 | `SalidaAgente` (extra prohibido); `test_esquema_de_salida_estricto`; `app/llm.py` | — |
| Jerarquía y vetos: riesgo vinculante; la IA solo confirma/veta; no puede ordenar | 4 | `test_la_ia_solo_puede_vetar_no_ordenar_ni_cambiar_tamano`; `test_capas.py::test_agentes_no_pueden_ordenar` | — |
| Robustez: tiempo máximo, abstención y respaldo determinista; Ollama local demostrado | 4 | `test_ollama_caido_abstencion_y_respaldo_determinista`, `test_timeout_y_basura_son_abstencion`; escenarios 3 y 4; `docs/evidencia/ollama_local.md` | — |
| Trazabilidad «Reflejo»: panel en UI y registro por decisión | 4 | `PanelReflejo.vue`; `/api/decisiones/{open_time}`; `docs/capturas/03_panel.png` | — |
| Aprendizaje de pesos con auditoría vs PnL, regla, piso, mínimo de operaciones y bitácora | 3 | `ajustar_pesos` (Wilson, piso 0.10, ≥ 20 ops) + `test_ajuste_de_pesos_con_minimo_y_piso`; registro `pesos` en la bitácora | No se alcanzó el mínimo de operaciones votadas en una corrida: los pesos no cambiaron en la práctica |
| Seguridad del prompt: versionado + hash, filtro de inyección, datos delimitados, pruebas con ataques | 4 | `app/seguridad_prompt.py`; `test_filtro_de_inyeccion` (7 ataques), `test_datos_delimitados_no_pueden_cerrar_el_bloque` | — |

## 5. Trading: entry, long, short (peso 20) — 18.57 pts

| Indicador | Nivel | Evidencia | Qué falta para el siguiente nivel |
|---|---|---|---|
| Tesis con régimen medible (dónde funciona y dónde no) | 3 | `docs/ESTRATEGIA.md` §1; tabla por régimen en `docs/MODELO.md` §8 | La tesis NO se sostiene en la prueba sellada (20.4 % vs 26.5 % fuera de régimen): haría falta una tesis que sí funcione, validada en un nuevo periodo sellado |
| Entry: condiciones medibles, precio/zona, tipo de orden, expiración | 4 | `docs/ESTRATEGIA.md` §2; `test_motor.py::test_limite_parcial_y_expiracion` | — |
| Long completo: señal, confirmación, SL bajo el invalidador, TP, tiempo máximo | 4 | `docs/ESTRATEGIA.md` §3; `app/estrategia.py`; `test_motor.py` | — |
| Short: justificación escrita de solo long; diseño listo y bloqueado | 4 | `docs/ESTRATEGIA.md` §7; `test_short_bloqueado_aunque_el_diseno_lo_admita` | — |
| Salidas: TP, SL, tiempo y señal contraria con prioridad definida | 4 | `docs/ESTRATEGIA.md` §4; `test_sl_tiene_prioridad_*`, `test_gap_*`, `test_tiempo_maximo_*` | — |
| Ejecución: bracket/OCO, tick/step de exchangeInfo, parciales, cancelación, 24/7 | 4 | `app/ejecucion/motor.py`; `test_motor.py`; `config/risk.yaml` (reglas del par) | — |
| Consistencia backtest ↔ paper con un solo motor; diferencias medidas | 3 | `test_backtest_y_paper_paso_a_paso_dan_las_mismas_operaciones`; `ml/entrenar.py` y `scripts/comparar_llm.py` dan las MISMAS 54 operaciones y −0.1326 R | Medir deslizamiento real vs supuesto en paper en vivo durante varios días |
