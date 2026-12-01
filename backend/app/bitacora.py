"""Bitácora INMUTABLE con hash encadenado (decisiones, órdenes, cambios de pesos, controles humanos, intentos prohibidos).

Cada registro: seq, ts (UTC), tipo, payload (JSON canónico), prev_hash y hash = SHA-256(prev_hash + JSON canónico de
{seq, ts, tipo, payload}). El primer prev_hash es 64 ceros. Inmutabilidad:
- a nivel de base de datos, triggers que abortan cualquier UPDATE o DELETE;
- a nivel criptográfico, `verificar()` recalcula la cadena y señala el primer registro alterado.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64

ESQUEMA = """
CREATE TABLE IF NOT EXISTS bitacora (
  seq INTEGER PRIMARY KEY, ts TEXT NOT NULL, tipo TEXT NOT NULL, payload TEXT NOT NULL,
  prev_hash TEXT NOT NULL, hash TEXT NOT NULL UNIQUE
);
CREATE TRIGGER IF NOT EXISTS bitacora_sin_update BEFORE UPDATE ON bitacora
BEGIN SELECT RAISE(ABORT, 'La bitácora es inmutable: no se permite UPDATE'); END;
CREATE TRIGGER IF NOT EXISTS bitacora_sin_delete BEFORE DELETE ON bitacora
BEGIN SELECT RAISE(ABORT, 'La bitácora es inmutable: no se permite DELETE'); END;
"""


def canonico(obj: Any) -> str:
    """JSON canónico: claves ordenadas, sin espacios, UTF-8, floats con repr estable."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str, allow_nan=False
    )


def sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def calcular_hash(prev: str, seq: int, ts: str, tipo: str, payload_canonico: str) -> str:
    return sha256(
        prev + canonico({"seq": seq, "ts": ts, "tipo": tipo, "payload": json.loads(payload_canonico)})
    )


@dataclass(frozen=True)
class Registro:
    seq: int
    ts: str
    tipo: str
    payload: dict[str, Any]
    prev_hash: str
    hash: str


@dataclass(frozen=True)
class Verificacion:
    ok: bool
    registros: int
    primer_error: int | None
    detalle: str
    ultimo_hash: str


class Bitacora:
    def __init__(self, con: sqlite3.Connection, lock: threading.RLock | None = None) -> None:
        self.con = con
        self.lock = lock or threading.RLock()
        with self.lock:
            self.con.executescript(ESQUEMA)

    def registrar(self, tipo: str, payload: dict[str, Any], ts: str | None = None) -> Registro:
        ts = ts or datetime.now(UTC).isoformat(timespec="milliseconds")
        cuerpo = canonico(payload)
        with self.lock:
            fila = self.con.execute("SELECT seq, hash FROM bitacora ORDER BY seq DESC LIMIT 1").fetchone()
            seq, prev = (int(fila[0]) + 1, str(fila[1])) if fila else (1, GENESIS)
            h = calcular_hash(prev, seq, ts, tipo, cuerpo)
            self.con.execute(
                "INSERT INTO bitacora VALUES (?, ?, ?, ?, ?, ?)", (seq, ts, tipo, cuerpo, prev, h)
            )
        return Registro(seq, ts, tipo, json.loads(cuerpo), prev, h)

    def registros(self, desde: int = 1, tipo: str | None = None, limite: int = 1_000_000) -> list[Registro]:
        sql = (
            "SELECT * FROM bitacora WHERE seq >= ? AND tipo = ? ORDER BY seq LIMIT ?"
            if tipo
            else "SELECT * FROM bitacora WHERE seq >= ? ORDER BY seq LIMIT ?"
        )
        args: tuple[Any, ...] = (desde, tipo, limite) if tipo else (desde, limite)
        with self.lock:
            filas = self.con.execute(sql, args).fetchall()
        return [Registro(int(f[0]), f[1], f[2], json.loads(f[3]), f[4], f[5]) for f in filas]

    def verificar(self) -> Verificacion:
        prev, n = GENESIS, 0
        with self.lock:
            filas = self.con.execute(
                "SELECT seq, ts, tipo, payload, prev_hash, hash FROM bitacora ORDER BY seq"
            ).fetchall()
        esperado_seq = 1
        for seq, ts, tipo, payload, prev_hash, h in filas:
            n += 1
            if seq != esperado_seq:
                return Verificacion(
                    False, n, seq, f"Falta el registro {esperado_seq} (secuencia rota).", prev
                )
            if prev_hash != prev:
                return Verificacion(
                    False, n, seq, f"prev_hash del registro {seq} no coincide con el hash anterior.", prev
                )
            try:
                recalculado = calcular_hash(prev, seq, ts, tipo, canonico(json.loads(payload)))
            except ValueError:
                return Verificacion(False, n, seq, f"Payload del registro {seq} no es JSON válido.", prev)
            if recalculado != h:
                return Verificacion(
                    False, n, seq, f"El contenido del registro {seq} fue alterado (hash distinto).", prev
                )
            prev, esperado_seq = h, esperado_seq + 1
        return Verificacion(True, n, None, f"Cadena íntegra: {n} registros.", prev)

    def exportar(self, formato: str = "json") -> str:
        regs = self.registros()
        if formato == "json":
            return json.dumps([r.__dict__ for r in regs], ensure_ascii=False, indent=1)
        if formato == "csv":
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["seq", "ts", "tipo", "payload", "prev_hash", "hash"])
            for r in regs:
                w.writerow([r.seq, r.ts, r.tipo, canonico(r.payload), r.prev_hash, r.hash])
            return buf.getvalue()
        raise ValueError("Formato de exportación no soportado (json | csv).")


def abrir(ruta: Path | str) -> Bitacora:
    con = sqlite3.connect(str(ruta), check_same_thread=False, isolation_level=None)
    return Bitacora(con)
