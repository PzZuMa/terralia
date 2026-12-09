"""Gate humano de borrados (GD6) como dependencia global de FastAPI.

Solo se gatea ``DELETE /api/*`` de un módulo con ``gate_humano_borrado=true``.
La cabecera es ``X-Confirmar: SI``; se normaliza con ``strip().upper()`` para
aceptar ``si``/``Si`` con espacios, pero ``SÍ`` (con acento) no vale: el
contrato es ASCII y el frontal envía exactamente ``SI``.

El fallo de resolución del contrato responde 503 ``CONTRATO_NO_DISPONIBLE`` y
no ejecuta el borrado (fallo cerrado). Los cuerpos de error son estables y
legibles por máquina; el 428 incluye el id de módulo resuelto.
"""

from __future__ import annotations

import logging

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.contratos import ContratoNoDisponible, resolver_modulo

logger = logging.getLogger(__name__)

CABECERA_CONFIRMACION = "X-Confirmar"
VALOR_CONFIRMACION = "SI"

CODIGO_GATE_HUMANO = "HUMAN_GATE_CONFIRMACION"
CODIGO_CONTRATO_NO_DISPONIBLE = "CONTRATO_NO_DISPONIBLE"

ESTADO_GATE_HUMANO = 428
ESTADO_CONTRATO_NO_DISPONIBLE = 503


class ErrorGateHumano(Exception):
    """Error del gate con cuerpo JSON propio; se registra como handler."""

    def __init__(self, status_code: int, codigo: str, modulo: str | None = None) -> None:
        super().__init__(codigo)
        self.status_code = status_code
        self.codigo = codigo
        self.modulo = modulo


async def manejar_error_gate(_request: Request, exc: ErrorGateHumano) -> JSONResponse:
    cuerpo: dict[str, object] = {"ok": False, "error": exc.codigo}
    if exc.modulo is not None:
        cuerpo["modulo"] = exc.modulo
    return JSONResponse(cuerpo, status_code=exc.status_code)


def exigir_confirmacion_borrado(request: Request) -> None:
    """Dependencia global: no hace nada salvo en DELETE de ``/api/*``."""
    if request.method != "DELETE":
        return

    ruta = request.url.path
    if not (ruta == "/api" or ruta.startswith("/api/")):
        return

    try:
        modulo = resolver_modulo(ruta)
    except ContratoNoDisponible:
        logger.exception("Contrato no disponible; se aborta el DELETE %s sin ejecutarlo", ruta)
        raise ErrorGateHumano(
            ESTADO_CONTRATO_NO_DISPONIBLE, CODIGO_CONTRATO_NO_DISPONIBLE
        ) from None

    if not modulo.gate_humano_borrado:
        return

    confirmacion = request.headers.get(CABECERA_CONFIRMACION, "")
    if confirmacion.strip().upper() != VALOR_CONFIRMACION:
        raise ErrorGateHumano(ESTADO_GATE_HUMANO, CODIGO_GATE_HUMANO, modulo.id)
