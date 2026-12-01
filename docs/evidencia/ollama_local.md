# Evidencia: Ollama realmente local

Generado: 2026-12-01T19:37:08+00:00 con `scripts/demo_ollama_local.py`.

## Dirección de escucha (lsof)
```
COMMAND   PID          USER   FD   TYPE             DEVICE SIZE/OFF NODE NAME
ollama  23711 javierramirez    4u  IPv4 0x43bf21fb7701c73a      0t0  TCP 127.0.0.1:11434 (LISTEN)
```

## Información del modelo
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

## Consulta real
- Latencia: **2626 ms** · intentos: 1 · JSON válido: True
- Datos enviados (estructurados):
```json
{
  "simbolo": "BTCUSDT",
  "fecha_vela": "2025-01-21",
  "cierre": 106143.82,
  "pronostico_rendimiento": 0.0042,
  "umbral": 0.0,
  "senal_modelo": "comprar",
  "distancia_sma20": 0.0763,
  "volatilidad_20": 0.0254,
  "posicion_btc": 0.0,
  "efectivo_usdt": 50000.0
}
```
- Propuesta validada con Pydantic:
```json
{
  "accion": "comprar",
  "simbolo": "BTCUSDT",
  "fecha_vela": "2025-01-21",
  "justificacion": "Se ha recibido la señal de compra del modelo y la volatilidad es baja, permitiendo abrir una posición larga."
}
```

El cliente rechaza cualquier `OLLAMA_HOST` que no sea loopback y los modelos `*-cloud` (pruebas `test_rechaza_hosts_no_locales` y `test_rechaza_modelos_cloud`).
