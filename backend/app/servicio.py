"""Fábrica del servicio por modo y tareas de fondo (scheduler y vela en curso).

Modos (cada uno con su propio archivo SQLite; nunca se mezclan):
- `real`: velas de MEXC en vivo (datos públicos), ciclo automático tras cada cierre de vela + margen. Ejecución PAPER.
- `replay`: velas históricas de `fixtures/ohlcv/` (sin internet ni claves de exchange), reloj simulado persistido; cada
  ciclo manual avanza UNA vela. Siempre etiquetado REPLAY.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agentes import cargar_config_agentes
from app.almacen import Almacen
from app.config import RAIZ, Ajustes
from app.datos import fixture
from app.ejecucion.tipos import cargar_costos
from app.estrategia import cargar_estrategia
from app.mexc import INTERVALOS_MS, ClienteMexc, ErrorDatos
from app.orquestador import (
    FuenteHistorica,
    FuenteMexcVivo,
    Orquestador,
    ResultadoCiclo,
    cargar_modelo,
    crear_llm,
)
from app.riesgo_final import cargar_config_riesgo

log = logging.getLogger(__name__)


@dataclass
class Servicio:
    modo: str
    orq: Orquestador
    clave: str
    clave_efimera: bool
    temporalidad: str
    proxima_ejecucion: str | None = None
    vela_en_curso: dict[str, Any] | None = None
    estado_fuente: str = "desconocido"
    tareas: list[asyncio.Task[None]] = field(default_factory=list)

    def reloj_replay(self) -> int:
        return int(self.orq.db.get("replay_reloj_ms", 0))

    def ciclo_manual(self) -> ResultadoCiclo:
        if self.modo == "replay":
            fuente = self.orq.fuente
            if not isinstance(fuente, FuenteHistorica):
                raise RuntimeError("Modo replay sin fuente histórica.")
            actual = self.reloj_replay()
            siguiente = next((v for v in fuente.velas if v.close_time > actual), None)
            if siguiente is None:
                return ResultadoCiclo(False, "Replay terminado: no quedan velas históricas por procesar.", [])
            self.orq.db.set(replay_reloj_ms=siguiente.close_time + 5 * 60_000)
        return self.orq.ciclo()


def crear_servicio(aj: Ajustes, ruta_db: Path | None = None, llm: Any = "auto") -> Servicio:
    modo = aj.run_mode
    est = cargar_estrategia(temporalidad=aj.temporalidad)
    rsg = cargar_config_riesgo()
    costos = cargar_costos(aj.escenario_costos or None)
    cfg_ag = cargar_config_agentes()
    ruta = ruta_db or (aj.ruta_db() if aj.db_path else RAIZ / "data" / f"agente_{modo}_{est.temporalidad}.db")
    almacen = Almacen(ruta, modo)
    cliente_llm = crear_llm(aj.ollama_host, aj.ollama_model, cfg_ag.timeout_s) if llm == "auto" else llm
    modelo = cargar_modelo(est.temporalidad)
    clave = aj.agent_api_key.get_secret_value()
    efimera = False
    if modo == "replay":
        fuente = FuenteHistorica(fixture(est.temporalidad))
        holder: dict[str, Servicio] = {}
        orq = Orquestador(
            almacen,
            fuente,
            est,
            rsg,
            costos,
            cfg_ag,
            cliente_llm,
            modelo,
            reloj_ms=lambda: holder["s"].reloj_replay(),
        )
        if not clave:  # modo simulado SIN claves: clave efímera local (solo replay; nunca en real)
            clave, efimera = secrets.token_urlsafe(24), True
            destino = RAIZ / "data" / "clave_demo.txt"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(clave + "\n", encoding="utf-8")
            destino.chmod(0o600)
        s = Servicio(modo, orq, clave, efimera, est.temporalidad, estado_fuente="replay (fixtures locales)")
        holder["s"] = s
        if not almacen.get("replay_reloj_ms"):
            inicio = datetime.fromisoformat(aj.replay_inicio).replace(tzinfo=UTC)
            almacen.set(replay_reloj_ms=int(inicio.timestamp() * 1000), replay_inicio=aj.replay_inicio)
        return s
    cliente = ClienteMexc(aj.mexc_base_url)
    orq = Orquestador(
        almacen, FuenteMexcVivo(cliente, est.temporalidad), est, rsg, costos, cfg_ag, cliente_llm, modelo
    )
    return Servicio(modo, orq, clave, False, est.temporalidad, estado_fuente="MEXC REST")


def proxima_ejecucion(ahora: datetime, temporalidad: str, margen_min: int) -> datetime:
    """Siguiente cierre de vela (múltiplo UTC de la temporalidad) + margen."""
    paso = INTERVALOS_MS[temporalidad] // 1000
    t = int(ahora.timestamp())
    cierre = (t // paso) * paso + margen_min * 60
    if cierre <= t:
        cierre = ((t // paso) + 1) * paso + margen_min * 60
    return datetime.fromtimestamp(cierre, UTC)


async def bucle_programado(s: Servicio, margen_min: int = 5) -> None:
    """Modo real: un ciclo tras cada cierre de vela. No acelera la frecuencia."""
    while True:
        objetivo = proxima_ejecucion(datetime.now(UTC), s.temporalidad, margen_min)
        s.proxima_ejecucion = objetivo.isoformat(timespec="minutes")
        await asyncio.sleep(max(1.0, (objetivo - datetime.now(UTC)).total_seconds()))
        r = await asyncio.to_thread(s.orq.ciclo)
        log.info("Ciclo programado: %s", r.mensaje)


async def bucle_vela_en_curso(s: Servicio, cada_s: float = 15.0) -> None:
    """Modo real: sondeo de la vela EN CURSO solo para la UI (etiquetada «en curso»), con espera creciente si falla."""
    espera = cada_s
    while True:
        try:
            v = await asyncio.to_thread(s.orq.fuente.en_curso, 0)
            s.vela_en_curso = (
                None
                if v is None
                else {
                    "fecha": v.fecha_hora,
                    "open": v.open,
                    "high": v.high,
                    "low": v.low,
                    "close": v.close,
                    "en_curso": True,
                }
            )
            s.estado_fuente, espera = "MEXC REST (en vivo)", cada_s
            if s.vela_en_curso:
                s.orq._emitir("vela_en_curso", s.vela_en_curso)
        except ErrorDatos as e:
            s.estado_fuente = f"MEXC con problemas: {e.mensaje[:80]}"
            espera = min(espera * 2, 300)
        await asyncio.sleep(espera)
