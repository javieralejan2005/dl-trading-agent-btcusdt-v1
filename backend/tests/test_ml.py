"""Paquete ml/: triple barrera, walk-forward con embargo, features sin fuga y calibración."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.datos import fixture  # noqa: E402
from app.features import NOMBRES, matriz  # noqa: E402
from app.mexc import Vela  # noqa: E402
from ml.etiquetas import triple_barrera  # noqa: E402
from ml.modelos import ajustar_calibrador  # noqa: E402
from ml.validacion import walk_forward  # noqa: E402

H = 14_400_000


def v(i: int, o: float, h: float, l: float, c: float) -> Vela:
    return Vela(i * H, o, h, l, c, 1.0, (i + 1) * H)


def test_triple_barrera_tp_sl_prioridad_y_vertical() -> None:
    atr = np.full(8, 1.0)
    # t=0 cierre 100: SL 98, TP 103 (2 y 3 ATR)
    tp = [
        v(0, 100, 100, 100, 100),
        v(1, 100, 101, 99, 100),
        v(2, 100, 103.5, 99.5, 103),
        *[v(i, 100, 100, 100, 100) for i in range(3, 8)],
    ]
    y, d = triple_barrera(tp, atr, 2, 3, 3)
    assert y[0] == 1 and d[0] == 2
    ambos = [
        v(0, 100, 100, 100, 100),
        v(1, 100, 104, 97, 100),
        *[v(i, 100, 100, 100, 100) for i in range(2, 8)],
    ]
    assert triple_barrera(ambos, atr, 2, 3, 3)[0][0] == 0  # misma vela → SL (conservador, igual que el motor)
    plano = [v(i, 100, 100.5, 99.5, 100) for i in range(8)]
    y, d = triple_barrera(plano, atr, 2, 3, 3)
    assert y[0] == 0 and d[0] == 3  # barrera vertical
    assert np.isnan(y[-3:]).all()  # sin futuro suficiente → sin etiqueta


def test_walk_forward_con_embargo_sin_solape() -> None:
    idx = np.arange(300, 10_000)
    for p in walk_forward(idx, 5, 20, 0.2):
        assert p.entrenamiento.max() + 20 < p.calibracion.min()
        assert p.calibracion.max() + 20 < p.prueba.min()
        assert len(np.intersect1d(p.entrenamiento, p.prueba)) == 0
    pruebas = np.concatenate([p.prueba for p in walk_forward(idx, 5, 20, 0.2)])
    assert np.all(np.diff(pruebas) > 0)  # tramos de prueba consecutivos, nunca mezclados


VELAS = fixture("4h")[:1500]


def test_features_sin_fuga_de_datos_futuros() -> None:
    X = matriz(VELAS)
    t = 1000
    futuro = [
        Vela(x.open_time, x.open * 2, x.high * 3, x.low * 0.5, x.close * 0.3, x.volume * 50, x.close_time)
        for x in VELAS[t + 1 :]
    ]
    X2 = matriz([*VELAS[: t + 1], *futuro])
    np.testing.assert_array_equal(X[: t + 1], X2[: t + 1])


def test_features_ventana_de_la_app_igual_a_la_serie_de_entrenamiento() -> None:
    X = matriz(VELAS)
    t = 1400
    Xv = matriz(VELAS[t - 399 : t + 1])  # la app calcula sobre su ventana fija de 400 velas
    assert Xv.shape[1] == len(NOMBRES)
    assert np.allclose(Xv[-1], X[t], rtol=1e-7, atol=1e-9, equal_nan=True)


def test_calibracion_isotonica_monotona_y_platt_con_pocos_datos() -> None:
    g = np.random.default_rng(0)
    p = g.random(2000)
    y = (g.random(2000) < p * 0.5).astype(float)
    cal = ajustar_calibrador(p, y)
    assert cal.metodo == "isotonica"
    q = cal(np.linspace(0, 1, 50))
    assert np.all(np.diff(q) >= -1e-12)
    assert ajustar_calibrador(p[:500], y[:500]).metodo == "platt"


def test_artefacto_final_declara_si_el_modelo_es_usable() -> None:
    import json

    meta = Path(__file__).resolve().parents[2] / "models" / "final" / "modelo_4h.json"
    if not meta.exists():
        pytest.skip("Ejecuta `make ml` para generar el artefacto")
    d = json.loads(meta.read_text(encoding="utf-8"))
    assert set(d) >= {"modelo", "umbral", "usable", "features", "registro"}
    assert d["usable"] == (d["umbral"] is not None)
