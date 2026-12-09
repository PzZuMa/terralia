"""Servicio de horas (EX-07).

La regla de visibilidad y borrado se re-deriva del contrato anterior:

* un jefe (``socio``, ``estudio``, ``gestor``) ve y borra todo el asiento;
* el resto solo ve lo suyo por ``usuario_id``, con respaldo por la etiqueta
  ``usuario`` para las filas históricas importadas sin usuario nuevo;
* un no-jefe no autor recibe el mismo 404 que un id inexistente: no se revela
  la existencia de lo ajeno.

El asiento sale siempre de la sesión (RLS); ninguna función lo acepta desde la
query ni desde el cuerpo. Los totales y ``puedeBorrar`` se calculan aquí para
que el cliente no duplique la regla de roles.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.oficina import Expediente
from app.models.oficina_ex07 import Hora
from app.models.user import User

ROLES_JEFE = frozenset({"socio", "estudio", "gestor"})
FASE_MAX = 60
NOTA_MAX = 500
MINUTOS_MIN = 1
MINUTOS_MAX = 1440
ULTIMAS = 100


def es_jefe(user: User) -> bool:
    return user.role in ROLES_JEFE


def etiqueta_usuario(user: User) -> str:
    """Etiqueta visible y de respaldo para filas históricas."""
    return (user.full_name or "").strip() or user.email


def _validar_expediente(db: Session, expediente_id: uuid.UUID | None) -> None:
    if expediente_id is not None and db.get(Expediente, expediente_id) is None:
        # Inexistente y ajeno producen la misma respuesta (RLS oculta el ajeno).
        raise ErrorApi(404, "EXPEDIENTE_NO_EXISTE")


def crear(db: Session, asiento_id: uuid.UUID, user: User, datos) -> Hora:
    tipo_entrada = datos.tipo
    es_estructural = tipo_entrada == "estructural"

    if datos.expediente_id is None and not es_estructural:
        raise ErrorApi(400, "EXPEDIENTE_O_TIPO_REQUERIDO")

    _validar_expediente(db, datos.expediente_id)

    minutos = max(MINUTOS_MIN, min(MINUTOS_MAX, datos.minutos))
    fase = str(datos.fase or "general")[:FASE_MAX]
    nota = str(datos.nota or "")[:NOTA_MAX]

    hora = Hora(
        asiento_id=asiento_id,
        usuario_id=user.id,
        usuario=etiqueta_usuario(user),
        expediente_id=datos.expediente_id,
        fase=fase,
        tipo="estructural" if es_estructural else "directa",
        minutos=minutos,
        nota=nota,
        t=utcnow(),
    )
    db.add(hora)
    db.commit()
    db.refresh(hora)
    return hora


def puede_borrar(user: User, hora: Hora) -> bool:
    if es_jefe(user):
        return True
    if hora.usuario_id is not None:
        return hora.usuario_id == user.id
    # Filas históricas sin usuario nuevo: manda la etiqueta.
    return hora.usuario == etiqueta_usuario(user)


def _condicion_visibilidad(user: User):
    if es_jefe(user):
        return None
    return or_(
        Hora.usuario_id == user.id,
        and_(
            Hora.usuario_id.is_(None),
            Hora.usuario == etiqueta_usuario(user),
        ),
    )


def _inicio_semana(ahora: datetime) -> datetime:
    """Lunes 00:00 UTC de la semana en curso (misma semana que el legacy)."""
    inicio_dia = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    return inicio_dia - timedelta(days=inicio_dia.weekday())


def listar(db: Session, user: User) -> dict:
    consulta = select(Hora).order_by(Hora.t, Hora.id)
    condicion = _condicion_visibilidad(user)
    if condicion is not None:
        consulta = consulta.where(condicion)
    visibles = list(db.scalars(consulta))

    por_expediente: dict[str, int] = {}
    for hora in visibles:
        clave = str(hora.expediente_id) if hora.expediente_id else "_estructural"
        por_expediente[clave] = por_expediente.get(clave, 0) + hora.minutos

    inicio = _inicio_semana(datetime.now(UTC))
    total_semana = sum(hora.minutos for hora in visibles if hora.t is not None and hora.t >= inicio)

    return {
        "horas": visibles[-ULTIMAS:],
        "por_expediente": por_expediente,
        "total_minutos": sum(hora.minutos for hora in visibles),
        "total_semana": total_semana,
    }


def borrar(db: Session, user: User, hora_id: uuid.UUID) -> Hora:
    hora = db.get(Hora, hora_id)
    if hora is None or not puede_borrar(user, hora):
        raise ErrorApi(404, "HORA_NO_EXISTE")
    db.delete(hora)
    db.commit()
    return hora
