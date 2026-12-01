"""Cliente de datos PÚBLICOS de MEXC (solo lectura).

Este módulo solo sabe hacer `GET /api/v3/klines`. No firma peticiones, no tiene clave y no
existe ningún método para crear órdenes: la lista blanca `RUTAS_PERMITIDAS` lo garantiza.

Notas de la API (verificadas contra api.mexc.com el 2026-12-01):
- `limit` máximo efectivo = 500 aunque se pida más.
- `endTime` SOLO se respeta si va con `startTime`; sin él la API devuelve siempre las 500 más recientes.
  Por eso se pide una ventana [endTime − 500 velas + 1 ms, endTime] y se pagina hacia atrás.
- Formato de cada vela: [open_time, open, high, low, close, volume, close_time, quote_volume].
- La última vela devuelta suele estar ABIERTA (close_time > ahora): se descarta.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

log = logging.getLogger(__name__)

RUTAS_PERMITIDAS = frozenset({"/api/v3/klines"})
SIMBOLOS_PERMITIDOS = frozenset({"BTCUSDT"})
INTERVALOS_MS = {"1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}
# Nombre que espera la API de MEXC (verificado 2026-12-01: "1h" da "Invalid interval"; se usa "60m")
INTERVALOS_API = {"1h": "60m", "4h": "4h", "1d": "1d"}
MAX_VELAS_POR_PETICION = 500


class ErrorDatos(RuntimeError):
    """Error de datos de mercado. `codigo` permite clasificarlo en la UI y en la base de datos."""

    def __init__(self, codigo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


@dataclass(frozen=True)
class Vela:
    open_time: int  # ms UTC
    open: float
    high: float
    low: float
    close: float
    volume: float
    close_time: int  # ms UTC

    @property
    def fecha_hora(self) -> str:
        return datetime.fromtimestamp(self.open_time / 1000, UTC).isoformat(timespec="minutes")

    @property
    def fecha(self) -> str:
        return datetime.fromtimestamp(self.open_time / 1000, UTC).date().isoformat()


def ahora_ms() -> int:
    return int(time.time() * 1000)


def _parsear(fila: object) -> Vela:
    if not isinstance(fila, list) or len(fila) < 7:
        raise ErrorDatos("formato", f"Vela con formato inesperado: {fila!r:.120}")
    try:
        v = Vela(
            open_time=int(fila[0]),
            open=float(fila[1]),
            high=float(fila[2]),
            low=float(fila[3]),
            close=float(fila[4]),
            volume=float(fila[5]),
            close_time=int(fila[6]),
        )
    except (TypeError, ValueError) as e:
        raise ErrorDatos("formato", f"Vela con valores no numéricos: {fila!r:.120}") from e
    if min(v.open, v.high, v.low, v.close) <= 0 or v.low > v.high:
        raise ErrorDatos("formato", f"Vela con precios incoherentes en {v.fecha}.")
    return v


class ClienteMexc:
    """Cliente con reintentos limitados y espera creciente (1, 2, 4, 8 s por defecto)."""

    def __init__(
        self,
        base_url: str = "https://api.mexc.com",
        *,
        reintentos: int = 4,
        espera_inicial_s: float = 1.0,
        timeout_s: float = 10.0,
        transport: httpx.BaseTransport | None = None,
        dormir: Callable[[float], None] = time.sleep,
        reloj_ms: Callable[[], int] = ahora_ms,
    ) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=timeout_s, transport=transport)
        self.reintentos = reintentos
        self.espera_inicial_s = espera_inicial_s
        self._dormir = dormir
        self._reloj_ms = reloj_ms
        self.esperas: list[float] = []  # para auditoría/pruebas

    def close(self) -> None:
        self._http.close()

    def _get(self, ruta: str, params: dict[str, str | int]) -> object:
        if ruta not in RUTAS_PERMITIDAS:
            raise ErrorDatos(
                "ruta_prohibida", f"Ruta {ruta} no permitida: este cliente solo lee velas públicas."
            )
        ultimo = ""
        for intento in range(self.reintentos + 1):
            try:
                r = self._http.get(ruta, params=params)
            except httpx.TimeoutException:
                ultimo = "MEXC no respondió a tiempo (timeout)."
            except httpx.TransportError as e:
                ultimo = f"No hay conexión con MEXC ({type(e).__name__})."
            else:
                if r.status_code == 200:
                    try:
                        return r.json()
                    except ValueError:
                        ultimo = "MEXC devolvió una respuesta que no es JSON."
                elif r.status_code == 429:
                    ultimo = "MEXC limitó la tasa de peticiones (HTTP 429)."
                elif r.status_code >= 500:
                    ultimo = f"MEXC tiene un error interno (HTTP {r.status_code})."
                else:
                    raise ErrorDatos(
                        "peticion_invalida",
                        f"MEXC rechazó la petición (HTTP {r.status_code}): {r.text[:200]}. "
                        "Revisa símbolo e intervalo en config/agent.yaml.",
                    )
                if r.status_code == 429:
                    espera = self._espera(intento, r.headers.get("Retry-After"))
                    if intento < self.reintentos:
                        log.warning("MEXC 429; esperando %.1f s", espera)
                        self.esperas.append(espera)
                        self._dormir(espera)
                    continue
            if intento < self.reintentos:
                espera = self._espera(intento, None)
                log.warning("%s Reintento %d/%d en %.1f s", ultimo, intento + 1, self.reintentos, espera)
                self.esperas.append(espera)
                self._dormir(espera)
        codigo = "limite_tasa" if "429" in ultimo else "api_no_disponible"
        raise ErrorDatos(
            codigo,
            f"{ultimo} Se agotaron {self.reintentos} reintentos (esperas {self.esperas}). "
            "Se pausan nuevas decisiones; revisa tu conexión o el estado de MEXC y reanuda desde la UI.",
        )

    def _espera(self, intento: int, retry_after: str | None) -> float:
        base: float = self.espera_inicial_s * (2**intento)
        if retry_after:
            try:
                return float(min(max(base, float(retry_after)), 60.0))
            except ValueError:
                return base
        return base

    def vela_en_curso(self, simbolo: str = "BTCUSDT", intervalo: str = "1d") -> Vela | None:
        """Vela EN CURSO (abierta) solo para mostrarla en la UI etiquetada «en curso». NUNCA se usa para decidir."""
        datos = self._get(
            "/api/v3/klines", {"symbol": simbolo, "interval": INTERVALOS_API[intervalo], "limit": 1}
        )
        if not isinstance(datos, list) or not datos:
            return None
        v = _parsear(datos[-1])
        return v if v.close_time > self._reloj_ms() else None

    def velas(
        self,
        simbolo: str = "BTCUSDT",
        intervalo: str = "1d",
        cantidad: int = 60,
        end_time: int | None = None,
        validar: bool = True,
    ) -> list[Vela]:
        """Devuelve hasta `cantidad` velas CERRADAS, de la más antigua a la más reciente.

        Pagina hacia atrás: cada petición trae ≤ 500 velas y la siguiente usa
        endTime = open_time de la vela más antigua − 1 ms.
        """
        if simbolo not in SIMBOLOS_PERMITIDOS:
            raise ErrorDatos(
                "simbolo", f"Símbolo {simbolo!r} no permitido (solo {sorted(SIMBOLOS_PERMITIDOS)})."
            )
        if intervalo not in INTERVALOS_MS:
            raise ErrorDatos(
                "intervalo", f"Intervalo {intervalo!r} no soportado (solo {sorted(INTERVALOS_MS)})."
            )
        if cantidad <= 0:
            raise ErrorDatos("cantidad", "La cantidad de velas debe ser positiva.")
        ahora = self._reloj_ms()
        fin = end_time if end_time is not None else ahora
        paso = INTERVALOS_MS[intervalo]
        acumuladas: dict[int, Vela] = {}
        primera = True
        while len(acumuladas) < cantidad:
            lote = min(MAX_VELAS_POR_PETICION, cantidad - len(acumuladas) + 1)  # +1: posible vela abierta
            params: dict[str, str | int] = {
                "symbol": simbolo,
                "interval": INTERVALOS_API[intervalo],
                "limit": lote,
            }
            if primera and end_time is None:
                pass  # sin ventana: la API devuelve las `lote` más recientes
            else:
                params |= {"startTime": max(0, fin - lote * paso + 1), "endTime": fin}
            primera = False
            datos = self._get("/api/v3/klines", params)
            if not isinstance(datos, list):
                raise ErrorDatos("formato", f"Respuesta inesperada de MEXC: {str(datos)[:200]}")
            if not datos:
                break  # no hay más historia
            nuevas = [_parsear(f) for f in datos]
            for v in nuevas:
                if v.close_time <= ahora and v.open_time <= fin:  # solo velas cerradas
                    acumuladas[v.open_time] = v
            mas_antigua = min(v.open_time for v in nuevas)
            if mas_antigua - 1 >= fin:
                break  # la API no retrocedió: evitar bucle infinito
            fin = mas_antigua - 1
        ordenadas = sorted(acumuladas.values(), key=lambda v: v.open_time)[-cantidad:]
        if validar:
            validar_serie(ordenadas, intervalo)
        return ordenadas


def validar_serie(velas: list[Vela], intervalo: str = "1d") -> None:
    """Orden estrictamente creciente, sin huecos ni duplicados, duración exacta del intervalo."""
    paso = INTERVALOS_MS[intervalo]
    for a, b in zip(velas, velas[1:], strict=False):
        if b.open_time <= a.open_time:
            raise ErrorDatos("orden", f"Velas desordenadas o duplicadas en {b.fecha}.")
        if b.open_time - a.open_time != paso:
            raise ErrorDatos("hueco", f"Falta al menos una vela entre {a.fecha} y {b.fecha}.")
    for v in velas:
        if v.close_time - v.open_time not in (paso, paso - 1):
            raise ErrorDatos("intervalo", f"La vela {v.fecha} no dura un intervalo {intervalo}.")


def detectar_huecos(velas: list[Vela], intervalo: str = "1d") -> list[tuple[str, str, int]]:
    """Huecos (sin rellenar): (vela anterior, vela siguiente, velas faltantes) en UTC."""
    paso = INTERVALOS_MS[intervalo]
    huecos = []
    for a, b in zip(velas, velas[1:], strict=False):
        if b.open_time - a.open_time != paso:
            huecos.append((a.fecha_hora, b.fecha_hora, (b.open_time - a.open_time) // paso - 1))
    return huecos


def validar_antiguedad(ultima: Vela, ahora: int, max_horas: float) -> None:
    """Rechaza el dato si la última vela cerrada es más vieja que `max_horas`."""
    edad_h = (ahora - ultima.close_time) / 3_600_000
    if edad_h > max_horas:
        raise ErrorDatos(
            "dato_atrasado",
            f"La última vela cerrada ({ultima.fecha}) tiene {edad_h:.1f} h de antigüedad "
            f"(máximo {max_horas:g} h). No se decide con datos atrasados; revisa la fuente de datos.",
        )
