"""Guardia EEE y registro de subencargados (EX-21).

La guardia es **global**: se aplica en la configuración de chat (``LLM_*``),
visión (``VISION_*``), organización (``XAI_*`` y respaldo ``LLM_*``) y en el
redactor de UrbaLex. Con ``IA_SOLO_EEE=1`` solo se permite un proveedor cuya
entrada del registro tenga ``eee: true``; ``"parcial"`` no cuenta.

El registro es **dato de configuración** embebido en el paquete
(``subencargados.json``), sin claves, URLs internas ni datos personales. La
ruta se puede sustituir con ``SUBENCARGADOS_PATH`` (tests y despliegues). Si el
registro falta o es ilegible con la guardia activa, se falla cerrado: no se
llama al proveedor y se degrada a hechos/fuentes.

El alias legacy ``OBRA_IA_SOLO_EEE`` se acepta para no romper un despliegue
existente; la variable canónica es ``IA_SOLO_EEE``.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

VARIABLE = "IA_SOLO_EEE"
ALIAS_LEGACY = "OBRA_IA_SOLO_EEE"
VARIABLE_RUTA = "SUBENCARGADOS_PATH"
RUTA_POR_DEFECTO = Path(__file__).with_name("subencargados.json")

VALORES_ACTIVOS = frozenset({"1", "true", "si", "sí", "on", "yes"})
CAMPOS = (
    "proveedor",
    "servicio",
    "ubicacion",
    "eee",
    "no_entrenamiento",
    "autorizacion",
)
MAX_TEXTO = 400
MAX_REGISTRO_BYTES = 256 * 1024

AVISO_EEE = (
    "IA_SOLO_EEE activa: el proveedor configurado no está autorizado como EEE. "
    "Se muestran solo los hechos deterministas; no se ha llamado al proveedor."
)
AVISO_EEE_FUENTES = (
    "IA_SOLO_EEE activa: el redactor no está autorizado como EEE. Se muestran "
    "solo las fuentes extractivas; no se ha llamado al proveedor."
)

_AVISADO = False
_LOCK = threading.Lock()


def activa() -> bool:
    """``True`` si la guardia está encendida (variable canónica o alias)."""
    for nombre in (VARIABLE, ALIAS_LEGACY):
        valor = os.environ.get(nombre)
        if valor is not None and valor.strip().lower() in VALORES_ACTIVOS:
            return True
    return False


def _ruta() -> Path:
    cruda = (os.environ.get(VARIABLE_RUTA) or "").strip()
    return Path(cruda) if cruda else RUTA_POR_DEFECTO


def _texto(valor: Any, maximo: int = MAX_TEXTO) -> str | None:
    if not isinstance(valor, str):
        return None
    limpio = valor.strip()
    return limpio[:maximo] if limpio else None


def _entrada(bruta: Any) -> dict[str, Any] | None:
    if not isinstance(bruta, dict):
        return None
    proveedor = _texto(bruta.get("proveedor"), 200)
    if proveedor is None:
        return None
    eee = bruta.get("eee")
    if eee is True:
        garantia: bool | str = True
    elif eee == "parcial":
        garantia = "parcial"
    else:
        garantia = False
    return {
        "proveedor": proveedor,
        "servicio": _texto(bruta.get("servicio")) or "",
        "ubicacion": _texto(bruta.get("ubicacion")) or "",
        "eee": garantia,
        "no_entrenamiento": _texto(bruta.get("no_entrenamiento")) or "",
        "autorizacion": _texto(bruta.get("autorizacion")) or "",
    }


def cargar() -> dict[str, Any] | None:
    """Registro saneado, o ``None`` si falta, es enorme o no es legible."""
    ruta = _ruta()
    try:
        if ruta.stat().st_size > MAX_REGISTRO_BYTES:
            return None
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(datos, dict):
        return None
    subencargados = datos.get("subencargados")
    if not isinstance(subencargados, list):
        return None
    limpios = [entrada for entrada in (_entrada(bruta) for bruta in subencargados) if entrada]
    return {"subencargados": limpios}


def disponible() -> bool:
    return cargar() is not None


def registro_publico() -> list[dict[str, Any]]:
    """Entradas saneadas para ``GET /api/ia-uso``; nunca lanza."""
    datos = cargar()
    return list(datos["subencargados"]) if datos is not None else []


def guardia_estado() -> dict[str, Any]:
    return {"activa": activa()}


def proveedor_permitido(nombre_proveedor: str) -> bool:
    """``True`` si el proveedor puede usarse con la guardia actual.

    Sin guardia, todo está permitido (comportamiento por defecto). Con guardia:
    el registro debe existir; se compara el nombre con la primera palabra de
    cada entrada (regla del legacy) y **todas** las coincidencias deben tener
    ``eee is True``. ``"parcial"`` no cuenta.
    """
    if not activa():
        return True

    datos = cargar()
    if datos is None:
        _avisar_registro()
        return False

    buscado = (nombre_proveedor or "").strip().lower()
    if not buscado:
        return False

    coincidencias = [
        entrada
        for entrada in datos["subencargados"]
        if entrada["proveedor"].lower().split(" ")[0] in buscado
    ]
    if not coincidencias:
        return False
    return all(entrada["eee"] is True for entrada in coincidencias)


def _avisar_registro() -> None:
    global _AVISADO
    with _LOCK:
        if _AVISADO:
            return
        _AVISADO = True
    logger.warning(
        "IA_SOLO_EEE activa y el registro de subencargados no es legible: "
        "se degrada a hechos/fuentes (fail-closed)"
    )
