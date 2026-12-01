"""Agentes de IA con ROL ÚNICO (técnico, riesgo, analista, sentimiento-proxy) y COORDINADOR determinista.

Jerarquía: regla técnica + riesgo determinista proponen y limitan; los agentes solo votan confirmar / vetar / abstener;
el coordinador combina los votos con pesos; el riesgo determinista conserva el veto vinculante. Ningún objeto que reciben
los agentes permite crear órdenes ni cambiar tamaños o límites (solo datos serializados).

Robustez: tiempo máximo por consulta; si Ollama cae, tarda o devuelve basura → ABSTENCIÓN de ese agente. Si todos se
abstienen → DECISIÓN DETERMINISTA DE RESPALDO (regla + modelo + riesgo, es decir, confirmar lo que el riesgo ya aprobó).
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol

import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import indicadores as I
from app.config import RAIZ
from app.ejecucion.bucle import ContextoEntrada, VotoDecisor
from app.llm import ErrorLLM
from app.metricas import wilson
from app.seguridad_prompt import Prompt, bloque_datos, cargar_prompt, filtrar_texto

ROLES = ("tecnico", "riesgo", "analista", "sentimiento")
Voto = Literal["confirmar", "vetar", "abstener"]


class SalidaAgente(BaseModel):
    """Esquema de salida validado (Pydantic). Campos extra prohibidos."""

    model_config = ConfigDict(extra="forbid")
    voto: Voto
    confianza: float = Field(ge=0, le=1)
    razon: str = Field(min_length=1, max_length=600)
    evidencia: list[str] = Field(default_factory=list, max_length=8)


ESQUEMA_AGENTE: dict[str, object] = {
    "type": "object",
    "properties": {
        "voto": {"type": "string", "enum": ["confirmar", "vetar", "abstener"]},
        "confianza": {"type": "number", "minimum": 0, "maximum": 1},
        "razon": {"type": "string"},
        "evidencia": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
    },
    "required": ["voto", "confianza", "razon", "evidencia"],
}


class ConfigAgentes(BaseModel):
    activo: bool = True
    timeout_s: float = Field(default=45, gt=0, le=300)
    pesos_iniciales: dict[str, float] = {r: 0.25 for r in ROLES}
    piso_peso: float = Field(default=0.10, ge=0, le=0.25)
    min_operaciones_ajuste: int = Field(default=20, ge=5)
    veto_fuerte_confianza: float = Field(default=0.85, gt=0.5, le=1)
    titulares_activo: bool = False  # fuente externa opcional, desactivada por defecto (datos no confiables)


def cargar_config_agentes() -> ConfigAgentes:
    ruta = RAIZ / "config" / "agentes.yaml"
    return ConfigAgentes.model_validate(
        yaml.safe_load(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
    )


@dataclass
class ResultadoAgente:
    rol: str
    voto: Voto
    confianza: float
    razon: str
    evidencia: list[str]
    valido: bool  # False → abstención por fallo
    latencia_ms: float | None
    prompt_version: str
    prompt_sha256: str
    datos_sha256: str
    alertas: list[str] = field(default_factory=list)
    error: str | None = None


class Consultor(Protocol):
    modelo: str

    def consultar(
        self, sistema: str, usuario: str, esquema: dict[str, object], timeout_s: float, reintentos: int = 0
    ) -> tuple[str, float]: ...


# ----------------------------------------------------------------------------- datos por rol (deterministas)
def datos_por_rol(ctx: ContextoEntrada, extra: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Construye el bloque de datos de cada rol a partir del contexto. Solo números y etiquetas generadas por el código."""
    lec = ctx.lectura
    velas = ctx.velas
    c = np.array([v.close for v in velas])
    vol = np.array([v.volume for v in velas])
    o = np.array([v.open for v in velas])
    h, l = np.array([v.high for v in velas]), np.array([v.low for v in velas])
    sube = c > o
    consecutivas = 0
    for x in sube[::-1]:
        if not x:
            break
        consecutivas += 1
    lv = np.log(np.maximum(vol[-20:], 1e-12))
    rango = (h - l) / c
    sma200 = I.sma(c, 200)[-1] if len(c) >= 200 else math.nan

    def rend(k: int) -> float | None:
        return float(c[-1] / c[-1 - k] - 1) if len(c) > k else None

    b = ctx.bracket
    comun = {
        "simbolo": "BTCUSDT",
        "vela_t": extra.get("fecha_vela"),
        "temporalidad": extra.get("temporalidad"),
        "cierre": round(lec.cierre, 2),
    }
    return {
        "tecnico": {
            **comun,
            "rsi14": round(lec.rsi, 2),
            "macd_histograma": round(lec.macd_hist, 2),
            "adx14": round(lec.adx, 2),
            "dist_sma20_pct": round(100 * (lec.cierre / lec.sma_corta - 1), 3),
            "dist_sma50_pct": round(100 * (lec.cierre / lec.sma_larga - 1), 3),
            "pendiente_sma50_pct": round(100 * (lec.sma_larga / lec.sma_larga_previa - 1), 3),
            "posicion_bollinger": round((lec.cierre - lec.bb_inf) / (lec.bb_sup - lec.bb_inf), 3)
            if lec.bb_sup > lec.bb_inf
            else None,
            "dist_vwap20_pct": round(100 * (lec.cierre / lec.vwap - 1), 3),
        },
        "riesgo": {
            **comun,
            "sl": ctx.sl,
            "tp": ctx.tp,
            "sl_en_atr": round((lec.cierre - ctx.sl) / lec.atr, 2),
            "tp_en_atr": round((ctx.tp - lec.cierre) / lec.atr, 2),
            "rr_neto": round(b.get("rr_neto", 0), 3),
            "acierto_equilibrio": round(b.get("acierto_equilibrio", 0), 3),
            "atr_relativo_pct": round(100 * lec.atr / lec.cierre, 3),
            "drawdown_actual_pct": extra.get("drawdown_pct"),
            "racha_perdidas": extra.get("racha"),
            "acierto_historico_regla": extra.get("acierto_regla"),
        },
        "analista": {
            **comun,
            "probabilidad_modelo": extra.get("p_modelo"),
            "modelo_utilizable": extra.get("modelo_usable", False),
            "acierto_historico_regla": extra.get("acierto_regla"),
            "wilson95_regla": extra.get("wilson_regla"),
            "regimen_alcista": lec.regimen_alcista,
            "rend_20_velas_pct": _pct(rend(20)),
            "rend_60_velas_pct": _pct(rend(60)),
            "dist_sma200_pct": None if math.isnan(sma200) else round(100 * (c[-1] / sma200 - 1), 2),
        },
        "sentimiento": {
            **comun,
            "fuente": "PROXY de precio/volumen (no hay noticias)",
            "volumen_z20": round(float((lv[-1] - lv.mean()) / (lv.std(ddof=1) + 1e-12)), 3),
            "fraccion_volumen_velas_alcistas_20": round(
                float(vol[-20:][sube[-20:]].sum()) / max(float(vol[-20:].sum()), 1e-12), 3
            ),
            "velas_alcistas_consecutivas": consecutivas,
            "expansion_rango": round(float(rango[-1]) / max(float(np.mean(rango[-20:])), 1e-12), 3),
            **({"titulares": extra["titulares"]} if extra.get("titulares") else {}),
        },
    }


def _pct(x: float | None) -> float | None:
    return None if x is None else round(100 * x, 2)


def _sha(obj: Any) -> str:
    import hashlib

    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def consultar_agente(
    rol: str, datos: dict[str, Any], llm: Consultor | None, comun: Prompt, prompt: Prompt, timeout_s: float
) -> ResultadoAgente:
    dh = _sha(datos)

    def abstencion(error: str, lat: float | None = None) -> ResultadoAgente:
        return ResultadoAgente(
            rol,
            "abstener",
            0.0,
            f"Abstención por fallo del agente: {error}",
            [],
            False,
            lat,
            prompt.version,
            prompt.sha256,
            dh,
            error=error,
        )

    if llm is None:
        return abstencion("LLM desactivado")
    sistema = f"{comun.texto}\n\n{prompt.texto}"
    try:
        crudo, lat = llm.consultar(sistema, bloque_datos(datos), ESQUEMA_AGENTE, timeout_s)
    except ErrorLLM as e:
        return abstencion(f"{e.codigo}: {e.mensaje}")
    try:
        s = SalidaAgente.model_validate_json(crudo)
    except ValidationError as e:
        return abstencion(f"JSON inválido: {str(e).splitlines()[0][:160]}", lat)
    razon = filtrar_texto(s.razon)
    evid = [filtrar_texto(x, 200) for x in s.evidencia[:5]]
    alertas = razon.alertas + [a for x in evid for a in x.alertas]
    return ResultadoAgente(
        rol,
        s.voto,
        float(s.confianza),
        razon.texto,
        [x.texto for x in evid],
        True,
        lat,
        prompt.version,
        prompt.sha256,
        dh,
        alertas,
    )


# ----------------------------------------------------------------------------- coordinador determinista
@dataclass
class Coordinacion:
    veredicto: Literal["confirmar", "vetar"]
    puntuacion: float  # S ∈ [−1, 1]
    respaldo: bool  # True si todos se abstuvieron → decisión determinista de respaldo
    veto_fuerte: str | None
    pesos: dict[str, float]
    acuerdos: list[str]
    conflictos: list[str]
    p_base: float | None
    p_final: float | None
    explicacion: str


def coordinar(
    resultados: Sequence[ResultadoAgente], pesos: dict[str, float], cfg: ConfigAgentes, p_base: float | None
) -> Coordinacion:
    """S = Σ wᵢ·cᵢ·sᵢ / Σ wᵢ (solo agentes que no se abstienen; s = +1 confirmar, −1 vetar).

    Veredicto: vetar si S < 0 o si algún agente veta con confianza ≥ veto_fuerte; si todos se abstienen → respaldo
    determinista (confirmar, porque la regla y el riesgo ya aprobaron). p_final = clip(p_base · (1 + 0.5·S)) es informativa.
    """
    activos = [r for r in resultados if r.voto != "abstener"]
    conf = [r.rol for r in activos if r.voto == "confirmar"]
    vet = [r.rol for r in activos if r.voto == "vetar"]
    acuerdos = [f"Confirman: {', '.join(conf)}"] if conf else []
    if vet:
        acuerdos.append(f"Vetan: {', '.join(vet)}")
    conflictos = [f"{a} confirma y {b} veta" for a in conf for b in vet]
    if not activos:
        return Coordinacion(
            "confirmar",
            0.0,
            True,
            None,
            pesos,
            acuerdos,
            conflictos,
            p_base,
            p_base,
            "Todos los agentes se abstuvieron: decisión determinista de respaldo (regla + riesgo).",
        )
    den = sum(pesos.get(r.rol, 0) for r in activos)
    s = (
        sum(pesos.get(r.rol, 0) * r.confianza * (1 if r.voto == "confirmar" else -1) for r in activos) / den
        if den
        else 0.0
    )
    fuerte = next(
        (r.rol for r in activos if r.voto == "vetar" and r.confianza >= cfg.veto_fuerte_confianza), None
    )
    veredicto: Literal["confirmar", "vetar"] = "vetar" if s < 0 or fuerte else "confirmar"
    p_final = None if p_base is None else float(min(1.0, max(0.0, p_base * (1 + 0.5 * s))))
    expl = (
        f"S = Σ peso·confianza·voto / Σ pesos = {s:+.3f}; "
        + (f"veto fuerte de {fuerte} (confianza ≥ {cfg.veto_fuerte_confianza}); " if fuerte else "")
        + f"veredicto {veredicto}. p_final = p_base·(1 + 0.5·S) = {p_final if p_final is None else round(p_final, 4)}."
    )
    return Coordinacion(
        veredicto, float(s), False, fuerte, pesos, acuerdos, conflictos, p_base, p_final, expl
    )


def _con_piso(bruto: dict[str, float], piso: float) -> dict[str, float]:
    """Normaliza a suma 1 garantizando peso ≥ piso: los que quedan por debajo se fijan en el piso y el resto
    se reparte proporcionalmente entre los demás (iterativo)."""
    fijos: dict[str, float] = {}
    libres = dict(bruto)
    while True:
        resto = 1 - piso * len(fijos)
        total = sum(libres.values()) or 1.0
        prop = (
            {k: resto * v / total for k, v in libres.items()}
            if sum(libres.values())
            else {k: resto / len(libres) for k in libres}
        )
        bajos = [k for k, v in prop.items() if v < piso]
        if not bajos:
            return {k: round(v, 4) for k, v in {**{k: piso for k in fijos}, **prop}.items()}
        for k in bajos:
            fijos[k] = piso
            libres.pop(k)


def ajustar_pesos(
    auditoria: dict[str, tuple[int, int]], pesos: dict[str, float], cfg: ConfigAgentes
) -> tuple[dict[str, float], str]:
    """Regla documentada: peso ∝ cota inferior de Wilson del acierto de cada agente en operaciones CERRADAS
    (confirmar y PnL > 0, o vetar y PnL ≤ 0), con piso mínimo y normalización a 1. Solo con ≥ min_operaciones por agente."""
    if any(n < cfg.min_operaciones_ajuste for _, n in auditoria.values()) or not auditoria:
        return (
            pesos,
            f"Sin ajuste: hace falta ≥ {cfg.min_operaciones_ajuste} operaciones cerradas votadas por agente.",
        )
    bruto = {rol: wilson(ac, n)[0] for rol, (ac, n) in auditoria.items()}
    nuevos = _con_piso(bruto, cfg.piso_peso)
    return nuevos, "Pesos ∝ Wilson inferior del acierto por agente, con piso " + f"{cfg.piso_peso:g}."


class PanelAgentes:
    """Decisor para el bucle común: consulta los 4 agentes y coordina. Guarda el último detalle para la bitácora."""

    def __init__(
        self,
        llm: Consultor | None,
        cfg: ConfigAgentes,
        pesos: dict[str, float] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self.llm, self.cfg = llm, cfg
        self.pesos = dict(pesos or cfg.pesos_iniciales)
        self.comun = cargar_prompt("_comun")
        self.prompts = {r: cargar_prompt(r) for r in ROLES}
        self.extra = extra or {}

    def __call__(self, ctx: ContextoEntrada) -> VotoDecisor:
        t0 = time.perf_counter()
        datos = datos_por_rol(ctx, self.extra)
        res = [
            consultar_agente(
                r,
                datos[r],
                self.llm if self.cfg.activo else None,
                self.comun,
                self.prompts[r],
                self.cfg.timeout_s,
            )
            for r in ROLES
        ]
        co = coordinar(res, self.pesos, self.cfg, self.extra.get("p_modelo"))
        detalle = {
            "agentes": [asdict(r) for r in res],
            "coordinacion": asdict(co),
            "datos_por_rol": datos,
            "prompts": {
                "_comun": {"version": self.comun.version, "sha256": self.comun.sha256},
                **{r: {"version": p.version, "sha256": p.sha256} for r, p in self.prompts.items()},
            },
            "llm_modelo": getattr(self.llm, "modelo", None),
            "segundos": round(time.perf_counter() - t0, 2),
        }
        return VotoDecisor(co.veredicto == "confirmar", co.p_final, detalle)
