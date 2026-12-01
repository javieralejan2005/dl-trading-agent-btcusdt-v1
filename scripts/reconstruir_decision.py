#!/usr/bin/env python3
"""Reconstruye una decisión DESDE LA BITÁCORA y la verifica contra los datos.

1. Verifica la cadena de hashes completa (SHA-256 encadenado).
2. Toma el registro 'decision' (por open_time o por número de secuencia; por defecto la última entrada enviada).
3. Recalcula desde las velas guardadas: hash de la ventana OHLCV, lectura de indicadores (régimen, señal) y hash de features,
   y los compara con lo registrado. Muestra la cadena completa: velas → lectura → modelo → agentes → coordinador → riesgo →
   tamaño → orden → eventos del broker.

Uso: .venv/bin/python scripts/reconstruir_decision.py --db data/agente_replay_4h.db [--open-time MS | --seq N] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

from app.almacen import Almacen  # noqa: E402
from app.estrategia import cargar_estrategia, leer  # noqa: E402
from app.mexc import Vela  # noqa: E402
from app.orquestador import coef_curso, hash_velas  # noqa: E402


def reconstruir(ruta: Path, open_time: int | None = None, seq: int | None = None) -> dict[str, object]:
    con = Almacen(ruta, Almacen_modo(ruta))
    verif = con.bitacora.verificar()
    regs = con.bitacora.registros(tipo="decision")
    if seq is not None:
        reg = next((r for r in regs if r.seq == seq), None)
    elif open_time is not None:
        reg = next((r for r in regs if r.payload["open_time"] == open_time), None)
    else:
        reg = next(
            (r for r in reversed(regs) if r.payload["accion"] == "entrada_enviada"),
            regs[-1] if regs else None,
        )
    if reg is None:
        raise SystemExit("No se encontró la decisión pedida en la bitácora.")
    d = reg.payload
    est = cargar_estrategia(temporalidad=d["temporalidad"])
    filas = con.q(
        "SELECT * FROM velas WHERE open_time <= ? ORDER BY open_time DESC LIMIT ?",
        (d["open_time"], d["velas"]["n"]),
    )
    ventana = [
        Vela(f["open_time"], f["open"], f["high"], f["low"], f["close"], f["volume"], f["close_time"])
        for f in reversed(filas)
    ]
    lect = leer(ventana, est)
    import numpy as np

    from app.bitacora import canonico, sha256
    from app.features import matriz

    fila = matriz(ventana, coef_curso())[-1]
    fh = sha256(canonico([None if not np.isfinite(x) else round(float(x), 12) for x in fila]))
    eventos = [
        r.payload
        for r in con.bitacora.registros(tipo="orden")
        if r.payload.get("clave", "").endswith(str(d["open_time"]))
    ]
    comprobaciones = {
        "cadena_hashes_integra": verif.ok,
        "velas_hash_coincide": hash_velas(ventana) == d["velas"]["sha256"],
        "lectura_coincide": lect is not None
        and d["lectura"] is not None
        and lect.como_dict() == d["lectura"],
        "features_hash_coincide": fh == d["features"]["sha256"],
        "solo_velas_cerradas": all(v.open_time <= d["open_time"] for v in ventana),
    }
    return {
        "bitacora": {
            "seq": reg.seq,
            "hash": reg.hash,
            "prev_hash": reg.prev_hash,
            "verificacion": verif.detalle,
        },
        "comprobaciones": comprobaciones,
        "decision": d,
        "eventos_broker_posteriores": eventos,
    }


def Almacen_modo(ruta: Path) -> str:
    import sqlite3

    c = sqlite3.connect(ruta)
    try:
        return str(c.execute("SELECT valor FROM meta WHERE clave='modo'").fetchone()[0])
    finally:
        c.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--open-time", type=int)
    ap.add_argument("--seq", type=int)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = reconstruir(Path(a.db), a.open_time, a.seq)
    if a.json:
        print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
        return 0 if all(r["comprobaciones"].values()) else 1  # type: ignore[union-attr]
    d = r["decision"]
    if not isinstance(d, dict):
        raise SystemExit("Registro de decisión con formato inesperado.")
    print(
        f"Bitácora #{r['bitacora']['seq']} · hash {r['bitacora']['hash'][:16]}… · {r['bitacora']['verificacion']}"
    )  # type: ignore[index]
    print(
        f"1. Velas cerradas: {d['velas']['n']} ({d['velas']['desde']} → {d['velas']['hasta']}) sha256 {d['velas']['sha256'][:16]}…"
    )
    lec = d["lectura"] or {}
    print(
        f"2. Lectura: régimen alcista={lec.get('regimen_alcista')} señal={lec.get('senal_entrada')} RSI={lec.get('rsi')} ATR={lec.get('atr')}"
    )
    print(
        f"   Features sha256 {d['features']['sha256'][:16]}… · modelo {d['modelo']['nombre']} v{d['modelo']['version']} usable={d['modelo']['usable']} p={d['modelo']['p']}"
    )
    voto = d.get("voto") or {}
    for ag in voto.get("agentes", []):
        print(
            f"3. Agente {ag['rol']:11s} {ag['voto']:9s} conf {ag['confianza']:.2f} · prompt v{ag['prompt_version']} {ag['prompt_sha256'][:10]}… · {ag['razon'][:70]}"
        )
    if voto.get("coordinacion"):
        print(f"4. Coordinador: {voto['coordinacion']['explicacion']} · pesos {d['pesos_agentes']}")
    for c in d.get("chequeos_riesgo") or []:
        print(f"5. Riesgo {'✓' if c['ok'] else '✗'} {c['nombre']}: {c['detalle']}")
    if d.get("tamano"):
        t = d["tamano"]
        print(
            f"6. Tamaño {t['metodo']}: {t['cantidad']} BTC · SL {t['sl']} · TP {t['tp']} · RR neto {t.get('rr_neto')}"
        )
    print(f"7. Acción: {d['accion']} — {d['motivo']}")
    if d.get("orden"):
        print(
            f"   Orden Paper: {d['orden']['lado']} {d['orden']['tipo']} {d['orden']['cantidad']} BTC SL {d['orden']['sl']} TP {d['orden']['tp']}"
        )
    for e in r["eventos_broker_posteriores"]:  # type: ignore[union-attr]
        print(f"8. Broker: {e['tipo']} {e.get('precio', '')} {e.get('motivo_salida', '')}")
    print("Comprobaciones:", r["comprobaciones"])
    return 0 if all(r["comprobaciones"].values()) else 1  # type: ignore[union-attr]


if __name__ == "__main__":
    sys.exit(main())
