"""Proxy Terral para ``POST /api/geo/consulta`` (EX-19).

En el sistema anterior ``/api/geo/consulta`` era la ruta del **sidecar Terral**
(``/api/terral/geo`` → ``/api/geo/consulta``), no una función de UrbaLex. Se
porta como proxy con las mismas garantías: solo servidor, sin redirecciones,
solo ``http``/``https``, timeout de 120 s y errores estables. No se inventan
geodatos ni se mezclan con la consulta normativa.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx2 as httpx

from app.core.errores import ErrorApi

TIMEOUT_GEO = 120.0
MAX_RESPUESTA = 1024 * 1024


@dataclass(frozen=True)
class ConfigTerral:
    base: str
    codigo: str


def configuracion() -> ConfigTerral | None:
    base = (os.environ.get("TERRAL_BASE_URL") or "").strip().rstrip("/")
    codigo = (os.environ.get("TERRAL_CODIGO") or "").strip()
    if not base or not codigo:
        return None
    partes = urlparse(base)
    if partes.scheme not in {"http", "https"} or not partes.netloc:
        return None
    if partes.username or partes.password:
        return None
    return ConfigTerral(base=base, codigo=codigo)


async def consultar(
    x: float,
    y: float,
    *,
    zoom: int | None = None,
    capa: str | None = None,
) -> dict[str, Any]:
    config = configuracion()
    if config is None:
        raise ErrorApi(
            503,
            "GEO_NO_CONFIGURADO",
            "Falta TERRAL_BASE_URL/TERRAL_CODIGO en el servidor. La aplicación "
            "sigue funcionando; el geo queda no disponible.",
        )
    cuerpo: dict[str, Any] = {"x": x, "y": y}
    if zoom is not None:
        cuerpo["zoom"] = zoom
    if capa is not None:
        cuerpo["capa"] = capa
    try:
        async with httpx.AsyncClient(
            timeout=TIMEOUT_GEO, follow_redirects=False
        ) as cliente:
            respuesta = await cliente.post(
                config.base + "/api/geo/consulta",
                headers={"authorization": f"Bearer {config.codigo}"},
                json=cuerpo,
            )
    except httpx.TimeoutException:
        raise ErrorApi(504, "GEO_TIMEOUT", "El servicio geo no respondió a tiempo.") from None
    except httpx.HTTPError:
        raise ErrorApi(
            502, "GEO_NO_DISPONIBLE", "El servicio geo no está disponible."
        ) from None

    if not respuesta.is_success:
        raise ErrorApi(
            502,
            "GEO_NO_DISPONIBLE",
            f"El servicio geo respondió {respuesta.status_code}.",
        )
    if len(respuesta.content) > MAX_RESPUESTA:
        raise ErrorApi(
            502, "GEO_NO_DISPONIBLE", "El servicio geo devolvió demasiados datos."
        )
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorApi(
            502, "GEO_NO_DISPONIBLE", "El servicio geo devolvió JSON ilegible."
        ) from None
    if isinstance(datos, dict) and "datos" in datos:
        datos = datos["datos"]
    return {"ok": True, "datos": datos}
