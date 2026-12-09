"""Rutas del acta de evaluación (EX-05).

``GET`` devuelve el documento del asiento (vacío si no existe), ``POST
/consulta`` añade una consulta y ``POST /pronunciamiento`` emite o reemplaza el
pronunciamiento único. No hay DELETE: el acta no se borra.

El asiento sale siempre de la sesión. El módulo de contrato al que pertenecen
estas rutas es ``oficina`` (migración de seed 0007), así que las mutaciones se
auditan con ese módulo.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import TenantContext, get_tenant_context
from app.core.errores import ErrorApi
from app.schemas.oficina_ex05 import (
    ConsultaAlta,
    PronunciamientoAlta,
    RespuestaActa,
    RespuestaConsultas,
    RespuestaPronunciamiento,
)
from app.services.acta_evaluacion import (
    ROLES_PRONUNCIAMIENTO,
    crear_consulta,
    emitir_pronunciamiento,
    leer,
    nombre_usuario,
)

router = APIRouter(prefix="/api/acta-evaluacion", tags=["oficina"])


@router.get("", response_model=RespuestaActa)
def obtener_acta(context: TenantContext = Depends(get_tenant_context)):
    consultas, pronunciamiento = leer(context.db)
    return {
        "ok": True,
        "acta": {
            "consultas": consultas,
            "pronunciamiento": pronunciamiento,
        },
    }


@router.post("/consulta", response_model=RespuestaConsultas)
def anadir_consulta(
    payload: ConsultaAlta,
    context: TenantContext = Depends(get_tenant_context),
):
    total = crear_consulta(
        context.db,
        context.asiento_id,
        nombre_usuario(context.user),
        payload,
        context.user.id,
    )
    return {"ok": True, "total": total}


@router.post("/pronunciamiento", response_model=RespuestaPronunciamiento)
def pronunciar(
    payload: PronunciamientoAlta,
    context: TenantContext = Depends(get_tenant_context),
):
    if context.user.role not in ROLES_PRONUNCIAMIENTO:
        raise ErrorApi(403, "ROL_SIN_AUTORIZACION")
    pronunciamiento = emitir_pronunciamiento(
        context.db,
        context.asiento_id,
        nombre_usuario(context.user),
        payload.pronunciamiento,
        context.user.id,
    )
    return {"ok": True, "pronunciamiento": pronunciamiento}
