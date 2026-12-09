"""Rutas de exportación global (EX-14).

``POST /api/exportar`` construye el ZIP en memoria y devuelve su id; la
mutación se audita con el módulo de contrato ``plataforma`` (fallback de la
ruta ``/api``). ``GET /api/exportar/{id}`` consume la entrada: la segunda
descarga responde 404. Solo socio, estudio y gestor pueden exportar; el socio
recibe el ZIP sin los datos del estudio.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from app.api.deps import ROLES_ECONOMIA, TenantContext, get_tenant_context
from app.core.errores import ErrorApi
from app.schemas.exportacion import RespuestaExportacion
from app.services import exportacion

router = APIRouter(prefix="/api/exportar", tags=["exportacion"])


@router.post("", response_model=RespuestaExportacion)
def post_exportar(context: TenantContext = Depends(get_tenant_context)):
    if context.user.role not in ROLES_ECONOMIA:
        raise ErrorApi(403, "ROL_SIN_ACCESO")

    datos = exportacion.generar(context.db, context.asiento_id, context.user.role)
    return {"ok": True, **datos}


@router.get("/{export_id}")
def get_exportacion(export_id: str, context: TenantContext = Depends(get_tenant_context)):
    contenido = exportacion.tomar(export_id, context.asiento_id)
    return Response(
        content=contenido,
        media_type="application/zip",
        headers={
            "Content-Disposition": (f'attachment; filename="terralia-export-{export_id}.zip"'),
            "Cache-Control": "no-store",
        },
    )
