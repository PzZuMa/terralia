"""Errores de API con el cuerpo estable del legacy: ``{ok, error}``.

FastAPI devuelve ``{"detail": ...}`` por defecto; las rutas de oficina
conservan el contrato anterior (``ITEM_NO_EXISTE``, ``CLIENTE_NO_EXISTE``,
``CONSULTA_CORTA``, ``ITEM_DEMASIADO_GRANDE``), legible por máquina.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request
from fastapi.responses import JSONResponse


@dataclass
class ErrorApi(Exception):
    status_code: int
    codigo: str
    detalle: str | None = None
    cabeceras: dict[str, str] | None = None

    def __post_init__(self) -> None:
        super().__init__(self.codigo)


async def manejar_error_api(request: Request, exc: ErrorApi) -> JSONResponse:
    # La traza de agentes (``agentes_uso``) necesita el código estable aunque
    # la respuesta salga por el manejador global; el estado es inocuo para el
    # resto de rutas.
    try:
        request.state.agente_error = exc.codigo
    except Exception:  # pragma: no cover - request.state siempre existe
        pass
    cuerpo: dict[str, object] = {"ok": False, "error": exc.codigo}
    if exc.detalle is not None:
        cuerpo["detalle"] = exc.detalle
    return JSONResponse(
        cuerpo, status_code=exc.status_code, headers=exc.cabeceras
    )
