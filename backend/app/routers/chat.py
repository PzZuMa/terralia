"""Rutas del asistente chat (EX-16).

``POST /api/chat`` con cuerpo cerrado ``{mensajes, proyectoId?}``:

* sesión obligatoria y asiento (401/403);
* cuerpo de 1 MB (413 ``CHAT_DEMASIADO_GRANDE``);
* esquema con ``extra="forbid"`` (422 ``CHAT_INVALIDO``): el ``contexto``
  libre del cliente no se acepta;
* saneado de roles y recorte (422 ``MENSAJES_INVALIDOS`` si no queda nada);
* 501 sin configuración, 404 de proyecto ajeno/inexistente, 429 de cuota y
  502/504 del proveedor.

La ruta **sí** se audita: no está en ``RUTAS_CONSULTA_POST``. El middleware
resuelve el módulo ``asistente`` por contrato y el ledger solo guarda
``duracion_ms``.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request
from pydantic import TypeAdapter, ValidationError

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.core.rate_limit import limiter
from app.schemas.chat import ChatEntrada, RespuestaChat
from app.services import chat
from app.services.ia import uso as ia_uso

router = APIRouter(prefix="/api", tags=["chat"])

_VALIDADOR = TypeAdapter(ChatEntrada)


@router.post("/chat", response_model=RespuestaChat)
@limiter.limit("30/minute")
async def post_chat(
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    crudo = await leer_cuerpo_limitado(
        request,
        chat.MAX_CUERPO_BYTES,
        "CHAT_DEMASIADO_GRANDE",
        "límite 1 MB",
    )

    try:
        datos = _VALIDADOR.validate_json(crudo)
    except ValidationError:
        raise ErrorApi(
            422,
            "CHAT_INVALIDO",
            "el cuerpo debe ser {mensajes: [{role, content}], proyectoId?}.",
        ) from None

    mensajes = chat.sanear_mensajes(datos.mensajes)
    if not mensajes:
        raise ErrorApi(
            422,
            "MENSAJES_INVALIDOS",
            "No hay mensajes de usuario o asistente que enviar.",
        )

    config = chat.configuracion_llm()
    if config is None:
        if chat.bloqueada_por_eee():
            raise ErrorApi(
                503,
                "IA_SOLO_EEE",
                "La guardia EEE está activa y el proveedor del asistente no "
                "está autorizado. No se ha llamado al proveedor.",
            )
        raise ErrorApi(
            501,
            "LLM_NO_CONFIGURADO",
            "Sin clave de modelo. Todo lo demás de la aplicación funciona "
            "sin el asistente.",
        )

    # El contexto lo construye siempre el servidor. Un proyecto ajeno o
    # inexistente responde 404 antes de consumir cuota.
    contexto = chat.construir_contexto(context.db, datos.proyectoId)

    if not chat.consumir_cuota(context.user.id):
        raise ErrorApi(
            429,
            "CUOTA_LLM",
            "Demasiadas consultas en un minuto. Espera unos segundos.",
        )

    inicio = time.monotonic()
    try:
        respuesta = await chat.completar(
            config, chat.construir_sistema(contexto), mensajes
        )
    except ErrorApi as error:
        ia_uso.registrar(
            context.db,
            asiento_id=context.asiento_id,
            usuario_id=context.user.id,
            vista=ia_uso.CLAVE_CHAT,
            skill=ia_uso.SKILL_CHAT,
            llm=True,
            proveedor=config.proveedor,
            modelo=config.modelo,
            duracion_ms=int((time.monotonic() - inicio) * 1000),
            ok=False,
            error=error.codigo,
        )
        raise
    except Exception:
        ia_uso.registrar(
            context.db,
            asiento_id=context.asiento_id,
            usuario_id=context.user.id,
            vista=ia_uso.CLAVE_CHAT,
            skill=ia_uso.SKILL_CHAT,
            llm=True,
            proveedor=config.proveedor,
            modelo=config.modelo,
            duracion_ms=int((time.monotonic() - inicio) * 1000),
            ok=False,
            error="ERROR_INTERNO",
        )
        raise

    ia_uso.registrar(
        context.db,
        asiento_id=context.asiento_id,
        usuario_id=context.user.id,
        vista=ia_uso.CLAVE_CHAT,
        skill=ia_uso.SKILL_CHAT,
        llm=True,
        proveedor=config.proveedor,
        modelo=config.modelo,
        duracion_ms=int((time.monotonic() - inicio) * 1000),
    )
    return RespuestaChat(respuesta=respuesta, modelo=config.modelo)
