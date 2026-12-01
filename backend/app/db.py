"""Persistencia SQLite (biblioteca estándar `sqlite3`).

Cada modo usa SU PROPIO archivo (`real` → data/agent.db, `replay` → data/replay.db) y la tabla `meta`
guarda el modo: abrir un archivo con otro modo es un error, así replay y real nunca se mezclan.
La idempotencia se garantiza con claves únicas por `open_time` de la vela.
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

from app.mexc import Vela

ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS velas (
  open_time INTEGER PRIMARY KEY, fecha TEXT NOT NULL, open REAL NOT NULL, high REAL NOT NULL,
  low REAL NOT NULL, close REAL NOT NULL, volume REAL NOT NULL, close_time INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS decisiones (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  open_time INTEGER NOT NULL UNIQUE,            -- idempotencia: una decisión por vela
  fecha_vela TEXT NOT NULL, creado TEXT NOT NULL, estrategia TEXT NOT NULL,
  cierre REAL NOT NULL, pronostico REAL NOT NULL, umbral REAL NOT NULL, senal_modelo TEXT NOT NULL,
  distancia_sma20 REAL NOT NULL, volatilidad_20 REAL NOT NULL,
  propuesta TEXT NOT NULL, justificacion TEXT NOT NULL, llm_valido INTEGER NOT NULL,
  llm_latencia_ms REAL, llm_modelo TEXT, llm_intentos INTEGER,
  decision_final TEXT NOT NULL, motivo TEXT NOT NULL, rechazada INTEGER NOT NULL, reglas TEXT NOT NULL,
  modelo_version TEXT NOT NULL, provisional INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ordenes_paper (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  clave TEXT NOT NULL UNIQUE,                   -- idempotencia (p. ej. 'dec:<open_time>' o 'stop:<ts>')
  lado TEXT NOT NULL CHECK (lado IN ('comprar','vender')),
  estado TEXT NOT NULL CHECK (estado IN ('pendiente','ejecutada','rechazada','cancelada')),
  creada TEXT NOT NULL, origen_open_time INTEGER, ejecutar_open_time INTEGER NOT NULL,
  monto_objetivo_usdt REAL, ejecutada TEXT, precio REAL, cantidad_btc REAL, monto_usdt REAL,
  costo_usdt REAL, motivo TEXT
);
CREATE TABLE IF NOT EXISTS costos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, orden_id INTEGER NOT NULL REFERENCES ordenes_paper(id),
  concepto TEXT NOT NULL, monto_usdt REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS patrimonio (
  open_time INTEGER PRIMARY KEY, fecha TEXT NOT NULL, efectivo REAL NOT NULL, btc REAL NOT NULL,
  precio_cierre REAL NOT NULL, patrimonio REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS errores (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, codigo TEXT NOT NULL, mensaje TEXT NOT NULL,
  detalle TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS cartera (id INTEGER PRIMARY KEY CHECK (id = 1), efectivo REAL NOT NULL, btc REAL NOT NULL);
CREATE TABLE IF NOT EXISTS estado_agente (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
"""


def ahora_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class ErrorBD(RuntimeError):
    pass


class BaseDatos:
    def __init__(self, ruta: Path | str, modo: str, capital_inicial: float) -> None:
        self.ruta = str(ruta)
        if self.ruta != ":memory:":
            Path(self.ruta).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(self.ruta, check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._con.execute("PRAGMA journal_mode=WAL")
            self._con.execute("PRAGMA foreign_keys=ON")
            self._con.executescript(ESQUEMA)
            fila = self._con.execute("SELECT valor FROM meta WHERE clave='modo'").fetchone()
            if fila is None:
                self._con.execute("INSERT INTO meta VALUES ('modo', ?)", (modo,))
                self._con.execute("INSERT INTO meta VALUES ('creada', ?)", (ahora_iso(),))
                self._con.execute("INSERT INTO cartera VALUES (1, ?, 0)", (capital_inicial,))
                self._con.execute("INSERT INTO estado_agente VALUES ('estado', 'activo')")
            elif fila["valor"] != modo:
                raise ErrorBD(
                    f"{self.ruta} pertenece al modo '{fila['valor']}' y se intentó abrir en modo '{modo}'. "
                    "Replay y real usan archivos distintos (DB_PATH); no se mezclan."
                )
        self.modo = modo

    def close(self) -> None:
        self._con.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """Transacción atómica: o se guarda todo (decisión + orden + cartera) o nada."""
        with self._lock:
            self._con.execute("BEGIN IMMEDIATE")
            try:
                yield self._con
            except BaseException:
                self._con.execute("ROLLBACK")
                raise
            self._con.execute("COMMIT")

    def q(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._con.execute(sql, args).fetchall()]

    def uno(self, sql: str, args: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        filas = self.q(sql, args)
        return filas[0] if filas else None

    # --- estado ---
    def estado(self, clave: str, defecto: str = "") -> str:
        f = self.uno("SELECT valor FROM estado_agente WHERE clave=?", (clave,))
        return str(f["valor"]) if f else defecto

    def fijar_estado(self, con: sqlite3.Connection | None = None, **valores: object) -> None:
        c = con or self._con
        with self._lock:
            for k, v in valores.items():
                c.execute(
                    "INSERT INTO estado_agente VALUES (?, ?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                    (k, json.dumps(v) if not isinstance(v, str) else v),
                )

    def cartera(self) -> tuple[float, float]:
        f = self.uno("SELECT efectivo, btc FROM cartera WHERE id=1")
        if f is None:
            raise ErrorBD(
                "Tabla cartera vacía; la base de datos está corrupta. Bórrala para reiniciar el Paper."
            )
        return float(f["efectivo"]), float(f["btc"])

    # --- registros ---
    def registrar_error(self, codigo: str, mensaje: str, detalle: str = "") -> None:
        with self._lock:
            self._con.execute(
                "INSERT INTO errores (ts, codigo, mensaje, detalle) VALUES (?, ?, ?, ?)",
                (ahora_iso(), codigo, mensaje, detalle[:1000]),
            )

    def guardar_velas(self, velas: list[Vela]) -> None:
        with self._lock:
            self._con.executemany(
                "INSERT OR IGNORE INTO velas VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (v.open_time, v.fecha, v.open, v.high, v.low, v.close, v.volume, v.close_time)
                    for v in velas
                ],
            )
