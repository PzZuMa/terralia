"""Rutas de la organización virtual (EX-20).

* ``GET /api/organizacion``: lectura para los seis roles del asiento. Incluye
  motor, departamentos, ciclo en curso, boletín, bandeja (150) y métricas.
* ``POST /api/organizacion/ciclo``: 202 y el ciclo corre en segundo plano. Solo
  ``estudio``/``gestor``; si ``ORG_PERMITIR_PILOTOS=1`` también el resto de
  roles internos del asiento (nunca plataforma sin asiento).
* ``GET /api/organizacion/ciclos/{id}``: detalle del informe del ciclo.
* ``POST /api/organizacion/bandeja/{id}``: aplicar/descartar. Cualquier rol del
  asiento puede decidir. Aplicar revalida y crea el registro con su origen.
* ``POST /api/organizacion/cadencia``: solo ``estudio``/``gestor``; pasos
  ``subir``/``bajar`` con topes y traza de quién.

No se expone ``encolar_externo``: es una función de servicio para EX-21. Los
cuerpos son cerrados y tienen tope de 64 KB. Los POST se auditan por el
middleware con módulo ``organizacion`` y solo ``duracion_ms``; los GET no.
"""

from __future__ import annotations

import json
import os

from fastapi import APIRouter, Depends, Request, Response
from pydantic import ValidationError

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.core.rate_limit import limiter
from app.schemas.organizacion import (
    BandejaEntrada,
    CadenciaEntrada,
    CicloEntrada,
)
from app.services.ia import catalogo
from app.services.organizacion import bandeja, runner, servicio

router = APIRouter(prefix="/api/organizacion", tags=["organizacion"])

MAX_CUERPO_BYTES = 64 * 1024
ROLES_TITULAR = catalogo.ROLES_ESTUDIO


def _validar(modelo, crudo: dict):
    try:
        return modelo.model_validate(crudo)
    except ValidationError:
        raise ErrorApi(
            422, "ORGANIZACION_INVALIDA", "El cuerpo no cumple el esquema."
        ) from None


async def _cuerpo(request: Request):
    contenido = await leer_cuerpo_limitado(
        request,
        MAX_CUERPO_BYTES,
        "ORGANIZACION_DEMASIADO_GRANDE",
        "límite 64 KB",
    )
    try:
        datos = json.loads(contenido)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorApi(422, "ORGANIZACION_INVALIDA", "JSON ilegible.") from None
    if not isinstance(datos, dict):
        raise ErrorApi(
            422, "ORGANIZACION_INVALIDA", "el cuerpo debe ser un objeto."
        )
    return datos


def _exigir_titular(context: TenantContext) -> None:
    if context.user.role not in ROLES_TITULAR:
        raise ErrorApi(403, "SOLO_ESTUDIO_TITULAR")


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------


@router.get("")
def get_organizacion(
    response: Response, context: TenantContext = Depends(get_tenant_context)
):
    # El ciclo cambia en segundo plano y la página sondea: sin no-store, el
    # navegador puede servir la copia de «en curso» y no ver el cierre.
    response.headers["Cache-Control"] = "no-store"
    datos = servicio.resumen(context.db, context.asiento_id)
    return {
        "ok": True,
        "motor": servicio.motor_estado(),
        **datos,
        "metricas": servicio.metricas(context.db, context.asiento_id),
    }


@router.get("/ciclos/{ciclo_id}")
def get_ciclo(
    ciclo_id: str,
    response: Response,
    context: TenantContext = Depends(get_tenant_context),
):
    response.headers["Cache-Control"] = "no-store"
    return {
        "ok": True,
        "ciclo": servicio.leer_ciclo(context.db, context.asiento_id, ciclo_id),
    }


# ---------------------------------------------------------------------------
# Ciclo
# ---------------------------------------------------------------------------


@router.post("/ciclo", status_code=202)
@limiter.limit("10/minute")
async def post_ciclo(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    datos = _validar(CicloEntrada, await _cuerpo(request))
    if context.user.role not in ROLES_TITULAR and os.environ.get(
        "ORG_PERMITIR_PILOTOS"
    ) != "1":
        raise ErrorApi(403, "SOLO_ESTUDIO_TITULAR")

    ciclo_id = runner.preparar_ciclo(
        context.db,
        context.asiento_id,
        context.user,
        forzar=datos.forzar,
        departamento=datos.departamento,
    )
    try:
        runner.lanzar_en_hilo(
            context.asiento_id,
            context.user.id,
            ciclo_id,
            forzar=datos.forzar,
            solo_departamento=datos.departamento,
        )
    except Exception:
        runner.cancelar_ciclo(context.db, context.asiento_id, ciclo_id)
        raise ErrorApi(
            503,
            "RUNNER_NO_DISPONIBLE",
            "No se pudo lanzar el ciclo en segundo plano; reintenta.",
        ) from None
    return {
        "ok": True,
        "lanzado": True,
        "cicloId": str(ciclo_id),
        "departamento": datos.departamento,
    }


# ---------------------------------------------------------------------------
# Bandeja y cadencia
# ---------------------------------------------------------------------------


@router.post("/bandeja/{propuesta_id}")
@limiter.limit("20/minute")
async def post_bandeja(
    propuesta_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    datos = _validar(BandejaEntrada, await _cuerpo(request))
    propuesta = bandeja.decidir(
        context.db,
        context.asiento_id,
        propuesta_id,
        datos.accion,
        context.user.full_name or context.user.email,
    )
    return {"ok": True, "propuesta": propuesta}


@router.post("/cadencia")
@limiter.limit("20/minute")
async def post_cadencia(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    _exigir_titular(context)
    datos = _validar(CadenciaEntrada, await _cuerpo(request))
    resultado = servicio.ajustar_cadencia(
        context.db,
        context.asiento_id,
        datos.clave,
        datos.direccion,
        context.user.full_name or context.user.email,
        context.user.id,
    )
    return {"ok": True, **resultado}


# ---------------------------------------------------------------------------
# Cualquier otra ruta bajo /api/organizacion
# ---------------------------------------------------------------------------


@router.api_route(
    "/{resto:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def ruta_organizacion_desconocida(resto: str):
    del resto
    raise ErrorApi(404, "RUTA_ORGANIZACION_INVALIDA")
