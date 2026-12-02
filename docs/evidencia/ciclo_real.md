# Evidencia: ciclo en modo REAL (datos de MEXC en vivo, ejecución PAPER)

- Ejecutado: 2026-12-02T01:00:36+00:00 · resultado: OK — Procesadas 1 vela(s): 2026-12-01T20:00+00:00.
- Vela en curso (solo informativa, NO se usa para decidir): 2026-12-02T00:00+00:00
- La decisión usa la última vela **cerrada**: 2026-12-01T20:00+00:00

```json
{
 "vela": "2026-12-01T20:00+00:00",
 "accion": "sin_senal",
 "motivo": "Régimen no alcista.",
 "velas": {
  "desde": "2026-09-26T08:00+00:00",
  "hasta": "2026-12-01T20:00+00:00",
  "n": 400,
  "regla": "solo velas cerradas; ventana fija contigua",
  "sha256": "1cc2ec8c168d339a66b5b0d4ba4b9e06b12473abaced2c02edbb2d625963621a"
 },
 "lectura": {
  "adx": 15.94875460269338,
  "atr": 1047.8608643405023,
  "bb_inf": 58313.97460716088,
  "bb_sup": 61379.14739283937,
  "cierre": 59699.69,
  "macd_hist": 110.64080690637078,
  "open_time": 1796155200000,
  "regimen_alcista": false,
  "rsi": 47.25704969451637,
  "senal_entrada": false,
  "senal_salida": true,
  "sma_corta": 59846.561000000125,
  "sma_larga": 60051.31780000031,
  "sma_larga_previa": 60244.892600000276,
  "vwap": 59782.79264012505
 },
 "modelo": {
  "nombre": "logistica",
  "p": 0.26865671641791045,
  "umbral": null,
  "usable": false,
  "version": "246bf151fd"
 }
}
```
