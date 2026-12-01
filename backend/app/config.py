"""Configuración del agente.

- Secretos y rutas: variables de entorno (o `.env` en la raíz, que solo lee el servidor).
- Parámetros de estrategia, riesgo, costos y agentes: `config/*.yaml` (versionados; ver app.estrategia, app.riesgo_final…).

El LLM nunca recibe estos objetos: solo datos de mercado estructurados.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parents[2]


class ErrorConfiguracion(RuntimeError):
    """Configuración ausente o inválida; el mensaje indica cómo corregirla."""


class Ajustes(BaseSettings):
    """Variables de entorno del servidor."""

    model_config = SettingsConfigDict(env_file=RAIZ / ".env", env_file_encoding="utf-8", extra="ignore")

    agent_api_key: SecretStr = SecretStr("")
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    mexc_base_url: str = "https://api.mexc.com"
    symbol: str = "BTCUSDT"
    interval: str = "1d"
    db_path: str = ""  # vacío → data/agente_<modo>_<temporalidad>.db (un archivo por modo)
    run_mode: Literal["real", "replay"] = "replay"  # por defecto simulado y sin internet
    scheduler_activo: bool = True
    temporalidad: Literal["1h", "4h", "1d"] = "4h"
    escenario_costos: str = ""  # vacío → escenario_activo de config/costos.yaml
    replay_inicio: str = "2025-06-01"  # inicio de la prueba sellada del modelo

    def ruta_db(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else RAIZ / p


@lru_cache
def ajustes() -> Ajustes:
    return Ajustes()
