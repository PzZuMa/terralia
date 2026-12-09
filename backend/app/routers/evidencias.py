"""Rutas de evidencias normativas (EX-19).

CRUD con sesión y RLS; el anclaje a expediente/obra/modelo/GUID se valida
contra las tablas del asiento (un ancla ajena responde 404 sin revelar). El
DELETE pasa por el gate humano global de EX-03 (428 sin ``X-Confirmar: SI``).
El archivo histórico es opcional: sin Paperless/Gotenberg responde 501 y nunca
se simula.
"""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Query, Request
from pydantic import ValidationError

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.core.rate_limit import limiter
from app.schemas.evidencias import EvidenciaActualizacion, EvidenciaEntrada
from app.services.urbalex import evidencias

router = APIRouter(prefix="/api/evidencias", tags=["evidencias"])

MAX_CUERPO = 256 * 1024


async def _cuerpo(request: Request) -> dict:
    crudo = await leer_cuerpo_limitado(
        request,
        MAX_CUERPO,
        "EVIDENCIA_DEMASIADO_GRANDE",
        "límite 256 KB",
    )
    try:
        datos = json.loads(crudo)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorApi(422, "EVIDENCIA_INVALIDA", "JSON ilegible.") from None
    if not isinstance(datos, dict):
        raise ErrorApi(422, "EVIDENCIA_INVALIDA", "El cuerpo no es un objeto.")
    return datos


def _validar(modelo, crudo: dict):
    try:
        return modelo.model_validate(crudo)
    except ValidationError:
        raise ErrorApi(
            422, "EVIDENCIA_INVALIDA", "El cuerpo no cumple el esquema."
        ) from None


@router.get("")
async def get_evidencias(
    expediente_id: uuid.UUID | None = Query(default=None, alias="expedienteId"),
    context: TenantContext = Depends(get_tenant_context),
):
    lista, generacion = await evidencias.listar(context.db, expediente_id)
    return {
        "ok": True,
        "evidencias": lista,
        "generacion_actual": generacion,
    }


@router.post("")
@limiter.limit("60/minute")
async def post_evidencia(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    crudo = await _cuerpo(request)
    datos = _validar(EvidenciaEntrada, crudo).model_dump(
        by_alias=True, exclude_unset=True
    )
    evidencia = await evidencias.crear(
        context.db, context.asiento_id, context.user.id, datos
    )
    return {"ok": True, "evidencia": evidencia}


@router.put("/{evidencia_id}")
@limiter.limit("60/minute")
async def put_evidencia(
    evidencia_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    crudo = await _cuerpo(request)
    datos = _validar(EvidenciaActualizacion, crudo).model_dump(
        by_alias=True, exclude_unset=True
    )
    evidencia = await evidencias.actualizar(
        context.db, evidencia_id, datos
    )
    return {"ok": True, "evidencia": evidencia}


@router.delete("/{evidencia_id}")
@limiter.limit("30/minute")
async def delete_evidencia(
    evidencia_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    evidencias.borrar(context.db, evidencia_id)
    return {"ok": True}


@router.post("/{evidencia_id}/archivo")
@limiter.limit("10/minute")
async def post_archivo(
    evidencia_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    archivo = await evidencias.archivar(context.db, evidencia_id)
    return {"ok": True, "archivo": archivo}
