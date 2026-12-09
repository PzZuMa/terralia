"""Rutas de horas (EX-07).

``GET/POST /api/horas`` y ``DELETE /api/horas/<id>``. El cuerpo del POST es
**plano** (sin envoltorio ``item``), como el legacy. No hay PUT: una imputación
no se edita. El asiento sale siempre de ``get_tenant_context``; la query
``asiento`` se ignora.

El gate humano de EX-03 ya actúa como dependencia global sobre el DELETE: aquí
no se duplica ninguna comprobación de la cabecera.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.api.deps import TenantContext, get_tenant_context
from app.core.errores import ErrorApi
from app.models.oficina_ex07 import Hora
from app.schemas.oficina_ex07 import (
    HoraAlta,
    HoraRead,
    RespuestaBorradoHora,
    RespuestaHora,
    RespuestaHoras,
)
from app.services.horas import borrar as borrar_hora
from app.services.horas import crear as crear_hora
from app.services.horas import listar as listar_horas
from app.services.horas import puede_borrar

router = APIRouter(prefix="/api/horas", tags=["horas"])


def _id_o_404(valor: str) -> uuid.UUID:
    try:
        return uuid.UUID(valor)
    except (TypeError, ValueError):
        raise ErrorApi(404, "HORA_NO_EXISTE") from None


def _leer(hora: Hora, user) -> HoraRead:
    return HoraRead(
        id=hora.id,
        t=hora.t,
        usuario_id=hora.usuario_id,
        usuario=hora.usuario,
        expediente_id=hora.expediente_id,
        fase=hora.fase,
        tipo=hora.tipo,
        minutos=hora.minutos,
        nota=hora.nota,
        puede_borrar=puede_borrar(user, hora),
    )


@router.get("", response_model=RespuestaHoras)
def get_horas(context: TenantContext = Depends(get_tenant_context)):
    resumen = listar_horas(context.db, context.user)
    return {
        "ok": True,
        "horas": [_leer(hora, context.user) for hora in resumen["horas"]],
        "por_expediente": resumen["por_expediente"],
        "total_minutos": resumen["total_minutos"],
        "total_semana": resumen["total_semana"],
    }


@router.post("", response_model=RespuestaHora)
def post_hora(
    payload: HoraAlta,
    context: TenantContext = Depends(get_tenant_context),
):
    hora = crear_hora(context.db, context.asiento_id, context.user, payload)
    return {"ok": True, "hora": _leer(hora, context.user)}


@router.delete("/{hora_id}", response_model=RespuestaBorradoHora)
def delete_hora(
    hora_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    hora = borrar_hora(context.db, context.user, _id_o_404(hora_id))
    return {"ok": True, "borrado": hora.id}
