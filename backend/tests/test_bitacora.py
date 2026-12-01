import json
import sqlite3
from pathlib import Path

import pytest

from app.bitacora import GENESIS, Bitacora, abrir, canonico


def llena(tmp_path: Path) -> tuple[Bitacora, Path]:
    ruta = tmp_path / "b.db"
    b = abrir(ruta)
    for i in range(5):
        b.registrar("decision", {"i": i, "precio": 100.5 + i, "texto": "ñandú"})
    return b, ruta


def test_cadena_encadenada_y_verificable(tmp_path: Path) -> None:
    b, _ = llena(tmp_path)
    regs = b.registros()
    assert regs[0].prev_hash == GENESIS and all(
        r.prev_hash == p.hash for p, r in zip(regs, regs[1:], strict=False)
    )
    v = b.verificar()
    assert v.ok and v.registros == 5 and v.ultimo_hash == regs[-1].hash


def test_update_y_delete_bloqueados_por_la_base_de_datos(tmp_path: Path) -> None:
    b, _ = llena(tmp_path)
    with pytest.raises(sqlite3.IntegrityError, match="inmutable"):
        b.con.execute("UPDATE bitacora SET payload='{}' WHERE seq=2")
    with pytest.raises(sqlite3.IntegrityError, match="inmutable"):
        b.con.execute("DELETE FROM bitacora WHERE seq=5")


def test_manipulacion_directa_se_detecta(tmp_path: Path) -> None:
    b, ruta = llena(tmp_path)
    b.con.close()
    # un atacante con acceso al archivo elimina los triggers y altera un precio
    con = sqlite3.connect(ruta)
    con.execute("DROP TRIGGER bitacora_sin_update")
    con.execute(
        "UPDATE bitacora SET payload=? WHERE seq=3", (canonico({"i": 2, "precio": 999.0, "texto": "ñandú"}),)
    )
    con.commit()
    con.close()
    v = abrir(ruta).verificar()
    assert not v.ok and v.primer_error == 3 and "alterado" in v.detalle


def test_borrado_y_reencadenado_parcial_se_detecta(tmp_path: Path) -> None:
    b, ruta = llena(tmp_path)
    b.con.close()
    con = sqlite3.connect(ruta)
    con.execute("DROP TRIGGER bitacora_sin_delete")
    con.execute("DELETE FROM bitacora WHERE seq=4")
    con.commit()
    con.close()
    v = abrir(ruta).verificar()
    assert not v.ok and v.primer_error == 5


def test_exportacion_json_y_csv(tmp_path: Path) -> None:
    b, _ = llena(tmp_path)
    j = json.loads(b.exportar("json"))
    assert len(j) == 5 and j[0]["payload"]["texto"] == "ñandú"
    c = b.exportar("csv").splitlines()
    assert c[0] == "seq,ts,tipo,payload,prev_hash,hash" and len(c) == 6
    with pytest.raises(ValueError):
        b.exportar("xml")


def test_json_canonico_estable() -> None:
    assert (
        canonico({"b": 1, "a": [1.5, "x"]}) == canonico({"a": [1.5, "x"], "b": 1}) == '{"a":[1.5,"x"],"b":1}'
    )
    with pytest.raises(ValueError):
        canonico({"x": float("nan")})
