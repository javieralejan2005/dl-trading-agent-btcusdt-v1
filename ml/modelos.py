"""Modelos (ML clásico y DL) con escalado y calibración DENTRO del pliegue.

- `logistica`: estandarización + regresión logística (L2).
- `gbm`: HistGradientBoostingClassifier (árboles; no necesita escalado).
- `lstm`: LSTM pequeño (PyTorch, CPU, determinista) sobre secuencias de `secuencia` velas de features estandarizadas.
Calibración: isotónica si el tramo de calibración tiene ≥ 1000 muestras; si no, Platt (sigmoide). Regla fijada a priori.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

Arr = NDArray[np.float64]


@dataclass
class Calibrador:
    metodo: str
    modelo: Any

    def __call__(self, p: Arr) -> Arr:
        if self.metodo == "isotonica":
            return np.asarray(self.modelo.predict(p), dtype=float)
        z = np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))).reshape(-1, 1)
        return np.asarray(self.modelo.predict_proba(z)[:, 1], dtype=float)


def ajustar_calibrador(p: Arr, y: Arr) -> Calibrador:
    if len(p) >= 1000:
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(p, y)
        return Calibrador("isotonica", iso)
    z = np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))).reshape(-1, 1)
    return Calibrador("platt", LogisticRegression().fit(z, y))


@dataclass
class ModeloEntrenado:
    nombre: str
    base: Any
    calibrador: Calibrador
    segundos: float
    extra: dict[str, Any] = field(default_factory=dict)

    def predecir(self, X: Arr, idx: NDArray[np.int64]) -> Arr:
        return self.calibrador(self.crudo(X, idx))

    def crudo(self, X: Arr, idx: NDArray[np.int64]) -> Arr:
        if self.nombre == "lstm":
            return lstm_predecir(self.base, X, idx, self.extra)
        return np.asarray(self.base.predict_proba(X[idx])[:, 1], dtype=float)


def entrenar(
    nombre: str,
    X: Arr,
    y: Arr,
    ent: NDArray[np.int64],
    cal: NDArray[np.int64],
    semilla: int,
    cfg_lstm: dict[str, Any],
) -> ModeloEntrenado:
    t0 = time.perf_counter()
    if nombre == "logistica":
        base = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000)).fit(X[ent], y[ent])
        extra: dict[str, Any] = {}
    elif nombre == "gbm":
        base = HistGradientBoostingClassifier(
            max_depth=3,
            learning_rate=0.05,
            max_iter=200,
            min_samples_leaf=100,
            l2_regularization=1.0,
            random_state=semilla,
        ).fit(X[ent], y[ent])
        extra = {}
    elif nombre == "lstm":
        base, extra = lstm_entrenar(X, y, ent, semilla, cfg_lstm)
    else:
        raise ValueError(nombre)
    m = ModeloEntrenado(nombre, base, Calibrador("identidad", None), 0.0, extra)
    m.calibrador = ajustar_calibrador(m.crudo(X, cal), y[cal])
    m.segundos = time.perf_counter() - t0
    return m


# ----------------------------------------------------------------------------- LSTM (PyTorch)
def _secuencias(Xs: Arr, idx: NDArray[np.int64], L: int) -> Arr:
    return np.stack([Xs[i - L + 1 : i + 1] for i in idx]).astype(np.float32)


def lstm_entrenar(
    X: Arr, y: Arr, ent: NDArray[np.int64], semilla: int, cfg: dict[str, Any]
) -> tuple[Any, dict[str, Any]]:
    import torch
    from torch import nn

    torch.manual_seed(semilla)
    np.random.seed(semilla)
    torch.use_deterministic_algorithms(True)
    L = int(cfg["secuencia"])
    ent = ent[ent >= L - 1]
    media, desv = (
        np.nanmean(X[ent], axis=0),
        np.nanstd(X[ent], axis=0) + 1e-9,
    )  # escalado SOLO con el entrenamiento
    Xs = np.nan_to_num((X - media) / desv)
    corte = int(len(ent) * 0.85)  # validación interna temporal para early stopping
    tr, va = ent[:corte], ent[corte:]

    class Red(nn.Module):
        def __init__(self, k: int, h: int) -> None:
            super().__init__()
            self.lstm = nn.LSTM(k, h, batch_first=True)
            self.sal = nn.Linear(h, 1)

        def forward(self, x: Any) -> Any:
            o, _ = self.lstm(x)
            return self.sal(o[:, -1]).squeeze(-1)

    red = Red(X.shape[1], int(cfg["oculto"]))
    opt = torch.optim.Adam(red.parameters(), lr=float(cfg["lr"]))
    perdida = nn.BCEWithLogitsLoss()
    xtr, ytr = torch.tensor(_secuencias(Xs, tr, L)), torch.tensor(y[tr].astype(np.float32))
    xva, yva = torch.tensor(_secuencias(Xs, va, L)), torch.tensor(y[va].astype(np.float32))
    mejor, estado, sin_mejora = np.inf, None, 0
    g = torch.Generator().manual_seed(semilla)
    for _ in range(int(cfg["epocas"])):
        red.train()
        for lote in torch.randperm(len(xtr), generator=g).split(int(cfg["lote"])):
            opt.zero_grad()
            perdida(red(xtr[lote]), ytr[lote]).backward()
            opt.step()
        red.eval()
        with torch.no_grad():
            pv = float(perdida(red(xva), yva))
        if pv < mejor - 1e-4:
            mejor, estado, sin_mejora = pv, {k: v.clone() for k, v in red.state_dict().items()}, 0
        else:
            sin_mejora += 1
            if sin_mejora >= int(cfg["paciencia"]):
                break
    if estado is not None:
        red.load_state_dict(estado)
    return red, {"media": media, "desv": desv, "L": L, "val_logloss": mejor}


def lstm_predecir(red: Any, X: Arr, idx: NDArray[np.int64], extra: dict[str, Any]) -> Arr:
    import torch

    Xs = np.nan_to_num((X - extra["media"]) / extra["desv"])
    red.eval()
    with torch.no_grad():
        return np.asarray(
            torch.sigmoid(red(torch.tensor(_secuencias(Xs, idx, extra["L"])))).numpy(), dtype=float
        )
