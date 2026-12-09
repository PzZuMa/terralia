"""Rutas del paquete de obra (EX-14).

* ``POST /api/paquete/export`` no persiste: es una consulta POST y se excluye
  del ledger (la decisión está fijada con test).
* ``POST /api/paquete/import`` sí muta y se audita con ``plataforma`` (fallback
  de la ruta ``/api``); no guarda cuerpos ni binarios.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.schemas.paquete import (
    ExportarPaqueteEntrada,
    RespuestaPaqueteExportado,
)
from app.services import paquete as paquete_service

router = APIRouter(prefix="/api/paquete", tags=["paquete"])


@router.post("/export", response_model=RespuestaPaqueteExportado)
async def post_exportar(
    payload: ExportarPaqueteEntrada,
    context: TenantContext = Depends(get_tenant_context),
):
    datos = await paquete_service.exportar_paquete(
        context.db, context.asiento_id, payload.expediente_id
    )
    return {"ok": True, "paquete": datos}


@router.post("/import")
async def post_importar(
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    contenido = await leer_cuerpo_limitado(
        request,
        paquete_service.MAX_PAQUETE_BYTES,
        "PAQUETE_DEMASIADO_GRANDE",
        "límite 10 MB",
    )
    try:
        cuerpo = json.loads(contenido)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorApi(400, "PAQUETE_INVALIDO", "JSON ilegible.") from None
    if not isinstance(cuerpo, dict):
        raise ErrorApi(400, "PAQUETE_INVALIDO", "El cuerpo no es un objeto.")

    return await paquete_service.importar_paquete(
        context.db, context.asiento_id, cuerpo.get("paquete"), context.user.id
    )
