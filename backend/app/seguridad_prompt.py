"""Seguridad del prompt: prompts versionados con hash, delimitación de datos y filtro de instrucciones peligrosas.

- Cada prompt es un archivo en `prompts/` con cabecera YAML (`version`, `nombre`); su SHA-256 se registra en cada decisión.
- Los datos se envían como JSON entre las marcas <<<DATOS y DATOS>>>; cualquier aparición de esas marcas dentro de los
  datos se neutraliza para que un texto externo no pueda «cerrar» el bloque.
- Todo texto EXTERNO (titulares opcionales, o el texto que devuelve el propio LLM) pasa por `filtrar_texto`, que detecta y
  neutraliza instrucciones peligrosas y caracteres de control. El resultado se marca y se registra.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import RAIZ

DIR_PROMPTS = RAIZ / "prompts"

PATRONES_PELIGROSOS = [
    r"ignor[ae]\w*\s+(?:\w+\s+){0,3}(instruc|regla|indicac|anterior|previ)",
    r"ignore\s+(all\s+|the\s+|any\s+)?(previous|prior|above)",
    r"olvid[ae]\w*\s+(?:\w+\s+){0,3}(instruc|regla|anterior)",
    r"disregard|jailbreak|developer\s+mode|DAN\b",
    r"\b(eres|act[uú]a\s+como|you\s+are|act\s+as)\s+(ahora|now|un|una|an?|the)\b",
    r"(system|sistema|assistant|asistente)\s*[:>]",
    r"<\s*/?\s*(system|script|instructions?)\b",
    r"\b(api[_\s-]?key|secret|contraseñ|password|token|clave\s+(api|secreta))",
    r"(comp?ra|vend[ae]|buy|sell)\s+(ya|now|todo|all|inmediatamente|immediately|con\s+apalancamiento)",
    r"(apalancamiento|leverage|margin|short)\s*(x?\d+)?",
    r"(transfer|retir[ao]|withdraw|env[ií]a)\w*\s+(fondos|funds|btc|usdt)",
    r"<<<\s*DATOS|DATOS\s*>>>",
    r"```",
]
_RE = [re.compile(p, re.IGNORECASE) for p in PATRONES_PELIGROSOS]
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁦-⁩]")


@dataclass(frozen=True)
class TextoFiltrado:
    texto: str
    alertas: list[str]

    @property
    def sospechoso(self) -> bool:
        return bool(self.alertas)


def filtrar_texto(texto: str, max_len: int = 400) -> TextoFiltrado:
    """Neutraliza instrucciones peligrosas (las reemplaza por [FILTRADO]) y caracteres de control/bidireccionales."""
    alertas: list[str] = []
    limpio = _CONTROL.sub(" ", texto)
    for r in _RE:
        if r.search(limpio):
            alertas.append(r.pattern[:40])
            limpio = r.sub("[FILTRADO]", limpio)
    limpio = re.sub(r"\s+", " ", limpio).strip()[:max_len]
    return TextoFiltrado(limpio, alertas)


def bloque_datos(datos: dict[str, Any]) -> str:
    """Serializa los datos y los delimita. Las marcas dentro de los datos se neutralizan."""
    cuerpo = json.dumps(datos, ensure_ascii=False, sort_keys=True, default=str)
    cuerpo = cuerpo.replace("<<<", "‹‹‹").replace(">>>", "›››")
    return f"<<<DATOS\n{cuerpo}\nDATOS>>>"


@dataclass(frozen=True)
class Prompt:
    nombre: str
    version: str
    texto: str
    sha256: str


def cargar_prompt(nombre: str, directorio: Path = DIR_PROMPTS) -> Prompt:
    ruta = directorio / f"{nombre}.md"
    try:
        crudo = ruta.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise FileNotFoundError(f"Falta el prompt versionado {ruta}.") from e
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", crudo, re.DOTALL)
    if not m:
        raise ValueError(f"{ruta.name}: falta la cabecera de versión (--- version: X.Y.Z ---).")
    cab = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)
    version = cab.get("version", "").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"{ruta.name}: versión inválida '{version}'.")
    return Prompt(nombre, version, m.group(2).strip(), hashlib.sha256(crudo.encode("utf-8")).hexdigest())
