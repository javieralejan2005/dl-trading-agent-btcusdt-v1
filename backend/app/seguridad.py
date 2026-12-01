"""Autenticación por API key (cabecera X-API-Key) con comparación en tiempo constante.

- Clave ausente → 401; clave incorrecta → 403. Ambos casos se registran (sin guardar la clave recibida).
- Si el servidor no tiene AGENT_API_KEY configurada → 503 con instrucciones (nunca se abre la API sin clave).
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable

from fastapi import HTTPException, Request, status

Registrar = Callable[[str, str, str], None]  # (codigo, mensaje, detalle)


def huella(valor: str) -> str:
    """Huella corta NO reversible para auditoría (nunca se registra la clave)."""
    return hashlib.sha256(valor.encode()).hexdigest()[:8]


def crear_dependencia(obtener_clave: Callable[[], str], registrar: Registrar) -> Callable[[Request], None]:
    def verificar(request: Request) -> None:
        esperada = obtener_clave()
        if not esperada:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "El servidor no tiene AGENT_API_KEY configurada. Defínela en .env (ver .env.example) y reinicia.",
            )
        recibida = request.headers.get("X-API-Key")
        origen = request.client.host if request.client else "desconocido"
        ruta = request.url.path
        if not recibida:
            registrar("auth_ausente", "Petición sin X-API-Key rechazada (401).", f"{origen} {ruta}")
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Falta la cabecera X-API-Key. Inicia sesión en la UI con la clave del servidor.",
            )
        if not hmac.compare_digest(recibida.encode(), esperada.encode()):
            registrar(
                "auth_incorrecta",
                "X-API-Key incorrecta rechazada (403).",
                f"{origen} {ruta} huella={huella(recibida)}",
            )
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Clave incorrecta. Verifica la clave e inténtalo de nuevo."
            )

    return verificar
