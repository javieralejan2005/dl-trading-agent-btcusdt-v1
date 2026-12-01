"""Genera docs/MODELO.md, figuras (fiabilidad) y CSV a partir del registro del experimento. Sin números a mano."""

from __future__ import annotations

import csv
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from ml import RAIZ  # noqa: E402

DOCS = RAIZ / "docs"
FIG = DOCS / "figuras"


def _f(x: Any, d: int = 3, pct: bool = False) -> str:
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return "—"
    return f"{x * 100:.{max(d - 2, 1)}f} %" if pct else f"{x:.{d}f}"


def _fiab(ax: Any, p: np.ndarray, y: np.ndarray, titulo: str, umbral: float | None, eq: float) -> None:
    cortes = np.linspace(0, 1, 11)
    xs, ys, ns = [], [], []
    for a, b in zip(cortes[:-1], cortes[1:], strict=False):
        m = (p >= a) & (p < b)
        if m.sum() >= 10:
            xs.append(p[m].mean())
            ys.append(y[m].mean())
            ns.append(m.sum())
    ax.plot([0, 1], [0, 1], "--", color="#888", lw=1, label="calibración perfecta")
    ax.plot(xs, ys, "o-", color="#0969da", label="observado")
    for x_, y_, n_ in zip(xs, ys, ns, strict=False):
        ax.annotate(str(n_), (x_, y_), fontsize=7, xytext=(3, -9), textcoords="offset points")
    ax.axhline(eq, color="#cf222e", lw=1, label=f"acierto de equilibrio realista ({eq:.2f})")
    if umbral is not None:
        ax.axvline(umbral, color="#1a7f37", lw=1, label=f"umbral elegido ({umbral:.3f})")
    ax.set(
        xlim=(0, 0.8),
        ylim=(0, 0.8),
        xlabel="probabilidad predicha (calibrada)",
        ylabel="frecuencia observada de TP antes que SL",
        title=titulo,
    )
    ax.legend(fontsize=7, loc="upper left")


def escribir(
    reg: dict[str, Any],
    velas: list[Any],
    y: np.ndarray,
    idx_oos: np.ndarray,
    p_oos: dict[str, np.ndarray],
    final: np.ndarray,
    p_final: np.ndarray,
) -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    (DOCS / "resultados").mkdir(parents=True, exist_ok=True)
    tf, eq, umbral, elegido = (
        reg["config"]["temporalidad"],
        reg["acierto_equilibrio_realista"],
        reg["umbral"],
        reg["elegido"],
    )
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.6))
    _fiab(
        axs[0],
        p_oos[elegido],
        y[idx_oos],
        f"Desarrollo (walk-forward, fuera de muestra) — {elegido}",
        umbral,
        eq,
    )
    _fiab(axs[1], p_final, y[final], "Prueba final sellada", umbral, eq)
    fig.tight_layout()
    fig.savefig(FIG / f"fiabilidad_{tf}.png", dpi=120)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(6, 4))
    for m, p in p_oos.items():
        cortes = np.linspace(0, 1, 11)
        xs, ys = [], []
        for a, b in zip(cortes[:-1], cortes[1:], strict=False):
            sel = (p >= a) & (p < b)
            if sel.sum() >= 10:
                xs.append(p[sel].mean())
                ys.append(y[idx_oos][sel].mean())
        ax.plot(xs, ys, "o-", label=m)
    ax.plot([0, 1], [0, 1], "--", color="#888")
    ax.set(
        xlim=(0, 0.8),
        ylim=(0, 0.8),
        xlabel="predicho",
        ylabel="observado",
        title=f"Fiabilidad por modelo (desarrollo, {tf})",
    )
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG / f"fiabilidad_modelos_{tf}.png", dpi=120)
    plt.close(fig)

    with (DOCS / "resultados" / f"ml_comparacion_{tf}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(reg["comparacion"][0]))
        w.writeheader()
        w.writerows(reg["comparacion"])
    filas_bt = []
    for clave, fila in reg["backtests"].items():
        for estrategia in ("regla_tecnica", "regla_mas_modelo", "cruce_medias"):
            r = fila.get(estrategia)
            if r:
                filas_bt.append(
                    {
                        "periodo_escenario": clave,
                        "estrategia": estrategia,
                        **{
                            k: r.get(k)
                            for k in (
                                "operaciones",
                                "win_rate",
                                "wilson_inf",
                                "wilson_sup",
                                "expectativa_r",
                                "expectativa_usdt",
                                "profit_factor",
                                "rr_neto",
                                "acierto_equilibrio",
                                "drawdown_max",
                                "sharpe",
                                "rendimiento_neto",
                                "comisiones_totales",
                                "p_valor_vs_azar_rend",
                                "p_valor_vs_azar_exp",
                            )
                        },
                    }
                )
        filas_bt.append(
            {
                "periodo_escenario": clave,
                "estrategia": "comprar_y_mantener",
                "rendimiento_neto": fila["comprar_y_mantener"]["rendimiento_neto"],
                "drawdown_max": fila["comprar_y_mantener"]["drawdown_max"],
            }
        )
        filas_bt.append(
            {
                "periodo_escenario": clave,
                "estrategia": f"azar ({fila['azar']['semillas']} semillas, mediana)",
                "operaciones": fila["azar"]["operaciones_media"],
                "rendimiento_neto": fila["azar"]["rendimiento_neto_p50"],
                "expectativa_r": fila["azar"]["expectativa_r_media"],
            }
        )
    with (DOCS / "resultados" / f"backtest_{tf}.csv").open("w", newline="", encoding="utf-8") as f:
        campos = sorted(
            {k for r in filas_bt for k in r}, key=lambda k: (k != "periodo_escenario", k != "estrategia", k)
        )
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(filas_bt)

    def tabla_bt(clave: str) -> list[str]:
        fila = reg["backtests"][clave]
        out = [
            "| Estrategia | Ops | Win rate [Wilson 95 %] | Expectativa (R) [IC 95 % bootstrap] | PF | RR neto | Acierto equilibrio | DD máx. | Sharpe | Rend. neto | p vs azar (rend.) |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for nombre, etiqueta in (
            ("regla_tecnica", "Regla técnica + riesgo"),
            ("regla_mas_modelo", f"Regla + modelo ({elegido}, p > {_f(umbral)})"),
            ("cruce_medias", "Cruce de medias (línea base)"),
        ):
            r = fila.get(nombre)
            if not r:
                out.append(f"| {etiqueta} | — | — | — | — | — | — | — | — | — | — |")
                continue
            ic = r.get("expectativa_r_ic95", [None, None])
            out.append(
                f"| {etiqueta} | {r['operaciones']} | {_f(r['win_rate'], pct=True)} [{_f(r['wilson_inf'], pct=True)}, {_f(r['wilson_sup'], pct=True)}] | "
                f"{_f(r['expectativa_r'])} [{_f(ic[0])}, {_f(ic[1])}] | {_f(r['profit_factor'], 2)} | {_f(r['rr_neto'], 2)} | {_f(r['acierto_equilibrio'], pct=True)} | "
                f"{_f(r['drawdown_max'], pct=True)} | {_f(r['sharpe'], 2)} | {_f(r['rendimiento_neto'], pct=True)} | {_f(r.get('p_valor_vs_azar_rend'))} |"
            )
        bh, az = fila["comprar_y_mantener"], fila["azar"]
        out.append(
            f"| Comprar y mantener (línea base) | 1 | — | — | — | — | — | {_f(bh['drawdown_max'], pct=True)} | — | {_f(bh['rendimiento_neto'], pct=True)} | — |"
        )
        out.append(
            f"| Azar ({az['semillas']} semillas; mediana, p95) | {az['operaciones_media']:.0f} | — | media {_f(az['expectativa_r_media'])}, p95 {_f(az['expectativa_r_p95'])} | — | — | — | — | — | "
            f"{_f(az['rendimiento_neto_p50'], pct=True)} (p95 {_f(az['rendimiento_neto_p95'], pct=True)}) | — |"
        )
        if fila.get("dif_exp_r_modelo_menos_regla_ic95"):
            d = fila["dif_exp_r_modelo_menos_regla_ic95"]
            out.append(
                f"\nDiferencia de expectativa (modelo − regla), IC 95 % bootstrap: [{_f(d[0])}, {_f(d[1])}] R."
            )
        return out

    fin_real = reg["backtests"]["prueba_final/realista"]
    modelo_bt = fin_real.get("regla_mas_modelo")
    regla_bt = fin_real["regla_tecnica"]
    supera = (
        modelo_bt is not None
        and modelo_bt["operaciones"] >= 10
        and modelo_bt.get("p_valor_vs_azar_rend", 1) < 0.05
        and modelo_bt["rendimiento_neto"] > fin_real["comprar_y_mantener"]["rendimiento_neto"]
        and (modelo_bt.get("expectativa_r") or -1) > (fin_real["cruce_medias"].get("expectativa_r") or -1)
        and (fin_real.get("dif_exp_r_modelo_menos_regla_ic95") or [-1])[0] > 0
    )
    modo = (
        "regla técnica + riesgo + modelo"
        if supera
        else "regla técnica + riesgo (el modelo NO se usa para decidir)"
    )
    comp = ["| Modelo | Brier (OOS) | Log loss | AUC | Costo (s, 5 pliegues) |", "|---|---|---|---|---|"]
    comp += [
        f"| {r['modelo']}{' **(elegido)**' if r['modelo'] == elegido else ''} | {r['brier']:.4f} | {r['logloss']:.4f} | {r['auc']:.3f} | {r['segundos_totales']:.1f} |"
        for r in reg["comparacion"]
    ]
    deriva = ["| Desde | PSI de la probabilidad | Brier | Brier tasa base |", "|---|---|---|---|"]
    deriva += [
        f"| {d['desde']} | {d['psi_prob']:.3f} | {d['brier']:.4f} | {d['brier_tasa_base']:.4f} |"
        for d in reg["deriva"]
    ]
    pf = reg["prueba_final"]
    texto = f"""# Modelo predictivo — P(TP antes que SL) · {tf}

> Generado por `python -m ml.entrenar` (registro `ml/registro/{reg["id"]}.json`, {
        reg["fecha"]
    }). No editar a mano.
> Hardware: {reg["hardware"]} (CPU; PyTorch determinista). Duración total: {reg["segundos"]:.0f} s.

## 1. Problema y objetivo
Objetivo **alineado con la regla de trading** (`docs/ESTRATEGIA.md`): para cada vela cerrada *t*, ¿se toca el **TP**
(cierre + {
        reg["config"].get("tp_atr", 3)
    }·ATR) **antes** que el **SL** (cierre − 2·ATR) en las siguientes **H = 20 velas**?
Etiquetado de **triple barrera** (`ml/etiquetas.py`): SL tiene prioridad si ambos se tocan en la misma vela; la barrera
vertical cuenta como «no TP». Tasa base en desarrollo: **{
        reg["tasa_base_dev"]:.3f}**. El acierto que hace falta para no
perder con costos realistas es **{
        eq:.3f}**: el modelo solo sirve si encuentra zonas donde la probabilidad calibrada lo supere.
El modelo de rendimiento del curso (20 rendimientos → ŷ) se conserva como feature (`ret_lineal_curso`).

## 2. Datos y features
- Fuente: velas **cerradas** {tf} de BTCUSDT (MEXC, datos públicos), `fixtures/ohlcv/btcusdt_{
        tf
    }.csv` (sha256 {reg["datos_sha256_16"]}…),
  2019-04-02 → 2026-12-01 UTC. Hueco real detectado (2022-01-09) **sin rellenar**: las ventanas que lo contienen no se usan.
- {
        len(reg["features"])
    } features, solo con información pasada (`backend/app/features.py`, las mismas que usa la app):
  {", ".join(f"`{n}`" for n in reg["features"])}.
- Escalado **dentro de cada pliegue** (solo con su entrenamiento); calibración en un tramo posterior separado por embargo.
- Muestras: desarrollo {reg["n_desarrollo"]} · prueba final {reg["n_prueba_final"]}.

## 3. Validación
- **Walk-forward expansivo** de {reg["config"]["pliegues"]} pliegues sobre el desarrollo, con **embargo de {
        reg["config"]["embargo_velas"]
    } velas ≥ H**
  entre entrenamiento → calibración → prueba (purga de etiquetas que se solapan). Nunca se mezcla al azar.
- **Prueba final sellada** desde **{
        reg["config"]["prueba_final_desde"]
    }** (con embargo previo): se usa UNA vez, con el modelo y el umbral
  ya fijados en desarrollo.
- **Contaminación declarada:** al elegir la temporalidad (1d vs 4h, `docs/ESTRATEGIA.md`) se vieron el **número de operaciones y las
  métricas agregadas de la regla técnica sobre toda la historia** (incluido el periodo final). No se ajustó ningún parámetro de
  trading ni del modelo con esa información; los parámetros de la estrategia se fijaron antes.

## 4. Modelos (fuera de muestra en desarrollo)
{chr(10).join(comp)}

Brier de la **tasa base** (predecir siempre la frecuencia del entrenamiento): {
        reg["brier_tasa_base_oos"]:.4f}.
Elegido: **{elegido}** (menor Brier; desempate por costo). *Brier skill score* frente a la tasa base: **{
        reg["brier_skill_score"]:.2%}**
(criterio a priori para considerar que mejora: ≥ 1 %) → **{
        "mejora" if reg["supera_tasa_base_brier"] else "NO mejora de forma relevante"
    }**.
LSTM: {reg["config"]["lstm"]["secuencia"]} velas × {len(reg["features"])} features, {
        reg["config"]["lstm"]["oculto"]
    } unidades, early stopping temporal; no había checkpoints del curso en `models/`.

## 5. Calibración y umbral
Calibración **{
        "isotónica" if reg["n_desarrollo"] > 5000 else "Platt"
    }** dentro del pliegue (regla a priori: isotónica si hay ≥ 1000 muestras de calibración).

![Fiabilidad]({"figuras/fiabilidad_" + tf + ".png"})

**Umbral:** la menor probabilidad de la rejilla 0.30–0.70 tal que (a) la tasa observada de las predicciones por encima
supere el acierto de equilibrio realista ({
        eq:.3f}) + 0.02, (b) todos los tramos de la curva por encima lo superen y (c) haya ≥ 50 casos.
Resultado: **{_f(umbral) if umbral is not None else "ninguno cumple → el modelo no se usa para decidir"}**.

Prueba final: Brier {pf["brier"]:.4f} (tasa base {pf["brier_tasa_base"]:.4f}), AUC {pf["auc"]:.3f}.

## 6. Del modelo al PnL (mismo motor que el paper; métricas con costos)
Riesgo fijo por operación (modo medición, `docs/ESTRATEGIA.md` §5). Líneas base con la MISMA gestión de salida, riesgo y costos.
p vs azar = proporción de las semillas al azar con rendimiento ≥ al de la estrategia (permutación).

### Prueba final sellada — costos realistas
{chr(10).join(tabla_bt("prueba_final/realista"))}

### Prueba final sellada — costos del curso (0 %)
{chr(10).join(tabla_bt("prueba_final/curso"))}

### Desarrollo (predicciones walk-forward) — costos realistas
{chr(10).join(tabla_bt("desarrollo_oos/realista"))}

## 7. Conclusión (honesta)
{
        "El modelo **supera** a las tres líneas base fuera de muestra y la diferencia no se explica por azar."
        if supera
        else "**El modelo NO supera de forma demostrable a las tres líneas base fuera de muestra** (o no hay umbral útil / pocas operaciones / el intervalo de la diferencia incluye 0). Se reporta tal cual: el pipeline queda en modo **«"
        + modo
        + "»**, y el modelo se registra en la bitácora solo como información (no decide). No se siguió ajustando hasta «que salga»."
    }
- Regla técnica en la prueba final (realista): {regla_bt["operaciones"]} operaciones, expectativa {
        _f(regla_bt["expectativa_r"])
    } R, rendimiento {_f(regla_bt["rendimiento_neto"], pct=True)}.

## 8. Tesis por régimen (tasa de «TP antes que SL», sin costos, todas las velas)
{
        chr(10).join(
            ["| Periodo | Grupo | n | Tasa TP primero |", "|---|---|---|---|"]
            + [
                f"| {r['periodo']} | {r['grupo']} | {r['n']} | {_f(r['tasa_tp'], pct=True)} |"
                for r in reg["por_regimen"]
            ]
        )
    }

Si la tesis de tendencia fuera cierta, la tasa en «régimen + señal» debería superar claramente a «fuera de régimen» y acercarse
al acierto de equilibrio ({eq:.1%}). Esta tabla permite comprobarlo con números.

## 9. Monitoreo de deriva y reentrenamiento
{chr(10).join(deriva)}

**Regla de reentrenamiento:** reentrenar (con el mismo pipeline y una nueva prueba sellada) si (a) el PSI de la probabilidad
supera **0.25** en un trimestre, (b) el Brier trimestral es peor que el de la tasa base dos trimestres seguidos, o (c) cada 6 meses.
La app registra la probabilidad de cada decisión en la bitácora para calcular esta deriva en paper.

## 10. Reproducir
```bash
.venv/bin/pip install -e 'backend[ml]'   # scikit-learn, PyTorch, matplotlib
make ml                                   # = .venv/bin/python -m ml.entrenar
```
"""
    (DOCS / "MODELO.md").write_text(texto, encoding="utf-8")
