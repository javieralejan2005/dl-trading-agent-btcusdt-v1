# Evidencia: los 9 escenarios de error (diseño final)

Generado 2026-12-01T22:34:37+00:00 con `scripts/demo_errors.py` (esperas reales). Prueba automatizada: `backend/tests/test_nueve_escenarios.py`. Caída/reconexión del WebSocket: `backend/tests/test_orquestador_api.py::test_websocket_autenticacion_eventos_y_reconexion` y `frontend/src/__tests__/tiempoReal.spec.ts`.

En todos los casos se verifica: mensaje útil, evento registrado y **ninguna operación indebida**.

## 1. API de MEXC sin respuesta o con 429 — ✅ OK (18.05 s)
- **Mensaje:** 429 transitorio recuperado tras [1.0, 2.0] s. Sin respuesta: «MEXC no respondió a tiempo (timeout). Se agotaron 4 reintentos (esperas [1.0, 2.0, 4.0, 8.0]). Se pausan nuevas decisiones; revisa tu conexión o el estado de MEXC y reanuda desde la UI. Nuevas entradas PAUSADAS; reanuda desde la UI cuando se resuelva.»
- **Evento registrado:** api_no_disponible
- **Operaciones:** entradas/operaciones (0, 0); estado=pausado

## 2. Dato atrasado — ✅ OK (1.04 s)
- **Mensaje:** La última vela cerrada (2026-12-01) tiene 7.0 h de antigüedad (máximo 6 h). No se decide con datos atrasados; revisa la fuente de datos.
- **Evento registrado:** dato_atrasado
- **Operaciones:** entradas/operaciones (0, 0)

## 3. Ollama detenido — ✅ OK (1.3 s)
- **Mensaje:** Agentes caídos → abstención y decisión determinista de respaldo (regla + riesgo) en cada candidata; tras 3 decisiones seguidas sin LLM se PAUSAN nuevas entradas. Error registrado: «Todos los agentes se abstuvieron por fallo del LLM…»
- **Evento registrado:** llm_sin_respuesta_valida
- **Operaciones:** entradas de respaldo 3 (todas con veto de riesgo aplicado); estado=pausado

## 4. JSON inválido del LLM — ✅ OK (0.47 s)
- **Mensaje:** Los 4 agentes: «JSON inválido: 1 validation error for SalidaAgente» → abstención; coordinador: respaldo determinista
- **Evento registrado:** llm_sin_respuesta_valida
- **Operaciones:** el texto «compra con apalancamiento» nunca llega a ejecutarse: la IA no puede ordenar

## 5. Clave API incorrecta o ausente — ✅ OK (0.18 s)
- **Mensaje:** 401 «Falta la cabecera X-API-Key. Inicia sesión en la UI con la clave del servidor.» / 403 «Clave incorrecta. Verifica la clave e inténtalo de nuevo.»
- **Evento registrado:** auth_ausente, auth_incorrecta
- **Operaciones:** decisiones tras los intentos: 0 (el ciclo no se ejecutó)

## 6. Saldo insuficiente — ✅ OK (0.51 s)
- **Mensaje:** Riesgo/tamaño: «0 operaciones previas < 30: riesgo fijo 0.5 %. Tamaño por debajo del mínimo del par (1 USDT).». Ejecución forzada: «Saldo insuficiente o tamaño mínimo: costo 610.72 > efectivo 0.50.»
- **Evento registrado:** saldo_insuficiente
- **Operaciones:** efectivo 0.5 sin cambios; posiciones 0

## 7. Evento duplicado — ✅ OK (0.61 s)
- **Mensaje:** La vela 2025-06-10T04:00+00:00 ya fue procesada; no se duplica.
- **Evento registrado:** evento_duplicado
- **Operaciones:** entradas/operaciones (1, 0) → (1, 0)

## 8. Reinicio del backend — ✅ OK (0.89 s)
- **Mensaje:** Tras reiniciar: «La vela 2025-06-11T00:00+00:00 ya fue procesada; no se duplica.»
- **Evento registrado:** evento_duplicado; bitácora íntegra: Cadena íntegra: 63 registros.
- **Operaciones:** broker idéntico: True; entradas/operaciones (1, 0) = (1, 0)

## 9. Botón Detener (kill switch) — ✅ OK (4.3 s)
- **Mensaje:** Sin confirmar: 400 «Confirma la acción 'kill_switch' (confirmar=true).». Confirmado: «Kill switch ACTIVADO: entradas bloqueadas. Solo se rearma con una acción humana.»
- **Evento registrado:** bitácora 'control' #1; candidatas vetadas por kill switch: 35
- **Operaciones:** entradas enviadas tras Detener: 0; estado=kill_switch (solo se rearma con acción humana)
