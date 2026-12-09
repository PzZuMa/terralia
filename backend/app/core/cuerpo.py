"""Lectura de cuerpos con tope, sin cargar más de lo permitido.

``Request.body()`` acumula el cuerpo completo antes de que la ruta pueda
comprobar el límite. Este iterador corta en cuanto se supera el máximo, de modo
que un cuerpo gigante no se copia entero en memoria.
"""

from __future__ import annotations

from fastapi import Request

from app.core.errores import ErrorApi


async def leer_cuerpo_limitado(
    request: Request,
    maximo: int,
    codigo: str,
    detalle: str | None = None,
) -> bytes:
    trozos: list[bytes] = []
    total = 0
    async for trozo in request.stream():
        total += len(trozo)
        if total > maximo:
            raise ErrorApi(413, codigo, detalle)
        trozos.append(trozo)
    return b"".join(trozos)
