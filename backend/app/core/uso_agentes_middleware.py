"""Traza por llamada de los agentes (EX-21).

El ledger existente solo audita métodos mutantes (``intent``/``result``) y no
resuelve tokens de agente (no son JWT). Para cubrir **cada** llamada, también
los GET, este middleware escribe una fila en ``agentes_uso`` con la identidad
resuelta por la dependencia (``request.state.agente``) y el estado real de la
respuesta. Nunca lee ni guarda el token, el cuerpo, los hechos o el texto.

La escritura es best-effort: un fallo de la traza no tumba la respuesta del
agente. El POST sigue teniendo el fail-closed del ledger para las mutaciones.
"""

from __future__ import annotations

import logging
import time
from functools import partial
from typing import Any

from anyio import to_thread
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.database.base import SessionLocal
from app.database.rls import apply_tenant_context
from app.services.agentes import uso

logger = logging.getLogger(__name__)

PREFIJO = "/api/agentes"
METODOS = frozenset({"GET", "POST"})


def _registrar(
    agente: Any,
    metodo: str,
    ruta: str,
    estado: int,
    duracion_ms: int,
    error: str | None,
    datos: dict[str, Any],
) -> None:
    db = SessionLocal()
    try:
        apply_tenant_context(db, agente.asiento_id)
        uso.registrar(
            db,
            asiento_id=agente.asiento_id,
            agente_id=agente.id,
            metodo=metodo,
            ruta=ruta,
            estado=estado,
            duracion_ms=duracion_ms,
            error=error,
            vista=datos.get("vista"),
            skill=datos.get("skill"),
            llm=bool(datos.get("llm", False)),
            propuestas=int(datos.get("propuestas", 0) or 0),
            descartados=int(datos.get("descartados", 0) or 0),
        )
    except Exception:
        logger.exception("No se pudo escribir agentes_uso para %s %s", metodo, ruta)
        db.rollback()
    finally:
        db.close()


class UsoAgentesMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or not str(scope.get("path", "")).startswith(PREFIJO)
            or str(scope.get("method", "")) not in METODOS
        ):
            await self.app(scope, receive, send)
            return

        inicio = time.monotonic()
        estado = {"codigo": 500}

        async def enviar(message: Message) -> None:
            if message["type"] == "http.response.start":
                estado["codigo"] = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, enviar)
        finally:
            estado_scope = scope.get("state") or {}
            agente = estado_scope.get("agente")
            if agente is not None:
                datos = estado_scope.get("agente_uso") or {}
                error = estado_scope.get("agente_error")
                await to_thread.run_sync(
                    partial(
                        _registrar,
                        agente,
                        str(scope.get("method", "")),
                        str(scope.get("path", "")),
                        estado["codigo"],
                        int((time.monotonic() - inicio) * 1000),
                        error,
                        datos,
                    )
                )
