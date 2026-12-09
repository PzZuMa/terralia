"""Rutas CAD: subida DXF, geometría guardada, unidades y estado (EX-11).

La subida recibe el binario crudo y ``X-Nombre``/``X-Unidades``; el nombre del
fichero lo genera el servidor y el tipo se deriva del contenido. El GET sirve
el documento ya guardado (no reparsea) y el POST de unidades solo reprocesa el
binario inmutable: su sha256 no cambia. El asiento sale siempre de
``get_tenant_context``.
"""

from __future__ import annotations

import urllib.parse

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import TenantContext, get_tenant_context
from app.core.errores import ErrorApi
from app.schemas.cad import (
    RespuestaDxf,
    RespuestaEstadoCad,
    UnidadesEntrada,
)
from app.services import cad_dxf, freecad

router = APIRouter(prefix="/api/cad", tags=["cad"])


@router.get("/estado", response_model=RespuestaEstadoCad)
def get_estado(_context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "dxf": cad_dxf.estado_dxf(), "freecad": freecad.estado()}


@router.post("/dxf", response_model=RespuestaDxf)
async def post_dxf(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    original = request.headers.get("X-Nombre") or request.headers.get("X-Original")
    if original:
        try:
            original = urllib.parse.unquote(original)
        except ValueError:
            original = ""
    unidades = request.headers.get("X-Unidades") or request.headers.get("x-unidades")
    contenido = await request.body()
    try:
        plano, documento = cad_dxf.guardar_dxf(
            context.db, context.asiento_id, contenido, original, unidades
        )
    except cad_dxf.ErrorDxf as exc:
        raise ErrorApi(exc.estado, exc.codigo, exc.detalle) from None
    return {
        "ok": True,
        "archivo": plano.archivo,
        "unidades": documento["unidades"],
        "resumen": documento["resumen"],
        "avisos": documento["avisos"],
    }


@router.get("/dxf/{archivo}")
def get_dxf(archivo: str, context: TenantContext = Depends(get_tenant_context)):
    _, _, documento = cad_dxf.obtener_dxf(context.db, archivo)
    return Response(
        content=cad_dxf.documento_json(documento),
        media_type="application/json; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/dxf/{archivo}/unidades", response_model=RespuestaDxf)
def post_unidades(
    archivo: str,
    payload: UnidadesEntrada,
    context: TenantContext = Depends(get_tenant_context),
):
    documento = cad_dxf.reprocesar_unidades(
        context.db, archivo, payload.unidades or ""
    )
    return {
        "ok": True,
        "archivo": archivo,
        "unidades": documento["unidades"],
        "resumen": documento["resumen"],
        "avisos": documento["avisos"],
    }
