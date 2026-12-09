"""Ruta del informe IFC de solo lectura (EX-12).

``POST /api/ifc/informe`` recibe el binario crudo (no multipart), con un límite
de 8 MB, y devuelve el informe del parser SPF. No guarda el fichero ni escribe
en la base: por eso se clasifica como POST de consulta y se excluye del ledger
junto a ``calibrar`` y ``sugerencias``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.schemas.ifc import RespuestaInformeIfc
from app.services import ifc_spf

router = APIRouter(prefix="/api/ifc", tags=["ifc"])

MAX_BYTES = 8 * 1024 * 1024


@router.post("/informe", response_model=RespuestaInformeIfc)
async def post_informe(
    request: Request, _context: TenantContext = Depends(get_tenant_context)
):
    contenido = await leer_cuerpo_limitado(
        request, MAX_BYTES, "IFC_DEMASIADO_GRANDE", "límite 8 MB"
    )
    try:
        informe = ifc_spf.inspeccionar_ifc(contenido)
    except ifc_spf.ErrorIfc as exc:
        raise ErrorApi(422, exc.codigo, exc.detalle) from None
    return {"ok": True, **informe}
