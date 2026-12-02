# Evidencia: Ollama realmente local (sin inferencia en la nube)

Generado: 2026-12-02T00:57:00+00:00 con `scripts/demo_ollama_local.py`.

## Dirección de escucha (lsof)
```
COMMAND   PID          USER   FD   TYPE             DEVICE SIZE/OFF NODE NAME
ollama  23711 javierramirez    4u  IPv4 0x43bf21fb7701c73a      0t0  TCP 127.0.0.1:11434 (LISTEN)
```

## Modelo y hardware
```json
{
  "host": "http://127.0.0.1:11434",
  "inferencia_local": true,
  "modelo": "qwen2.5:3b",
  "ollama_version": "0.40.16",
  "parametros": "3.1B",
  "cuantizacion": "Q4_K_M",
  "hardware": "Apple M1 (arm64) · Darwin 27.2.0 · 8 GB RAM"
}
```

## Consulta real: 4 agentes sobre la vela 2026-10-22T00:00+00:00 (señal de entrada)
Temperatura 0 y semilla 42; salida JSON validada con Pydantic (`{voto, confianza, razon, evidencia[]}`).

| Agente | Voto | Confianza | JSON válido | Latencia ms | Razón |
|---|---|---|---|---|---|
| tecnico | confirmar | 0.85 | True | 18570 | Los indicadores indican una posible continuación alcista. El RSI está por encima de 50, el |
| riesgo | abstener | 0.60 | True | 22576 | La evidencia proporcionada no incluye información suficiente sobre el acierto histórico de |
| analista | vetar | 0.85 | True | 17412 | El modelo no es utilizable y la probabilidad calibrada no está disponible. El régimen alci |
| sentimiento | abstener | 0.60 | True | 21559 | El proxy de precio/volumen muestra señales mixtas y no hay noticias externas. La confianza |

Coordinador: S = Σ peso·confianza·voto / Σ pesos = +0.000; veto fuerte de analista (confianza ≥ 0.85); veredicto vetar. p_final = p_base·(1 + 0.5·S) = None.

El cliente rechaza cualquier `OLLAMA_HOST` que no sea loopback y los modelos `*-cloud` (pruebas `test_rechaza_hosts_no_locales` y `test_rechaza_modelos_cloud`).
