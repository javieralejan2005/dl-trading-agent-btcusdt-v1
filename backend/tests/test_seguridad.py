from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.seguridad import crear_dependencia


def app_con_clave(clave: str) -> tuple[TestClient, list[tuple[str, str, str]]]:
    eventos: list[tuple[str, str, str]] = []
    dep = crear_dependencia(lambda: clave, lambda c, m, d: eventos.append((c, m, d)))
    app = FastAPI()

    @app.get("/privado", dependencies=[Depends(dep)])
    def privado() -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app), eventos


def test_clave_ausente_401_y_registro() -> None:
    c, ev = app_con_clave("secreta-larga")
    r = c.get("/privado")
    assert r.status_code == 401 and "X-API-Key" in r.json()["detail"]
    assert ev[0][0] == "auth_ausente"


def test_clave_incorrecta_403_y_registro_sin_guardar_la_clave() -> None:
    c, ev = app_con_clave("secreta-larga")
    r = c.get("/privado", headers={"X-API-Key": "intento-malicioso"})
    assert r.status_code == 403
    assert ev[0][0] == "auth_incorrecta"
    assert "intento-malicioso" not in " ".join(ev[0]) and "secreta-larga" not in " ".join(ev[0])


def test_clave_correcta() -> None:
    c, ev = app_con_clave("secreta-larga")
    assert c.get("/privado", headers={"X-API-Key": "secreta-larga"}).json() == {"ok": True}
    assert ev == []


def test_servidor_sin_clave_no_abre_la_api() -> None:
    c, _ = app_con_clave("")
    r = c.get("/privado", headers={"X-API-Key": ""})
    assert r.status_code == 503 and ".env" in r.json()["detail"]


def test_comparacion_en_tiempo_constante() -> None:
    import inspect

    from app import seguridad

    assert "hmac.compare_digest" in inspect.getsource(seguridad)
