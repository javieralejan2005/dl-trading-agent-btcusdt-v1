import pytest

from app.broker import Broker, ErrorModoReal, PaperBroker, crear_broker
from app.ejecucion.tipos import ReglasPar, cargar_costos

C = cargar_costos("curso")[1]


@pytest.mark.parametrize("modo", ["real", "live", "mexc", "PAPER ", ""])
def test_cualquier_modo_distinto_de_paper_se_rechaza(modo: str) -> None:
    with pytest.raises(ErrorModoReal, match="solo opera en PAPER"):
        crear_broker(modo, 1000, C, ReglasPar())


def test_paper_broker_cumple_la_interfaz() -> None:
    b: Broker = crear_broker("paper", 1000, C, ReglasPar())
    assert isinstance(b, PaperBroker) and b.modo == "paper"


def test_no_existe_ningun_adaptador_de_broker_real() -> None:
    import app.broker as mod

    clases = [n for n in dir(mod) if n.endswith("Broker")]
    assert sorted(clases) == ["Broker", "PaperBroker"]
