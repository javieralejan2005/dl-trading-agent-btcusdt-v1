"""Indicadores contra (1) ejemplos numéricos calculados a mano con las reglas de Wilder y
(2) fixtures de la librería de referencia `ta` (generados con scripts/generar_fixtures_indicadores.py)."""

import json
from pathlib import Path

import numpy as np
import pytest

from app import indicadores as I

REF = json.loads((Path(__file__).parent / "fixtures" / "indicadores_ref.json").read_text(encoding="utf-8"))
O = {k: np.array(v) for k, v in REF["ohlcv"].items()}
CAL = 300  # calentamiento: desde aquí la siembra ya no influye


def ref(k: str) -> np.ndarray:
    return np.array([np.nan if x is None else x for x in REF[k]])


def test_rsi_ejemplo_de_libro_wilder() -> None:
    # 15 cierres (ejemplo clásico de RSI de Wilder). Cambios: +0.06+0.72+0.50+0.27+0.32+0.42+0.24+0.14+0.67 = 3.34;
    # pérdidas: 0.25+0.54+0.19+0.42 = 1.40. Medias de Wilder iniciales = 3.34/14 y 1.40/14 → RS = 2.385714.
    c = [
        44.34,
        44.09,
        44.15,
        43.61,
        44.33,
        44.83,
        45.10,
        45.42,
        45.84,
        46.08,
        45.89,
        46.03,
        45.61,
        46.28,
        46.28,
    ]
    r = I.rsi(c, 14)
    assert np.isnan(r[:14]).all()  # primer valor válido en el índice n
    assert r[14] == pytest.approx(100 - 100 / (1 + (3.34 / 14) / (1.40 / 14)), abs=1e-9)
    assert r[14] == pytest.approx(70.4641, abs=1e-4)
    # siguiente valor con suavizado de Wilder: cierre 46.00 (pérdida 0.28)
    r2 = I.rsi([*c, 46.00], 14)[15]
    ag, ap = (3.34 / 14 * 13 + 0) / 14, (1.40 / 14 * 13 + 0.28) / 14
    assert r2 == pytest.approx(100 - 100 / (1 + ag / ap), abs=1e-9)


def test_rsi_convenciones_sin_perdidas_y_plano() -> None:
    assert I.rsi(np.arange(1.0, 20.0), 14)[-1] == 100.0  # sin pérdidas → 100
    assert I.rsi(np.full(20, 5.0), 14)[-1] == 50.0  # sin cambios → 50 (0/0 definido)


def test_atr_ejemplo_a_mano() -> None:
    # 4 velas, n=3. TR1=max(2,|12-10|,|10-10|)=2 ... semilla = media(TR1..TR3); luego (ATR·2 + TR4)/3
    h, l, c = [11, 12, 13, 15, 14], [9, 10, 11, 12, 10], [10, 11, 12, 14, 11]
    tr = [2, 2, 2, 3, 4]
    a = I.atr(h, l, c, 3)
    assert np.isnan(a[:3]).all()
    assert a[3] == pytest.approx(np.mean(tr[1:4]))
    assert a[4] == pytest.approx((a[3] * 2 + tr[4]) / 3)


def test_sma_bollinger_poblacional_y_vwap_a_mano() -> None:
    assert I.sma([1, 2, 3, 4], 2)[1:].tolist() == [1.5, 2.5, 3.5]
    inf, med, sup = I.bollinger([1.0, 2.0, 3.0], 3, 2)
    assert med[2] == 2 and sup[2] == pytest.approx(2 + 2 * np.std([1, 2, 3]))
    v = I.vwap([3, 6], [1, 2], [2, 4], [1, 3], 2)
    assert v[1] == pytest.approx((2 * 1 + 4 * 3) / 4)
    assert np.isnan(I.vwap([1, 1], [1, 1], [1, 1], [0, 0], 2)[1])  # volumen 0 → NaN, no se inventa


@pytest.mark.parametrize(
    ("nombre", "calc", "desde", "tol"),
    [
        ("rsi14", lambda: I.rsi(O["close"], 14), CAL, 1e-8),
        ("atr14", lambda: I.atr(O["high"], O["low"], O["close"], 14), CAL, 1e-8),
        ("macd", lambda: I.macd(O["close"])[0], CAL, 1e-8),
        ("macd_senal", lambda: I.macd(O["close"])[1], CAL, 1e-8),
        ("macd_hist", lambda: I.macd(O["close"])[2], CAL, 1e-6),
        ("bb_sup", lambda: I.bollinger(O["close"])[2], 19, 1e-10),
        ("bb_inf", lambda: I.bollinger(O["close"])[0], 19, 1e-10),
        ("vwap20", lambda: I.vwap(O["high"], O["low"], O["close"], O["volume"]), 19, 1e-10),
        ("adx14", lambda: I.adx(O["high"], O["low"], O["close"]), 27, 1e-10),
    ],
)
def test_contra_libreria_de_referencia(nombre: str, calc, desde: int, tol: float) -> None:  # type: ignore[no-untyped-def]
    nuestro, esperado = calc()[desde:], ref(nombre)[desde:]
    assert np.allclose(nuestro, esperado, rtol=tol, atol=tol * 10), nombre


def test_primer_indice_valido() -> None:
    c = O["close"]
    assert np.argmax(~np.isnan(I.sma(c, 20))) == 19
    assert np.argmax(~np.isnan(I.rsi(c, 14))) == 14
    assert np.argmax(~np.isnan(I.atr(O["high"], O["low"], c, 14))) == 14
    assert np.argmax(~np.isnan(I.macd(c)[0])) == 25
    assert np.argmax(~np.isnan(I.macd(c)[1])) == 33
    assert np.argmax(~np.isnan(I.adx(O["high"], O["low"], c, 14))) == 27


def test_sin_mirar_al_futuro() -> None:
    """Cambiar datos posteriores a t no cambia ningún indicador en t."""
    h, l, c, v = (O[k].copy() for k in ("high", "low", "close", "volume"))
    t = 350
    base = [
        I.rsi(c)[t],
        I.atr(h, l, c)[t],
        I.macd(c)[2][t],
        I.bollinger(c)[2][t],
        I.vwap(h, l, c, v)[t],
        I.adx(h, l, c)[t],
    ]
    h[t + 1 :] *= 3
    l[t + 1 :] *= 0.2
    c[t + 1 :] *= 1.7
    v[t + 1 :] = 0
    nuevo = [
        I.rsi(c)[t],
        I.atr(h, l, c)[t],
        I.macd(c)[2][t],
        I.bollinger(c)[2][t],
        I.vwap(h, l, c, v)[t],
        I.adx(h, l, c)[t],
    ]
    assert nuevo == base
