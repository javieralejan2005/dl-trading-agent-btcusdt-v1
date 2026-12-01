"""Pipeline completo y reproducible: `python -m ml.entrenar` (o `make ml`).

1. Datos (fixture OHLCV) → features (backend/app/features.py) → etiquetas de triple barrera.
2. Desarrollo = antes de `prueba_final_desde` − embargo; prueba final SELLADA = desde `prueba_final_desde`.
3. Walk-forward con embargo en desarrollo: logística, GBM y LSTM calibrados dentro del pliegue → predicciones fuera de muestra.
4. Elección del modelo (Brier fuera de muestra; desempate por costo) y del umbral desde la curva de fiabilidad.
5. Reentrenamiento con todo el desarrollo → UNA aplicación a la prueba final.
6. Backtests con el MISMO motor que el paper: regla técnica, regla + modelo y líneas base (comprar y mantener, azar con
   muchas semillas, cruce de medias), en los escenarios de costos «curso» y «realista». Bootstrap y permutación.
7. Deriva (PSI) y regla de reentrenamiento. Registro en ml/registro/ y artefacto en models/final/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import yaml
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

from app import indicadores as I  # noqa: E402
from app.datos import fixture  # noqa: E402
from app.ejecucion.bucle import ContextoEntrada, Sesion, VotoDecisor, precalcular_lecturas  # noqa: E402
from app.ejecucion.motor import Motor, estimar_bracket  # noqa: E402
from app.ejecucion.tipos import TipoOrden, cargar_costos  # noqa: E402
from app.estrategia import Lectura, cargar_estrategia  # noqa: E402
from app.features import NOMBRES, matriz  # noqa: E402
from app.metricas import resumir  # noqa: E402
from app.mexc import Vela  # noqa: E402
from app.riesgo_final import cargar_config_riesgo  # noqa: E402
from ml import RAIZ
from ml.etiquetas import triple_barrera
from ml.modelos import ModeloEntrenado, entrenar
from ml.validacion import walk_forward

DOCS = RAIZ / "docs"
FIG = DOCS / "figuras"
MODELOS = ["logistica", "gbm", "lstm"]


def coef_curso() -> tuple[Any, Any, Any, float]:
    m = json.loads((RAIZ / "models" / "provisional" / "modelo_provisional.json").read_text(encoding="utf-8"))
    return np.array(m["media_x"]), np.array(m["desv_x"]), np.array(m["coef"]), float(m["intercepto"])


def ms(fecha: str) -> int:
    return int(datetime.fromisoformat(fecha).replace(tzinfo=UTC).timestamp() * 1000)


def psi(a: np.ndarray, b: np.ndarray, bins: int = 10) -> float:
    cortes = np.quantile(a, np.linspace(0, 1, bins + 1))
    cortes[0], cortes[-1] = -np.inf, np.inf
    pa = np.histogram(a, cortes)[0] / len(a) + 1e-6
    pb = np.histogram(b, cortes)[0] / len(b) + 1e-6
    return float(np.sum((pb - pa) * np.log(pb / pa)))


def fiabilidad(p: np.ndarray, y: np.ndarray, bins: int = 10) -> list[dict[str, float]]:
    cortes = np.linspace(0, 1, bins + 1)
    filas = []
    for a, b in zip(cortes[:-1], cortes[1:], strict=False):
        m = (p >= a) & (p < b if b < 1 else p <= b)
        if m.sum():
            filas.append(
                {
                    "desde": a,
                    "hasta": b,
                    "n": int(m.sum()),
                    "p_media": float(p[m].mean()),
                    "observado": float(y[m].mean()),
                }
            )
    return filas


# ----------------------------------------------------------------------------- backtests con el motor compartido
def correr(
    velas: list[Vela],
    lecturas: dict[int, Lectura | None],
    desde: int,
    hasta: int,
    escenario: str,
    decisor: Any = None,
    regla: Any = None,
) -> dict[str, Any]:
    est = cargar_estrategia(temporalidad=TF)
    rsg = cargar_config_riesgo().model_copy(update={"modo_tamano": "fijo"})
    _, costos = cargar_costos(escenario)
    m = Motor(
        rsg.capital_inicial,
        costos,
        rsg.reglas(),
        participacion_max=est.participacion_max_volumen,
        rr_neto_min=est.rr_neto_min,
    )
    kw: dict[str, Any] = {"lecturas": lecturas, "regla_entrada": regla}
    if decisor:
        kw["decisor"] = decisor
    s = Sesion(m, est, rsg, costos, **kw)
    sub = [v for v in velas if v.open_time < hasta]
    i0 = next(i for i, v in enumerate(sub) if v.open_time >= desde)
    for i in range(i0, len(sub)):
        # las lecturas ya están precalculadas con la misma función leer(): basta con pasar la vela t
        s.paso(
            sub[i : i + 1]
            if sub[i].open_time in lecturas
            else sub[max(0, i + 1 - est.ventana_indicadores) : i + 1]
        )
    res = resumir(m.e.operaciones, [p for _, p in s.curva], rsg.capital_inicial, TF)
    return {
        "resumen": res.a_dict(),
        "r": [o.r_multiple for o in m.e.operaciones],
        "curva": s.curva,
        "operaciones": len(m.e.operaciones),
    }


def comprar_y_mantener(velas: list[Vela], desde: int, hasta: int, escenario: str) -> dict[str, Any]:
    _, c = cargar_costos(escenario)
    capital = cargar_config_riesgo().capital_inicial
    sub = [v for v in velas if desde <= v.open_time < hasta]
    entrada = c.precio_compra_mercado(sub[0].open)
    q = capital / (entrada * (1 + c.taker))
    curva = [(v.open_time, q * v.close) for v in sub]
    final = q * c.precio_venta_mercado(sub[-1].close) * (1 - c.taker)
    curva[-1] = (curva[-1][0], final)
    return {
        "rendimiento_neto": final / capital - 1,
        "drawdown_max": float(
            np.min(np.array([x for _, x in curva]) / np.maximum.accumulate([x for _, x in curva])) - 1
        ),
        "curva": curva,
    }


def bootstrap_media(x: list[float], n: int, rng: np.random.Generator) -> tuple[float, float, float]:
    if not x:
        return (np.nan, np.nan, np.nan)
    a = np.array(x)
    medias = rng.choice(a, (n, len(a)), replace=True).mean(axis=1)
    return float(a.mean()), float(np.quantile(medias, 0.025)), float(np.quantile(medias, 0.975))


TF = "4h"


def main() -> int:
    global TF
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(RAIZ / "ml" / "experimento.yaml"))
    ap.add_argument("--rapido", action="store_true", help="menos semillas/épocas (solo pruebas)")
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text(encoding="utf-8"))
    if a.rapido:
        cfg["semillas_azar"], cfg["bootstrap"], cfg["lstm"]["epocas"] = 50, 500, 3
    TF = cfg["temporalidad"]
    semilla = int(cfg["semilla"])
    rng = np.random.default_rng(semilla)
    t_inicio = time.perf_counter()
    est = cargar_estrategia(temporalidad=TF)
    velas = fixture(TF)
    datos_hash = hashlib.sha256((RAIZ / "fixtures" / "ohlcv" / f"btcusdt_{TF}.csv").read_bytes()).hexdigest()[
        :16
    ]
    h, l, c = (np.array([getattr(v, k) for v in velas]) for k in ("high", "low", "close"))
    atr = I.atr(h, l, c, est.atr_periodo)
    X = matriz(velas, coef_curso())
    y, _ = triple_barrera(velas, atr, est.sl_atr, est.tp_atr, est.horizonte_velas)
    t_ms = np.array([v.open_time for v in velas])
    corte = ms(cfg["prueba_final_desde"])
    emb = int(cfg["embargo_velas"])
    assert emb >= est.horizonte_velas, "embargo < H"  # noqa: S101
    valido = np.all(np.isfinite(X), axis=1) & ~np.isnan(y) & (np.arange(len(velas)) >= est.calentamiento)
    idx = np.arange(len(velas))
    i_corte = int(np.searchsorted(t_ms, corte))
    dev = idx[valido & (idx < i_corte - emb)]  # embargo también antes de la prueba final
    final = idx[valido & (idx >= i_corte)]
    print(
        f"{TF}: {len(velas)} velas · desarrollo {len(dev)} · prueba final {len(final)} (desde {cfg['prueba_final_desde']}) · tasa base {np.nanmean(y[dev]):.3f}"
    )

    # ---------------------------------------------------------------- 3. walk-forward
    pliegues = walk_forward(dev, int(cfg["pliegues"]), emb, float(cfg["fraccion_calibracion"]))
    oos: dict[str, dict[int, float]] = {m: {} for m in MODELOS}
    costo: dict[str, float] = {m: 0.0 for m in MODELOS}
    met_pliegue = []
    for k, pl in enumerate(pliegues):
        for nombre in MODELOS:
            mod = entrenar(nombre, X, y, pl.entrenamiento, pl.calibracion, semilla, cfg["lstm"])
            p = mod.predecir(X, pl.prueba)
            oos[nombre].update(dict(zip(pl.prueba.tolist(), p.tolist(), strict=False)))
            costo[nombre] += mod.segundos
            met_pliegue.append(
                {
                    "pliegue": k + 1,
                    "modelo": nombre,
                    "calibracion": mod.calibrador.metodo,
                    "n_ent": len(pl.entrenamiento),
                    "n_prueba": len(pl.prueba),
                    "brier": brier_score_loss(y[pl.prueba], p),
                    "segundos": mod.segundos,
                }
            )
            print(f"  pliegue {k + 1} {nombre:9s} brier={met_pliegue[-1]['brier']:.4f} ({mod.segundos:.1f}s)")
    idx_oos = np.array(sorted(oos["logistica"]))
    y_oos = y[idx_oos]
    base_rate_brier = brier_score_loss(y_oos, np.full(len(y_oos), y[pliegues[0].entrenamiento].mean()))
    comparacion = []
    for nombre in MODELOS:
        p = np.array([oos[nombre][i] for i in idx_oos])
        comparacion.append(
            {
                "modelo": nombre,
                "brier": brier_score_loss(y_oos, p),
                "logloss": log_loss(y_oos, np.clip(p, 1e-6, 1 - 1e-6)),
                "auc": roc_auc_score(y_oos, p),
                "segundos_totales": costo[nombre],
            }
        )
    comparacion.sort(key=lambda r: (round(r["brier"], 4), r["segundos_totales"]))
    elegido = comparacion[0]["modelo"]
    p_dev = np.array([oos[elegido][i] for i in idx_oos])
    curva_fiab = fiabilidad(p_dev, y_oos)

    # ---------------------------------------------------------------- 4. umbral desde la fiabilidad
    _, c_real = cargar_costos("realista")
    eq = estimar_bracket(100.0, 100 - est.sl_atr, 100 + est.tp_atr, 1.0, c_real, TipoOrden.MERCADO)[
        "acierto_equilibrio"
    ]
    margen = 0.02
    umbral = None
    for thr in np.round(np.arange(0.30, 0.701, 0.025), 3):
        m = p_dev > thr
        if (
            m.sum() >= 50
            and y_oos[m].mean() >= eq + margen
            and all(b["observado"] >= eq for b in curva_fiab if b["desde"] >= thr and b["n"] >= 20)
        ):
            umbral = float(thr)
            break
    bss = 1 - comparacion[0]["brier"] / base_rate_brier  # Brier skill score frente a la tasa base
    supera_brier = bss >= 0.01  # criterio a priori: mejora de al menos 1 %
    print(
        f"elegido={elegido} brier={comparacion[0]['brier']:.4f} vs tasa base {base_rate_brier:.4f} · acierto equilibrio {eq:.3f} · umbral={umbral}"
    )

    # ---------------------------------------------------------------- 5. reentrenar con todo el desarrollo y aplicar UNA vez
    n_cal = int(len(dev) * float(cfg["fraccion_calibracion"]))
    cal_f = dev[-n_cal:]
    ent_f = dev[dev < cal_f[0] - emb]
    mod_final: ModeloEntrenado = entrenar(elegido, X, y, ent_f, cal_f, semilla, cfg["lstm"])
    p_final = mod_final.predecir(X, final)
    pred_final = dict(zip(final.tolist(), p_final.tolist(), strict=False))
    met_final = {
        "brier": brier_score_loss(y[final], p_final),
        "brier_tasa_base": brier_score_loss(y[final], np.full(len(final), y[dev].mean())),
        "auc": roc_auc_score(y[final], p_final),
        "fiabilidad": fiabilidad(p_final, y[final]),
    }

    # ---------------------------------------------------------------- 6. backtests
    lecturas = precalcular_lecturas(velas, est)
    pos = {v.open_time: i for i, v in enumerate(velas)}
    pred_total = {
        **{int(t_ms[i]): p for i, p in oos[elegido].items()},
        **{int(t_ms[i]): p for i, p in pred_final.items()},
    }

    def decisor_modelo(ctx: ContextoEntrada) -> VotoDecisor:
        p = pred_total.get(ctx.lectura.open_time)
        if p is None or umbral is None:
            return VotoDecisor(False, p, {"modo": "sin predicción o sin umbral"})
        return VotoDecisor(p > umbral, p, {"umbral": umbral})

    def cruce_medias(lect: Lectura, previa: Lectura | None) -> bool:
        return previa is not None and lect.sma_corta > lect.sma_larga and previa.sma_corta <= previa.sma_larga

    periodos = {
        "desarrollo_oos": (int(t_ms[idx_oos[0]]), int(t_ms[pliegues[-1].prueba[-1]]) + 1),
        "prueba_final": (corte, int(t_ms[-1]) + 1),
    }
    resultados: dict[str, Any] = {}
    for per, (d, hst) in periodos.items():
        for esc in ("curso", "realista"):
            clave = f"{per}/{esc}"
            r_regla = correr(velas, lecturas, d, hst, esc)
            r_modelo = (
                correr(velas, lecturas, d, hst, esc, decisor=decisor_modelo) if umbral is not None else None
            )
            r_cruce = correr(velas, lecturas, d, hst, esc, regla=cruce_medias)
            bh = comprar_y_mantener(velas, d, hst, esc)
            n_bar = sum(1 for v in velas if d <= v.open_time < hst)
            # probabilidad por vela libre para igualar la frecuencia de la regla técnica (duración media ≈ 12 velas)
            libres = max(n_bar - r_regla["operaciones"] * 12, r_regla["operaciones"], 1)
            tasa = max(r_regla["operaciones"], 1) / libres
            azar = []
            for s_ in range(int(cfg["semillas_azar"])):
                g = np.random.default_rng(semilla + 1000 + s_)
                sorteo = {v.open_time: bool(g.random() < tasa) for v in velas if d <= v.open_time < hst}
                azar.append(
                    correr(
                        velas,
                        lecturas,
                        d,
                        hst,
                        esc,
                        regla=lambda lect, _p, s=sorteo: s.get(lect.open_time, False),
                    )
                )
            rend_azar = np.array([z["resumen"]["rendimiento_neto"] for z in azar])
            exp_azar = np.array(
                [z["resumen"]["expectativa_r"] for z in azar if z["resumen"]["expectativa_r"] is not None]
            )
            ops_azar = np.array([z["operaciones"] for z in azar])
            fila: dict[str, Any] = {
                "regla_tecnica": r_regla["resumen"],
                "regla_mas_modelo": r_modelo["resumen"] if r_modelo else None,
                "cruce_medias": r_cruce["resumen"],
                "comprar_y_mantener": {k: v for k, v in bh.items() if k != "curva"},
                "azar": {
                    "semillas": len(azar),
                    "operaciones_media": float(ops_azar.mean()),
                    "rendimiento_neto_p50": float(np.median(rend_azar)),
                    "rendimiento_neto_p95": float(np.quantile(rend_azar, 0.95)),
                    "expectativa_r_media": float(exp_azar.mean()) if len(exp_azar) else None,
                    "expectativa_r_p95": float(np.quantile(exp_azar, 0.95)) if len(exp_azar) else None,
                },
            }
            for nombre, rr in (
                ("regla_tecnica", r_regla),
                ("regla_mas_modelo", r_modelo),
                ("cruce_medias", r_cruce),
            ):
                if rr is None:
                    continue
                media, lo, hi = bootstrap_media(rr["r"], int(cfg["bootstrap"]), rng)
                rend = rr["resumen"]["rendimiento_neto"]
                exp = rr["resumen"]["expectativa_r"]
                fila[nombre] = {
                    **fila[nombre],
                    "expectativa_r_ic95": [lo, hi],
                    "p_valor_vs_azar_rend": float((np.sum(rend_azar >= rend) + 1) / (len(rend_azar) + 1)),
                    "p_valor_vs_azar_exp": float((np.sum(exp_azar >= exp) + 1) / (len(exp_azar) + 1))
                    if exp is not None
                    else None,
                }
            if r_modelo is not None:
                dif = []
                a_, b_ = np.array(r_modelo["r"]), np.array(r_regla["r"])
                for _ in range(int(cfg["bootstrap"])):
                    if len(a_) and len(b_):
                        dif.append(rng.choice(a_, len(a_)).mean() - rng.choice(b_, len(b_)).mean())
                fila["dif_exp_r_modelo_menos_regla_ic95"] = (
                    [float(np.quantile(dif, 0.025)), float(np.quantile(dif, 0.975))] if dif else None
                )
            resultados[clave] = fila
            print(
                f"  {clave}: regla {fila['regla_tecnica']['operaciones']} ops exp {fila['regla_tecnica']['expectativa_r']}"
                f" · modelo {fila['regla_mas_modelo']['operaciones'] if fila['regla_mas_modelo'] else '—'}"
            )
    _ = pos

    # ---------------------------------------------------------------- tesis por régimen (tasa de TP antes que SL)
    j_reg, j_sen = NOMBRES.index("regimen"), NOMBRES.index("senal")
    por_regimen = []
    for nombre_p, conj in (("desarrollo", dev), ("prueba_final", final)):
        for etiqueta, m in (
            ("régimen alcista", X[conj, j_reg] == 1),
            ("fuera de régimen", X[conj, j_reg] == 0),
            ("régimen + señal de impulso", X[conj, j_sen] == 1),
        ):
            yy = y[conj][m]
            por_regimen.append(
                {
                    "periodo": nombre_p,
                    "grupo": etiqueta,
                    "n": int(len(yy)),
                    "tasa_tp": float(yy.mean()) if len(yy) else None,
                }
            )

    # ---------------------------------------------------------------- 7. deriva
    p_ent = mod_final.predecir(X, ent_f[-2000:])
    trimestres = []
    for q0 in range(0, len(final), 540):  # ~90 días de velas 4h
        sel = final[q0 : q0 + 540]
        if len(sel) > 50:
            trimestres.append(
                {
                    "desde": velas[sel[0]].fecha,
                    "psi_prob": psi(p_ent, mod_final.predecir(X, sel)),
                    "brier": brier_score_loss(y[sel], mod_final.predecir(X, sel)),
                    "brier_tasa_base": brier_score_loss(y[sel], np.full(len(sel), y[dev].mean())),
                }
            )

    # ---------------------------------------------------------------- registro, artefacto e informe
    ident = hashlib.sha256(
        json.dumps({"cfg": cfg, "datos": datos_hash}, sort_keys=True).encode()
    ).hexdigest()[:10]
    registro = {
        "id": ident,
        "fecha": datetime.now(UTC).isoformat(timespec="seconds"),
        "config": cfg,
        "datos_sha256_16": datos_hash,
        "hardware": f"{platform.machine()} {platform.system()} {platform.release()} · Python {platform.python_version()}",
        "features": NOMBRES,
        "n_desarrollo": int(len(dev)),
        "n_prueba_final": int(len(final)),
        "tasa_base_dev": float(np.nanmean(y[dev])),
        "pliegues": met_pliegue,
        "comparacion": comparacion,
        "brier_tasa_base_oos": base_rate_brier,
        "elegido": elegido,
        "supera_tasa_base_brier": bool(supera_brier),
        "brier_skill_score": float(bss),
        "por_regimen": por_regimen,
        "acierto_equilibrio_realista": eq,
        "umbral": umbral,
        "fiabilidad_dev": curva_fiab,
        "prueba_final": met_final,
        "backtests": resultados,
        "deriva": trimestres,
        "segundos": time.perf_counter() - t_inicio,
    }
    (RAIZ / "ml" / "registro" / f"{ident}.json").write_text(
        json.dumps(registro, indent=1, default=float), encoding="utf-8"
    )
    destino = RAIZ / "models" / "final"
    destino.mkdir(parents=True, exist_ok=True)
    if elegido != "lstm":
        joblib.dump(
            {
                "modelo": mod_final,
                "features": NOMBRES,
                "umbral": umbral,
                "temporalidad": TF,
                "registro": ident,
            },
            destino / f"modelo_{TF}.joblib",
        )
    (destino / f"modelo_{TF}.json").write_text(
        json.dumps(
            {
                "registro": ident,
                "modelo": elegido,
                "umbral": umbral,
                "temporalidad": TF,
                "features": NOMBRES,
                "calibracion": mod_final.calibrador.metodo,
                "usable": umbral is not None,
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    from ml.informe import escribir

    escribir(
        registro,
        velas,
        y,
        idx_oos,
        {m: np.array([oos[m][i] for i in idx_oos]) for m in MODELOS},
        final,
        p_final,
    )
    print(f"Registro ml/registro/{ident}.json · {registro['segundos']:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
