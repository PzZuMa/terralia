"""Rutas FreeCAD: estado, generación y descargas autenticadas (EX-11).

No hay visor 3D, BCF ni ``/api/ifc/*``: eso es EX-12. El binario se genera en
un proceso aparte y solo se entrega por una ruta autenticada con RLS y
``Content-Disposition: attachment`` saneado.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from app.api.deps import TenantContext, get_tenant_context
from app.schemas.cad import (
    FreecadEntrada,
    RespuestaEstadoFreecad,
    RespuestaModeloFreecad,
)
from app.services import freecad

router = APIRouter(prefix="/api/freecad", tags=["cad"])


@router.get("/estado", response_model=RespuestaEstadoFreecad)
def get_estado(_context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, **freecad.estado()}


@router.post("/modelo", response_model=RespuestaModeloFreecad)
def post_modelo(
    payload: FreecadEntrada, context: TenantContext = Depends(get_tenant_context)
):
    identificador, informe = freecad.generar_modelo(
        context.db, context.asiento_id, payload
    )
    return {"ok": True, "id": identificador, "informe": informe}


@router.get("/descarga/{modelo_id}/{fichero}")
def get_descarga(
    modelo_id: str,
    fichero: str,
    context: TenantContext = Depends(get_tenant_context),
):
    modelo, ruta = freecad.obtener_descarga(context.db, modelo_id, fichero)
    return FileResponse(
        ruta,
        media_type=freecad.FICHEROS[fichero],
        headers={
            "Content-Disposition": freecad.cabecera_disposicion(modelo, fichero),
            "Cache-Control": "no-store",
        },
    )
