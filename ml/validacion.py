"""Particiones temporales: walk-forward (expansivo) con embargo + periodo final sellado. Nunca se mezcla al azar."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class Pliegue:
    entrenamiento: NDArray[np.int64]  # índices (ya purgados por el embargo)
    calibracion: NDArray[np.int64]
    prueba: NDArray[np.int64]


def walk_forward(
    indices_validos: NDArray[np.int64], k: int, embargo: int, frac_cal: float, min_entrenamiento: float = 0.4
) -> list[Pliegue]:
    """Divide el desarrollo en (1 + k) tramos: el primero (≥ min_entrenamiento) solo entrena; cada pliegue prueba un tramo.

    Entre entrenamiento→calibración y calibración→prueba se dejan `embargo` velas sin usar (purga de etiquetas solapadas).
    """
    idx = np.sort(indices_validos)
    n = len(idx)
    inicio_prueba = int(n * min_entrenamiento)
    cortes = np.linspace(inicio_prueba, n, k + 1).astype(int)
    pliegues = []
    for a, b in zip(cortes[:-1], cortes[1:], strict=False):
        prueba = idx[a:b]
        disponibles = idx[
            idx < prueba[0] - embargo
        ]  # purga: la etiqueta de t usa hasta t+H < inicio de la prueba
        n_cal = int(len(disponibles) * frac_cal)
        cal = disponibles[-n_cal:]
        ent = disponibles[disponibles < cal[0] - embargo]
        pliegues.append(Pliegue(ent, cal, prueba))
    return pliegues
