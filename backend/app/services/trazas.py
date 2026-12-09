"""Lectura del ledger de auditoría.

``listar_trazas`` sigue alimentando el contexto interno del agente IA
(``Trazas``): devuelve las últimas 200 mutaciones del asiento. La vista humana
de auditoría se mudó a ``/plataforma/auditoria`` y usa
``consultar_trazas_plataforma``, que consulta el ledger global con filtros.

No hay tabla de trazas paralela: el ledger de EX-02 es la única fuente.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auditoria import METODOS_AUDITADOS, timestamp_canonico
from app.models.asiento import Asiento
from app.models.auditoria import AuditoriaEvento
from app.models.platform_admin import PlatformAdmin
from app.models.user import User

TOPE_TRAZAS = 200


def listar_trazas(db: Session, asiento_id: uuid.UUID) -> list[dict]:
    filas = db.scalars(
        select(AuditoriaEvento)
        .where(
            AuditoriaEvento.asiento_id == asiento_id,
            AuditoriaEvento.evento == "result",
            AuditoriaEvento.metodo.in_(sorted(METODOS_AUDITADOS)),
        )
        .order_by(AuditoriaEvento.seq.desc())
        .limit(TOPE_TRAZAS)
    )
    return [
        {
            "t": timestamp_canonico(fila.ts),
            "accion": fila.metodo,
            "coleccion": fila.modulo,
            "ruta": fila.ruta,
            "estado": fila.estado,
            "actor": str(fila.actor_id) if fila.actor_id else None,
        }
        for fila in filas
    ]


def consultar_trazas_plataforma(
    db: Session,
    *,
    asiento_id: uuid.UUID | None = None,
    sin_asiento: bool = False,
    actor_id: uuid.UUID | None = None,
    modulo: str | None = None,
    metodo: str | None = None,
    evento: str | None = None,
    resultado: str | None = None,
    desde: datetime | None = None,
    hasta: datetime | None = None,
    q: str | None = None,
    limite: int = 100,
    offset: int = 0,
) -> dict:
    """Consulta global del ledger para el backoffice de plataforma.

    Devuelve los eventos completos con metadatos de estudio y actor. No hay
    RLS: es la excepción de plataforma y la protección es la dependencia
    ``require_platform_admin``. Los payloads del ledger nunca se devuelven.
    """
    condiciones = []
    if sin_asiento:
        condiciones.append(AuditoriaEvento.asiento_id.is_(None))
    elif asiento_id is not None:
        condiciones.append(AuditoriaEvento.asiento_id == asiento_id)
    if actor_id is not None:
        condiciones.append(AuditoriaEvento.actor_id == actor_id)
    if modulo:
        condiciones.append(AuditoriaEvento.modulo == modulo)
    if metodo:
        condiciones.append(AuditoriaEvento.metodo == metodo)
    if evento:
        condiciones.append(AuditoriaEvento.evento == evento)
    if resultado == "ok":
        condiciones.append(AuditoriaEvento.estado >= 200)
        condiciones.append(AuditoriaEvento.estado < 400)
    elif resultado == "error":
        condiciones.append(AuditoriaEvento.estado >= 400)
    if desde is not None:
        condiciones.append(AuditoriaEvento.ts >= desde)
    if hasta is not None:
        condiciones.append(AuditoriaEvento.ts <= hasta)

    termino = (q or "").strip()
    if termino:
        patron = f"%{termino}%"
        condiciones.append(
            or_(
                AuditoriaEvento.ruta.ilike(patron),
                AuditoriaEvento.modulo.ilike(patron),
                Asiento.codigo.ilike(patron),
                Asiento.nombre.ilike(patron),
                User.email.ilike(patron),
                User.full_name.ilike(patron),
                PlatformAdmin.email.ilike(patron),
                PlatformAdmin.full_name.ilike(patron),
            )
        )

    base = (
        select(AuditoriaEvento.seq)
        .select_from(AuditoriaEvento)
        .outerjoin(Asiento, Asiento.id == AuditoriaEvento.asiento_id)
        .outerjoin(User, User.id == AuditoriaEvento.actor_id)
        .outerjoin(PlatformAdmin, PlatformAdmin.id == AuditoriaEvento.actor_id)
        .where(*condiciones)
    )
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)

    filas = db.execute(
        select(
            AuditoriaEvento.seq,
            AuditoriaEvento.ts,
            AuditoriaEvento.evento,
            AuditoriaEvento.metodo,
            AuditoriaEvento.ruta,
            AuditoriaEvento.estado,
            AuditoriaEvento.modulo,
            AuditoriaEvento.asiento_id,
            AuditoriaEvento.actor_id,
            Asiento.codigo.label("asiento_codigo"),
            Asiento.nombre.label("asiento_nombre"),
            User.email.label("usuario_email"),
            User.full_name.label("usuario_nombre"),
            PlatformAdmin.email.label("admin_email"),
            PlatformAdmin.full_name.label("admin_nombre"),
        )
        .select_from(AuditoriaEvento)
        .outerjoin(Asiento, Asiento.id == AuditoriaEvento.asiento_id)
        .outerjoin(User, User.id == AuditoriaEvento.actor_id)
        .outerjoin(PlatformAdmin, PlatformAdmin.id == AuditoriaEvento.actor_id)
        .where(*condiciones)
        .order_by(AuditoriaEvento.seq.desc())
        .limit(limite)
        .offset(offset)
    ).all()

    eventos = []
    for fila in filas:
        actor_email = fila.usuario_email or fila.admin_email
        actor_nombre = fila.usuario_nombre or fila.admin_nombre
        actor_tipo = (
            "estudio" if fila.usuario_email else ("plataforma" if fila.admin_email else None)
        )
        eventos.append(
            {
                "seq": fila.seq,
                "t": timestamp_canonico(fila.ts),
                "evento": fila.evento,
                "metodo": fila.metodo,
                "ruta": fila.ruta,
                "estado": fila.estado,
                "modulo": fila.modulo,
                "asiento_id": fila.asiento_id,
                "asiento_codigo": fila.asiento_codigo,
                "asiento_nombre": fila.asiento_nombre,
                "actor_id": fila.actor_id,
                "actor_email": actor_email,
                "actor_nombre": actor_nombre,
                "actor_tipo": actor_tipo,
            }
        )

    modulos = list(
        db.scalars(
            select(AuditoriaEvento.modulo)
            .where(AuditoriaEvento.modulo.is_not(None))
            .distinct()
            .order_by(AuditoriaEvento.modulo)
        )
    )
    return {"total": total, "eventos": eventos, "modulos": modulos}
