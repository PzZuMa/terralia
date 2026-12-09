"""Rutas de proyectos y mediciones de la mesa (EX-10).

El asiento sale siempre de ``get_tenant_context``. ``calibrar`` y
``sugerencias`` son rutas de **consulta** aunque usen POST: el middleware de
auditoría las excluye explícitamente (no mutan ni escriben en el ledger).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from app.api.deps import TenantContext, get_tenant_context
from app.core.errores import ErrorApi
from app.schemas.mesa import (
    CalibracionEntrada,
    ProyectoAlta,
    ProyectoEdicion,
    RespuestaActualizacion,
    RespuestaCalibracion,
    RespuestaProyecto,
    RespuestaProyectos,
    RespuestaSugerencias,
    SugerenciasEntrada,
)
from app.schemas.oficina import RespuestaOk
from app.services import mesa
from app.services.mesa_proactiva import sugerir

router = APIRouter(prefix="/api/proyectos", tags=["mesa"])


@router.get("", response_model=RespuestaProyectos)
def get_proyectos(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "proyectos": mesa.listar(context.db)}


@router.post("", response_model=RespuestaProyecto)
def post_proyecto(
    payload: ProyectoAlta,
    context: TenantContext = Depends(get_tenant_context),
):
    return {
        "ok": True,
        "proyecto": mesa.crear(context.db, context.asiento_id, payload),
    }


@router.post("/calibrar", response_model=RespuestaCalibracion)
def post_calibrar(
    payload: CalibracionEntrada,
    _context: TenantContext = Depends(get_tenant_context),
):
    return {
        "ok": True,
        "escala": mesa.calibrar(payload.px, payload.valor, payload.unidad),
    }


@router.post("/sugerencias", response_model=RespuestaSugerencias)
def post_sugerencias(
    payload: SugerenciasEntrada,
    _context: TenantContext = Depends(get_tenant_context),
):
    items = [item.model_dump() for item in payload.items]
    return {
        "ok": True,
        "sugerencia": sugerir(payload.escala, payload.sistema, items),
    }


@router.get("/{proyecto_id}", response_model=RespuestaProyecto)
def get_proyecto(
    proyecto_id: str, context: TenantContext = Depends(get_tenant_context)
):
    return {"ok": True, "proyecto": mesa.obtener(context.db, proyecto_id)}


@router.put("/{proyecto_id}", response_model=RespuestaActualizacion)
def put_proyecto(
    proyecto_id: str,
    payload: dict[str, Any] = Body(...),
    context: TenantContext = Depends(get_tenant_context),
):
    datos = payload.get("proyecto", payload)
    if not isinstance(datos, dict):
        raise ErrorApi(422, "PROYECTO_INVALIDO")
    return mesa.actualizar(context.db, proyecto_id, ProyectoEdicion.model_validate(datos))


@router.delete("/{proyecto_id}", response_model=RespuestaOk)
def delete_proyecto(
    proyecto_id: str, context: TenantContext = Depends(get_tenant_context)
):
    mesa.borrar(context.db, proyecto_id)
    return {"ok": True}
