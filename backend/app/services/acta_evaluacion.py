"""Acta de evaluación: consultas append-only y pronunciamiento único (EX-05).

* Una consulta por fila en ``acta_evaluaciones``; no hay rutas de edición ni
  borrado, así que el registro es append-only por contrato.
* El pronunciamiento vive en ``acta_evaluacion_pronunciamientos`` con PK
  ``asiento_id``: volver a emitirlo reemplaza el anterior (único por asiento).
* Solo ``socio``, ``estudio`` y ``gestor`` pueden pronunciarse. El legacy
  guardaba ``decision=null`` ante una decisión inválida; aquí se rechaza con
  422 ``DECISION_INVALIDA`` para no escribir un pronunciamiento vacío.
* Los textos se recortan a 2000/5000 caracteres y las fuentes a 10, como en la
  ruta del legacy. El usuario sale de la sesión, nunca del cuerpo.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.oficina_ex05 import ActaEvaluacion, ActaEvaluacionPronunciamiento
from app.models.user import User
from app.schemas.oficina_ex05 import ConsultaAlta

DECISIONES = ("GO", "GO CON AJUSTES", "NO-GO")
ROLES_PRONUNCIAMIENTO = frozenset({"socio", "estudio", "gestor"})

MAX_PREGUNTA = 2000
MAX_RESPUESTA = 5000
MAX_FUENTES = 10


def nombre_usuario(user: User) -> str:
    return user.full_name or user.email


def leer(db: Session) -> tuple[list[ActaEvaluacion], ActaEvaluacionPronunciamiento | None]:
    consultas = list(
        db.scalars(select(ActaEvaluacion).order_by(ActaEvaluacion.t, ActaEvaluacion.id))
    )
    # RLS limita a una sola fila como máximo (PK del asiento de la sesión).
    pronunciamiento = db.scalar(select(ActaEvaluacionPronunciamiento))
    return consultas, pronunciamiento


def crear_consulta(
    db: Session,
    asiento_id: uuid.UUID,
    usuario: str,
    datos: ConsultaAlta,
    usuario_id: uuid.UUID | None = None,
) -> int:
    consulta = ActaEvaluacion(
        asiento_id=asiento_id,
        usuario=usuario,
        usuario_id=usuario_id,
        pregunta=(datos.pregunta or "")[:MAX_PREGUNTA],
        respuesta=(datos.respuesta or "")[:MAX_RESPUESTA],
        fuentes=list(datos.fuentes[:MAX_FUENTES]),
        valoracion=datos.valoracion,
        minutos_ahorrados=datos.minutos_ahorrados,
    )
    db.add(consulta)
    db.commit()
    return db.scalar(select(func.count()).select_from(ActaEvaluacion)) or 0


def emitir_pronunciamiento(
    db: Session,
    asiento_id: uuid.UUID,
    usuario: str,
    decision: str | None,
    usuario_id: uuid.UUID | None = None,
) -> ActaEvaluacionPronunciamiento:
    if decision not in DECISIONES:
        raise ErrorApi(422, "DECISION_INVALIDA")

    pronunciamiento = db.get(ActaEvaluacionPronunciamiento, asiento_id)
    if pronunciamiento is None:
        pronunciamiento = ActaEvaluacionPronunciamiento(
            asiento_id=asiento_id,
            decision=decision,
            fecha=utcnow(),
            por=usuario,
            por_id=usuario_id,
        )
        db.add(pronunciamiento)
    else:
        pronunciamiento.decision = decision
        pronunciamiento.fecha = utcnow()
        pronunciamiento.por = usuario
        pronunciamiento.por_id = usuario_id

    db.commit()
    db.refresh(pronunciamiento)
    return pronunciamiento
