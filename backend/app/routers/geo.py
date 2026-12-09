"""Proxy Terral de ``POST /api/geo/consulta`` (EX-19).

Es una consulta pura (no persiste) y por eso se añade a
``RUTAS_CONSULTA_POST``: no escribe ``intent``/``result`` en el ledger, igual
que un GET. El cuerpo es cerrado y las coordenadas deben ser finitas.
"""

from __future__ import annotations

import json
import math

from fastapi import APIRouter, Depends, Request

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.core.rate_limit import limiter
from app.services import geo

router = APIRouter(prefix="/api/geo", tags=["geo"])

MAX_CUERPO = 8 * 1024
CAMPOS = frozenset({"x", "y", "zoom", "capa"})


def _coordenada(valor):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErrorApi(400, "COORDENADAS_INVALIDAS")
    numero = float(valor)
    if not math.isfinite(numero) or abs(numero) > 1e7:
        raise ErrorApi(400, "COORDENADAS_INVALIDAS")
    return numero


@router.post("/consulta")
@limiter.limit("60/minute")
async def post_consulta(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    crudo = await leer_cuerpo_limitado(
        request, MAX_CUERPO, "GEO_DEMASIADO_GRANDE", "límite 8 KB"
    )
    try:
        datos = json.loads(crudo)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorApi(422, "GEO_INVALIDO", "JSON ilegible.") from None
    if not isinstance(datos, dict):
        raise ErrorApi(422, "GEO_INVALIDO", "El cuerpo no es un objeto.")
    if set(datos) - CAMPOS:
        raise ErrorApi(
            422, "GEO_INVALIDO", "El cuerpo solo admite x, y, zoom y capa."
        )
    if "x" not in datos or "y" not in datos:
        raise ErrorApi(400, "COORDENADAS_INVALIDAS")

    x = _coordenada(datos["x"])
    y = _coordenada(datos["y"])
    zoom = datos.get("zoom")
    if zoom is not None:
        if isinstance(zoom, bool) or not isinstance(zoom, int) or not 0 <= zoom <= 22:
            raise ErrorApi(422, "GEO_INVALIDO", "zoom debe ser un entero 0–22.")
    capa = datos.get("capa")
    if capa is not None:
        if not isinstance(capa, str) or len(capa) > 40:
            raise ErrorApi(422, "GEO_INVALIDO", "capa admite hasta 40 caracteres.")

    return await geo.consultar(x, y, zoom=zoom, capa=capa)
