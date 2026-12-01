"""Dobles de prueba: API de MEXC simulada que imita sus límites reales."""

from __future__ import annotations

import json
import math

import httpx

DIA = 86_400_000
T0 = 1_704_067_200_000  # 2024-01-01 00:00 UTC


def serie_precios(n: int, p0: float = 40_000.0, semilla: int = 7) -> list[float]:
    """Precios deterministas (sin aleatoriedad global) con tendencia y ciclo."""
    precios = [p0]
    for i in range(1, n):
        r = 0.0004 + 0.02 * math.sin(i * 0.37 + semilla) * math.cos(i * 0.11)
        precios.append(precios[-1] * (1 + r))
    return precios


def filas_klines(n: int, inicio: int = T0) -> list[list[object]]:
    precios = serie_precios(n + 1)
    filas: list[list[object]] = []
    for i in range(n):
        o, c = precios[i], precios[i + 1]
        filas.append(
            [
                inicio + i * DIA,
                f"{o:.2f}",
                f"{max(o, c) * 1.01:.2f}",
                f"{min(o, c) * 0.99:.2f}",
                f"{c:.2f}",
                "100.0",
                inicio + (i + 1) * DIA,
                "1000.0",
            ]
        )
    return filas


class MexcSimulada:
    """Imita /api/v3/klines tal como se comportó la API real (2026-12-01): máx. 500 por petición;
    `endTime` sin `startTime` se IGNORA (devuelve las más recientes); con ambos devuelve la ventana
    desde startTime. Incluye la vela abierta. Permite inyectar fallos por petición."""

    def __init__(self, filas: list[list[object]], fallos: list[int | str] | None = None) -> None:
        self.filas = filas
        self.fallos = list(fallos or [])  # p. ej. [429, 500, "timeout"]
        self.peticiones: list[dict[str, str]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        params = dict(req.url.params)
        self.peticiones.append({"path": req.url.path, "method": req.method, **params})
        if self.fallos:
            f = self.fallos.pop(0)
            if f == "timeout":
                raise httpx.ReadTimeout("simulado", request=req)
            if f == "conexion":
                raise httpx.ConnectError("simulado", request=req)
            if f == "basura":
                return httpx.Response(200, text="<html>mantenimiento</html>")
            assert isinstance(f, int)
            return httpx.Response(f, json={"msg": "simulado"})
        if req.url.path != "/api/v3/klines":
            return httpx.Response(404)
        limite = min(int(params.get("limit", 500)), 500)
        if "startTime" not in params:
            return httpx.Response(200, content=json.dumps(self.filas[-limite:]))
        ini, fin = int(params["startTime"]), int(params.get("endTime", 10**15))
        elegibles = [f for f in self.filas if ini <= int(str(f[0])) <= fin]
        return httpx.Response(200, content=json.dumps(elegibles[:limite]))

    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)
