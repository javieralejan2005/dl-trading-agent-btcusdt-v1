# Estrategia — BTC/USDT, solo long, velas cerradas

> Documento escrito **antes** de implementar el motor (2026-12-01) y sincronizado con `config/estrategia.yaml`,
> `config/risk.yaml` y `config/costos.yaml`. Los parámetros se fijaron **antes de ver resultados fuera de muestra**;
> cualquier cambio posterior se anota en la sección «Historial de cambios» con fecha y motivo.
> Solo simulación (Paper). No es asesoría financiera.

## 1. Tesis y régimen
**Hipótesis (seguimiento de tendencia con entrada por impulso):** en BTC, los tramos con tendencia alcista establecida tienden
a continuar durante varias velas; entrar cuando el impulso se reactiva dentro de esa tendencia ofrece una ganancia esperada
(TP a 3 ATR) mayor que la pérdida esperada (SL a 2 ATR).

**Régimen donde debería funcionar:** tendencia alcista medible:
- `cierre > SMA50` **y** pendiente de la SMA50 positiva (`SMA50_t > SMA50_{t−10}`), **y**
- `ADX14 ≥ 20` (fuerza de tendencia de Wilder).

**Régimen donde NO debería funcionar:** mercados laterales (ADX < 20: el precio cruza las medias sin continuidad y los stops
se activan) y tendencias bajistas (cierre < SMA50 o pendiente negativa). En esos regímenes **no se abren posiciones**. Los
resultados se reportan **por régimen** para comprobar la tesis.

## 2. Entrada (*entry*)
Se evalúa **solo al cierre de una vela cerrada *t*** (la vela en curso nunca se usa). Los indicadores se calculan sobre una
**ventana fija de 400 velas contiguas** que termina en *t* (igual en backtest y paper; las siembras de Wilder/EMA ya no influyen
tras 300 velas). Si la ventana contiene un **hueco** de datos, no se decide (los huecos no se rellenan). Todas las condiciones son medibles:
1. Filtro de régimen (§1) verdadero en *t*.
2. **Señal técnica (impulso):** histograma MACD(12, 26, 9) `> 0` **y** RSI14 de Wilder entre 50 y 70 (impulso sin sobrecompra)
   **y** `cierre > SMA20`.
3. **Confirmación del modelo (si supera a las líneas base, ver `docs/MODELO.md`):** `p(TP antes que SL) > umbral`, con el umbral
   elegido de la curva de fiabilidad. Si el modelo no supera a las líneas base, el pipeline opera en modo **«regla técnica + riesgo»**.
4. **Coordinador de agentes:** puede **vetar** (nunca iniciar) la entrada. Si los agentes no responden → abstención y decisión
   determinista de respaldo.
5. **Riesgo determinista (veto vinculante):** límites de `config/risk.yaml` (§6).
6. Sin posición abierta (posiciones máximas = 1) y sin entrada pendiente.

**Tipo de orden, precio y expiración** (`config/estrategia.yaml: tipo_entrada`):
- **Por defecto: mercado a la apertura de *t+1*** (orden *taker*). En cripto la apertura de *t+1* coincide en la práctica con
  el cierre de *t*, así que el precio de entrada es la apertura de *t+1* más el deslizamiento del escenario de costos.
- **Alternativa: límite *maker*** en `cierre_t − 0.25·ATR14` (zona de retroceso). **Expira** si no se ejecuta durante la vela
  *t+1* (validez de 1 vela) y se cancela y registra. Se ejecuta si `mínimo_{t+1} ≤ límite`, **al precio límite** (supuesto conservador). Participación máxima del 10 % del volumen de la vela; si el tamaño la excede, la ejecución es **parcial**
  y el resto se cancela al expirar.

## 3. Long completo
| Elemento | Definición |
|---|---|
| Señal | §2 (régimen + impulso) |
| Confirmación | modelo calibrado (si aplica) + coordinador de agentes sin veto + riesgo |
| **SL** (bajo el invalidador) | `entrada − 2.0·ATR14_t`. La tesis se invalida si el precio retrocede 2 ATR: es más que el ruido diario típico (~1 ATR) y, si ocurre, el impulso ha fallado. Orden *stop-market* simulada. |
| **TP** | `entrada + 3.0·ATR14_t` (orden límite *maker*) |
| RR bruto | 3 / 2 = **1.5** |
| Tiempo máximo | **H = 20 velas** (en 1d, unas 4 semanas). Al vencer, salida a mercado en la apertura siguiente. |
| Tamaño | §5 (en función de la distancia al stop) |

SL, TP y tamaño se calculan **antes** de enviar la entrada. El motor **rechaza** cualquier entrada sin ellos o con SL/TP
incoherentes (SL ≥ entrada, TP ≤ entrada, RR neto < `rr_neto_min`).

## 4. Salidas y prioridad
Se evalúan en cada vela cerrada mientras haya posición, en este orden de prioridad:
1. **SL**: si `mínimo ≤ SL`. Si la vela abre por debajo del SL (*gap*), se ejecuta a la **apertura** (peor precio).
2. **TP**: si `máximo ≥ TP`. Si SL y TP se tocan en la **misma vela**, se asume **SL** (supuesto conservador: con OHLC no se
   conoce el orden intradía).
3. **Señal contraria**: si al cierre `cierre < SMA50` (el régimen se rompe), se sale a mercado en la apertura de la vela siguiente.
4. **Tiempo máximo**: al cumplirse H velas desde la entrada, se sale a mercado en la apertura siguiente.

SL y TP forman un **OCO** (bracket): al ejecutarse uno, el otro se cancela.

## 5. Tamaño de posición
- **Riesgo por operación** = fracción del patrimonio que se pierde si se toca el SL (incluye costos).
- **Antes de `kelly_min_operaciones` = 30 operaciones cerradas:** riesgo fijo conservador del **0.5 %** del patrimonio.
- **Después:** Kelly fraccional `f = ½ · (W − (1 − W)/R)`, donde `W` es la **cota inferior de Wilson (95 %)** del acierto
  observado y `R` el RR **neto** medio. Se acota a `[0, 2 %]` de riesgo; si `f ≤ 0`, **no se opera** (no hay ventaja demostrada): el agente deja de
  abrir posiciones hasta que un humano lo revise. Para **medir** la ventaja de la señal en la evaluación se usa además el
  modo `modo_tamano: fijo` (riesgo constante), porque acierto y expectativa en R no dependen del tamaño; ambos modos se publican.
- **Cantidad** = `riesgo_USDT / (entrada − SL + costos por unidad)`, redondeada **hacia abajo** al paso de 0.000001 BTC.
- **Topes:** notional ≤ 100 % del patrimonio (sin apalancamiento), ≤ `max_quote_amount` del par (4,000,000 USDT) y ≥ 1 USDT.

## 6. Gestión de riesgo (determinista, `config/risk.yaml`; el LLM no lo lee ni lo modifica)
| Regla | Valor | Efecto |
|---|---|---|
| Pérdida diaria máxima | 5 % | bloquea entradas el resto del día UTC |
| Drawdown máximo | 20 % desde el pico | pausa entradas hasta un rearme humano |
| Posiciones máximas | 1 | — |
| Racha de pérdidas | 4 seguidas | pausa entradas durante 5 velas |
| Antigüedad máxima del dato | 1.5 × duración de la vela | no decide |
| **Kill switch** manual | — | bloquea entradas y cancela entradas pendientes; **no cierra** las posiciones abiertas, que conservan su SL/TP (`kill_switch_cierra_posiciones: false`, configurable). Solo se rearma con una acción humana explícita. |

## 7. Short: por qué la estrategia es solo long
- **MEXC spot no permite vender en corto** (el par BTCUSDT es spot: `isMarginTradingAllowed = false` en `exchangeInfo`).
  Hacer short exigiría futuros o margen, que añaden apalancamiento, financiación y riesgo de liquidación, y están fuera
  del alcance del curso.
- El protocolo prohíbe ventas en corto y apalancamiento (`ventas_en_corto: false`, `apalancamiento: false`).
- El diseño queda preparado: `Lado` (`LARGO`/`CORTO`) y el bracket son simétricos, pero la entrada `CORTO` está
  **deshabilitada** y una prueba verifica que se rechaza (`test_short_bloqueado`).

## 8. Costos (dos escenarios, `config/costos.yaml`)
Fuente: `GET https://api.mexc.com/api/v3/exchangeInfo?symbol=BTCUSDT` (API oficial, consultada el 2026-12-01):
`makerCommission = 0`, `takerCommission = 0.0005`. La página web de comisiones no mostró la tabla sin iniciar sesión;
según la propia MEXC, las tasas «pueden variar con eventos de la plataforma o la región». Mediciones del mismo día:
spread mediano 0.00002 % e impacto de una compra de 50,000 USDT en el libro de 0.0017 %.

| Concepto | Escenario **curso** | Escenario **realista** |
|---|---|---|
| Comisión maker (TP, entrada límite) | 0 % | 0 % (exchangeInfo) |
| Comisión taker (entrada mercado, SL, salidas a mercado) | 0 % | **0.05 %** (exchangeInfo) |
| Medio spread por lado (órdenes a mercado) | 0 % | **0.005 %** (conservador: unas 250 veces el medido) |
| Deslizamiento (órdenes a mercado y stops) | 0 % | **0.02 %** (conservador frente al 0.0017 % medido, para cubrir aperturas volátiles) |

**Acierto de equilibrio:** con ganancia neta `G` en el TP y pérdida neta `L` en el SL (ambas en USDT por unidad, con costos),
`p* = L / (G + L)`. Se publica para cada escenario en `docs/resultados.md` y en la UI.

## 9. Ejecución
- **Un solo motor** (`backend/app/ejecucion/`) para backtest y paper: mismas reglas de ejecución, costos y redondeo.
- Órdenes **bracket/OCO simuladas**, redondeo de cantidad al paso (0.000001 BTC) y de precio al tick (0.01 USDT) según
  `exchangeInfo`; ejecuciones parciales por participación en el volumen; cancelación de entradas vencidas.
- **Horario:** cripto opera **24/7**; las velas diarias cierran a las 00:00 UTC (todas las horas se expresan en UTC).
- **Consistencia backtest ↔ paper:** con las mismas velas, los dos modos producen **las mismas operaciones** (lo verifica una
  prueba). En paper real se mide el **deslizamiento real frente al supuesto** (precio de ejecución frente al cierre de *t*)
  y se publica.

**Medición (2026-12-01):** sobre la prueba sellada (4h, 2025-06-01 → 2026-12-01, costos realistas, riesgo fijo), el backtest
de `ml/entrenar.py` y el pipeline completo de la app (`scripts/comparar_llm.py`: orquestador + PaperBroker + bitácora) producen
**las mismas 54 operaciones, expectativa −0.1326 R y rendimiento −3.57 %**: diferencia 0. En replay el deslizamiento real es,
por construcción, igual al supuesto (se ejecuta a la apertura con el mismo modelo de costos); en paper en vivo cada ejecución
registra `deslizamiento_real` (precio de ejecución frente al cierre de *t*) para compararlo con el supuesto (pendiente de medir
durante varios días).

## 10. Métricas (todas con costos, en ambos escenarios)
Win rate con **IC de Wilson 95 %**, expectativa por operación, profit factor, drawdown máximo, Sharpe (rendimientos diarios,
anualizado √365), RR neto, acierto de equilibrio, número de operaciones y exposición. Aparecen en el backtest, en el paper
y en la UI.

## Historial de cambios
- 2026-12-01: versión inicial (parámetros fijados antes de evaluar fuera de muestra).
- 2026-12-01 (implementación, sin cambiar parámetros de trading): entrada límite al precio límite; ventana fija de 400 velas;
  Kelly ≤ 0 → no operar, más modo de medición con riesgo fijo; huecos → sin decisión.
- 2026-12-01 (temporalidad, decisión f de `PLAN_FINAL.md`): con la regla técnica y riesgo fijo, **1d** da 51 operaciones en
  2020-05 → 2026-11 (solo 11 desde 2025) y **4h** da 300 (69 desde 2025), con Wilson 95 % = [37 %, 48 %]. 1d no permite evaluar
  con rigor: la evaluación principal se hace en **4h** con los MISMOS parámetros (en velas). 1d se sigue reportando.
