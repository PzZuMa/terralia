"""Backlog por asiento (EX-06).

``GET /api/backlog`` devuelve ``{ok, backlog: {items: []}}`` y
``POST /api/backlog`` recibe el cuerpo plano del legacy ``{titulo, prioridad}``
y responde ``{ok, total}``. No hay PUT ni DELETE: el legacy no los tenía y no
se inventan.

La ruta pertenece al módulo de contrato ``oficina`` desde la migración de seed
0009: sus mutaciones se auditan con ese módulo y el gate humano de borrados no
cambia (no hay DELETE). El asiento sale siempre de la sesión.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import TenantContext, get_tenant_context
from app.schemas.oficina_ex06 import BacklogAlta, RespuestaBacklog, RespuestaBacklogAlta
from app.services.backlog import crear as crear_item
from app.services.backlog import listar

router = APIRouter(tags=["backlog"])


@router.get("/api/backlog", response_model=RespuestaBacklog)
def listar_backlog(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "backlog": {"items": listar(context.db)}}


@router.post("/api/backlog", response_model=RespuestaBacklogAlta)
def crear_backlog(
    payload: BacklogAlta,
    context: TenantContext = Depends(get_tenant_context),
):
    total = crear_item(
        context.db,
        context.asiento_id,
        context.user,
        payload.titulo,
        payload.prioridad,
    )
    return {"ok": True, "total": total}
