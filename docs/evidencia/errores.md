# Evidencia: los 9 escenarios de error

Generado 2026-12-01T20:02:33+00:00 con `scripts/demo_errors.py` (esperas reales entre reintentos). Prueba automatizada: `backend/tests/test_nueve_escenarios.py`.

En todos los casos se verifica: mensaje útil, evento registrado y **ninguna operación indebida**.

## 1. API de MEXC sin respuesta o con 429 — ✅ OK (18.05 s)
- **Mensaje:** 429 transitorio: recuperado tras esperas [1.0, 2.0] s. Sin respuesta: «MEXC no respondió a tiempo (timeout). Se agotaron 4 reintentos (esperas [1.0, 2.0, 4.0, 8.0]). Se pausan nuevas decisiones; revisa tu conexión o el estado de MEXC y reanuda desde la UI. Nuevas decisiones PAUSADAS; reanuda desde la UI cuando se resuelva.»
- **Evento registrado:** api_no_disponible
- **Operaciones:** órdenes/decisiones (0, 0); estado=pausado

## 2. Dato atrasado — ✅ OK (0.04 s)
- **Mensaje:** La última vela cerrada (2025-02-28) tiene 40.0 h de antigüedad (máximo 36 h). No se decide con datos atrasados; revisa la fuente de datos.
- **Evento registrado:** dato_atrasado
- **Operaciones:** órdenes/decisiones (0, 0)

## 3. Ollama detenido — ✅ OK (7.08 s)
- **Mensaje:** Ollama no está disponible en http://127.0.0.1:9 (ConnectError). Inícialo con 'ollama serve'. (tras 3 reintentos: [1.0, 2.0, 4.0]) Nuevas decisiones PAUSADAS; reanuda desde la UI cuando se resuelva.
- **Evento registrado:** ollama_no_disponible
- **Operaciones:** órdenes/decisiones (0, 0); estado=pausado

## 4. JSON inválido del LLM — ✅ OK (0.04 s)
- **Mensaje:** JSON inválido del LLM tras reintentos: se mantiene por seguridad. → decisión final «mantener»
- **Evento registrado:** json_invalido
- **Operaciones:** órdenes 0 (ninguna)

## 5. Clave API incorrecta o ausente — ✅ OK (0.06 s)
- **Mensaje:** 401 «Falta la cabecera X-API-Key. Inicia sesión en la UI con la clave del servidor.» / 403 «Clave incorrecta. Verifica la clave e inténtalo de nuevo.»
- **Evento registrado:** auth_ausente, auth_incorrecta
- **Operaciones:** decisiones tras los intentos: 0 (el ciclo no se ejecutó)

## 6. Saldo insuficiente — ✅ OK (0.02 s)
- **Mensaje:** Riesgo: «El LLM propuso comprar pero la señal del modelo no es de compra (ŷ ≤ δ).». Ejecución: «Saldo insuficiente al ejecutar: 0.50 USDT no cubren el mínimo (1e-06 BTC / 1 USDT).»
- **Evento registrado:** saldo_insuficiente
- **Operaciones:** cartera (0.5, 0.0) sin cambios; órdenes ejecutadas 0

## 7. Evento duplicado — ✅ OK (0.01 s)
- **Mensaje:** La vela 2024-12-31 ya fue procesada; no se duplica.
- **Evento registrado:** evento_duplicado
- **Operaciones:** órdenes/decisiones (0, 1) → (0, 1)

## 8. Reinicio del backend — ✅ OK (0.04 s)
- **Mensaje:** Tras reiniciar: «La vela 2025-01-05 ya fue procesada; no se duplica.»
- **Evento registrado:** evento_duplicado
- **Operaciones:** cartera/órdenes/decisiones antes ((0.009499270003288984, 0.528587), (1, 6)) = después ((0.009499270003288984, 0.528587), (1, 6))

## 9. Botón Detener — ✅ OK (0.04 s)
- **Mensaje:** Sin confirmar: 400 «Confirma la acción 'detener' (confirmar=true).». Confirmado: «Agente detenido. 1 orden(es) pendiente(s) cancelada(s). La posición se mantiene (stop_policy=hold).» · siguiente ciclo: «Agente detenido: se liquidaron pendientes y se valoró la cartera, sin nuevas decisiones.»
- **Evento registrado:** estado_agente.estado=detenido · motivo «Detenido por el usuario (stop_policy=hold)»
- **Operaciones:** decisiones 3 → 3; órdenes pendientes 0
