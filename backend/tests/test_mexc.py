import pytest

from app.mexc import ClienteMexc, ErrorDatos, Vela, validar_antiguedad, validar_serie
from tests.fakes import DIA, T0, MexcSimulada, filas_klines


def cliente(api: MexcSimulada, ahora: int, **kw: object) -> tuple[ClienteMexc, list[float]]:
    esperas: list[float] = []
    c = ClienteMexc(transport=api.transporte(), dormir=esperas.append, reloj_ms=lambda: ahora, **kw)  # type: ignore[arg-type]
    return c, esperas


def test_pagina_hacia_atras_con_maximo_500_y_descarta_vela_abierta() -> None:
    filas = filas_klines(1200)
    ahora = T0 + 1199 * DIA + 3_600_000  # 1 h dentro de la última vela (abierta)
    api = MexcSimulada(filas)
    c, _ = cliente(api, ahora)
    velas = c.velas(cantidad=1100)
    assert len(velas) == 1100
    assert velas[-1].open_time == T0 + 1198 * DIA  # la abierta (1199) se descartó
    assert all(v.close_time <= ahora for v in velas)
    assert len(api.peticiones) >= 3
    assert all(int(p["limit"]) <= 500 for p in api.peticiones)
    # cada endTime = vela más antigua del lote anterior - 1 ms
    assert "endTime" not in api.peticiones[0]  # 1.ª: las más recientes
    fines = [int(p["endTime"]) for p in api.peticiones[1:]]
    assert fines[0] == T0 + 700 * DIA - 1  # vela más antigua del lote anterior − 1 ms
    assert all(
        int(p["startTime"]) == int(p["endTime"]) - int(p["limit"]) * DIA + 1 for p in api.peticiones[1:]
    )
    assert all(p["method"] == "GET" and p["path"] == "/api/v3/klines" for p in api.peticiones)


def test_historia_corta_no_entra_en_bucle() -> None:
    api = MexcSimulada(filas_klines(30))
    c, _ = cliente(api, T0 + 40 * DIA)
    assert len(c.velas(cantidad=200)) == 30


def test_429_y_caidas_reintenta_con_espera_creciente_y_luego_recupera() -> None:
    api = MexcSimulada(filas_klines(50), fallos=[429, 503, "timeout"])
    c, esperas = cliente(api, T0 + 60 * DIA)
    assert len(c.velas(cantidad=25)) == 25
    assert esperas == [1, 2, 4]


def test_429_respeta_retry_after_mayor() -> None:
    import httpx

    llamadas = {"n": 0}

    def manejador(req: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        return httpx.Response(200, json=filas_klines(5))

    esperas: list[float] = []
    c = ClienteMexc(
        transport=httpx.MockTransport(manejador), dormir=esperas.append, reloj_ms=lambda: T0 + 9 * DIA
    )
    c.velas(cantidad=3)
    assert esperas == [5.0]


def test_api_caida_agota_reintentos_1_2_4_8_y_da_mensaje_util() -> None:
    api = MexcSimulada(filas_klines(50), fallos=["conexion"] * 10)
    c, esperas = cliente(api, T0 + 60 * DIA)
    with pytest.raises(ErrorDatos) as e:
        c.velas(cantidad=25)
    assert esperas == [1, 2, 4, 8]
    assert e.value.codigo == "api_no_disponible"
    assert "Se pausan nuevas decisiones" in e.value.mensaje


def test_429_persistente_se_clasifica_como_limite_de_tasa() -> None:
    api = MexcSimulada(filas_klines(50), fallos=[429] * 10)
    c, _ = cliente(api, T0 + 60 * DIA)
    with pytest.raises(ErrorDatos) as e:
        c.velas(cantidad=25)
    assert e.value.codigo == "limite_tasa"


def test_respuesta_no_json_se_reintenta() -> None:
    api = MexcSimulada(filas_klines(50), fallos=["basura"])
    c, esperas = cliente(api, T0 + 60 * DIA)
    assert len(c.velas(cantidad=10)) == 10 and esperas == [1]


def test_400_no_se_reintenta() -> None:
    api = MexcSimulada(filas_klines(50), fallos=[400])
    c, esperas = cliente(api, T0 + 60 * DIA)
    with pytest.raises(ErrorDatos, match="rechazó"):
        c.velas(cantidad=10)
    assert esperas == []


@pytest.mark.parametrize(("simbolo", "intervalo"), [("ETHUSDT", "1d"), ("BTCUSDT", "1m")])
def test_valida_activo_y_frecuencia(simbolo: str, intervalo: str) -> None:
    c, _ = cliente(MexcSimulada([]), T0)
    with pytest.raises(ErrorDatos):
        c.velas(simbolo, intervalo, 10)


def test_ruta_de_ordenes_no_permitida() -> None:
    c, _ = cliente(MexcSimulada([]), T0)
    with pytest.raises(ErrorDatos) as e:
        c._get("/api/v3/order", {})
    assert e.value.codigo == "ruta_prohibida"


def _v(i: int) -> Vela:
    return Vela(T0 + i * DIA, 1, 1, 1, 1, 1, T0 + (i + 1) * DIA)


def test_valida_orden_y_huecos() -> None:
    validar_serie([_v(0), _v(1), _v(2)])
    with pytest.raises(ErrorDatos, match="Falta"):
        validar_serie([_v(0), _v(2)])
    with pytest.raises(ErrorDatos, match="desordenadas"):
        validar_serie([_v(1), _v(0)])


def test_dato_atrasado() -> None:
    v = _v(0)
    validar_antiguedad(v, v.close_time + 35 * 3_600_000, 36)
    with pytest.raises(ErrorDatos) as e:
        validar_antiguedad(v, v.close_time + 37 * 3_600_000, 36)
    assert e.value.codigo == "dato_atrasado"
