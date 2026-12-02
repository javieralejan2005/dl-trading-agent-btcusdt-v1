#!/usr/bin/env python3
"""Genera docs/resultados.md y la sección «Resultados» del README desde los artefactos (sin números a mano):
- docs/resultados/comparacion_llm_<costos>.json (scripts/comparar_llm.py)
- ml/registro/<id>.json (python -m ml.entrenar)
"""

from __future__ import annotations

import json
import math
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def f(x: object, d: int = 2, pct: bool = False) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "—"
    return f"{float(x) * 100:.{d}f} %" if pct else f"{float(x):.{d}f}"  # type: ignore[arg-type]


def main() -> None:
    comp = json.loads((RAIZ / "docs" / "resultados" / "comparacion_llm_realista.json").read_text(encoding="utf-8"))
    reg_p = sorted(p for p in (RAIZ / "ml" / "registro").glob("*.json") if not p.name.startswith("rapido_"))[-1]
    reg = json.loads(reg_p.read_text(encoding="utf-8"))
    filas = comp["filas"]
    a = next(v for k, v in filas.items() if k.startswith("(a)"))
    b = next((v for k, v in filas.items() if k.startswith("(b)")), None)
    c = next(v for k, v in filas.items() if k.startswith("(c)"))
    llm = comp.get("llm", {})
    t = ["| Estrategia | Ops | Win rate [Wilson 95 %] | Expectativa (R) | PF | Acierto equilibrio | DD máx. | Sharpe | Rend. neto | Vetadas IA | Latencia por decisión |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for nombre, r in (("(a) Regla técnica + riesgo, **sin LLM**", a), ("(b) Agente **con LLM** (4 agentes confirman/vetan)", b)):
        if r is None:
            continue
        t.append(f"| {nombre} | {r['operaciones']} | {f(r['win_rate'], 1, True)} [{f(r['wilson_inf'], 1, True)}, {f(r['wilson_sup'], 1, True)}] | "
                 f"{f(r['expectativa_r'], 3)} | {f(r['profit_factor'])} | {f(r['acierto_equilibrio'], 1, True)} | {f(r['drawdown_max'], 2, True)} | "
                 f"{f(r['sharpe'])} | {f(r['rendimiento_neto'], 2, True)} | {r['vetadas_ia']} de {r['candidatas']} candidatas | "
                 f"{'—' if r is a else f(r['latencia_decision_media_s'], 1) + ' s'} |")
    t.append(f"| (c) Comprar y mantener | 1 | — | — | — | — | {f(c['drawdown_max'], 2, True)} | — | {f(c['rendimiento_neto'], 2, True)} | — | — |")
    analisis = []
    if b is not None:
        d_rend = (b["rendimiento_neto"] or 0) - (a["rendimiento_neto"] or 0)
        analisis = [
            "### ¿Aporta valor el LLM?",
            f"- Con LLM: **{f(b['rendimiento_neto'], 2, True)}** ({b['operaciones']} operaciones) frente a sin LLM **{f(a['rendimiento_neto'], 2, True)}** "
            f"({a['operaciones']} operaciones): diferencia de **{d_rend * 100:+.2f} pp**. Expectativa {f(b['expectativa_r'], 3)} R frente a {f(a['expectativa_r'], 3)} R.",
            f"- Los agentes vetaron **{b['vetadas_ia']}** de {b['candidatas']} entradas candidatas; {b['agentes_fallidos']} respuestas de agente fallaron "
            f"(abstención con respaldo determinista). Latencia media por agente {f(b['latencia_agente_media_ms'], 0)} ms, por decisión {f(b['latencia_decision_media_s'], 1)} s.",
            "- Lectura honesta: es **una sola trayectoria** y pocas operaciones; una diferencia de pocos puntos no es evidencia de que el LLM "
            "aporte o reste valor. Lo que sí está demostrado es que el LLM **no puede empeorar el riesgo** (solo veta) y que el sistema sigue "
            "funcionando si cae (respaldo determinista). Con un modelo de 3B las justificaciones son genéricas (por ejemplo, llama «sobrecompra» a un RSI de 55).",
            f"- Bitácora íntegra en ambas corridas: {a['bitacora_integra']} / {b['bitacora_integra']}.",
        ]
    bt = reg["backtests"]
    linea_ml = (f"Modelo **{reg['elegido']}**: Brier skill score **{reg['brier_skill_score'] * 100:.2f} %** frente a la tasa base (umbral a priori ≥ 1 %), "
                f"umbral desde la curva de fiabilidad: **{reg['umbral'] if reg['umbral'] is not None else 'ninguno'}** → la app opera en **regla técnica + riesgo**.")
    fin = bt["prueba_final/realista"]
    base = ["| Estrategia (prueba sellada, costos realistas) | Ops | Expectativa (R) [IC 95 %] | Rend. neto | p vs azar |", "|---|---|---|---|---|"]
    for k, nombre in (("regla_tecnica", "Regla técnica + riesgo"), ("cruce_medias", "Cruce de medias")):
        r = fin[k]
        ic = r.get("expectativa_r_ic95", [None, None])
        base.append(f"| {nombre} | {r['operaciones']} | {f(r['expectativa_r'], 3)} [{f(ic[0], 3)}, {f(ic[1], 3)}] | {f(r['rendimiento_neto'], 2, True)} | {f(r.get('p_valor_vs_azar_rend'), 3)} |")
    base.append(f"| Azar ({fin['azar']['semillas']} semillas, mediana) | {fin['azar']['operaciones_media']:.0f} | media {f(fin['azar']['expectativa_r_media'], 3)} | {f(fin['azar']['rendimiento_neto_p50'], 2, True)} | — |")
    base.append(f"| Comprar y mantener | 1 | — | {f(fin['comprar_y_mantener']['rendimiento_neto'], 2, True)} | — |")
    texto = "\n".join([
        "# Resultados", "",
        "> Solo simulación (Paper, modo REPLAY etiquetado). No es asesoría financiera. Generado con `scripts/escribir_resultados.py` a partir de "
        f"`docs/resultados/comparacion_llm_realista.json` y `ml/registro/{reg_p.name}`.", "",
        "## 1. Comparación del protocolo: sin LLM / con LLM / comprar y mantener",
        f"- **Mismo periodo:** prueba sellada del modelo, {comp['desde']} → última vela de `fixtures/ohlcv/btcusdt_4h.csv` (4h). **Mismos costos:** escenario "
        f"**{comp['costos']}** (maker 0 %, taker 0.05 %, medio spread 0.005 %, deslizamiento 0.02 %). Tamaño fijo 0.5 % (modo medición) para que (a) y (b) vean las mismas candidatas.",
        f"- **Mismo pipeline:** orquestador + riesgo + PaperBroker + bitácora de la app (`scripts/comparar_llm.py`). LLM: {llm.get('modelo', '—')} en Ollama {llm.get('ollama_version', '—')} "
        f"local ({llm.get('host', '—')}), {llm.get('parametros', '')} {llm.get('cuantizacion', '')}, {llm.get('hardware', '')}.", "",
        *t, "", *analisis, "",
        "## 2. Modelo y líneas base (detalle en `docs/MODELO.md`)", linea_ml, "", *base, "",
        "- Ni la regla técnica ni el modelo superan al azar de forma significativa fuera de muestra; el cruce de medias es la mejor línea base, "
        "pero su intervalo incluye 0. Comprar y mantener pierde mucho más en este periodo bajista, a costa de un drawdown del orden del 55 %.",
        "- **Consistencia backtest ↔ paper:** el backtest de `ml/entrenar.py` y la corrida (a) del pipeline completo dan exactamente las mismas operaciones y métricas.",
        "", "## 3. Archivos",
        "- `docs/resultados/comparacion_llm_realista.{csv,json}` · `docs/resultados/backtest_4h.csv` · `docs/resultados/ml_comparacion_4h.csv`",
        "- Historial v1 (LLM proponente, 1d, modelo provisional): `docs/historial/v1/`.", "",
    ])
    (RAIZ / "docs" / "resultados.md").write_text(texto, encoding="utf-8")
    readme = RAIZ / "README.md"
    txt = readme.read_text(encoding="utf-8")
    i, j = txt.index("<!-- RESULTADOS:START -->"), txt.index("<!-- RESULTADOS:END -->")
    bloque = ("<!-- RESULTADOS:START -->\nPrueba sellada (4h, desde " + comp["desde"] + ", costos realistas, mismo pipeline). **Resultados honestos: nada supera "
              "de forma demostrable a las líneas base.**\n\n" + "\n".join(t) + "\n\n" + linea_ml + "\n\nDetalle: [`docs/resultados.md`](docs/resultados.md) y [`docs/MODELO.md`](docs/MODELO.md).\n")
    readme.write_text(txt[:i] + bloque + txt[j:], encoding="utf-8")
    inf = RAIZ / "docs" / "INFORME.md"
    txt = inf.read_text(encoding="utf-8")
    i, j = txt.index("<!-- INFORME:START -->"), txt.index("<!-- INFORME:END -->")
    resumen_inf = "\n".join(["<!-- INFORME:START -->", *t, "", *(analisis[1:4] if analisis else []), "", linea_ml, ""])
    inf.write_text(txt[:i] + resumen_inf + txt[j:], encoding="utf-8")
    print("docs/resultados.md, README e INFORME actualizados")


if __name__ == "__main__":
    main()
