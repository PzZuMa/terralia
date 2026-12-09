"""Middleware GD5: intent antes de despachar, result al terminar.

* Toda mutación ``/api/*`` (POST/PUT/PATCH/DELETE) escribe su ``intent`` antes
  de entrar en la ruta. Si esa escritura falla, la petición responde 500
  ``AUDITORIA_NO_ESCRIBIBLE`` y la ruta **no** se ejecuta (fail-closed).
* Al terminar se escribe el ``result`` con el estado HTTP real, incluidas las
  respuestas 401/403/404 y los 500. Si falla la escritura del result, la
  operación ya ocurrió: se registra el error y se devuelve la respuesta
  original sin alterarla (el intent queda visible).
* GET/HEAD/OPTIONS no se auditan. No se guardan cuerpos ni cabeceras.
* La identidad (actor y asiento) sale del token verificado; nunca de la query.
  Sin sesión válida ambos campos quedan nulos.
"""

from __future__ import annotations

import logging
import time
import uuid
from functools import partial

from anyio import to_thread
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import auditoria
from app.core.contratos import resolver_modulo
from app.core.security import SCOPE_ESTUDIO, SCOPE_PLATAFORMA, decode_token
from app.database.base import SessionLocal
from app.models.platform_admin import PlatformAdmin
from app.models.user import User

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "x-request-id"

# Rutas POST que solo calculan (no mutan ni escriben): se excluyen del ledger
# por ser consultas, igual que un GET. La lista es explícita y cerrada para no
# abrir un agujero en la auditoría de las mutaciones.
RUTAS_CONSULTA_POST = frozenset(
    {
        "/api/ifc/informe",
        "/api/proyectos/calibrar",
        "/api/proyectos/sugerencias",
        # EX-13: el cálculo de honorarios no persiste; es una consulta POST.
        "/api/economia/honorarios",
        # EX-14: exportar el paquete no persiste nada; es una consulta POST.
        "/api/paquete/export",
        # EX-15: el dossier PDF se genera en memoria; es una consulta POST.
        "/api/pdf",
        # EX-19: el proxy geo de Terral solo calcula; es una consulta POST.
        "/api/geo/consulta",
    }
)


def _resolver_identidad(
    cabeceras: dict[str, str],
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    autorizacion = cabeceras.get("authorization", "")
    if not autorizacion.lower().startswith("bearer "):
        return None, None

    payload = decode_token(autorizacion[7:].strip(), expected_type="access")
    if not payload:
        return None, None

    try:
        identidad_id = uuid.UUID(str(payload.get("sub")))
    except (TypeError, ValueError):
        return None, None

    scope = str(payload.get("scope") or SCOPE_ESTUDIO)
    with SessionLocal() as db:
        if scope == SCOPE_PLATAFORMA:
            admin = db.get(PlatformAdmin, identidad_id)
            if admin is None or not admin.is_active:
                return None, None
            return admin.id, None
        if scope != SCOPE_ESTUDIO:
            return None, None
        usuario = db.get(User, identidad_id)
        if usuario is None or not usuario.is_active:
            return None, None
        return usuario.id, usuario.asiento_id


async def _modulo(ruta: str) -> str | None:
    """Módulo resuelto por contrato; si falla, se audita sin módulo.

    El fallo cerrado del contrato solo actúa en el DELETE gateado (lo aplica la
    dependencia). Para el resto de mutaciones la auditoría no debe impedir la
    operación: se deja constancia con ``modulo=null`` y el error en logs.
    """
    try:
        contrato = await to_thread.run_sync(resolver_modulo, ruta)
    except Exception:
        logger.exception(
            "No se pudo resolver el módulo de contrato para %s; "
            "el evento se escribe con modulo=null",
            ruta,
        )
        return None
    return contrato.id


def _duracion_ms(inicio: float) -> int:
    return int((time.monotonic() - inicio) * 1000)


async def _escribir_result(
    *,
    metodo: str,
    ruta: str,
    request_id: uuid.UUID,
    estado: int,
    asiento_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    modulo: str | None,
    duracion_ms: int,
) -> None:
    try:
        await to_thread.run_sync(
            partial(
                auditoria.append_evento,
                evento=auditoria.EVENTO_RESULT,
                request_id=request_id,
                metodo=metodo,
                ruta=ruta,
                estado=estado,
                asiento_id=asiento_id,
                actor_id=actor_id,
                modulo=modulo,
                payload={"duracion_ms": duracion_ms},
            )
        )
    except Exception:
        logger.exception(
            "No se pudo escribir el result del ledger para %s %s "
            "(request_id=%s); la operación ya ocurrió",
            metodo,
            ruta,
            request_id,
        )


class AuditoriaMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        metodo = str(scope.get("method", ""))
        ruta = str(scope.get("path", ""))
        if (
            not ruta.startswith("/api/")
            or metodo not in auditoria.METODOS_AUDITADOS
            or ruta in RUTAS_CONSULTA_POST
        ):
            await self.app(scope, receive, send)
            return

        cabeceras = {
            clave.decode("latin-1").lower(): valor.decode("latin-1")
            for clave, valor in scope.get("headers", [])
        }
        request_id = uuid.uuid4()
        inicio = time.monotonic()
        modulo = await _modulo(ruta)

        try:
            actor_id, asiento_id = await to_thread.run_sync(_resolver_identidad, cabeceras)
        except Exception:
            # La identidad es metadato: si no se puede resolver, el evento se
            # escribe igual con actor/asiento nulos. El append decide si hay
            # fail-closed.
            logger.exception("No se pudo resolver la identidad para auditar %s %s", metodo, ruta)
            actor_id = asiento_id = None

        try:
            await to_thread.run_sync(
                partial(
                    auditoria.append_evento,
                    evento=auditoria.EVENTO_INTENT,
                    request_id=request_id,
                    metodo=metodo,
                    ruta=ruta,
                    asiento_id=asiento_id,
                    actor_id=actor_id,
                    modulo=modulo,
                )
            )
        except Exception:
            logger.exception(
                "Ledger no escribible: se aborta %s %s (request_id=%s)",
                metodo,
                ruta,
                request_id,
            )
            await JSONResponse(
                {"ok": False, "error": "AUDITORIA_NO_ESCRIBIBLE"},
                status_code=500,
                headers={REQUEST_ID_HEADER: str(request_id)},
            )(scope, receive, send)
            return

        estado_visto: dict[str, int] = {}

        async def enviar(message: Message) -> None:
            if message["type"] == "http.response.start":
                estado_visto["estado"] = int(message["status"])
                message = dict(message)
                message["headers"] = [
                    *message.get("headers", []),
                    (
                        REQUEST_ID_HEADER.encode("latin-1"),
                        str(request_id).encode("ascii"),
                    ),
                ]
            await send(message)

        try:
            await self.app(scope, receive, enviar)
        except Exception:
            await _escribir_result(
                metodo=metodo,
                ruta=ruta,
                request_id=request_id,
                estado=500,
                asiento_id=asiento_id,
                actor_id=actor_id,
                modulo=modulo,
                duracion_ms=_duracion_ms(inicio),
            )
            raise

        await _escribir_result(
            metodo=metodo,
            ruta=ruta,
            request_id=request_id,
            estado=estado_visto.get("estado", 500),
            asiento_id=asiento_id,
            actor_id=actor_id,
            modulo=modulo,
            duracion_ms=_duracion_ms(inicio),
        )
