"""Integración: orquestador (ciclo, bitácora, reinicio, agentes) y gateway (REST, WS, errores uniformes, modo real)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.bitacora import abrir
from app.servicio import proxima_ejecucion
from tests.conftest import CLAVE, H, LLMSimulado, avanzar, servicio


def primera_entrada(s, maximo: int = 800) -> int:  # type: ignore[no-untyped-def]
    for _ in range(maximo):
        s.ciclo_manual()
        if s.orq.db.q("SELECT 1 FROM decisiones WHERE accion='entrada_enviada'"):
            return 1
    return 0


def test_20_ciclos_validos_replay_con_bitacora_integra(tmp_path: Path) -> None:
    s = servicio(tmp_path, LLMSimulado())
    avanzar(s, 25)
    assert len(s.orq.db.q("SELECT * FROM decisiones")) == 25
    v = s.orq.db.bitacora.verificar()
    assert v.ok and v.registros >= 25


def test_decision_trazable_de_punta_a_punta(tmp_path: Path) -> None:
    s = servicio(tmp_path, LLMSimulado())
    assert primera_entrada(s)
    d = s.orq.db.q("SELECT * FROM decisiones WHERE accion='entrada_enviada'")[0]
    t = json.loads(d["registro"])
    for campo in (
        "velas",
        "lectura",
        "features",
        "modelo",
        "pesos_agentes",
        "voto",
        "chequeos_riesgo",
        "tamano",
        "orden",
        "costos",
    ):
        assert t[campo], campo
    assert len(t["velas"]["sha256"]) == 64 and t["features"]["sha256"]
    assert {a["rol"] for a in t["voto"]["agentes"]} == {"tecnico", "riesgo", "analista", "sentimiento"}
    assert all(len(a["prompt_sha256"]) == 64 for a in t["voto"]["agentes"])
    assert (
        t["orden"]["sl"] < t["orden"]["precio_referencia"] < t["orden"]["tp"] and t["orden"]["cantidad"] > 0
    )
    reg = s.orq.db.bitacora.registros(d["bitacora_seq"], limite=1)[0]
    assert reg.tipo == "decision" and reg.payload["orden"] == t["orden"]


def test_agentes_que_vetan_impiden_la_entrada_pero_no_ordenan(tmp_path: Path) -> None:
    s = servicio(tmp_path, LLMSimulado("vetar"))
    avanzar(s, 400)
    acciones = {d["accion"] for d in s.orq.db.q("SELECT accion FROM decisiones")}
    assert "vetada_ia" in acciones and "entrada_enviada" not in acciones and not s.orq.broker.e.operaciones


def test_ollama_caido_abstencion_respaldo_y_pausa_tras_fallos(tmp_path: Path) -> None:
    s = servicio(tmp_path, LLMSimulado("caido"))
    for _ in range(800):
        s.ciclo_manual()
        if s.orq.estado == "pausado":
            break
    t = [
        json.loads(d["registro"])
        for d in s.orq.db.q("SELECT registro FROM decisiones WHERE accion='entrada_enviada'")
    ]
    assert t and t[0]["voto"]["coordinacion"]["respaldo"] is True  # decisión determinista de respaldo
    assert s.orq.estado == "pausado"  # 3 decisiones seguidas sin LLM → pausa de nuevas entradas
    assert {e["codigo"] for e in s.orq.db.q("SELECT codigo FROM errores")} >= {"llm_sin_respuesta_valida"}


def test_reinicio_recupera_estado_sin_duplicar(tmp_path: Path) -> None:
    s = servicio(tmp_path, LLMSimulado())
    primera_entrada(s)
    avanzar(s, 5)
    antes = (
        s.orq.broker.a_dict(),
        len(s.orq.db.q("SELECT * FROM decisiones")),
        s.orq.db.bitacora.verificar().registros,
    )
    s.orq.db.close()
    s2 = servicio(tmp_path, LLMSimulado())  # «reinicio del backend»: mismo archivo
    assert s2.orq.broker.a_dict() == antes[0]
    r = s2.orq.ciclo()  # el scheduler reintenta la misma vela
    assert r.duplicado and len(s2.orq.db.q("SELECT * FROM decisiones")) == antes[1]
    avanzar(s2, 1)
    assert len(s2.orq.db.q("SELECT * FROM decisiones")) == antes[1] + 1 and s2.orq.db.bitacora.verificar().ok


def test_kill_switch_bloquea_y_solo_se_rearma_con_accion_humana(tmp_path: Path) -> None:
    s = servicio(tmp_path, LLMSimulado())
    s.orq.control("kill_switch")
    avanzar(s, 400)
    assert not s.orq.broker.e.operaciones and s.orq.estado == "kill_switch"
    assert "entrada_enviada" not in {d["accion"] for d in s.orq.db.q("SELECT accion FROM decisiones")}
    s.orq.control("rearmar")
    assert s.orq.estado == "activo"
    assert [r.payload["accion"] for r in s.orq.db.bitacora.registros(tipo="control")] == [
        "kill_switch",
        "rearmar",
    ]


def test_scheduler_tras_cierre_utc_de_la_temporalidad() -> None:
    from datetime import UTC, datetime

    assert proxima_ejecucion(datetime(2026, 12, 1, 4, 2, tzinfo=UTC), "4h", 5) == datetime(
        2026, 12, 1, 4, 5, tzinfo=UTC
    )
    assert proxima_ejecucion(datetime(2026, 12, 1, 4, 6, tzinfo=UTC), "4h", 5) == datetime(
        2026, 12, 1, 8, 5, tzinfo=UTC
    )
    assert proxima_ejecucion(datetime(2026, 12, 1, 13, 0, tzinfo=UTC), "1d", 5) == datetime(
        2026, 12, 2, 0, 5, tzinfo=UTC
    )


# ------------------------------------------------------------------------------------------------ API
def test_salud_publica_y_rutas_protegidas(cliente: TestClient) -> None:
    assert cliente.get("/api/salud").json()["modo"] == "PAPER"
    for ruta in ("/api/estado", "/api/velas", "/api/bitacora", "/api/metricas"):
        assert cliente.get(ruta).status_code == 401
        r = cliente.get(ruta, headers={"X-API-Key": "mala"})
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "prohibido"


@pytest.mark.parametrize("modo", ["real", "live", "REAL", "mexc"])
def test_activar_modo_real_falla_y_se_registra(cliente: TestClient, modo: str) -> None:
    r = cliente.post("/api/modo", headers=H, json={"modo": modo})
    assert r.status_code == 403 and "PAPER" in r.json()["error"]["mensaje"]
    errores = cliente.get("/api/errores", headers=H).json()
    assert errores[0]["codigo"] == "modo_real_bloqueado"
    bit = cliente.get("/api/bitacora?tipo=intento_prohibido", headers=H).json()
    assert bit and modo in bit[-1]["payload"]["que"]


@pytest.mark.parametrize("ruta", ["/api/v3/order", "/api/ordenes/real", "/api/real/comprar", "/live"])
def test_rutas_de_ordenes_reales_bloqueadas_y_registradas(cliente: TestClient, ruta: str) -> None:
    r = cliente.post(ruta, headers=H, json={"side": "BUY"})
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "modo_real_bloqueado"
    assert cliente.get("/api/bitacora?tipo=intento_prohibido", headers=H).json()


def test_ciclo_estado_velas_e_indicadores(cliente: TestClient) -> None:
    for _ in range(3):
        assert cliente.post("/api/ciclo", headers=H).json()["ok"]
    e = cliente.get("/api/estado", headers=H).json()
    assert e["modo"] == "PAPER" and e["modo_datos"] == "replay" and e["temporalidad"] == "4h"
    v = cliente.get("/api/velas?limite=100", headers=H).json()
    assert len(v["velas"]) == 100 and set(v["indicadores"]) >= {
        "sma20",
        "bb_sup",
        "vwap20",
        "rsi14",
        "macd_hist",
    }
    assert "nunca se usa para decidir" in v["nota"]


def test_errores_uniformes_y_validacion_de_ordenes_manuales(cliente: TestClient) -> None:
    cliente.post("/api/ciclo", headers=H)
    casos = [
        ({"simbolo": "ETHUSDT", "lado": "LARGO", "cantidad": 0.01, "sl": 1, "tp": 2}, "Símbolo"),
        ({"simbolo": "BTCUSDT", "lado": "CORTO", "cantidad": 0.01, "sl": 200000, "tp": 1000}, "Short"),
        (
            {"simbolo": "BTCUSDT", "lado": "LARGO", "cantidad": 0.0123456, "sl": 1000, "tp": 999999},
            "múltiplo",
        ),
        ({"simbolo": "BTCUSDT", "lado": "LARGO", "cantidad": 0.01, "sl": 999999, "tp": 1000}, "incoherentes"),
        ({"simbolo": "BTCUSDT", "lado": "LARGO", "cantidad": 0.01, "sl": 1000.001, "tp": 999999}, "tick"),
    ]
    for cuerpo, texto in casos:
        r = cliente.post("/api/paper/ordenes", headers=H, json=cuerpo)
        assert r.status_code == 422 and texto in r.json()["error"]["mensaje"], (cuerpo, r.json())
    r = cliente.post("/api/paper/ordenes", headers=H, json={"simbolo": "BTCUSDT"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "validacion"


def test_controles_requieren_confirmacion(cliente: TestClient) -> None:
    r = cliente.post("/api/control", headers=H, json={"accion": "kill_switch"})
    assert r.status_code == 400 and "Confirma" in r.json()["error"]["mensaje"]
    assert (
        cliente.post("/api/control", headers=H, json={"accion": "kill_switch", "confirmar": True}).json()[
            "estado"
        ]
        == "kill_switch"
    )


def test_bitacora_verificar_exportar_y_detectar_manipulacion(cliente: TestClient, tmp_path: Path) -> None:
    for _ in range(3):
        cliente.post("/api/ciclo", headers=H)
    assert cliente.get("/api/bitacora/verificar", headers=H).json()["ok"] is True
    csv = cliente.get("/api/bitacora/exportar?formato=csv", headers=H)
    assert csv.status_code == 200 and csv.text.startswith("seq,ts,tipo")
    assert len(cliente.get("/api/bitacora/exportar?formato=json", headers=H).json()) >= 3


def test_websocket_autenticacion_eventos_y_reconexion(cliente: TestClient) -> None:
    with cliente.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"tipo": "auth", "clave": "mala"}))
        assert ws.receive_json()["tipo"] == "error"
    for _ in range(2):  # la segunda conexión simula la reconexión del navegador tras una caída
        with cliente.websocket_connect("/ws") as ws:
            ws.send_text(json.dumps({"tipo": "auth", "clave": CLAVE}))
            assert ws.receive_json()["tipo"] == "hola"
            cliente.post("/api/ciclo", headers=H)
            tipos = {ws.receive_json()["tipo"] for _ in range(2)}
            assert tipos & {"decision", "ciclo"}
            ws.send_text("ping")
            assert any(ws.receive_json()["tipo"] == "pong" for _ in range(3))


def test_manipulacion_de_la_bitacora_en_disco_se_detecta(tmp_path: Path) -> None:
    import sqlite3

    s = servicio(tmp_path, LLMSimulado())
    avanzar(s, 5)
    s.orq.db.close()
    con = sqlite3.connect(tmp_path / "replay.db")
    con.execute("DROP TRIGGER bitacora_sin_update")
    con.execute("UPDATE bitacora SET payload=replace(payload, 'sin_senal', 'entrada_enviada') WHERE seq=2")
    con.commit()
    con.close()
    v = abrir(tmp_path / "replay.db").verificar()
    assert not v.ok and v.primer_error == 2


def test_cada_decision_se_reconstruye_desde_la_bitacora(tmp_path: Path) -> None:
    import importlib.util
    import sys

    ruta = Path(__file__).resolve().parents[2] / "scripts" / "reconstruir_decision.py"
    spec = importlib.util.spec_from_file_location("reconstruir_decision", ruta)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["reconstruir_decision"] = mod
    spec.loader.exec_module(mod)
    s = servicio(tmp_path, LLMSimulado())
    assert primera_entrada(s)
    avanzar(s, 30)
    ots = [d["open_time"] for d in s.orq.db.q("SELECT open_time FROM decisiones ORDER BY open_time")]
    s.orq.db.close()
    for ot in [ots[0], *ots[-5:]]:
        r = mod.reconstruir(tmp_path / "replay.db", open_time=ot)
        assert all(r["comprobaciones"].values()), r["comprobaciones"]
    r = mod.reconstruir(
        tmp_path / "replay.db"
    )  # última entrada enviada: agentes, riesgo, tamaño y orden presentes
    assert r["decision"]["orden"] and r["decision"]["voto"]["agentes"]


def test_historial_de_la_regla_no_usa_muestras_diminutas_del_paper(tmp_path: Path) -> None:
    """Regresión: con 1 operación perdedora el acierto observado era 0 % y los agentes vetaban para siempre."""
    from app.ejecucion.tipos import Lado, Operacion

    s = servicio(tmp_path, LLMSimulado())
    s.orq.broker.e.operaciones.append(
        Operacion("ent:1", Lado.LARGO, 0.1, 1, 2, 100, 95, 95, 110, 0, -5, 5, "sl")
    )
    h = s.orq._stats_regla()
    assert h["fuente"].startswith("backtest de desarrollo") and h["n_operaciones"] >= 30 and h["acierto"] > 0
    s.orq.broker.e.operaciones.extend([s.orq.broker.e.operaciones[0]] * 29)
    assert s.orq._stats_regla()["fuente"] == "operaciones paper cerradas"


def test_bd_de_version_anterior_se_rechaza_con_mensaje_util(tmp_path: Path) -> None:
    import sqlite3

    from app.almacen import Almacen, ErrorAlmacen

    ruta = tmp_path / "v1.db"
    con = sqlite3.connect(ruta)
    con.execute("CREATE TABLE meta (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
    con.execute("INSERT INTO meta VALUES ('modo', 'real')")
    con.commit()
    con.close()
    with pytest.raises(ErrorAlmacen, match="versión anterior"):
        Almacen(ruta, "real")
