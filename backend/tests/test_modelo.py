import builtins
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from app import modelo, variables

# Caso conocido: 21 cierres reales de MEXC (2025-01-01 → 2025-01-21), fuera de la muestra de entrenamiento.
CIERRES = [
    94591.79,
    96984.79,
    98174.18,
    98220.51,
    98363.61,
    102235.6,
    96954.6,
    95068.15,
    92552.49,
    94726.1,
    94599.99,
    94545.06,
    94536.1,
    96560.86,
    100497.35,
    99987.29,
    104077.47,
    104556.22,
    101311.29,
    102260.0,
    106143.82,
]
Y_ESPERADO = -0.0030612265697444736


def test_variables_contrato_20_rendimientos() -> None:
    v = variables.calcular(CIERRES)
    assert v.rendimientos.shape == (20,)
    assert v.rendimientos[0] == pytest.approx(CIERRES[1] / CIERRES[0] - 1)  # más antiguo primero
    assert v.rendimientos[-1] == pytest.approx(CIERRES[-1] / CIERRES[-2] - 1)
    assert v.distancia_sma20 == pytest.approx(CIERRES[-1] / np.mean(CIERRES[-20:]) - 1)
    assert v.volatilidad_20 == pytest.approx(np.std(v.rendimientos, ddof=1))  # muestral, sin anualizar


def test_variables_usa_solo_historia_hasta_t() -> None:
    # añadir un cierre futuro no cambia las variables calculadas en t
    v_t = variables.calcular(CIERRES)
    v_t1 = variables.calcular([*CIERRES, 1.0])
    assert not np.allclose(v_t.rendimientos, v_t1.rendimientos)
    assert np.allclose(variables.calcular(CIERRES).rendimientos, v_t.rendimientos)


def test_historia_insuficiente_no_rellena() -> None:
    with pytest.raises(variables.ErrorVariables, match="Historia insuficiente"):
        variables.calcular(CIERRES[:20])


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), -1.0])
def test_rechaza_no_finitos(malo: float) -> None:
    with pytest.raises(variables.ErrorVariables):
        variables.calcular([*CIERRES[:-1], malo])


def test_validar_forma() -> None:
    with pytest.raises(variables.ErrorVariables, match="Forma"):
        variables.validar(np.zeros(19))


def test_pronostico_reproducible_caso_conocido() -> None:
    p = modelo.cargar()
    assert p.provisional is True
    x = variables.calcular(CIERRES).rendimientos
    y1, y2 = p.predecir(x), p.predecir(x.copy())
    assert y1 == y2 == pytest.approx(Y_ESPERADO, abs=1e-12)
    assert modelo.senal(y1, p.delta) == "efectivo"
    assert modelo.senal(0.01, p.delta) == "comprar"


def test_provisional_no_importa_tensorflow(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def vigilado(name: str, *a: object, **k: object) -> object:
        if name.split(".")[0] in {"tensorflow", "keras"}:
            raise AssertionError("No debe cargarse TensorFlow")
        return real_import(name, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", vigilado)
    modelo.cargar()
    assert "tensorflow" not in sys.modules


def test_artefacto_corrupto_da_mensaje_util(tmp_path: Path) -> None:
    (tmp_path / "provisional").mkdir()
    (tmp_path / "provisional" / "modelo_provisional.json").write_text(json.dumps({"ventana": 20}))
    with pytest.raises(modelo.ErrorModelo, match="incompleto"):
        modelo.cargar(tmp_path)


def test_sin_artefactos_dice_como_resolver(tmp_path: Path) -> None:
    with pytest.raises(modelo.ErrorModelo, match="crear_modelo_provisional"):
        modelo.cargar(tmp_path)


def test_regla_real_incompleta(tmp_path: Path) -> None:
    (tmp_path / "regla_seleccionada_A3.json").write_text("{}")
    with pytest.raises(modelo.ErrorModelo, match="delta"):
        modelo.cargar(tmp_path)
