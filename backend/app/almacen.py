"""Persistencia SQLite de la app final (un archivo por modo; la tabla `meta` impide mezclar real/replay/demo).

Tablas: meta, velas, decisiones (una por vela procesada, idempotente por open_time), errores, estado (JSON del broker,
de la sesión y de los pesos de los agentes) y `bitacora` (inmutable con hash encadenado, app.bitacora).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.bitacora import Bitacora
from app.mexc import Vela

ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS velas (
  open_time INTEGER PRIMARY KEY, fecha TEXT NOT NULL, open REAL, high REAL, low REAL, close REAL, volume REAL,
  close_time INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS decisiones (
  open_time INTEGER PRIMARY KEY, fecha TEXT NOT NULL, accion TEXT NOT NULL, motivo TEXT NOT NULL,
  bitacora_seq INTEGER, registro TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS errores (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, codigo TEXT NOT NULL, mensaje TEXT NOT NULL, detalle TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS estado (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
"""


VERSION_ESQUEMA = "final-1"


def ahora_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class ErrorAlmacen(RuntimeError):
    pass


class Almacen:
    def __init__(self, ruta: Path | str, modo: str, *, permitir_esquema_previo: bool = False) -> None:
        """`permitir_esquema_previo` solo para herramientas de análisis de solo lectura (nunca para operar)."""
        self.ruta = str(ruta)
        if self.ruta != ":memory:":
            Path(self.ruta).parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(self.ruta, check_same_thread=False, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.con.execute("PRAGMA journal_mode=WAL")
            self.con.executescript(ESQUEMA)
            fila = self.con.execute("SELECT valor FROM meta WHERE clave='modo'").fetchone()
            esquema = self.con.execute("SELECT valor FROM meta WHERE clave='esquema'").fetchone()
            if (
                fila is not None
                and not permitir_esquema_previo
                and (esquema is None or esquema["valor"] != VERSION_ESQUEMA)
            ):
                raise ErrorAlmacen(
                    f"{self.ruta} es de una versión anterior de la app (esquema "
                    f"{esquema['valor'] if esquema else 'v1'}; se espera {VERSION_ESQUEMA}). Usa otro DB_PATH o "
                    "mueve ese archivo: no se migra automáticamente para no mezclar resultados."
                )
            if fila is None:
                self.con.execute("INSERT INTO meta VALUES ('modo', ?)", (modo,))
                self.con.execute("INSERT INTO meta VALUES ('esquema', ?)", (VERSION_ESQUEMA,))
            elif fila["valor"] != modo:
                raise ErrorAlmacen(
                    f"{self.ruta} pertenece al modo '{fila['valor']}' y se intentó abrir en modo '{modo}'. "
                    "Cada modo usa su propio archivo (DB_PATH); real, replay y demo no se mezclan."
                )
        self.modo = modo
        self.bitacora = Bitacora(self.con, self.lock)

    def close(self) -> None:
        self.con.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self.lock:
            self.con.execute("BEGIN IMMEDIATE")
            try:
                yield self.con
            except BaseException:
                self.con.execute("ROLLBACK")
                raise
            self.con.execute("COMMIT")

    def q(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    def get(self, clave: str, defecto: Any = None) -> Any:
        f = self.q("SELECT valor FROM estado WHERE clave=?", (clave,))
        return json.loads(f[0]["valor"]) if f else defecto

    def set(self, con: sqlite3.Connection | None = None, **valores: Any) -> None:
        c = con or self.con
        with self.lock:
            for k, v in valores.items():
                c.execute(
                    "INSERT INTO estado VALUES (?, ?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                    (k, json.dumps(v, default=str)),
                )

    def error(self, codigo: str, mensaje: str, detalle: str = "") -> None:
        with self.lock:
            self.con.execute(
                "INSERT INTO errores (ts, codigo, mensaje, detalle) VALUES (?, ?, ?, ?)",
                (ahora_iso(), codigo, mensaje, detalle[:2000]),
            )
        self.bitacora.registrar("error", {"codigo": codigo, "mensaje": mensaje, "detalle": detalle[:500]})

    def guardar_velas(self, velas: list[Vela]) -> None:
        with self.lock:
            self.con.executemany(
                "INSERT OR IGNORE INTO velas VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (v.open_time, v.fecha_hora, v.open, v.high, v.low, v.close, v.volume, v.close_time)
                    for v in velas
                ],
            )
