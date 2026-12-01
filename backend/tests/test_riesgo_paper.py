from pathlib import Path

import pytest

from app.config import ConfigRiesgo, cargar_riesgo
from app.db import BaseDatos, ErrorBD
from app.mexc import Vela
from app.paper import crear_orden, ejecutar_pendientes, marcar_patrimonio, redondear_abajo
from app.riesgo import Contexto, evaluar

DIA = 86_400_000
CFG = ConfigRiesgo()


def ctx(**kw: object) -> Contexto:
    base: dict[str, object] = dict(
        propuesta="comprar",
        senal_modelo="comprar",
        efectivo=50_000.0,
        btc=0.0,
        precio=100_000.0,
        perdida_dia_pct=0.0,
    )
    base.update(kw)
    return Contexto(**base)  # type: ignore[arg-type]


def vela(i: int, o: float, c: float) -> Vela:
    return Vela(i * DIA, o, max(o, c), min(o, c), c, 1.0, (i + 1) * DIA)


def test_config_versionada_carga_y_valores_acordados() -> None:
    c = cargar_riesgo()
    assert c.capital_inicial == 50_000 and c.costo_por_operacion == 0.0
    assert c.apalancamiento is False and c.ventas_en_corto is False and c.stop_policy in {"hold", "liquidate"}


def test_compra_aprobada_usa_todo_el_efectivo_sin_apalancamiento() -> None:
    d = evaluar(ctx(), CFG)
    assert d.accion == "comprar" and not d.rechazada and d.monto_usdt == 50_000


def test_llm_no_puede_comprar_contra_el_modelo() -> None:
    d = evaluar(ctx(senal_modelo="efectivo"), CFG)
    assert d.accion == "mantener" and d.rechazada and "señal del modelo" in d.motivo


def test_sin_cortos() -> None:
    d = evaluar(ctx(propuesta="vender", btc=0.0), CFG)
    assert d.accion == "mantener" and d.rechazada and "corto" in d.motivo


def test_saldo_insuficiente() -> None:
    d = evaluar(ctx(efectivo=0.5), CFG)
    assert d.accion == "mantener" and d.rechazada and "Saldo insuficiente" in d.motivo


def test_perdida_diaria_bloquea_compras_pero_no_ventas() -> None:
    assert evaluar(ctx(perdida_dia_pct=-5.0), CFG).rechazada
    assert evaluar(ctx(propuesta="vender", btc=0.5, perdida_dia_pct=-9), CFG).accion == "vender"


def test_limite_de_exposicion() -> None:
    cfg = ConfigRiesgo(max_exposicion_pct=50)
    d = evaluar(ctx(), cfg)
    assert d.monto_usdt == pytest.approx(25_000)
    d2 = evaluar(ctx(efectivo=25_000, btc=0.25), cfg)
    assert d2.accion == "mantener" and "máximo de exposición" in d2.motivo


def test_accion_fuera_de_lista_blanca() -> None:
    assert evaluar(ctx(propuesta="apalancar"), CFG).rechazada


def test_redondeo_a_la_precision_del_par() -> None:
    assert redondear_abajo(0.12345678, 6) == 0.123456


def db_mem() -> BaseDatos:
    return BaseDatos(":memory:", "replay", 50_000)


def test_ejecucion_en_apertura_t_mas_1_con_costo_y_deslizamiento() -> None:
    cfg = ConfigRiesgo(costo_por_operacion=0.001, deslizamiento_supuesto_pct=0.1)
    db = db_mem()
    with db.tx() as con:
        assert crear_orden(con, "dec:0", "comprar", 1 * DIA, 0, 50_000)
    assert ejecutar_pendientes(db, vela(0, 1.0, 1.0), cfg) == []  # aún no es su turno
    r = ejecutar_pendientes(db, vela(1, 100_000, 101_000), cfg)
    assert r[0]["estado"] == "ejecutada" and r[0]["precio"] == pytest.approx(100_100)  # apertura + 0.1 %
    efectivo, btc = db.cartera()
    assert btc == redondear_abajo(50_000 / (100_100 * 1.001), 6)
    assert efectivo >= 0 and efectivo == pytest.approx(50_000 - btc * 100_100 * 1.001)
    costos = db.q("SELECT concepto, monto_usdt FROM costos")
    assert {c["concepto"] for c in costos} == {"comision", "deslizamiento"}
    assert marcar_patrimonio(db, vela(1, 100_000, 101_000)) == pytest.approx(efectivo + btc * 101_000)


def test_orden_duplicada_no_se_crea_dos_veces() -> None:
    db = db_mem()
    with db.tx() as con:
        assert crear_orden(con, "dec:0", "comprar", DIA, 0, 1000)
        assert not crear_orden(con, "dec:0", "comprar", DIA, 0, 1000)
    assert len(db.q("SELECT * FROM ordenes_paper")) == 1


def test_saldo_insuficiente_al_ejecutar_se_rechaza_y_registra() -> None:
    db = BaseDatos(":memory:", "replay", 0.5)
    with db.tx() as con:
        crear_orden(con, "dec:0", "comprar", DIA, 0, 0.5)
    r = ejecutar_pendientes(db, vela(1, 100_000, 100_000), CFG)
    assert r[0]["estado"] == "rechazada"
    assert db.cartera() == (0.5, 0.0)
    assert db.q("SELECT codigo FROM errores")[0]["codigo"] == "saldo_insuficiente"


def test_venta_cierra_toda_la_posicion() -> None:
    db = db_mem()
    with db.tx() as con:
        crear_orden(con, "a", "comprar", DIA, 0, 50_000)
        crear_orden(con, "b", "vender", 2 * DIA, 1, None)
    ejecutar_pendientes(db, vela(1, 100_000, 100_000), CFG)
    ejecutar_pendientes(db, vela(2, 110_000, 110_000), CFG)
    efectivo, btc = db.cartera()
    assert btc == 0 and efectivo == pytest.approx(50_000 + 0.5 * 10_000)


def test_reinicio_recupera_estado_y_modos_no_se_mezclan(tmp_path: Path) -> None:
    ruta = tmp_path / "agente.db"
    db = BaseDatos(ruta, "real", 50_000)
    with db.tx() as con:
        crear_orden(con, "dec:0", "comprar", DIA, 0, 50_000)
    ejecutar_pendientes(db, vela(1, 100_000, 100_000), CFG)
    antes = db.cartera()
    db.close()
    db2 = BaseDatos(ruta, "real", 50_000)  # "reinicio del backend"
    assert db2.cartera() == antes
    assert ejecutar_pendientes(db2, vela(1, 100_000, 100_000), CFG) == []  # no se re-ejecuta
    db2.close()
    with pytest.raises(ErrorBD, match="no se mezclan"):
        BaseDatos(ruta, "replay", 50_000)


def test_comprar_con_posicion_abierta_no_es_rechazo() -> None:
    d = evaluar(ctx(efectivo=0.01, btc=0.5), CFG)
    assert d.accion == "mantener" and not d.rechazada and "posición abierta" in d.motivo
