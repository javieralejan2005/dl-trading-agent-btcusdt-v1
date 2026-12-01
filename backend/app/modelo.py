"""Carga del modelo predictivo y del umbral δ desde `models/` (sin reentrenar).

Prioridad:
1. Artefactos reales de los Avances (`regla_seleccionada_A3.json` + modelo indicado):
   - regresión lineal (`regresion_lineal.joblib` + `escalador_TR.joblib`): NO se importa TensorFlow;
   - red (MLP/LSTM, `checkpoints/*.keras` + `escaladores_avance2_TR.joblib`): promedio de 3 semillas.
2. Si no existen: modelo PROVISIONAL `models/provisional/modelo_provisional.json` (ver models/PROVISIONAL.md).
   Sus resultados NO se publican como finales.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from app.config import RAIZ
from app.variables import validar

DIR_MODELOS = RAIZ / "models"


class ErrorModelo(RuntimeError):
    """Artefacto ausente o inconsistente; el mensaje dice qué archivo revisar."""


class Predictor(Protocol):
    nombre: str
    version: str
    delta: float
    provisional: bool
    ventana: int

    def predecir(self, x: NDArray[np.float64]) -> float: ...


@dataclass
class PredictorLinealJSON:
    """Regresión lineal sobre rendimientos estandarizados (formato JSON, sin dependencias pesadas)."""

    media: NDArray[np.float64]
    desv: NDArray[np.float64]
    coef: NDArray[np.float64]
    intercepto: float
    delta: float
    version: str
    nombre: str = "regresion_lineal_provisional"
    provisional: bool = True
    ventana: int = 20
    meta: dict[str, Any] = field(default_factory=dict)

    def predecir(self, x: NDArray[np.float64]) -> float:
        validar(x, self.ventana)
        z = (x - self.media) / self.desv
        y = float(z @ self.coef + self.intercepto)
        if not math.isfinite(y):
            raise ErrorModelo("El pronóstico no es finito; revisa los artefactos del modelo.")
        return y


@dataclass
class PredictorExterno:
    """Envuelve modelos reales (scikit-learn o Keras). Para redes promedia las semillas."""

    modelos: list[Any]
    escalador_x: Any | None
    escalador_y: Any | None
    delta: float
    version: str
    nombre: str
    provisional: bool = False
    ventana: int = 20

    def predecir(self, x: NDArray[np.float64]) -> float:
        validar(x, self.ventana)
        entrada = x.reshape(1, -1)
        if self.escalador_x is not None:
            entrada = self.escalador_x.transform(entrada)
        salidas = []
        for m in self.modelos:
            e = entrada.reshape(1, self.ventana, 1) if "lstm" in self.nombre.lower() else entrada
            pred = m.predict(e, verbose=0) if hasattr(m, "layers") else m.predict(e)
            salidas.append(float(np.asarray(pred).reshape(-1)[0]))
        y = float(np.mean(salidas))
        if self.escalador_y is not None:
            y = float(self.escalador_y.inverse_transform(np.array([[y]]))[0, 0])
        if not math.isfinite(y):
            raise ErrorModelo("El pronóstico no es finito; revisa los artefactos del modelo.")
        return y


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _leer_regla(p: Path) -> tuple[str, float]:
    try:
        regla = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErrorModelo(f"No pude leer {p.name}: {e}") from e
    modelo = str(regla.get("modelo") or regla.get("modelo_elegido") or "")
    delta = regla.get("delta", regla.get("umbral"))
    if not modelo or not isinstance(delta, int | float):
        raise ErrorModelo(f"{p.name} debe tener 'modelo' y 'delta' (o 'umbral') numérico.")
    return modelo, float(delta)


def _cargar_real(d: Path) -> Predictor:
    modelo, delta = _leer_regla(d / "regla_seleccionada_A3.json")
    try:
        import joblib  # importación diferida: solo con artefactos reales
    except ImportError as e:
        raise ErrorModelo("Instala scikit-learn y joblib: pip install -e 'backend[modelo]'.") from e
    version = _sha(d / "regla_seleccionada_A3.json")
    if "lineal" in modelo.lower():
        archivo = d / "regresion_lineal.joblib"
        if not archivo.exists():
            raise ErrorModelo("Falta models/regresion_lineal.joblib (Avance 1).")
        esc = d / "escalador_TR.joblib"
        return PredictorExterno(
            modelos=[joblib.load(archivo)],
            escalador_x=joblib.load(esc) if esc.exists() else None,
            escalador_y=None,
            delta=delta,
            version=f"{version}-{_sha(archivo)}",
            nombre="regresion_lineal",
        )
    checkpoints = sorted((d / "checkpoints").glob(f"*{modelo.lower()}*.keras"))
    if len(checkpoints) < 3:
        raise ErrorModelo(
            f"Se esperaban 3 checkpoints (semillas) de '{modelo}' en models/checkpoints/; "
            f"hay {len(checkpoints)}."
        )
    try:
        import keras
    except ImportError as e:
        raise ErrorModelo("El modelo elegido es una red: instala tensorflow (pip install tensorflow).") from e
    escaladores = joblib.load(d / "escaladores_avance2_TR.joblib")
    ex = escaladores.get("x") if isinstance(escaladores, dict) else escaladores
    ey = escaladores.get("y") if isinstance(escaladores, dict) else None
    return PredictorExterno(
        modelos=[keras.models.load_model(c) for c in checkpoints[:3]],
        escalador_x=ex,
        escalador_y=ey,
        delta=delta,
        version=version,
        nombre=modelo,
    )


def cargar_provisional(archivo: Path) -> PredictorLinealJSON:
    try:
        m = json.loads(archivo.read_text(encoding="utf-8"))
        p = PredictorLinealJSON(
            media=np.asarray(m["media_x"], dtype=np.float64),
            desv=np.asarray(m["desv_x"], dtype=np.float64),
            coef=np.asarray(m["coef"], dtype=np.float64),
            intercepto=float(m["intercepto"]),
            delta=float(m["delta"]),
            ventana=int(m["ventana"]),
            version=f"provisional-{_sha(archivo)}",
            meta={k: v for k, v in m.items() if k not in {"media_x", "desv_x", "coef"}},
        )
    except FileNotFoundError as e:
        raise ErrorModelo(
            f"No hay artefactos reales ni modelo provisional ({archivo}). "
            "Copia los artefactos a models/ o ejecuta scripts/crear_modelo_provisional.py."
        ) from e
    except (KeyError, ValueError, TypeError) as e:
        raise ErrorModelo(f"{archivo.name} está incompleto o corrupto: {e}") from e
    if not (p.media.shape == p.desv.shape == p.coef.shape == (p.ventana,)) or np.any(p.desv <= 0):
        raise ErrorModelo(f"{archivo.name}: dimensiones inconsistentes o desviaciones no positivas.")
    return p


def cargar(d: Path = DIR_MODELOS) -> Predictor:
    if (d / "regla_seleccionada_A3.json").exists():
        return _cargar_real(d)
    return cargar_provisional(d / "provisional" / "modelo_provisional.json")


def senal(y_hat: float, delta: float) -> str:
    """Regla del Avance 3: comprar si ŷ > δ; en otro caso efectivo/cerrar."""
    return "comprar" if y_hat > delta else "efectivo"
