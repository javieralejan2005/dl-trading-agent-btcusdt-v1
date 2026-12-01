# ⚠️ MODELO PROVISIONAL — no es el modelo final del proyecto

Los artefactos reales de los Avances 1–3 **no están en `models/`** (faltan `checkpoints/*.keras`,
`escaladores_avance2_TR.joblib`, `escalador_TR.joblib`, `regresion_lineal.joblib`,
`configuracion_congelada_A2.json`, `regla_seleccionada_A3.json`). Mientras falten, el agente usa:

| Campo | Valor |
|---|---|
| Archivo | `models/provisional/modelo_provisional.json` |
| Tipo | Regresión lineal (mínimos cuadrados, numpy) sobre 20 rendimientos estandarizados |
| Contrato | Igual al del proyecto: 20 rendimientos `r_t = P_t/P_{t-1} − 1` (antiguo → reciente) → `ŷ = P_{t+1}/P_t − 1` |
| Datos | Velas diarias cerradas de MEXC `BTCUSDT` (instantánea `models/provisional/btcusdt_1d.csv`, 2019-04-02 → 2026-11-30) |
| Entrenamiento | 2019-04-02 → 2024-12-31 (n = 2080). MAE 0.0233, RMSE 0.0344 (en entrenamiento) |
| Fuera de muestra | 2025-01-01 en adelante (se usa en la evaluación de la Fase 9) |
| Regla | δ = 0: comprar si ŷ > 0; en otro caso efectivo/cerrar. δ no se optimizó |
| Script | `scripts/crear_modelo_provisional.py` (`--sin-descarga` reutiliza el CSV) |

**Todos los resultados obtenidos con este modelo se etiquetan "PROVISIONAL" y no se presentan como resultado final.**

Notas de datos encontradas al construirlo: antes de 2018-08-23 MEXC cerraba las velas diarias a las 16:00 UTC
y falta la vela del 2019-03-20; por eso la instantánea empieza el 2019-04-02 (el validador de series lo detecta).

## Cómo sustituirlo por el modelo real
1. Copia los artefactos a `models/` según `models/README.md` y escribe `models/MODEL_CARD.md`.
2. `regla_seleccionada_A3.json` debe incluir `"modelo"` (`"lineal"`, `"MLP"` o `"LSTM"`) y `"delta"`.
3. Si es lineal: `pip install -e 'backend[modelo]'` (scikit-learn + joblib, sin TensorFlow).
   Si es una red: además `pip install tensorflow`; se promedian sus 3 semillas.
4. El cargador (`backend/app/modelo.py`) prioriza automáticamente los artefactos reales.
   La ruta de artefactos reales **no se ha probado con los archivos reales** (no estaban disponibles).
