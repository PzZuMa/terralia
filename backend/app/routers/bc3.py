"""Rutas BC3 por proyecto (EX-14).

* ``GET /api/proyectos/{id}/bc3`` calcula la descarga en servidor; no escribe
  ni deja ledger (es un GET).
* ``POST /api/proyectos/{id}/bc3/import`` recibe el binario crudo (5 MB),
  **solo añade** mediciones y nunca reemplaza el conjunto: las geométricas
  quedan intactas. La mutación se audita con el módulo ``mesa_obra``.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.models.mesa_ex10 import Proyecto
from app.schemas.bc3 import RespuestaBc3Importado
from app.services import bc3, exportacion, mesa

router = APIRouter(prefix="/api/proyectos", tags=["bc3"])


def _proyecto_o_404(context: TenantContext, proyecto_id: str) -> Proyecto:
    try:
        identificador = uuid.UUID(str(proyecto_id))
    except (TypeError, ValueError):
        raise ErrorApi(404, "PROYECTO_NO_EXISTE") from None
    proyecto = context.db.get(Proyecto, identificador)
    if proyecto is None:
        raise ErrorApi(404, "PROYECTO_NO_EXISTE")
    return proyecto


@router.get("/{proyecto_id}/bc3")
def get_bc3(
    proyecto_id: str, context: TenantContext = Depends(get_tenant_context)
):
    proyecto = mesa.obtener(context.db, proyecto_id)
    contenido, nombre = bc3.exportar_bc3(
        exportacion.partidas_de(
            proyecto.model_dump(mode="json", by_alias=True)
        ),
        {
            "nombre": proyecto.nombre,
            "aplicacion": "TERRAL-IA-BC3",
        },
    )
    return Response(
        content=contenido,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/{proyecto_id}/bc3/import", response_model=RespuestaBc3Importado)
async def post_bc3_import(
    proyecto_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    proyecto = _proyecto_o_404(context, proyecto_id)
    contenido = await leer_cuerpo_limitado(
        request,
        bc3.MAX_BC3_BYTES,
        "BC3_DEMASIADO_GRANDE",
        "límite 5 MB",
    )
    try:
        resultado = bc3.importar_bc3(contenido)
    except bc3.BC3Invalido as exc:
        return JSONResponse(
            {
                "ok": False,
                "error": "BC3_INVALIDO",
                "linea": exc.linea,
                "motivo": exc.motivo,
            },
            status_code=400,
        )

    if len(resultado["partidas"]) > bc3.MAX_ITEMS:
        raise ErrorApi(
            413,
            "BC3_DEMASIADO_GRANDE",
            f"el BC3 trae más de {bc3.MAX_ITEMS} partidas",
        )

    datos = bc3.insertar_items(
        context.db, proyecto, bc3.a_items(resultado)
    )
    return {
        "ok": True,
        "n": datos["n"],
        "capitulos": len(resultado["capitulos"]),
        "omitidos": datos["omitidos"],
        "refs": datos["refs"],
    }
