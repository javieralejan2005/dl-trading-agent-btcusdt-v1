# Agente de trading BTC/USDT (Paper) — MEXC · Ollama · Vue

[![CI](https://github.com/javieralejan2005/dl-trading-agent-btcusdt-v1/actions/workflows/ci.yml/badge.svg)](https://github.com/javieralejan2005/dl-trading-agent-btcusdt-v1/actions/workflows/ci.yml)

> [!WARNING]
> **Solo simulación (Paper) con dinero virtual. No envía órdenes reales y NO es asesoría financiera.**
> No existe ninguna ruta ni adaptador de órdenes reales (lo demuestran pruebas automatizadas). Proyecto académico de
> Deep Learning para Finanzas. Los resultados son **honestos**: ni el modelo ni la regla superan de forma demostrable a las
> líneas base fuera de muestra (ver [Resultados](#resultados)).

Agente **solo long** sobre velas **cerradas** de BTC/USDT (4h; 1h y 1d soportadas) con datos públicos de **MEXC**:
1. una **regla técnica con filtro de régimen** propone la entrada, con **SL/TP por ATR** y **tamaño** (riesgo fijo → Kelly ½ sobre la cota inferior de Wilson) calculados **antes** de entrar;
2. un **modelo calibrado** estima P(TP antes que SL) y solo decide si supera a las líneas base;
3. **4 agentes de IA** en Ollama local (técnico, riesgo, analista, sentimiento-*proxy*) **solo confirman, vetan o se abstienen**, y un coordinador determinista combina sus votos;
4. el **riesgo determinista** tiene **veto vinculante** (kill switch, drawdown, pérdida diaria, racha, posiciones, antigüedad del dato);
5. un **PaperBroker** ejecuta con el **mismo motor** que el backtest (bracket OCO, costos maker/taker + spread + deslizamiento);
6. todo queda en una **bitácora inmutable con hash encadenado**, de la que se puede reconstruir cada decisión.

## Arranque en un comando (sin internet ni claves)
```bash
git clone https://github.com/javieralejan2005/dl-trading-agent-btcusdt-v1.git && cd dl-trading-agent-btcusdt-v1
make up        # instala si falta, compila la UI y arranca TODO en http://127.0.0.1:8000
```
`make up` arranca en **modo REPLAY** con las velas históricas incluidas en `fixtures/ohlcv/` (sin internet) e imprime una
**clave efímera** de demo para entrar a la UI. Si Ollama no está corriendo, los agentes se abstienen y se aplica la decisión
determinista de respaldo. Requisitos: Python 3.12 (≥ 3.11), Node 22 LTS (≥ 22.18 o ≥ 24.12; **Node 23 no es compatible**) y `make`.

### Con agentes de IA (Ollama local) y con datos reales
```bash
OLLAMA_HOST=127.0.0.1:11434 ollama serve      # otra terminal; escucha SOLO en loopback
ollama pull qwen2.5:3b                         # ~1.9 GB, adecuado para 8 GB de RAM
cp .env.example .env && chmod 600 .env         # pon AGENT_API_KEY (obligatoria en modo real) y RUN_MODE=real
make up                                        # modo real: velas de MEXC en vivo; ejecución SIEMPRE Paper
```
Desarrollo con recarga: `make dev-backend` + `make dev-frontend` (Vite en :5173 con proxy de `/api` y `/ws`).

## Arquitectura
```mermaid
flowchart LR
  NAV["Navegador · Vue 3 + TS<br/>(clave solo en memoria)"] -->|"REST /api + X-API-Key"| GW["Gateway FastAPI"]
  NAV <-->|"WebSocket /ws<br/>reconexión + sondeo de respaldo"| GW
  GW --> ORQ["Orquestador"]
  ORQ -->|"velas cerradas"| MEXC[("MEXC REST público")]
  ORQ --> EST["Regla técnica + indicadores"]
  ORQ --> RK["Riesgo determinista<br/>(veto vinculante)"]
  ORQ --> AG["4 agentes IA<br/>confirman / vetan"] --> OL["Ollama 127.0.0.1"]
  ORQ --> PB["PaperBroker<br/>(motor compartido con backtest)"]
  ORQ --> DB[("SQLite + bitácora<br/>hash encadenado")]
```
Detalle de capas, **flujo de decisión** y flujos REST/WebSocket en [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md).

## Machine Learning y redes neuronales
Sí: el proyecto usa **machine learning clásico** y **redes neuronales (deep learning)**, entrenados y evaluados en el paquete
[`ml/`](ml) (reproducible con `make setup-ml && make ml`, semillas fijas, registro en `ml/registro/`). Detalle en [`docs/MODELO.md`](docs/MODELO.md).

| Tipo | Modelo | Para qué | Cómo se entrenó / usa |
|---|---|---|---|
| ML clásico | **Regresión logística** (scikit-learn) | Estimar P(tocar el TP antes que el SL en 20 velas) | Escalado dentro de cada pliegue, calibración isotónica |
| ML clásico | **Gradient boosting** (`HistGradientBoostingClassifier`) | Mismo objetivo, relaciones no lineales | Árboles poco profundos y regularizados |
| Red neuronal | **LSTM** (PyTorch, 32 unidades, secuencias de 32 velas × 16 features) | Mismo objetivo, con memoria temporal | Entrenada en CPU (MacBook Air M1, 8 GB), *early stopping* temporal, determinista |
| Red neuronal (LLM) | **qwen2.5:3b** (transformer de 3.1B parámetros, Q4_K_M) en **Ollama local** | 4 agentes que solo **confirman / vetan / se abstienen** | Inferencia local en 127.0.0.1, temperatura 0, JSON validado |
| Referencia del curso | Regresión lineal sobre 20 rendimientos (Avance 1, provisional) | Se conserva como *feature* (`ret_lineal_curso`) | Coeficientes fijos (`models/provisional/`) |

**Validación:** etiquetado de **triple barrera**, *walk-forward* de 5 pliegues con **embargo de 20 velas** y una **prueba final
sellada** (desde 2025-06-01) que el modelo nunca vio. Se compara contra 3 líneas base (comprar y mantener, azar con 1000 semillas,
cruce de medias), con bootstrap y prueba de permutación.

**Resultado honesto (fuera de muestra, 4h):**

| Modelo | Brier | AUC | Costo (5 pliegues) |
|---|---|---|---|
| Regresión logística (elegida) | 0.1990 | 0.552 | 0.1 s |
| Gradient boosting | 0.1990 | 0.546 | 1.5 s |
| LSTM | 0.1997 | 0.538 | 11.2 s |
| Tasa base (sin modelo) | 0.1994 | 0.500 | — |

Ninguno mejora de forma relevante a la tasa base (*Brier skill score* 0.18 %, frente al ≥ 1 % fijado de antemano) y la curva de
fiabilidad no permite ningún umbral rentable con costos. Por eso **el modelo no decide**: la app opera en modo «regla técnica + riesgo»,
el modelo queda como información para el agente analista y la UI lo indica. Los checkpoints LSTM del curso (entrenados en T4) no
estaban disponibles; el LSTM de este repositorio es uno pequeño entrenado aquí.

## Documentación
| Documento | Contenido |
|---|---|
| [`docs/ESTRATEGIA.md`](docs/ESTRATEGIA.md) | Tesis y régimen, entrada, long completo, por qué solo long, salidas y prioridad, ejecución, costos, tamaño |
| [`docs/MODELO.md`](docs/MODELO.md) | Triple barrera, walk-forward con embargo, prueba sellada, 3 modelos, calibración, 3 líneas base, deriva |
| [`docs/resultados.md`](docs/resultados.md) | Comparación sin LLM / con LLM / comprar y mantener y resumen del backtest |
| [`docs/DEMO.md`](docs/DEMO.md) | Guion de la demo en vivo de 10 min (`make demo`) con una decisión trazada de punta a punta |
| [`docs/CHECKLIST_ENTREGA.md`](docs/CHECKLIST_ENTREGA.md) | Lista de verificación con una prueba o evidencia por casilla |
| [`docs/RUBRICA_CHECK.md`](docs/RUBRICA_CHECK.md) | Autoevaluación por indicador y puntaje |
| [`docs/INFORME.md`](docs/INFORME.md) | Informe breve |
| [`docs/evidencia/`](docs/evidencia) | 9 errores, ≥ 20 ciclos, Ollama local, ciclo real, auditoría de secretos |
| [`PLAN_FINAL.md`](PLAN_FINAL.md) | Plan, decisiones de reconciliación rúbrica ↔ protocolo y matriz de indicadores |

## Tecnologías y versiones aplicadas
<!-- VERSIONES:START -->
| Tecnología | Versión | Uso |
|---|---|---|
| Python | 3.12.14 | Lenguaje del backend |
| Node.js | 22.20.0 | Entorno del frontend |
| Ollama | 0.40.16 | LLM local (servidor) |
| SQLite | 3.54.1 | Persistencia (módulo sqlite3 de Python) |
| qwen2.5:3b | 357c53fb659c | Modelo del LLM (Ollama, Q4_K_M) |
| fastapi | 0.163.2 | API del backend |
| uvicorn | 0.54.0 | Servidor ASGI |
| pydantic | 2.14.3 | Validación de datos y JSON del LLM |
| pydantic-settings | 2.16.3 | Configuración y secretos del servidor |
| httpx | 0.28.1 | Cliente HTTP (MEXC, Ollama) |
| numpy | 2.5.5 | Cálculo numérico (indicadores, features, métricas) |
| PyYAML | 6.0.3 | Configuración (estrategia, riesgo, costos, agentes) |
| scipy | 1.18.1 | Filtros recursivos (EMA/Wilder) de los indicadores |
| scikit-learn | 1.9.1 | Modelos clásicos y calibración |
| joblib | 1.6.0 | Artefacto del modelo |
| torch | 2.15.0 | LSTM (solo entrenamiento, extra [ml]) |
| matplotlib | 3.11.2 | Figuras del informe (extra [ml]) |
| ta | 0.11.0 | Librería de referencia para fixtures de indicadores (solo desarrollo) |
| pytest | 9.2.0 | Pruebas backend |
| ruff | 0.17.5 | Linter/formateador Python |
| mypy | 2.4.1 | Tipado estático Python |
| vue | 3.5.45 | Interfaz (Vue 3) |
| typescript | 6.0.3 | Tipado del frontend |
| vite | 8.3.8 | Build y servidor de desarrollo |
| pinia | 4.1.0 | Estado de la UI |
| vitest | 4.1.12 | Pruebas frontend |
| eslint | 10.15.0 | Linter JS/TS |
| vue-tsc | 3.3.14 | Chequeo de tipos Vue |
| lightweight-charts | 5.3.0 | Gráfico de velas e indicadores |
| openapi-typescript | 7.13.0 | Tipos TS generados del OpenAPI |
| @playwright/test | 1.65.2 | Capturas de la UI |

_Generado con `scripts/versions.py`._
<!-- VERSIONES:END -->

## API (resumen)
| Método | Ruta | Auth | Descripción |
|---|---|---|---|
| GET | `/api/salud` | — | Vida y modo `PAPER` |
| GET | `/api/estado` | X-API-Key | Agente, cartera, posición con bracket, riesgo, costos, modelo, agentes |
| GET | `/api/velas` | X-API-Key | Velas cerradas + indicadores; vela en curso etiquetada (no decide) |
| GET | `/api/decisiones`, `/api/decisiones/{open_time}` | X-API-Key | Decisiones y traza completa («Reflejo») |
| GET | `/api/operaciones`, `/api/metricas`, `/api/errores` | X-API-Key | Operaciones cerradas, métricas con costos, errores |
| GET | `/api/bitacora`, `/api/bitacora/verificar`, `/api/bitacora/exportar` | X-API-Key | Bitácora, verificación de la cadena, exportación JSON/CSV |
| POST | `/api/ciclo` | X-API-Key | Ciclo manual (en replay avanza una vela) |
| POST | `/api/control` | X-API-Key | pausar / reanudar / kill_switch / rearmar (con `confirmar=true`) |
| POST | `/api/paper/ordenes` | X-API-Key | Entrada Paper manual validada (símbolo, lado, paso, tick, SL/TP, riesgo) |
| POST | `/api/modo` | X-API-Key | Solo `paper`; cualquier otro → **403** registrado |
| WS | `/ws` | 1.er mensaje `auth` | Eventos en tiempo real y latidos |

Errores uniformes `{"error": {"codigo", "mensaje", "detalle"}}`. OpenAPI en `/docs`. Tabla completa en `docs/ARQUITECTURA.md`.

## Configuración y seguridad
| Archivo | Contenido |
|---|---|
| `.env` (no versionado) | `AGENT_API_KEY`, `RUN_MODE` (`replay`/`real`), `TEMPORALIDAD`, `OLLAMA_HOST` (solo loopback), `OLLAMA_MODEL`, `ESCENARIO_COSTOS` |
| `config/estrategia.yaml` | Régimen, señal, SL 2 ATR, TP 3 ATR, H = 20 velas, tipo de entrada, ventana de indicadores |
| `config/risk.yaml` | 50,000 USDT, sin apalancamiento ni cortos, riesgo fijo 0.5 % → Kelly ½ (≥ 30 ops), tope 2 %, pérdida diaria 5 %, DD 20 %, racha 4, kill switch, reglas del par |
| `config/costos.yaml` | Escenarios **curso** (0 %) y **realista** (maker 0 %, taker 0.05 % según `exchangeInfo`; spread 0.005 %; deslizamiento 0.02 %) |
| `config/agentes.yaml` | Pesos iniciales, piso 0.10, mínimo de 20 operaciones para ajustar, veto fuerte 0.85, tiempo máximo 45 s, titulares desactivados |
| `prompts/*.md` | Prompts versionados (cabecera `version`; su SHA-256 se registra en cada decisión) |

- Secretos solo en el servidor (`.env`); la UI guarda la clave **solo en memoria**; sin variables `VITE_*`.
- Toda la API salvo `/api/salud` exige `X-API-Key` (`hmac.compare_digest`); 401/403 se registran sin guardar la clave.
- Intentar activar el modo real o llamar rutas de órdenes reales devuelve **403** y queda en la bitácora.
- Datos externos = datos: los agentes reciben JSON delimitado; el texto externo y el del LLM pasan por un filtro de inyección.

## Uso de la UI
| Acceso | Panel: velas + indicadores, Reflejo, métricas, bitácora |
|---|---|
| ![Acceso](docs/capturas/01_acceso.png) | ![Panel](docs/capturas/03_panel.png) |
| **Clave incorrecta** | **Kill switch con confirmación** |
| ![Clave incorrecta](docs/capturas/02_clave_incorrecta.png) | ![Kill switch](docs/capturas/04_confirmar_kill_switch.png) |

Vista móvil: [`docs/capturas/05_movil.png`](docs/capturas/05_movil.png). Regenerar: `make capturas`.

## Pruebas y reproducción de la evidencia
| Comando | Qué hace |
|---|---|
| `make test` / `make lint` | pytest + vitest / ruff + mypy estricto + oxlint + eslint + vue-tsc (también en GitHub Actions, con build y auditoría de secretos) |
| `make demo-errors` | Los **9 escenarios de error** con esperas reales → `docs/evidencia/errores.md` |
| `make replay` | ≥ 20 ciclos en REPLAY con Ollama → `docs/evidencia/replay_ciclos.md` |
| `make ml` | Pipeline ML completo y reproducible (requiere `make setup-ml`) → `docs/MODELO.md` |
| `make comparar` | Sin LLM / con LLM / comprar y mantener con el pipeline completo (≈ 2 h con LLM) |
| `make demo-ollama` | Consulta real a Ollama local → `docs/evidencia/ollama_local.md` |
| `bash scripts/auditar_secretos.sh` | Árbol, historial y bundle del navegador |
| `.venv/bin/python scripts/reconstruir_decision.py --db <bd>` | Reconstruye y verifica una decisión desde la bitácora |

## Resultados
<!-- RESULTADOS:START -->
Prueba sellada (4h, desde 2025-06-01, costos realistas). **Resultados honestos: nada supera de forma demostrable a las líneas base.**

| Estrategia | Ops | Expectativa (R) [IC 95 %] | Rend. neto | p vs azar |
|---|---|---|---|---|
| Regla técnica + riesgo (sin LLM) | 54 | −0.133 [−0.382, 0.125] | −3.57 % | 0.816 |
| Cruce de medias (línea base) | 35 | 0.065 [−0.218, 0.352] | 1.1 % | 0.140 |
| Azar (1000 semillas, mediana) | 61 | −0.047 | −1.5 % | — |
| Comprar y mantener | 1 | — | −42.1 % | — |

La comparación **con LLM** (mismo periodo, costos y pipeline) se está recalculando tras corregir un error detectado en la primera
corrida (ver `docs/historial/comparacion_con_bug_historial/`); se publicará en [`docs/resultados.md`](docs/resultados.md).
Detalle del modelo y las líneas base: [`docs/MODELO.md`](docs/MODELO.md).
<!-- RESULTADOS:END -->

## Cumplimiento de la rúbrica
<!-- RUBRICA:START -->
| Criterio | Peso | Promedio de factores | Puntaje |
|---|---|---|---|
| 1. App frontend y backend | 20 | 0.929 | **18.57** |
| 2. Consideraciones financieras | 25 | 0.964 | **24.11** |
| 3. ML/DL y predicciones | 20 | 0.938 | **18.75** |
| 4. IA como cerebro | 15 | 0.964 | **14.46** |
| 5. Trading: entry, long, short | 20 | 0.929 | **18.57** |
| **Total** | 100 | | **94.46** (aprobado; umbral 70) |

Detalle por indicador, evidencia y lo que falta: [`docs/RUBRICA_CHECK.md`](docs/RUBRICA_CHECK.md).
<!-- RUBRICA:END -->

## Estructura del repositorio
```
backend/app/     main (gateway) · esquemas · seguridad · servicio · orquestador · almacen · bitacora
                 estrategia · indicadores · features · riesgo_final · metricas · agentes · llm · seguridad_prompt
                 broker · ejecucion/{tipos,motor,bucle} · mexc · datos · config
backend/tests/   pytest: indicadores, motor, riesgo, ML, agentes, bitácora, orquestador/API/WS, 9 errores, capas, sin órdenes reales
frontend/src/    App · components/{PantallaAcceso,PanelAgente,GraficoVelas,PanelReflejo} · stores · api/{cliente,tiempoReal,schema}
ml/              etiquetas · validacion · modelos · entrenar · informe · registro/        config/  prompts/  models/  fixtures/ohlcv/
scripts/         demo_errors · replay · comparar_llm · reconstruir_decision · auditar_secretos · preparar_demo · capturas · versions …
docs/            ARQUITECTURA · ESTRATEGIA · MODELO · resultados · DEMO · CHECKLIST_ENTREGA · RUBRICA_CHECK · INFORME · evidencia/ · historial/
```

## Pendientes
- **Artefactos del curso** (checkpoints .keras del Avance 2, escaladores, regla del Avance 3) **no están en `models/`**: el LSTM
  se entrenó aquí en pequeño (CPU de un M1) y el modelo de rendimiento del curso solo se conserva como feature provisional.
- **El modelo no supera a las líneas base** y la tesis de tendencia no se sostiene en la prueba sellada: la app opera en modo
  «regla técnica + riesgo» y, en operativa, Kelly sobre Wilson la frenará si no aparece ventaja. Probar otras tesis exige una
  nueva prueba sellada (no reutilizar la actual).
- **Ajuste de pesos de los agentes**: implementado y probado, pero en las corridas no se llegó al mínimo de 20 operaciones
  cerradas por agente, así que los pesos siguen en los iniciales.
- **Paper en vivo**: el modo real está verificado con ciclos sueltos (`scripts/ciclo_real.py`), pero no se ha dejado operando
  varios días; por eso el deslizamiento real frente al supuesto solo está medido en replay.
- **Vue vs React**: la rúbrica no exige React; sigue pendiente confirmarlo con el profesor.
- `npm audit` reporta vulnerabilidades en dependencias **solo de desarrollo**; aviso de deprecación de Starlette sobre `httpx` en `TestClient`.

## Licencia
MIT — ver [`LICENSE`](LICENSE). © 2026 Javier Ramírez González.
