"""Tareas, lecciones, peritaciones, apuntes, backlog y calendario (EX-06).

Cuatro colecciones de negocio con la misma disciplina que EX-04/EX-05: UUID,
FK a ``asientos``, RLS por asiento y ``expediente_id`` como referencia lógica
(sin FK; la validación cruzada se hace al escribir).

``tareas`` conserva el booleano antiguo ``hecha``: los datos históricos tienen
tareas con ``hecha: true`` y sin ``estado``, y la lectura las normaliza a la
columna «hecha» del tablero (``estado`` es el campo canónico). ``backlog``
guarda una fila por ítem; el máximo de 12 es regla de servicio, no constraint.
``calendario`` es un registro global de claves por asiento (sin RLS): la ruta
ICS no tiene sesión y resuelve la clave antes de fijar el asiento.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow
from app.models.auditoria_usuario import AuditoriaUsuarioMixin


class _Timestamps:
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class Tarea(_Timestamps, AuditoriaUsuarioMixin, Base):
    __tablename__ = "tareas"
    __table_args__ = (
        CheckConstraint("btrim(titulo) <> ''", name="ck_tareas_titulo"),
        Index("ix_tareas_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_tareas_asiento_expediente", "asiento_id", "expediente_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_tareas_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    titulo: Mapped[str] = mapped_column(Text, nullable=False)
    vence: Mapped[date | None] = mapped_column(Date)
    expediente_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    estado: Mapped[str | None] = mapped_column(Text)
    notas: Mapped[str | None] = mapped_column(Text)
    # Compatibilidad con el booleano del legacy: se sincroniza con ``estado``
    # al escribir y la lectura lo deriva del estado canónico.
    hecha: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # EX-20: origen de la propuesta aplicada (nullable, metadato interno).
    origen: Mapped[str | None] = mapped_column(Text)


class Leccion(_Timestamps, AuditoriaUsuarioMixin, Base):
    __tablename__ = "lecciones"
    __table_args__ = (
        CheckConstraint("btrim(titulo) <> ''", name="ck_lecciones_titulo"),
        CheckConstraint("btrim(detalle) <> ''", name="ck_lecciones_detalle"),
        Index("ix_lecciones_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_lecciones_asiento_expediente", "asiento_id", "expediente_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_lecciones_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    ambito: Mapped[str | None] = mapped_column(Text)
    titulo: Mapped[str] = mapped_column(Text, nullable=False)
    detalle: Mapped[str] = mapped_column(Text, nullable=False)
    expediente_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    aplicada: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # EX-20: origen de la propuesta aplicada (nullable, metadato interno).
    origen: Mapped[str | None] = mapped_column(Text)


class Peritacion(_Timestamps, AuditoriaUsuarioMixin, Base):
    __tablename__ = "peritaciones"
    __table_args__ = (
        Index("ix_peritaciones_asiento_creado", "asiento_id", "creado_en", "id"),
        Index(
            "ix_peritaciones_asiento_expediente", "asiento_id", "expediente_id"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_peritaciones_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    tipo: Mapped[str | None] = mapped_column(Text)
    cliente: Mapped[str | None] = mapped_column(Text)
    expediente_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    elemento: Mapped[str | None] = mapped_column(Text)
    hipotesis: Mapped[str | None] = mapped_column(Text)
    hallazgos: Mapped[str | None] = mapped_column(Text)
    causa: Mapped[str | None] = mapped_column(Text)
    estado: Mapped[str | None] = mapped_column(Text)


class Apunte(_Timestamps, AuditoriaUsuarioMixin, Base):
    __tablename__ = "apuntes"
    __table_args__ = (
        CheckConstraint("btrim(tipo) <> ''", name="ck_apuntes_tipo"),
        CheckConstraint("btrim(concepto) <> ''", name="ck_apuntes_concepto"),
        Index("ix_apuntes_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_apuntes_asiento_expediente", "asiento_id", "expediente_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_apuntes_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    tipo: Mapped[str] = mapped_column(Text, nullable=False)
    categoria: Mapped[str | None] = mapped_column(Text)
    concepto: Mapped[str] = mapped_column(Text, nullable=False)
    # NUMERIC, nunca float: el importe es dinero.
    importe: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    expediente_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))


class BacklogItem(_Timestamps, Base):
    """Una fila por ítem del backlog del asiento (máximo 12, regla de servicio)."""

    __tablename__ = "backlog"
    __table_args__ = (
        Index("ix_backlog_asiento_t", "asiento_id", "t", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_backlog_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    titulo: Mapped[str] = mapped_column(Text, nullable=False)
    prioridad: Mapped[str] = mapped_column(
        Text, nullable=False, default="media", server_default="media"
    )
    estado: Mapped[str] = mapped_column(
        Text, nullable=False, default="pendiente", server_default="pendiente"
    )
    pedido_por: Mapped[str | None] = mapped_column(Text)
    t: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class CalendarioClave(Base):
    """Clave ICS por asiento (dato global, sin RLS).

    La ruta ``/api/calendario.ics`` no tiene sesión: resuelve la clave antes de
    fijar el asiento. El legacy no tenía rutas de alta ni revocación; las
    claves se gestionan por seed/SQL.
    """

    __tablename__ = "calendario"
    __table_args__ = (
        UniqueConstraint("clave", name="uq_calendario_clave"),
        Index("ix_calendario_asiento", "asiento_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_calendario_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    clave: Mapped[str] = mapped_column(Text, nullable=False)
    revocada: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )
