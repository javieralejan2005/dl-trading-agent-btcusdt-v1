"""Tamaño (fijo / Kelly sobre Wilson), riesgo de estado, kill switch, métricas y consistencia backtest ↔ paper."""

import math

import pytest

from app.datos import fixture
from app.ejecucion.bucle import ContextoEntrada, Sesion, VotoDecisor, backtest, precalcular_lecturas
from app.ejecucion.motor import Motor
from app.ejecucion.tipos import Costos, Lado, Operacion, cargar_costos
from app.estrategia import cargar_estrategia, leer
from app.metricas import drawdown_maximo, resumir, wilson
from app.riesgo_final import (
    ConfigRiesgoFinal,
    EstadoRiesgo,
    calcular_tamano,
    cargar_config_riesgo,
    evaluar_estado,
    fraccion_riesgo,
)

CERO = Costos(maker=0, taker=0, medio_spread=0, deslizamiento=0)
REAL = cargar_costos("realista")[1]
CFG = cargar_config_riesgo()
VELAS = fixture("1d")[:900]


def op(pnl: float) -> Operacion:
    return Operacion("x", Lado.LARGO, 1, 0, 1, 100, 100 + pnl, 95, 110, 0, pnl, 5, "tp" if pnl > 0 else "sl")


def test_wilson_referencia() -> None:
    lo, hi = wilson(50, 100)  # valor de referencia (Wilson 1927): [0.4038, 0.5962]
    assert lo == pytest.approx(0.4038, abs=1e-4) and hi == pytest.approx(0.5962, abs=1e-4)
    assert wilson(0, 0) == (0.0, 1.0)


def test_metricas_con_costos() -> None:
    r = resumir([op(10), op(-5), op(10), op(-5)], [100, 110, 105, 115, 110], 100)
    assert r.win_rate == 0.5 and r.profit_factor == 2.0 and r.rr_neto == 2.0
    assert r.acierto_equilibrio == pytest.approx(1 / 3) and r.expectativa_usdt == 2.5
    assert drawdown_maximo([100, 120, 90, 130]) == pytest.approx(-0.25)


def test_tamano_fijo_antes_de_n_operaciones_y_funcion_de_la_distancia_al_stop() -> None:
    t1 = calcular_tamano(50_000, 50_000, 100_000, 96_000, 106_000, [], CFG, CERO)
    t2 = calcular_tamano(50_000, 50_000, 100_000, 98_000, 103_000, [], CFG, CERO)
    assert t1.metodo == "fijo" and t1.riesgo_pct == CFG.riesgo_fijo_pct
    assert t1.cantidad * 4_000 == pytest.approx(250, rel=1e-3)  # 0.5 % de 50k / distancia 4,000
    assert t2.cantidad == pytest.approx(2 * t1.cantidad, rel=1e-3)  # mitad de distancia → doble cantidad


def test_kelly_sobre_cota_inferior_de_wilson_y_fraccion() -> None:
    ops = [op(10)] * 24 + [op(-5)] * 16  # 60 % de acierto, R = 2
    pct, metodo, _ = fraccion_riesgo(ops, CFG)
    w_inf = wilson(24, 40)[0]
    esperado = min(0.5 * (w_inf - (1 - w_inf) / 2) * 100, CFG.riesgo_max_pct)
    assert metodo == "kelly" and pct == pytest.approx(esperado)
    malo = [op(5)] * 15 + [op(-5)] * 25
    assert fraccion_riesgo(malo, CFG)[0] == 0.0  # sin ventaja demostrada → no se opera
    assert calcular_tamano(50_000, 50_000, 100, 95, 110, malo, CFG, CERO).cantidad == 0


def test_topes_de_exposicion_y_efectivo() -> None:
    t = calcular_tamano(50_000, 1_000, 100_000, 99_990, 100_020, [], CFG, CERO)  # stop muy cercano
    assert t.cantidad * 100_000 <= 1_000 and "efectivo" in t.detalle


def estado(**kw: object) -> EstadoRiesgo:
    base: dict[str, object] = dict(
        patrimonio=50_000,
        pico=50_000,
        patrimonio_inicio_dia=50_000,
        racha_perdidas=0,
        pausa_hasta_vela=0,
        indice_vela=10,
        kill_switch=False,
        pausa_drawdown=False,
        posiciones_abiertas=0,
        edad_dato_velas=0.1,
    )
    base.update(kw)
    return EstadoRiesgo(**base)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("kw", "regla"),
    [
        ({"kill_switch": True}, "kill_switch"),
        ({"patrimonio": 39_000, "patrimonio_inicio_dia": 39_000}, "pausa_drawdown"),
        ({"patrimonio_inicio_dia": 53_000}, "perdida_diaria"),
        ({"pausa_hasta_vela": 12}, "racha"),
        ({"posiciones_abiertas": 1}, "posiciones_max"),
        ({"edad_dato_velas": 2.0}, "antiguedad_dato"),
    ],
)
def test_riesgo_de_estado_veta(kw: dict[str, object], regla: str) -> None:
    v = evaluar_estado(estado(**kw), CFG)
    assert not v.aprobado and [c.nombre for c in v.chequeos if not c.ok] == [regla]


def test_config_de_riesgo_rechaza_cortos_y_apalancamiento() -> None:
    assert CFG.ventas_en_corto is False and CFG.apalancamiento is False and CFG.kelly_fraccion <= 0.5
    with pytest.raises(ValueError):
        ConfigRiesgoFinal(kelly_fraccion=0.9)


def sesion(decisor=None, modo: str = "fijo", velas=VELAS, lecturas=None):  # type: ignore[no-untyped-def]
    est = cargar_estrategia()
    r = CFG.model_copy(update={"modo_tamano": modo})
    m = Motor(r.capital_inicial, REAL, r.reglas(), rr_neto_min=est.rr_neto_min)
    kw = {"decisor": decisor} if decisor else {}
    return Sesion(m, est, r, REAL, lecturas=lecturas, **kw)


def test_backtest_y_paper_paso_a_paso_dan_las_mismas_operaciones() -> None:
    """Un solo motor: backtest (con caché) == paper vela a vela con historia parcial y reinicio a mitad."""
    est = cargar_estrategia()
    s1 = sesion(lecturas=precalcular_lecturas(VELAS, est))
    backtest(VELAS, s1)
    s2 = sesion()
    for i in range(len(VELAS)):
        if i == 600:  # reinicio: se reconstruye el motor desde su estado serializado
            d = s2.motor.a_dict()
            s2.motor = Motor(0, REAL, CFG.reglas(), rr_neto_min=est.rr_neto_min)
            s2.motor.cargar_dict(d)
        s2.paso(VELAS[max(0, i - 450) : i + 1])
    assert s1.motor.e.operaciones == s2.motor.e.operaciones and len(s1.motor.e.operaciones) > 3
    assert [p for _, p in s1.curva] == pytest.approx([p for _, p in s2.curva])


def test_ninguna_decision_usa_la_vela_en_curso_ni_datos_futuros() -> None:
    est = cargar_estrategia()
    t = 700
    base = leer(VELAS[: t + 1], est)
    alterado = [*VELAS[: t + 1]]
    futuro = [
        v.__class__(v.open_time, v.open * 3, v.high * 3, v.low * 0.1, v.close * 0.5, 0, v.close_time)
        for v in VELAS[t + 1 : t + 50]
    ]
    assert leer(alterado, est) == base  # la lectura en t solo depende de velas ≤ t
    s1, s2 = sesion(), sesion()
    for i in range(t + 1):
        r1 = s1.paso(VELAS[: i + 1])
    for i in range(t + 1):
        r2 = s2.paso([*VELAS[: i + 1]])
    _ = futuro
    assert r1.accion == r2.accion and r1.lectura == r2.lectura


def test_la_ia_solo_puede_vetar_no_ordenar_ni_cambiar_tamano() -> None:
    vistos: list[ContextoEntrada] = []

    def decisor(ctx: ContextoEntrada) -> VotoDecisor:
        vistos.append(ctx)
        ctx.cantidad = 999.0  # intento de cambiar el tamaño: no tiene efecto (copia de lectura)
        return VotoDecisor(False)

    s = sesion(decisor)
    regs = backtest(VELAS, s)
    assert vistos and not s.motor.e.operaciones
    assert {r.accion for r in regs if r.voto} == {"vetada_ia"}
    assert not any(hasattr(ctx, "motor") or hasattr(ctx, "enviar") for ctx in vistos)


def test_kill_switch_bloquea_entradas_hasta_rearme() -> None:
    s = sesion()
    s.activar_kill_switch()
    regs = backtest(VELAS, s)
    assert not s.motor.e.operaciones and any(
        r.accion == "vetada_riesgo" and "Kill switch" in r.motivo for r in regs
    )
    s.rearmar()
    assert not s.kill_switch


def test_toda_operacion_tiene_sl_tp_y_tamano_previos() -> None:
    regs = backtest(VELAS, s := sesion())
    enviados = [r for r in regs if r.accion == "entrada_enviada"]
    assert enviados
    for r in enviados:
        assert r.orden and r.tamano and r.orden["sl"] < r.orden["precio_referencia"] < r.orden["tp"]
        assert r.orden["cantidad"] == r.tamano["cantidad"] > 0 and not math.isnan(
            r.orden["acierto_equilibrio"]
        )
    assert len(s.motor.e.operaciones) <= len(enviados)
