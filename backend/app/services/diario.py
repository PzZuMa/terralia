"""Servicio del diario de obra (EX-07).

Conserva la forma del CRUD genérico del legacy (``{ok, items}`` / ``{ok,
item}`` / ``{ok}``, fusión en el PUT, 404 ``ITEM_NO_EXISTE``) y añade la
adaptación del plan de exportación: las fotos dataURL se validan y se guardan
en disco con nombre generado, registrando la ruta en ``diario_adjuntos``. La
respuesta solo devuelve metadatos, nunca el base64.

La autoría es siempre la de la sesión: un ``usuario`` del cuerpo se ignora.
Al reemplazar o borrar fotos se eliminan los ficheros que sobran.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.oficina import Expediente
from app.models.oficina_ex07 import DiarioAdjunto, DiarioObra
from app.models.user import User
from app.schemas.oficina_ex07 import AdjuntoLeido, DiarioRead
from app.services.adjuntos import (
    borrar_ficheros,
    escribir_fotos,
    preparar_fotos,
    url_adjunto,
)
from app.services.auditoria_usuario import marcar_actualizacion
from app.services.horas import etiqueta_usuario


def _validar_expediente(db: Session, expediente_id: uuid.UUID | None) -> None:
    if expediente_id is not None and db.get(Expediente, expediente_id) is None:
        raise ErrorApi(404, "EXPEDIENTE_NO_EXISTE")


def _normalizar_fecha(valor: datetime | None) -> datetime:
    if valor is None:
        return utcnow()
    return valor if valor.tzinfo is not None else valor.replace(tzinfo=UTC)


def _adjuntos_de(db: Session, diario_id: uuid.UUID) -> list[DiarioAdjunto]:
    return list(
        db.scalars(
            select(DiarioAdjunto)
            .where(DiarioAdjunto.diario_id == diario_id)
            .order_by(DiarioAdjunto.creado_en, DiarioAdjunto.id)
        )
    )


def serializar(entrada: DiarioObra, adjuntos: list[DiarioAdjunto]) -> DiarioRead:
    return DiarioRead(
        id=entrada.id,
        fecha=entrada.fecha,
        tipo=entrada.tipo,
        texto=entrada.texto,
        expediente_id=entrada.expediente_id,
        usuario=entrada.usuario,
        origen=entrada.origen,
        creado_por_id=entrada.usuario_id,
        creado_por=entrada.usuario,
        actualizado_por_id=entrada.actualizado_por_id,
        actualizado_por=entrada.actualizado_por,
        fotos=[
            AdjuntoLeido(
                id=adjunto.id,
                nombre=adjunto.nombre,
                kb=max(0, round(adjunto.bytes / 1024)),
                url=url_adjunto(entrada.id, adjunto.id),
            )
            for adjunto in adjuntos
        ],
        creado_en=entrada.creado_en,
        actualizado_en=entrada.actualizado_en,
    )


def listar(db: Session) -> list[DiarioRead]:
    entradas = list(
        db.scalars(select(DiarioObra).order_by(DiarioObra.fecha, DiarioObra.id))
    )
    adjuntos: dict[uuid.UUID, list[DiarioAdjunto]] = defaultdict(list)
    for adjunto in db.scalars(
        select(DiarioAdjunto).order_by(DiarioAdjunto.creado_en, DiarioAdjunto.id)
    ):
        adjuntos[adjunto.diario_id].append(adjunto)
    return [serializar(entrada, adjuntos[entrada.id]) for entrada in entradas]


def crear(
    db: Session, asiento_id: uuid.UUID, user: User, datos, base=None
) -> DiarioRead:
    _validar_expediente(db, datos.expediente_id)
    preparadas = preparar_fotos(datos.fotos)

    entrada = DiarioObra(
        asiento_id=asiento_id,
        usuario_id=user.id,
        usuario=etiqueta_usuario(user),
        fecha=_normalizar_fecha(datos.fecha),
        tipo=datos.tipo,
        texto=datos.texto,
        expediente_id=datos.expediente_id,
        origen=datos.origen,
    )
    marcar_actualizacion(entrada, user)
    nuevos: list[DiarioAdjunto] = []
    db.add(entrada)
    try:
        db.flush()
        nuevos = escribir_fotos(db, asiento_id, entrada.id, preparadas, base)
        db.commit()
    except Exception:
        db.rollback()
        borrar_ficheros(nuevos, base)
        raise
    db.refresh(entrada)
    return serializar(entrada, _adjuntos_de(db, entrada.id))


def actualizar(
    db: Session, user: User, item_id: uuid.UUID, datos, base=None
) -> DiarioRead:
    entrada = db.get(DiarioObra, item_id)
    if entrada is None:
        raise ErrorApi(404, "ITEM_NO_EXISTE")

    campos = datos.model_dump(exclude_unset=True, by_alias=False, mode="python")
    for clave in ("id", "creado_en", "actualizado_en", "usuario"):
        campos.pop(clave, None)

    reemplazar_fotos = "fotos" in campos
    campos.pop("fotos", None)

    if "expediente_id" in campos:
        _validar_expediente(db, campos["expediente_id"])
    if "fecha" in campos:
        campos["fecha"] = _normalizar_fecha(campos["fecha"])

    # Validar el conjunto nuevo antes de tocar los ficheros antiguos.
    preparadas = preparar_fotos(datos.fotos) if reemplazar_fotos else None

    antiguos: list[DiarioAdjunto] = []
    nuevos: list[DiarioAdjunto] = []
    if reemplazar_fotos:
        antiguos = _adjuntos_de(db, entrada.id)
        for adjunto in antiguos:
            db.delete(adjunto)

    for clave, valor in campos.items():
        setattr(entrada, clave, valor)
    entrada.actualizado_en = utcnow()
    marcar_actualizacion(entrada, user)

    try:
        if preparadas is not None:
            nuevos = escribir_fotos(
                db, entrada.asiento_id, entrada.id, preparadas, base
            )
        db.commit()
    except Exception:
        db.rollback()
        borrar_ficheros(nuevos, base)
        raise

    if reemplazar_fotos:
        borrar_ficheros(antiguos, base)

    db.refresh(entrada)
    return serializar(entrada, _adjuntos_de(db, entrada.id))


def borrar(db: Session, item_id: uuid.UUID, base=None) -> None:
    entrada = db.get(DiarioObra, item_id)
    if entrada is None:
        raise ErrorApi(404, "ITEM_NO_EXISTE")

    adjuntos = _adjuntos_de(db, entrada.id)
    db.delete(entrada)
    db.commit()
    borrar_ficheros(adjuntos, base)


def obtener_adjunto(
    db: Session, diario_id: uuid.UUID, adjunto_id: uuid.UUID
) -> DiarioAdjunto:
    adjunto = db.get(DiarioAdjunto, adjunto_id)
    if adjunto is None or adjunto.diario_id != diario_id:
        raise ErrorApi(404, "ADJUNTO_NO_EXISTE")
    return adjunto
