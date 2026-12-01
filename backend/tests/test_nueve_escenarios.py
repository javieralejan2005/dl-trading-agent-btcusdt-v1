"""Los 9 escenarios de error (mismo código que scripts/demo_errors.py, sin esperas reales)."""

import importlib.util
import sys
from pathlib import Path

import pytest

RUTA = Path(__file__).resolve().parents[2] / "scripts" / "demo_errors.py"
spec = importlib.util.spec_from_file_location("demo_errors", RUTA)
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
sys.modules["demo_errors"] = demo  # necesario para @dataclass
spec.loader.exec_module(demo)


@pytest.fixture(scope="module")
def resultados() -> list:  # type: ignore[type-arg]
    return demo.ejecutar(rapido=True)


def test_son_nueve(resultados: list) -> None:  # type: ignore[type-arg]
    assert [r.n for r in resultados] == list(range(1, 10))


@pytest.mark.parametrize("i", range(9))
def test_escenario(resultados: list, i: int) -> None:  # type: ignore[type-arg]
    r = resultados[i]
    assert r.ok, f"{r.nombre}: {r.mensaje} | {r.evento} | {r.operaciones}"
    assert r.mensaje and r.evento and r.operaciones
