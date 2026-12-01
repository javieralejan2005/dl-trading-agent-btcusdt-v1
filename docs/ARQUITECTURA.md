# Arquitectura (versión final)

## 1. Capas y flujos REST / WebSocket
```mermaid
flowchart LR
  subgraph NAV["Navegador (FrontEnd · Vue 3 + TS + Pinia)"]
    UI["UI: velas + indicadores, Reflejo,<br/>métricas, bitácora, controles"]
    TR["Tiempo real: WebSocket con reconexión<br/>(1→30 s) + sondeo de respaldo"]
  end
  subgraph SRV["Servidor local 127.0.0.1:8000"]
    GW["Gateway FastAPI (app.main)<br/>X-API-Key · errores uniformes · OpenAPI<br/>bloqueo de rutas/modo real"]
    SV["Servicio / Orquestador<br/>(app.servicio, app.orquestador)"]
    subgraph DOM["Dominio determinista"]
      EST["Estrategia + indicadores<br/>(app.estrategia, app.indicadores)"]
      RK["Riesgo + tamaño<br/>(app.riesgo_final)"]
    end
    subgraph IA["IA (solo vota)"]
      AG["4 agentes + coordinador<br/>(app.agentes)"]
      GL["Gateway LLM (app.llm)<br/>solo loopback"]
    end
    subgraph BRK["Broker (interfaz Broker)"]
      PB["PaperBroker = motor compartido<br/>(app.broker, app.ejecucion.motor)"]
    end
    DB[("SQLite por modo<br/>+ bitácora con hash encadenado")]
    ML["Modelo calibrado (models/final)<br/>solo informativo si no supera líneas base"]
  end
  MEXC[("MEXC · datos públicos<br/>GET /api/v3/klines (REST, sondeo)")]
  FX[("fixtures/ohlcv<br/>(replay sin internet)")]
  OL["Ollama 127.0.0.1:11434<br/>qwen2.5:3b"]
  UI -->|"REST /api/* + X-API-Key"| GW
  TR <-->|"WS /ws (auth en el 1.er mensaje)<br/>eventos: decision, ciclo, estado, vela_en_curso, latido"| GW
  GW --> SV
  SV --> EST & RK & AG & PB & DB & ML
  AG --> GL --> OL
  SV -->|"velas cerradas"| MEXC
  SV -->|"replay"| FX
```
- **El navegador solo habla con `/api` y `/ws`**: nunca con MEXC ni con el broker (`backend/tests/test_capas.py`).
- **No existe adaptador de broker real**: `crear_broker` solo acepta `paper` (`backend/tests/test_broker.py`).
- **Aguas arriba:** el WebSocket público de MEXC transmite en **Protocol Buffers** (doc. vigente, `spot@public.kline.v3.api.pb@…`).
  Se eligió **REST con sondeo** (vela en curso cada 15 s con espera creciente si falla, y ciclo tras cada cierre): menos
  dependencias y suficiente para velas de 4h.

## 2. Flujo de decisión (por cada vela CERRADA, idempotente por `open_time`)
```mermaid
flowchart TD
  A["Vela cerrada t<br/>(validación: activo, temporalidad, orden, huecos, antigüedad)"] --> B["Motor: ejecuta lo pendiente a la apertura de t,<br/>bracket OCO dentro de t (SL > TP), tiempo máximo"]
  B --> C["Lectura en ventana fija de 400 velas contiguas<br/>(SMA, RSI, MACD, ATR, ADX, Bollinger, VWAP)"]
  C -->|"posición abierta y cierre < SMA50"| X["Salida a mercado en t+1"]
  C -->|"sin señal o fuera de régimen"| N["Sin acción"]
  C -->|"régimen + señal de impulso"| D["Riesgo de estado (veto vinculante):<br/>kill switch, pausa, DD máx., pérdida diaria, racha,<br/>posiciones máx., antigüedad"]
  D -->|"veto"| V1["vetada_riesgo"]
  D --> E["SL = cierre − 2 ATR · TP = cierre + 3 ATR (tick)<br/>Tamaño: fijo 0.5 % → Kelly ½ sobre Wilson inf.<br/>topes de exposición, efectivo y monto"]
  E -->|"tamaño 0"| V2["sin_tamano"]
  E --> F["Modelo calibrado: p(TP antes que SL)<br/>(decide solo si es utilizable)"]
  F --> G["4 agentes: técnico · riesgo · analista · sentimiento-proxy<br/>voto confirmar / vetar / abstener (JSON validado)"]
  G --> H["Coordinador determinista: S = Σ w·c·s / Σ w<br/>veto fuerte · todos abstienen → respaldo determinista"]
  H -->|"vetar"| V3["vetada_ia"]
  H --> I["Validación de la orden en el motor:<br/>símbolo, lado (solo LARGO), paso, tick, SL/TP, RR neto ≥ 1"]
  I -->|"inválida"| V4["rechazada_orden"]
  I --> J["Orden Paper pendiente → apertura de t+1"]
  J --> K[("Bitácora: decision + orden<br/>(hash encadenado) · estado persistido")]
  V1 & V2 & V3 & V4 & N & X --> K
  K --> L["WS → UI (Reflejo)"]
```

## 3. Módulos (backend/app)
| Capa | Módulo | Responsabilidad |
|---|---|---|
| Gateway | `main.py`, `esquemas.py`, `seguridad.py` | REST + WS, auth, errores uniformes, bloqueo de rutas reales, OpenAPI |
| Servicio | `servicio.py`, `orquestador.py`, `almacen.py`, `bitacora.py` | modos, scheduler, ciclo, persistencia, trazabilidad |
| Dominio | `estrategia.py`, `indicadores.py`, `features.py`, `riesgo_final.py`, `metricas.py` | reglas, indicadores, riesgo, tamaño, métricas |
| IA | `agentes.py`, `llm.py`, `seguridad_prompt.py` + `prompts/` | votos validados, coordinador, prompts versionados, filtro de inyección |
| Broker | `broker.py`, `ejecucion/{tipos,motor,bucle}.py` | interfaz `Broker`, `PaperBroker`, motor compartido con el backtest |
| Datos | `mexc.py`, `datos.py` + `fixtures/ohlcv/` | REST público de MEXC (≤ 500 velas, paginado hacia atrás), fixtures |

## 4. Rutas del gateway
| Método | Ruta | Auth | Descripción |
|---|---|---|---|
| GET | `/api/salud` | — | Vida y modo (`PAPER`) |
| GET | `/api/estado` | X-API-Key | Estado del agente, cartera, posición/bracket, riesgo, costos, modelo, agentes, fuente |
| GET | `/api/velas?limite=` | X-API-Key | Velas cerradas + SMA20/50, Bollinger, VWAP20, RSI14, MACD; vela en curso etiquetada |
| GET | `/api/decisiones?limite=&solo_candidatas=` | X-API-Key | Decisiones por vela |
| GET | `/api/decisiones/{open_time}` | X-API-Key | Traza completa («Reflejo») |
| GET | `/api/operaciones` | X-API-Key | Operaciones cerradas (PnL neto, R) |
| GET | `/api/metricas` | X-API-Key | Métricas Paper con costos + backtest/prueba sellada |
| GET | `/api/errores?limite=` | X-API-Key | Errores y eventos |
| GET | `/api/bitacora?desde=&limite=&tipo=` | X-API-Key | Registros de la bitácora |
| GET | `/api/bitacora/verificar` | X-API-Key | Verificación de la cadena de hashes |
| GET | `/api/bitacora/exportar?formato=json\|csv` | X-API-Key | Exportación |
| POST | `/api/ciclo` | X-API-Key | Ciclo manual (en replay avanza una vela) |
| POST | `/api/control` | X-API-Key | `pausar` / `reanudar` / `kill_switch` / `rearmar` (exige `confirmar=true`) |
| POST | `/api/paper/ordenes` | X-API-Key | Entrada Paper manual validada (mismo motor y riesgo) |
| POST | `/api/modo` | X-API-Key | Solo acepta `paper`; cualquier otro → **403** registrado |
| WS | `/ws` | 1.er mensaje `{"tipo":"auth","clave":…}` | Eventos en tiempo real y latidos cada 15 s |
| * | `/real`, `/live`, `/api/v3/order`… | — | **403** `modo_real_bloqueado`, registrado en la bitácora |

OpenAPI completo: `http://127.0.0.1:8000/docs` y `frontend/openapi.json` (los tipos TS se generan con `make openapi`;
una prueba falla si quedan desalineados).

## 5. Persistencia y modos
Un archivo SQLite por modo (`data/agente_<modo>_<tf>.db`); la tabla `meta` impide abrirlo con otro modo. Tablas: `velas`,
`decisiones` (traza JSON por vela), `errores`, `estado` (broker, sesión, pesos), `bitacora` (inmutable: triggers contra
UPDATE/DELETE y hash encadenado). Tras un reinicio se recupera el estado y, si faltan velas, se procesan en orden sin duplicar.
