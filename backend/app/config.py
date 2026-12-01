"""Configuración del agente.

- Secretos y rutas: variables de entorno (o `.env` en la raíz, que solo lee el servidor).
- Parámetros del agente y del riesgo: `config/agent.yaml` y `config/risk.yaml` (versionados).

El LLM nunca recibe estos objetos: solo datos de mercado estructurados.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, SecretStr, ValidationError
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
    db_path: str = "data/agent.db"
    run_mode: Literal["real", "replay"] = "real"
    scheduler_activo: bool = True

    def ruta_db(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else RAIZ / p


class ConfigLLM(BaseModel):
    reintentos_json: int = Field(default=2, ge=0, le=5)
    timeout_s: float = Field(default=30, gt=0, le=300)
    acciones_permitidas: list[str] = ["comprar", "mantener", "vender"]


class ConfigMexc(BaseModel):
    reintentos: int = Field(default=4, ge=0, le=6)
    espera_inicial_s: float = Field(default=1, ge=0, le=10)


class ConfigAgente(BaseModel):
    simbolo: Literal["BTCUSDT"] = "BTCUSDT"
    intervalo: Literal["1d"] = "1d"
    ventana_rendimientos: int = Field(default=20, ge=2)
    ejecucion: Literal["apertura_t+1"] = "apertura_t+1"
    margen_tras_cierre_min: int = Field(default=5, ge=0, le=720)
    fallos_para_pausar: int = Field(default=3, ge=1, le=20)
    llm: ConfigLLM = ConfigLLM()
    mexc: ConfigMexc = ConfigMexc()


class ConfigRiesgo(BaseModel):
    capital_inicial: float = Field(default=50_000, gt=0)
    costo_por_operacion: float = Field(default=0.0, ge=0, lt=0.05)
    apalancamiento: Literal[False] = False
    ventas_en_corto: Literal[False] = False
    max_exposicion_pct: float = Field(default=100, gt=0, le=100)
    perdida_diaria_max_pct: float = Field(default=5, gt=0, le=100)
    antiguedad_max_dato_horas: float = Field(default=36, gt=0)
    stop_policy: Literal["hold", "liquidate"] = "hold"
    deslizamiento_supuesto_pct: float = Field(default=0, ge=0, lt=5)
    llm_puede_contradecir_compra: Literal[False] = False
    tamano_minimo_btc: float = Field(default=0.000001, gt=0)
    precision_btc: int = Field(default=6, ge=0, le=8)
    monto_minimo_usdt: float = Field(default=1.0, ge=0)


def _leer_yaml(nombre: str) -> dict[str, object]:
    ruta = RAIZ / "config" / nombre
    try:
        datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ErrorConfiguracion(
            f"Falta {ruta}. Restáuralo desde el repositorio (git checkout config/)."
        ) from e
    except yaml.YAMLError as e:
        raise ErrorConfiguracion(f"{ruta} no es YAML válido: {e}") from e
    if not isinstance(datos, dict):
        raise ErrorConfiguracion(f"{ruta} debe contener un diccionario de claves.")
    return datos


def cargar_agente() -> ConfigAgente:
    try:
        return ConfigAgente.model_validate(_leer_yaml("agent.yaml"))
    except ValidationError as e:
        raise ErrorConfiguracion(f"config/agent.yaml inválido: {e}") from e


def cargar_riesgo() -> ConfigRiesgo:
    try:
        return ConfigRiesgo.model_validate(_leer_yaml("risk.yaml"))
    except ValidationError as e:
        raise ErrorConfiguracion(f"config/risk.yaml inválido: {e}") from e


@lru_cache
def ajustes() -> Ajustes:
    return Ajustes()
