"""Paquete de ML del agente: triple barrera, walk-forward con embargo, modelos, calibración, líneas base y backtest.

Reproducible con un comando: `make ml` (semillas fijas; cada corrida queda en ml/registro/).
Usa las MISMAS features (`backend/app/features.py`) y el MISMO motor de ejecución que la app.
"""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ / "backend") not in sys.path:
    sys.path.insert(0, str(RAIZ / "backend"))
