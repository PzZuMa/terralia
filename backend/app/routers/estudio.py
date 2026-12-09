"""Rutas del estudio y de ``/api/estudio-datos`` (EX-09).

``GET/PUT /api/oficina/estudio`` viven en el router con prefijo ``/api`` (la
ruta completa coincide con el legacy). El asiento sale siempre de
``get_tenant_context`` y la query ``asiento`` se ignora. Los datos del estudio
son solo de ``estudio``/``gestor``: la dependencia ``require_estudio_titular``
responde 403 ``SOLO_ESTUDIO_TITULAR`` al resto.

El PUT reemplaza el documento entero; no hay DELETE. ``/api/estudio-datos``
devuelve las respuestas identificadas de los formularios, sin economía.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import TenantContext, require_estudio_titular
from app.schemas.estudio import (
    EnvoltorioEstudio,
    RespuestaEstudio,
    RespuestaEstudioDatos,
    RespuestaOk,
)
from app.services.estudio import (
    cargar_estudio_datos,
    guardar_estudio,
    leer_estudio,
)

router = APIRouter(prefix="/api", tags=["estudio"])


@router.get("/oficina/estudio", response_model=RespuestaEstudio)
def get_estudio(context: TenantContext = Depends(require_estudio_titular)):
    return {"ok": True, "estudio": leer_estudio(context.db, context.asiento_id)}


@router.put("/oficina/estudio", response_model=RespuestaOk)
def put_estudio(
    payload: EnvoltorioEstudio,
    context: TenantContext = Depends(require_estudio_titular),
):
    guardar_estudio(context.db, context.asiento_id, payload.estudio)
    return {"ok": True}


@router.get("/estudio-datos", response_model=RespuestaEstudioDatos)
def get_estudio_datos(context: TenantContext = Depends(require_estudio_titular)):
    return {"ok": True, **cargar_estudio_datos(context.db)}
