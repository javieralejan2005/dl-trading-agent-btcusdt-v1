"""Motor de ejecución compartido: validación de órdenes, bracket OCO, prioridad de salidas, parciales, expiración."""

import pytest

from app.ejecucion.motor import Motor, estimar_bracket
from app.ejecucion.tipos import (
    Costos,
    ErrorOrden,
    Lado,
    ReglasPar,
    SolicitudEntrada,
    TipoOrden,
    cargar_costos,
)
from app.mexc import Vela

H = 14_400_000
CERO = Costos(maker=0, taker=0, medio_spread=0, deslizamiento=0)
REAL = cargar_costos("realista")[1]


def vela(i: int, o: float, h: float, l: float, c: float, vol: float = 1e6) -> Vela:
    return Vela(i * H, o, h, l, c, vol, (i + 1) * H)


def sol(**kw: object) -> SolicitudEntrada:
    base: dict[str, object] = dict(
        clave="e1",
        lado=Lado.LARGO,
        tipo=TipoOrden.MERCADO,
        cantidad=0.1,
        sl=95.0,
        tp=110.0,
        precio_referencia=100.0,
        origen_open_time=0,
        horizonte_velas=5,
    )
    base.update(kw)
    return SolicitudEntrada(**base)  # type: ignore[arg-type]


def test_costos_realistas_vienen_de_exchangeinfo() -> None:
    assert REAL.maker == 0.0 and REAL.taker == 0.0005
    assert cargar_costos("curso")[1] == CERO


@pytest.mark.parametrize(
    ("kw", "texto"),
    [
        ({"lado": Lado.CORTO}, "Short deshabilitado"),
        ({"sl": 101.0}, "incoherentes"),
        ({"tp": 99.0}, "incoherentes"),
        ({"cantidad": 0.0}, "SL, TP y cantidad"),
        ({"cantidad": 0.1234567}, "múltiplo"),
        ({"sl": 95.001}, "tick"),
        ({"cantidad": 0.000001}, "Monto"),
        ({"tp": 101.0}, "RR neto"),
    ],
)
def test_validacion_de_ordenes(kw: dict[str, object], texto: str) -> None:
    m = Motor(10_000, CERO)
    with pytest.raises(ErrorOrden) as e:
        m.enviar(sol(**kw))
    assert texto in str(e.value)
    assert m.e.pendiente is None


def test_entrada_sin_sl_tp_rechazada() -> None:
    with pytest.raises(ErrorOrden, match="SL, TP"):
        Motor(10_000, CERO).enviar(sol(sl=None, tp=None))  # type: ignore[arg-type]


def test_short_bloqueado_aunque_el_diseno_lo_admita() -> None:
    m = Motor(10_000, CERO)
    with pytest.raises(ErrorOrden, match="Short"):
        m.enviar(sol(lado=Lado.CORTO, sl=105.0, tp=90.0))


def test_duplicado_y_posiciones_max() -> None:
    m = Motor(10_000, CERO)
    m.enviar(sol())
    with pytest.raises(ErrorOrden, match="duplicada|posición"):
        m.enviar(sol())


def test_mercado_en_apertura_siguiente_y_tp_maker() -> None:
    m = Motor(10_000, REAL)
    m.enviar(sol())
    ev = m.procesar_vela(vela(1, 100, 104, 99, 103))
    p = m.e.posicion
    assert ev[0].tipo == "entrada_ejecutada" and p is not None
    assert p.precio_entrada == pytest.approx(
        100 * (1 + 0.00005 + 0.0002)
    )  # apertura + medio spread + deslizamiento
    assert p.comision_entrada == pytest.approx(p.precio_entrada * 0.1 * 0.0005)
    ev = m.procesar_vela(vela(2, 103, 111, 102, 108))
    op = m.e.operaciones[0]
    assert op.motivo_salida == "tp" and op.precio_salida == 110.0  # límite maker, sin spread ni comisión
    assert op.pnl_neto == pytest.approx((110 - p.precio_entrada) * 0.1 - p.comision_entrada)


def test_sl_tiene_prioridad_si_ambos_se_tocan_en_la_misma_vela() -> None:
    m = Motor(10_000, CERO)
    m.enviar(sol())
    m.procesar_vela(vela(1, 100, 101, 99, 100))
    m.procesar_vela(vela(2, 100, 115, 90, 100))
    assert m.e.operaciones[0].motivo_salida == "sl" and m.e.operaciones[0].precio_salida == 95.0


def test_gap_bajo_el_sl_se_ejecuta_a_la_apertura() -> None:
    m = Motor(10_000, CERO)
    m.enviar(sol())
    m.procesar_vela(vela(1, 100, 101, 99, 100))
    m.procesar_vela(vela(2, 90, 92, 88, 91))
    assert m.e.operaciones[0].precio_salida == 90.0  # peor que el SL: supuesto conservador


def test_tiempo_maximo_y_senal_salen_a_mercado_en_la_apertura_siguiente() -> None:
    m = Motor(10_000, CERO)
    m.enviar(sol(horizonte_velas=2))
    m.procesar_vela(vela(1, 100, 101, 99, 100))
    m.procesar_vela(vela(2, 100, 101, 99, 100))  # 2.ª vela en posición → salida programada
    assert m.e.salida_pendiente == "tiempo" and m.e.posicion is not None
    m.procesar_vela(vela(3, 102, 103, 101, 102))
    assert m.e.operaciones[0].motivo_salida == "tiempo" and m.e.operaciones[0].precio_salida == 102


def test_limite_parcial_y_expiracion() -> None:
    m = Motor(10_000, CERO, participacion_max=0.10)
    m.enviar(sol(tipo=TipoOrden.LIMITE, precio_limite=99.0, cantidad=0.5))
    ev = m.procesar_vela(vela(1, 100, 101, 98.5, 100, vol=2.0))  # 10 % de 2 = 0.2 BTC
    assert ev[0].tipo == "entrada_parcial" and m.e.posicion and m.e.posicion.cantidad == pytest.approx(0.2)
    m2 = Motor(10_000, CERO)
    m2.enviar(sol(tipo=TipoOrden.LIMITE, precio_limite=95.5, sl=95.0, cantidad=0.1))
    ev = m2.procesar_vela(vela(1, 100, 101, 99, 100))
    assert ev[0].tipo == "entrada_expirada" and m2.e.pendiente is None and m2.e.posicion is None


def test_saldo_insuficiente_al_ejecutar() -> None:
    m = Motor(10, CERO)
    m.enviar(sol(cantidad=0.2))  # validación usa el precio de referencia; la ejecución verifica el saldo
    ev = m.procesar_vela(vela(1, 100, 101, 99, 100))
    assert ev[0].tipo == "entrada_rechazada" and "Saldo insuficiente" in str(ev[0].detalle["motivo"])
    assert m.e.efectivo == 10


def test_acierto_de_equilibrio_con_costos() -> None:
    sin = estimar_bracket(100, 95, 110, 1, CERO, TipoOrden.MERCADO)
    con = estimar_bracket(100, 95, 110, 1, REAL, TipoOrden.MERCADO)
    assert sin["acierto_equilibrio"] == pytest.approx(5 / 15)
    assert con["acierto_equilibrio"] > sin["acierto_equilibrio"] and con["rr_neto"] < sin["rr_neto"]


def test_estado_serializable_reanuda_identico() -> None:
    m = Motor(10_000, REAL)
    m.enviar(sol())
    m.procesar_vela(vela(1, 100, 104, 99, 103))
    m2 = Motor(0, REAL)
    m2.cargar_dict(m.a_dict())
    for mm in (m, m2):
        mm.procesar_vela(vela(2, 103, 111, 102, 108))
    assert m.a_dict() == m2.a_dict()


def test_reglas_del_par() -> None:
    r = ReglasPar()
    assert r.cantidad_abajo(0.1234569) == pytest.approx(0.123456)
    assert r.precio_tick(100.005, "abajo") == 100.0 and r.precio_tick(100.001, "arriba") == 100.01
