from pathlib import Path

import pytest

from app.agente import FuenteMexc
from app.config import ConfigRiesgo
from app.db import BaseDatos
from app.mexc import ClienteMexc, Vela
from tests.conftest import LLMFalso, Reloj, hacer_agente
from tests.fakes import MexcSimulada, filas_klines

DIA = 86_400_000


def avanzar(reloj: Reloj, velas: list[Vela], i: int) -> None:
    reloj.ms = velas[i].close_time + 300_000


def test_20_ciclos_validos_en_replay_sin_duplicados(velas: list[Vela]) -> None:
    ag, reloj = hacer_agente(velas, LLMFalso())
    for i in range(30, 55):
        avanzar(reloj, velas, i)
        r = ag.ciclo()
        assert r.ok and not r.duplicado, r.mensaje
    dec = ag.db.q("SELECT * FROM decisiones")
    assert len(dec) == 25
    assert len({d["open_time"] for d in dec}) == 25
    assert all(d["provisional"] == 1 for d in dec)
    assert ag.db.q("SELECT COUNT(*) AS n FROM patrimonio")[0]["n"] >= 25


def test_orden_se_ejecuta_a_la_apertura_de_t_mas_1(velas: list[Vela]) -> None:
    ag, reloj = hacer_agente(velas, LLMFalso(modo="seguir"))
    for i in range(30, 60):
        avanzar(reloj, velas, i)
        ag.ciclo()
    for o in ag.db.q("SELECT * FROM ordenes_paper WHERE estado='ejecutada'"):
        assert o["ejecutar_open_time"] == o["origen_open_time"] + DIA
        v = next(v for v in velas if v.open_time == o["ejecutar_open_time"])
        assert o["precio"] == pytest.approx(v.open)
    assert ag.db.q("SELECT COUNT(*) AS n FROM ordenes_paper WHERE estado='ejecutada'")[0]["n"] > 0


def test_evento_duplicado_no_duplica_operaciones(velas: list[Vela]) -> None:
    ag, reloj = hacer_agente(velas, LLMFalso(modo="comprar"), riesgo=ConfigRiesgo())
    for i in range(30, 40):
        avanzar(reloj, velas, i)
        ag.ciclo()
    n_ord = len(ag.db.q("SELECT * FROM ordenes_paper"))
    r = ag.ciclo()  # mismo reloj → misma vela
    assert r.duplicado and "no se duplica" in r.mensaje
    assert len(ag.db.q("SELECT * FROM ordenes_paper")) == n_ord
    assert ag.db.q("SELECT codigo FROM errores WHERE codigo='evento_duplicado'")


def test_ciclo_concurrente_se_ignora(velas: list[Vela]) -> None:
    ag, _ = hacer_agente(velas, LLMFalso())
    ag._lock.acquire()
    try:
        assert ag.ciclo().duplicado
    finally:
        ag._lock.release()


def test_llm_no_salta_el_riesgo(velas: list[Vela]) -> None:
    ag, reloj = hacer_agente(velas, LLMFalso(modo="comprar"))
    for i in range(30, 60):
        avanzar(reloj, velas, i)
        ag.ciclo()
    contra = ag.db.q("SELECT * FROM decisiones WHERE senal_modelo='efectivo' AND propuesta='comprar'")
    assert contra and all(d["decision_final"] == "mantener" and d["rechazada"] == 1 for d in contra)


def test_dato_atrasado_no_decide(velas: list[Vela]) -> None:
    ag, reloj = hacer_agente(velas, LLMFalso())
    reloj.ms = velas[-1].close_time + 40 * 3_600_000
    r = ag.ciclo()
    assert not r.ok and "antigüedad" in r.mensaje
    assert ag.db.q("SELECT * FROM decisiones") == []
    assert ag.db.q("SELECT codigo FROM errores")[0]["codigo"] == "dato_atrasado"


def test_fallos_repetidos_pausan(velas: list[Vela]) -> None:
    ag, reloj = hacer_agente(velas, LLMFalso())
    reloj.ms = velas[-1].close_time + 40 * 3_600_000
    for _ in range(3):
        ag.ciclo()
    assert ag.estado() == "pausado"


def test_api_caida_pausa_nuevas_decisiones() -> None:
    filas = filas_klines(80)
    api = MexcSimulada(filas, fallos=["conexion"] * 5)
    esperas: list[float] = []
    ahora = int(str(filas[-1][6])) + 300_000
    cli = ClienteMexc(transport=api.transporte(), dormir=esperas.append, reloj_ms=lambda: ahora)
    from app import modelo as mod
    from app.agente import Agente
    from app.config import ConfigAgente

    ag = Agente(
        BaseDatos(":memory:", "real", 50_000),
        FuenteMexc(cli),
        mod.cargar(),
        LLMFalso(),
        ConfigAgente(),
        ConfigRiesgo(),
        reloj_ms=lambda: ahora,
    )
    r = ag.ciclo()
    assert not r.ok and "PAUSADAS" in r.mensaje and esperas == [1, 2, 4, 8]
    assert ag.estado() == "pausado"
    assert ag.db.q("SELECT * FROM decisiones") == [] and ag.db.q("SELECT * FROM ordenes_paper") == []
    # se recupera la API y el usuario reanuda
    ag.iniciar()
    assert ag.ciclo().ok


def test_ollama_detenido_pausa_y_no_opera(velas: list[Vela]) -> None:
    llm = LLMFalso(modo="caido")
    ag, _ = hacer_agente(velas, llm)
    r = ag.ciclo()
    assert not r.ok and "ollama serve" in r.mensaje
    assert ag.estado() == "pausado"
    assert ag.db.q("SELECT * FROM decisiones") == [] and ag.db.q("SELECT * FROM ordenes_paper") == []
    llm.modo = "seguir"
    ag.iniciar()
    assert ag.ciclo().ok


def test_json_invalido_mantener_seguro(velas: list[Vela]) -> None:
    ag, _ = hacer_agente(velas, LLMFalso(modo="json_invalido"))
    r = ag.ciclo()
    assert (
        r.ok and r.decision and r.decision["decision_final"] == "mantener" and r.decision["llm_valido"] == 0
    )
    assert ag.db.q("SELECT * FROM ordenes_paper") == []
    assert ag.db.q("SELECT codigo FROM errores")[0]["codigo"] == "json_invalido"


def test_reinicio_recupera_estado_sin_duplicar(tmp_path: Path, velas: list[Vela]) -> None:
    ruta = tmp_path / "replay.db"
    ag, reloj = hacer_agente(velas, LLMFalso(), db=BaseDatos(ruta, "replay", 50_000))
    for i in range(30, 45):
        avanzar(reloj, velas, i)
        ag.ciclo()
    antes = (ag.db.cartera(), ag.db.q("SELECT * FROM ordenes_paper"), ag.db.q("SELECT * FROM decisiones"))
    ag.db.close()
    # "reinicio": nueva instancia, mismo archivo, mismo reloj
    ag2, _ = hacer_agente(velas, LLMFalso(), db=BaseDatos(ruta, "replay", 50_000), reloj=reloj)
    r = ag2.ciclo()
    assert r.duplicado
    assert (
        ag2.db.cartera(),
        ag2.db.q("SELECT * FROM ordenes_paper"),
        ag2.db.q("SELECT * FROM decisiones"),
    ) == antes
    avanzar(reloj, velas, 45)
    assert ag2.ciclo().ok and len(ag2.db.q("SELECT * FROM decisiones")) == 16


@pytest.mark.parametrize("politica", ["hold", "liquidate"])
def test_boton_detener(velas: list[Vela], politica: str) -> None:
    ag, reloj = hacer_agente(velas, LLMFalso(modo="comprar"), riesgo=ConfigRiesgo(stop_policy=politica))  # type: ignore[arg-type]
    # avanzar hasta tener posición abierta
    i = 30
    while ag.db.cartera()[1] == 0 and i < 110:
        avanzar(reloj, velas, i)
        ag.ciclo()
        i += 1
    assert ag.db.cartera()[1] > 0
    msg = ag.detener()
    assert ag.estado() == "detenido" and "detenido" in msg
    n_dec = len(ag.db.q("SELECT * FROM decisiones"))
    avanzar(reloj, velas, i)
    r = ag.ciclo()
    assert r.ok and "sin nuevas decisiones" in r.mensaje
    assert len(ag.db.q("SELECT * FROM decisiones")) == n_dec  # no hay nuevas decisiones
    btc = ag.db.cartera()[1]
    assert (btc == 0) if politica == "liquidate" else (btc > 0)
