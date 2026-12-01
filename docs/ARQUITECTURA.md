# Arquitectura v1

```mermaid
flowchart TB
  subgraph Navegador
    UI["Vue 3 + TS + Vite + Pinia<br/>clave API solo en memoria"]
  end
  subgraph Servidor["Servidor local (FastAPI, 127.0.0.1:8000)"]
    AUTH["X-API-Key<br/>hmac.compare_digest · 401/403 registrados"]
    SCH["Scheduler diario<br/>00:00 UTC + margen"]
    AG["Agente: ciclo de 7 pasos"]
    MD["Variables (20 rendimientos)<br/>+ modelo de models/"]
    GW["Gateway LLM<br/>JSON validado (Pydantic)"]
    RK["Riesgo determinista<br/>config/risk.yaml"]
    PP["Motor Paper<br/>apertura t+1"]
    DB[("SQLite<br/>real: data/agent.db<br/>replay: data/replay.db")]
  end
  MEXC[("MEXC API pública<br/>GET /api/v3/klines")]
  OL["Ollama 127.0.0.1:11434<br/>qwen2.5:3b"]
  UI <-->|"/api/* + X-API-Key"| AUTH --> AG
  SCH --> AG
  AG -->|"1. velas cerradas"| MEXC
  AG -->|"2. pronóstico"| MD
  AG -->|"3-4. propuesta"| GW --> OL
  AG -->|"5. decisión final"| RK
  AG -->|"6. orden Paper"| PP --> DB
  AG <--> DB
```

## Ciclo (siete pasos) — `backend/app/agente.py`
1. **Velas cerradas y validación** (`app/mexc.py`): solo `BTCUSDT` `1d`; se descarta la vela abierta
   (`close_time > ahora`); orden creciente sin huecos; antigüedad ≤ `antiguedad_max_dato_horas`.
2. **Variables y pronóstico** (`app/variables.py`, `app/modelo.py`): 20 rendimientos (antiguo → reciente);
   `ŷ = P_{t+1}/P_t − 1`; señal `comprar` si `ŷ > δ`, si no `efectivo`.
3. **Propuesta del LLM** (`app/llm.py`): Ollama local recibe un objeto JSON solo con números/fechas generados
   por el backend; el mensaje de sistema declara que son datos, no instrucciones.
4. **JSON validado**: `{accion, simbolo, fecha_vela, justificacion}` con Pydantic (`extra="forbid"`), lista
   blanca de acciones y símbolo, `fecha_vela` igual a la consultada; 2 reintentos y luego `mantener` seguro.
5. **Riesgo determinista** (`app/riesgo.py`): sin cortos ni apalancamiento, el LLM no puede comprar contra la
   señal del modelo, exposición máxima, pérdida diaria máxima (bloquea compras), saldo/tamaño mínimo.
6. **Ejecución Paper** (`app/paper.py`): la decisión y su orden pendiente se guardan en UNA transacción con
   clave única por `open_time`; la orden se ejecuta al precio de **apertura de t+1** cuando esa vela ya cerró.
7. **UI**: `GET /api/estado|decisiones|errores|patrimonio|velas|ordenes`.

Si el agente está **pausado/detenido**, el ciclo sigue liquidando pendientes y valorando la cartera, pero no
toma nuevas decisiones. Fallos de infraestructura (MEXC/Ollama tras sus reintentos) pausan automáticamente;
otros fallos pausan al llegar a `fallos_para_pausar` consecutivos. Reanudar es una acción humana.

## Real vs. replay
- `RUN_MODE=real`: datos de MEXC en vivo, scheduler diario, BD `data/agent.db`.
- `RUN_MODE=replay`: velas históricas cerradas (`models/provisional/btcusdt_1d.csv`), reloj simulado
  persistido en la BD (`replay_reloj_ms`), cada `POST /api/ciclo` avanza un día. BD propia (`data/replay.db`);
  la tabla `meta` guarda el modo y abrir un archivo con otro modo es un error. La UI muestra **REPLAY**.

## Tablas SQLite — `backend/app/db.py`
`meta` (modo), `velas`, `decisiones` (propuesta LLM, decisión final, motivo, reglas, latencia, modelo),
`ordenes_paper` (clave única de idempotencia), `costos`, `patrimonio`, `errores`, `cartera`, `estado_agente`.

## Seguridad
- No existe cliente ni ruta de órdenes reales: el cliente MEXC solo admite `GET /api/v3/klines` y no firma
  peticiones (`tests/test_sin_ordenes_reales.py`).
- `AGENT_API_KEY` solo en el servidor (`.env`, ignorado por git). Sin clave configurada la API responde 503.
- Ollama: el cliente rechaza hosts que no sean loopback y modelos `*-cloud`.
- El texto del LLM se muestra en la UI como texto (Vue escapa HTML) y se limpia de caracteres de control.
