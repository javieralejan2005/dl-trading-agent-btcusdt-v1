from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Ajustes
from app.main import create_app
from app.servicio import crear_servicio
from tests.conftest import LLMFalso

CLAVE = "clave-de-prueba-suficientemente-larga"
H = {"X-API-Key": CLAVE}


@pytest.fixture
def cliente(tmp_path: Path) -> Iterator[TestClient]:
    aj = Ajustes(_env_file=None, agent_api_key=SecretStr(CLAVE), run_mode="replay", scheduler_activo=False)  # type: ignore[call-arg]
    app = create_app(lambda a: crear_servicio(a, llm=LLMFalso(), ruta_db=tmp_path / "replay.db"), aj)
    with TestClient(app) as c:
        yield c


def test_salud_publica(cliente: TestClient) -> None:
    assert cliente.get("/api/salud").json()["modo"] == "PAPER"


@pytest.mark.parametrize(
    ("metodo", "ruta"),
    [("get", "/api/estado"), ("get", "/api/decisiones"), ("post", "/api/ciclo"), ("get", "/api/errores")],
)
def test_rutas_protegidas(cliente: TestClient, metodo: str, ruta: str) -> None:
    assert getattr(cliente, metodo)(ruta).status_code == 401
    assert getattr(cliente, metodo)(ruta, headers={"X-API-Key": "mala"}).status_code == 403


def test_clave_incorrecta_queda_registrada(cliente: TestClient) -> None:
    cliente.get("/api/estado", headers={"X-API-Key": "mala"})
    errs = cliente.get("/api/errores", headers=H).json()
    assert errs[0]["codigo"] == "auth_incorrecta" and "mala" not in errs[0]["detalle"]


def test_replay_etiquetado_y_ciclos(cliente: TestClient) -> None:
    e = cliente.get("/api/estado", headers=H).json()
    assert e["modo"] == "PAPER" and e["modo_datos"] == "replay" and e["modelo"]["provisional"] is True
    for _ in range(22):
        r = cliente.post("/api/ciclo", headers=H).json()
        assert r["ok"], r["mensaje"]
    assert len(cliente.get("/api/decisiones", headers=H).json()) == 22
    e = cliente.get("/api/estado", headers=H).json()
    assert e["ultima_vela"] == "2025-01-22" and e["cartera"]["patrimonio_usdt"] > 0
    assert len(cliente.get("/api/patrimonio", headers=H).json()) >= 22
    assert cliente.get("/api/velas", headers=H).json()[-1]["fecha"] == "2025-01-22"


def test_controles_requieren_confirmacion(cliente: TestClient) -> None:
    r = cliente.post("/api/control", headers=H, json={"accion": "detener"})
    assert r.status_code == 400 and "Confirma" in r.json()["detail"]
    r = cliente.post("/api/control", headers=H, json={"accion": "detener", "confirmar": True})
    assert r.json()["estado"] == "detenido"
    r = cliente.post("/api/ciclo", headers=H).json()
    assert r["ok"] and r["decision"] is None
    assert cliente.post("/api/control", headers=H, json={"accion": "iniciar"}).json()["estado"] == "activo"


def test_accion_de_control_fuera_de_lista(cliente: TestClient) -> None:
    assert (
        cliente.post(
            "/api/control", headers=H, json={"accion": "comprar_real", "confirmar": True}
        ).status_code
        == 422
    )


def test_servidor_sin_clave_responde_503(tmp_path: Path) -> None:
    aj = Ajustes(_env_file=None, agent_api_key=SecretStr(""), run_mode="replay", scheduler_activo=False)  # type: ignore[call-arg]
    app = create_app(lambda a: crear_servicio(a, llm=LLMFalso(), ruta_db=tmp_path / "r.db"), aj)
    with TestClient(app) as c:
        assert c.get("/api/estado", headers=H).status_code == 503
