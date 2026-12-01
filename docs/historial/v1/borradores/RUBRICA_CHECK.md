# Verificación contra la rúbrica del proyecto final

Leyenda: ✅ cumplido con evidencia verificable · 🟡 cumplido parcialmente o con una condición pendiente · ❌ no cumplido.
Los subcriterios se derivan de `PLAN_V1.md` (Definición de terminado) y del protocolo del curso. Cada fila apunta a la
prueba, archivo o captura que la respalda. Las pruebas se ejecutan con `make test` (backend: pytest; frontend: vitest).

## 1. Integración y modelo (15)
| Subcriterio | Evidencia | Estado |
|---|---|---|
| Modelo y transformaciones cargados desde `models/` sin reentrenar | `backend/app/modelo.py`; `tests/test_modelo.py::test_pronostico_reproducible_caso_conocido` | 🟡 con modelo **PROVISIONAL** (`models/PROVISIONAL.md`); faltan los artefactos reales de los Avances |
| Variables con el mismo contrato del entrenamiento (20 rendimientos, solo velas cerradas, sin relleno) | `backend/app/variables.py`; `tests/test_modelo.py::test_variables_*`, `test_historia_insuficiente_no_rellena` | ✅ |
| Validación de forma y finitud | `tests/test_modelo.py::test_rechaza_no_finitos`, `test_validar_forma` | ✅ |
| Pronóstico reproducible sobre un caso conocido | `tests/test_modelo.py::test_pronostico_reproducible_caso_conocido` (2025-01-21, ŷ = −0.003061) | ✅ (provisional) |
| Sin TensorFlow si el modelo es lineal | `tests/test_modelo.py::test_provisional_no_importa_tensorflow` | ✅ |
| Red neuronal: promedio de 3 semillas | `backend/app/modelo.py::_cargar_real` | 🟡 implementado, **no probado con checkpoints reales** |
| `MODEL_CARD.md` | `models/PROVISIONAL.md` (ficha del modelo provisional) | 🟡 `MODEL_CARD.md` pendiente hasta tener el modelo real |

## 2. API privada y secretos (10)
| Subcriterio | Evidencia | Estado |
|---|---|---|
| Rutas protegidas con `X-API-Key`; 401 ausente / 403 incorrecta | `tests/test_api.py::test_rutas_protegidas`, `tests/test_seguridad.py` | ✅ |
| Comparación en tiempo constante | `backend/app/seguridad.py` (`hmac.compare_digest`); `test_comparacion_en_tiempo_constante` | ✅ |
| Intentos fallidos registrados sin guardar la clave | `tests/test_api.py::test_clave_incorrecta_queda_registrada`; captura `docs/capturas/02_clave_incorrecta.png` | ✅ |
| Secretos solo en el servidor (no en repo, logs, frontend ni `VITE_*`) | `.gitignore`; `.env.example` vacío; clave solo en memoria (`frontend/src/stores/agente.ts`; vitest «la clave no se guarda en el navegador»); auditoría en el README | ✅ |
| Servidor sin clave no abre la API | `tests/test_api.py::test_servidor_sin_clave_responde_503` | ✅ |
| LLM sin acceso a claves; datos externos tratados como datos | `backend/app/llm.py` (mensaje de sistema + JSON de datos); `tests/test_llm.py::test_propuesta_valida_y_datos_como_datos`, escenario 4 de `docs/evidencia/errores.md` | ✅ |

## 3. Datos MEXC y Paper (15)
| Subcriterio | Evidencia | Estado |
|---|---|---|
| `GET /api/v3/klines`, máx. 500 por petición, paginado hacia atrás con `endTime` | `backend/app/mexc.py`; `tests/test_mexc.py::test_pagina_hacia_atras_con_maximo_500_y_descarta_vela_abierta` (la API real ignora `endTime` sin `startTime`; verificado el 2026-12-01) | ✅ |
| Solo velas cerradas; validación de activo, frecuencia, orden y antigüedad | `tests/test_mexc.py::test_valida_*`, `test_dato_atrasado`; `docs/evidencia/ciclo_real.md` | ✅ |
| Reintentos 1, 2, 4, 8 s; 429 explícito | `tests/test_mexc.py::test_429_*`, `test_api_caida_agota_reintentos_1_2_4_8_y_da_mensaje_util` | ✅ |
| Nunca órdenes reales; prueba de que no existe la ruta | `backend/tests/test_sin_ordenes_reales.py` | ✅ |
| Paper: señal al cierre de t, ejecución a la apertura de t+1 | `tests/test_agente.py::test_orden_se_ejecuta_a_la_apertura_de_t_mas_1`; `tests/test_riesgo_paper.py` | ✅ |
| Saldo, tamaño mínimo y precisión del par, costo y deslizamiento | `tests/test_riesgo_paper.py::test_ejecucion_en_apertura_t_mas_1_con_costo_y_deslizamiento`, `test_redondeo_a_la_precision_del_par` | ✅ |

## 4. Ciclo del agente (15)
| Subcriterio | Evidencia | Estado |
|---|---|---|
| Los 7 pasos implementados | `backend/app/agente.py`; `docs/ARQUITECTURA.md` | ✅ |
| ≥ 20 ciclos válidos (replay etiquetado) | `docs/evidencia/replay_ciclos.md` (25 ciclos con Ollama); `tests/test_agente.py::test_20_ciclos_validos_en_replay_sin_duplicados`; `tests/test_api.py::test_replay_etiquetado_y_ciclos` | ✅ |
| Ejecución diaria tras el cierre UTC + ciclo manual | `backend/app/servicio.py::bucle_diario`; `tests/test_scheduler.py`; `POST /api/ciclo` | 🟡 el scheduler está probado de forma unitaria; no se dejó corriendo varios días reales |
| Ciclo en modo real con datos en vivo | `docs/evidencia/ciclo_real.md` | ✅ (1 ciclo) |
| Ollama realmente local (sin nube) | `docs/evidencia/ollama_local.md` (escucha en 127.0.0.1); `tests/test_llm.py::test_rechaza_hosts_no_locales`, `test_rechaza_modelos_cloud` | ✅ |
| JSON validado, lista blanca y «mantener» seguro | `tests/test_llm.py::test_json_invalido_reintenta_y_luego_mantener_seguro` | ✅ |
| Replay etiquetado y separado del real | `tests/test_riesgo_paper.py::test_reinicio_recupera_estado_y_modos_no_se_mezclan`; etiqueta REPLAY en `docs/capturas/03_panel.png` | ✅ |

## 5. Riesgo y control humano (10)
| Subcriterio | Evidencia | Estado |
|---|---|---|
| `config/risk.yaml` (50,000 USDT, costo 0 %, sin apalancamiento ni cortos, exposición, pérdida diaria, antigüedad, `stop_policy`) | `config/risk.yaml`; `tests/test_riesgo_paper.py::test_config_versionada_carga_y_valores_acordados` | ✅ |
| El riesgo decide en última instancia; el LLM no puede saltarlo | `tests/test_agente.py::test_llm_no_salta_el_riesgo`; `tests/test_riesgo_paper.py` | ✅ |
| Iniciar/Pausar/Detener con confirmación | `tests/test_api.py::test_controles_requieren_confirmacion`; vitest «Detener pide confirmación»; `docs/capturas/04_confirmar_detener.png` | ✅ |
| `stop_policy` hold/liquidate | `tests/test_agente.py::test_boton_detener[hold/liquidate]` | ✅ |

## 6. Errores y persistencia (15)
| Subcriterio | Evidencia | Estado |
|---|---|---|
| 9 escenarios con prueba automatizada y evidencia | `backend/tests/test_nueve_escenarios.py`; `scripts/demo_errors.py`; `docs/evidencia/errores.md` | ✅ |
| Mensaje útil + evento registrado + ninguna operación indebida | `docs/evidencia/errores.md` (las tres columnas en cada escenario) | ✅ |
| Pausa de nuevas decisiones tras reintentos limitados | escenarios 1 y 3; `tests/test_agente.py::test_api_caida_pausa_nuevas_decisiones` | ✅ |
| SQLite: velas, decisiones, órdenes, costos, patrimonio, errores, estado | `backend/app/db.py` | ✅ |
| Reinicio recupera el estado sin duplicar | `tests/test_agente.py::test_reinicio_recupera_estado_sin_duplicar`; escenario 8 | ✅ |

## 7. Evaluación (10)
| Subcriterio | Evidencia | Estado |
|---|---|---|
| (a) sin LLM, (b) con LLM, (c) comprar y mantener; mismo periodo y costos | `scripts/evaluar.py`; `docs/resultados.md`; `docs/resultados/*.csv` | 🟡 completa, pero con modelo **PROVISIONAL** |
| Rendimiento neto, drawdown, Win Rate, operaciones, latencia, rechazadas | `docs/resultados.md` | ✅ |
| Análisis honesto de si el LLM aporta valor | `docs/resultados.md` § «¿Aporta valor el LLM?» | ✅ |

## 8. Entrega reproducible (10)
| Subcriterio | Evidencia | Estado |
|---|---|---|
| README en español con aviso, Mermaid, versiones, instalación, uso, pruebas, resultados y limitaciones | `README.md` | ✅ |
| Tabla de versiones generada (`make versions`) | `README.md` § Tecnologías; `scripts/versions.py` | ✅ |
| `make test` y `make lint` en verde; CI en GitHub Actions | `.github/workflows/ci.yml`; insignia del README | ✅ (ver ejecución en GitHub) |
| Repo público sin secretos (árbol e historial auditados) | README § Auditoría de secretos | ✅ |
| Arranque desde un clon limpio | README § Instalación (verificado en carpeta temporal) | ✅ |
| Informe breve | `docs/INFORME.md` | ✅ |
| UI con capturas | `docs/capturas/*.png` | ✅ |
| Stack del protocolo (React + TS) | Se usó **Vue 3 + TS** por decisión del autor | 🟡 pendiente de confirmar con el profesor |
