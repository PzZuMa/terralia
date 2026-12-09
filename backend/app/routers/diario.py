"""Rutas del diario de obra (EX-07).

Mismas rutas y forma que el CRUD genérico del legacy
(``/api/oficina/diarioobra``): ``{ok, items}``, ``{ok, item}`` y ``{ok}``.
La descarga de adjuntos es una ruta autenticada con RLS del asiento.

El gate humano de EX-03 actúa sobre el DELETE como dependencia global; aquí no
se duplica. El asiento sale siempre de la sesión.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from app.api.deps import TenantContext, get_tenant_context
from app.core.errores import ErrorApi
from app.schemas.oficina import RespuestaOk
from app.schemas.oficina_ex07 import (
    EnvoltorioDiario,
    EnvoltorioDiarioEdicion,
    ItemDiario,
    ListaDiario,
)
from app.services.adjuntos import ruta_fisica
from app.services.diario import (
    actualizar as actualizar_entrada,
)
from app.services.diario import (
    borrar as borrar_entrada,
)
from app.services.diario import (
    crear as crear_entrada,
)
from app.services.diario import (
    listar as listar_diario,
)
from app.services.diario import obtener_adjunto
from app.services.oficina import validar_peso

router = APIRouter(prefix="/api/oficina/diarioobra", tags=["diario"])


def _id_o_404(valor: str) -> uuid.UUID:
    try:
        return uuid.UUID(valor)
    except (TypeError, ValueError):
        raise ErrorApi(404, "ITEM_NO_EXISTE") from None


def _adjunto_o_404(valor: str) -> uuid.UUID:
    try:
        return uuid.UUID(valor)
    except (TypeError, ValueError):
        raise ErrorApi(404, "ADJUNTO_NO_EXISTE") from None


def _nombre_seguro(nombre: str | None, mime: str) -> str:
    limpio = (nombre or "").replace("\\", "/").split("/")[-1].strip()
    if limpio in ("", ".", ".."):
        extension = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
        return "adjunto" + extension.get(mime, "")
    return limpio


@router.get("", response_model=ListaDiario)
def get_diario(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar_diario(context.db)}


@router.post("", response_model=ItemDiario)
def post_diario(
    payload: EnvoltorioDiario,
    context: TenantContext = Depends(get_tenant_context),
):
    # El tope de 3 MB se mide sobre el ítem normalizado, antes de decodificar
    # las fotos (misma doctrina que el CRUD genérico del legacy).
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear_entrada(
            context.db, context.asiento_id, context.user, payload.item
        ),
    }


@router.put("/{item_id}", response_model=ItemDiario)
def put_diario(
    item_id: str,
    payload: EnvoltorioDiarioEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar_entrada(
            context.db, context.user, _id_o_404(item_id), payload.item
        ),
    }


@router.delete("/{item_id}", response_model=RespuestaOk)
def delete_diario(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar_entrada(context.db, _id_o_404(item_id))
    return {"ok": True}


@router.get("/{item_id}/adjuntos/{adjunto_id}", response_class=FileResponse)
def get_adjunto(
    item_id: str,
    adjunto_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    """Descarga autenticada del binario; la ruta registrada nunca se expone."""
    adjunto = obtener_adjunto(
        context.db, _id_o_404(item_id), _adjunto_o_404(adjunto_id)
    )
    try:
        destino = ruta_fisica(adjunto.ruta)
    except ValueError:
        raise ErrorApi(404, "ADJUNTO_NO_EXISTE") from None
    if not destino.is_file():
        raise ErrorApi(404, "ADJUNTO_NO_EXISTE")

    return FileResponse(
        Path(destino),
        media_type=adjunto.mime,
        filename=_nombre_seguro(adjunto.nombre, adjunto.mime),
    )
