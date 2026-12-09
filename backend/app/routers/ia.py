"""Rutas del copiloto de skills (EX-17) y de la automedición (EX-18).

``GET /api/ia/skills?vista=`` devuelve el catálogo público filtrado por rol
(sin ``instr`` ni prompts). Sin ``vista`` excluye ``PanelPrecio`` y la mesa,
como el catálogo general del sistema anterior.

``POST /api/ia/skill`` ejecuta una skill: valida vista/skill/entrada/registro,
lee los datos del asiento con RLS, calcula los hechos en servidor y, solo si
hay LLM, redacta y sanea las propuestas. Sin LLM responde 200 con hechos y
aviso.

``GET /api/ia/automedir`` informa si la visión está configurada (sin clave) y
``POST /api/ia/automedir`` lanza la automedición con disparo explícito: el
cuerpo cerrado solo lleva ``{proyectoId, buscar?}`` y el servidor lee la imagen
del plano. La ruta POST **sí** se audita (llamada externa con coste).

``GET /api/ia-uso`` devuelve conteos del asiento y descripciones estáticas.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import TypeAdapter, ValidationError

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.core.rate_limit import limiter
from app.schemas.ia import (
    AutomedirEntrada,
    EstadoAutomedir,
    IaEntrada,
    RespuestaAutomedir,
    RespuestaSkill,
    RespuestaSkills,
    RespuestaUsoIA,
)
from app.services import chat
from app.services.ia import catalogo, ejecutar, uso, vision

router = APIRouter(prefix="/api", tags=["ia"])

MAX_CUERPO_BYTES = 64 * 1024
_VALIDADOR = TypeAdapter(IaEntrada)
_VALIDADOR_AUTOMEDIR = TypeAdapter(AutomedirEntrada)


@router.get("/ia/skills", response_model=RespuestaSkills)
def get_skills(
    vista: str | None = Query(default=None),
    context: TenantContext = Depends(get_tenant_context),
):
    if vista is not None:
        if not catalogo.vista_existe(vista):
            raise ErrorApi(404, "VISTA_INVALIDA")
        codigo = catalogo.permiso_vista(context.user.role, vista)
        if codigo is not None:
            raise ErrorApi(403, codigo)
        skills = catalogo.catalogo_publico(vista)
    else:
        skills = catalogo.catalogo_permitido(context.user.role)

    config = chat.configuracion_llm()
    return {
        "ok": True,
        "llm": config is not None,
        "proveedor": config.proveedor if config is not None else None,
        "modelo": config.modelo if config is not None else None,
        "vista": vista,
        "skills": skills,
    }


@router.post("/ia/skill", response_model=RespuestaSkill)
@limiter.limit("30/minute")
async def post_skill(
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    crudo = await leer_cuerpo_limitado(
        request,
        MAX_CUERPO_BYTES,
        "IA_DEMASIADO_GRANDE",
        "límite 64 KB",
    )
    try:
        datos = _VALIDADOR.validate_json(crudo)
    except ValidationError:
        raise ErrorApi(
            422,
            "IA_INVALIDA",
            "el cuerpo debe ser {vista, skill, entrada?, refId?, proyectoId?}.",
        ) from None

    return await ejecutar.ejecutar_skill(
        context.db,
        context.user,
        context.asiento_id,
        vista=datos.vista,
        skill_id=datos.skill,
        entrada=datos.entrada,
        ref_id=datos.ref_id,
        proyecto_id=datos.proyecto_id,
    )


@router.get("/ia/automedir", response_model=EstadoAutomedir)
def get_automedir(context: TenantContext = Depends(get_tenant_context)):
    return vision.estado()


@router.post("/ia/automedir", response_model=RespuestaAutomedir)
@limiter.limit("10/minute")
async def post_automedir(
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    crudo = await leer_cuerpo_limitado(
        request,
        vision.MAX_CUERPO_BYTES,
        "AUTOMEDIR_DEMASIADO_GRANDE",
        "límite 16 KB",
    )
    try:
        datos = _VALIDADOR_AUTOMEDIR.validate_json(crudo)
    except ValidationError:
        raise ErrorApi(
            422,
            "AUTOMEDIR_INVALIDO",
            "el cuerpo debe ser {proyectoId, buscar?} y nada más.",
        ) from None

    proyecto_id = (datos.proyecto_id or "").strip()
    if not proyecto_id:
        raise ErrorApi(
            400,
            "PROYECTO_REQUERIDO",
            "Abre un proyecto de la mesa para automedir su plano.",
        )

    return await vision.automedir(
        context.db,
        context.user,
        context.asiento_id,
        proyecto_id,
        datos.buscar,
    )


@router.get("/ia-uso", response_model=RespuestaUsoIA)
def get_uso(context: TenantContext = Depends(get_tenant_context)):
    return uso.respuesta_uso(context.db)
