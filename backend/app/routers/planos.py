"""Subida y descarga autenticada de planos (EX-10).

La subida recibe el binario crudo con la cabecera ``X-Tipo`` y, opcionalmente,
``X-Nombre`` (nombre original de presentación). El nombre del fichero lo genera
el servidor; el tipo se valida por magic bytes. La descarga solo ve el plano si
pertenece al asiento de la sesión (RLS) y responde ``Content-Disposition:
inline`` saneado y ``Cache-Control: no-store``. No existe el servido estático
``/planos/...`` del legacy.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse

from app.api.deps import TenantContext, get_tenant_context
from app.schemas.mesa import RespuestaPlanoSubido
from app.services import mesa

router = APIRouter(prefix="/api/planos", tags=["mesa"])


@router.post("", response_model=RespuestaPlanoSubido)
async def post_plano(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    declarado = request.headers.get("X-Tipo") or request.headers.get("x-tipo")
    original = request.headers.get("X-Nombre") or request.headers.get("X-Original")
    contenido = await request.body()
    plano = mesa.crear_plano(
        context.db, context.asiento_id, contenido, declarado, original
    )
    return {
        "ok": True,
        "archivo": plano.archivo,
        "bytes": plano.bytes,
        "tipo": plano.tipo,
    }


@router.get("/{archivo}", response_class=FileResponse)
def get_plano(archivo: str, context: TenantContext = Depends(get_tenant_context)):
    plano, destino = mesa.obtener_plano(context.db, archivo)
    return FileResponse(
        destino,
        media_type=plano.tipo,
        headers={
            "Content-Disposition": mesa.cabecera_disposicion(plano),
            "Cache-Control": "no-store",
        },
    )
