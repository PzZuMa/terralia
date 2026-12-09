"""Backlog por asiento (EX-06).

Derivación del ``/api/backlog`` del legacy: una lista de como máximo 12 ítems
por asiento, sin edición ni borrado. El ``POST`` recibe un cuerpo plano
``{titulo, prioridad}`` y añade ``id``, ``t``, ``titulo`` recortado a 200,
``prioridad`` restringida a alta|media|baja (defecto media), ``estado:
'pendiente'`` y ``pedidoPor`` de la sesión (nombre completo, con el email como
respaldo: equivale a la etiqueta del sistema anterior).

El máximo es una regla de servicio, no un constraint: el legacy lo comprobaba
al escribir.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.oficina_ex06 import BacklogItem
from app.models.user import User

MAX_ITEMS = 12
TITULO_MAX = 200
PRIORIDADES = ("alta", "media", "baja")
PRIORIDAD_DEFECTO = "media"
ESTADO_INICIAL = "pendiente"


def listar(db: Session) -> list[BacklogItem]:
    return list(
        db.scalars(select(BacklogItem).order_by(BacklogItem.t, BacklogItem.id))
    )


def _pedido_por(usuario: User) -> str:
    return usuario.full_name or usuario.email


def crear(
    db: Session,
    asiento_id: uuid.UUID,
    usuario: User,
    titulo: str | None,
    prioridad: str | None,
) -> int:
    """Añade un ítem y devuelve el total; 409 si ya hay 12."""
    total = db.scalar(select(func.count()).select_from(BacklogItem)) or 0
    if total >= MAX_ITEMS:
        raise ErrorApi(409, "BACKLOG_LLENO", "Máximo 12 ítems (cl. 3 Etapa 4).")

    item = BacklogItem(
        asiento_id=asiento_id,
        titulo=str(titulo or "")[:TITULO_MAX],
        prioridad=prioridad if prioridad in PRIORIDADES else PRIORIDAD_DEFECTO,
        estado=ESTADO_INICIAL,
        pedido_por=_pedido_por(usuario),
        t=utcnow(),
    )
    db.add(item)
    db.commit()
    return total + 1
