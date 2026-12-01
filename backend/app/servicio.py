"""Ensambla el agente según el modo (real o replay) y el scheduler diario."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app import modelo as mod
from app.agente import Agente, FuenteMexc, FuenteReplay, Proponente, ResultadoCiclo
from app.config import RAIZ, Ajustes, ConfigAgente, ConfigRiesgo, cargar_agente, cargar_riesgo
from app.db import BaseDatos
from app.llm import ClienteOllama, ErrorLLM
from app.mexc import ClienteMexc

log = logging.getLogger(__name__)
DIA_MS = 86_400_000
CSV_REPLAY = RAIZ / "models" / "provisional" / "btcusdt_1d.csv"


@dataclass
class Servicio:
    modo: str  # "real" | "replay"
    db: BaseDatos
    agente: Agente
    predictor: mod.Predictor
    cfg: ConfigAgente
    riesgo: ConfigRiesgo
    llm: ClienteOllama | None = None
    replay_inicio: str | None = None
    proxima_ejecucion: str | None = None
    tareas: list[asyncio.Task[None]] = field(default_factory=list)

    # ---- reloj del replay: persiste en la BD para continuar tras un reinicio ----
    def reloj_replay(self) -> int:
        return int(self.db.estado("replay_reloj_ms", "0") or 0)

    def ciclo_manual(self) -> ResultadoCiclo:
        if self.modo == "replay":
            fuente = self.agente.fuente
            if not isinstance(fuente, FuenteReplay):
                raise RuntimeError("Modo replay sin fuente de replay; revisa crear_servicio().")
            actual = self.reloj_replay()
            siguiente = next((v for v in fuente.velas if v.close_time > actual), None)
            if siguiente is None:
                return ResultadoCiclo(False, "Replay terminado: no quedan velas históricas por procesar.")
            margen = self.cfg.margen_tras_cierre_min * 60_000
            self.db.fijar_estado(replay_reloj_ms=str(siguiente.close_time + margen))
        return self.agente.ciclo()


def crear_servicio(
    ajustes: Ajustes,
    *,
    llm: Proponente | None = None,
    usar_llm: bool = True,
    fuente_replay: FuenteReplay | None = None,
    replay_inicio: str = "2025-01-01",
    ruta_db: Path | None = None,
) -> Servicio:
    cfg, rsg = cargar_agente(), cargar_riesgo()
    predictor = mod.cargar()
    modo = ajustes.run_mode
    ruta = ruta_db or ajustes.ruta_db()
    if modo == "replay" and ruta.name == "agent.db":
        ruta = ruta.with_name("replay.db")  # nunca el mismo archivo que el modo real
    db = BaseDatos(ruta, modo, rsg.capital_inicial)
    cliente_llm: ClienteOllama | None = None
    if llm is None and usar_llm:
        cliente_llm = ClienteOllama(
            ajustes.ollama_host,
            ajustes.ollama_model,
            timeout_s=cfg.llm.timeout_s,
            reintentos=cfg.llm.reintentos_json,
        )
        llm = cliente_llm
    if modo == "replay":
        fuente = fuente_replay or FuenteReplay.desde_csv(CSV_REPLAY)
        srv_holder: dict[str, Servicio] = {}
        agente = Agente(
            db,
            fuente,
            predictor,
            llm if usar_llm else None,
            cfg,
            rsg,
            reloj_ms=lambda: srv_holder["s"].reloj_replay(),
        )
        s = Servicio(modo, db, agente, predictor, cfg, rsg, cliente_llm, replay_inicio)
        srv_holder["s"] = s
        if not db.estado("replay_reloj_ms"):
            inicio = datetime.fromisoformat(replay_inicio).replace(tzinfo=UTC)
            db.fijar_estado(replay_reloj_ms=str(int(inicio.timestamp() * 1000)), replay_inicio=replay_inicio)
        return s
    cliente = ClienteMexc(
        ajustes.mexc_base_url, reintentos=cfg.mexc.reintentos, espera_inicial_s=cfg.mexc.espera_inicial_s
    )
    agente = Agente(
        db, FuenteMexc(cliente, cfg.simbolo, cfg.intervalo), predictor, llm if usar_llm else None, cfg, rsg
    )
    return Servicio(modo, db, agente, predictor, cfg, rsg, cliente_llm)


def proxima_ejecucion(ahora: datetime, margen_min: int) -> datetime:
    """Siguiente cierre diario UTC (00:00) + margen."""
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=margen_min)
    return hoy if hoy > ahora else hoy + timedelta(days=1)


async def bucle_diario(s: Servicio) -> None:
    """Ejecuta el ciclo una vez al día tras el cierre UTC (solo modo real). No acelera la frecuencia."""
    while True:
        objetivo = proxima_ejecucion(datetime.now(UTC), s.cfg.margen_tras_cierre_min)
        s.proxima_ejecucion = objetivo.isoformat(timespec="minutes")
        await asyncio.sleep(max(1.0, (objetivo - datetime.now(UTC)).total_seconds()))
        try:
            r = await asyncio.to_thread(s.agente.ciclo)
            log.info("Ciclo programado: %s", r.mensaje)
        except (ErrorLLM, OSError, RuntimeError) as e:  # el ciclo ya registra sus errores conocidos
            s.db.registrar_error("scheduler", f"Fallo inesperado en el ciclo programado: {e}")
