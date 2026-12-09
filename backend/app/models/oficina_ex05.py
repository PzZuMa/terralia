"""Órdenes, certificaciones, actas y licencias (EX-05).

Cuatro colecciones de oficina con la misma disciplina que EX-04: UUID, FK a
``asientos``, RLS por asiento y ``expediente_id`` como referencia lógica (sin
FK; la validación cruzada se hace al escribir). Los importes son ``NUMERIC``,
las fechas ``DATE`` y los textos largos ``TEXT``.

``acta_evaluaciones`` modela una consulta por fila (append-only por ausencia de
rutas de edición/borrado) y ``acta_evaluacion_pronunciamientos`` guarda el
pronunciamiento único por asiento (la PK es ``asiento_id``). ``fuentes`` es
JSONB porque el contrato del legacy admite una lista de valores arbitrarios de
hasta 10 elementos; el resto de campos son columnas explícitas.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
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


class Orden(_Timestamps, AuditoriaUsuarioMixin, Base):
    __tablename__ = "ordenes"
    __table_args__ = (
        CheckConstraint("btrim(descripcion) <> ''", name="ck_ordenes_descripcion"),
        Index("ix_ordenes_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_ordenes_asiento_expediente", "asiento_id", "expediente_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_ordenes_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    expediente_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    tipo: Mapped[str | None] = mapped_column(String(50))
    descripcion: Mapped[str] = mapped_column(Text, nullable=False)
    # EX-20: origen de la propuesta aplicada (nullable, metadato interno).
    origen: Mapped[str | None] = mapped_column(Text)


class Certificacion(_Timestamps, AuditoriaUsuarioMixin, Base):
    __tablename__ = "certificaciones"
    __table_args__ = (
        CheckConstraint("btrim(numero) <> ''", name="ck_certificaciones_numero"),
        Index("ix_certificaciones_asiento_creado", "asiento_id", "creado_en", "id"),
        Index(
            "ix_certificaciones_asiento_expediente",
            "asiento_id",
            "expediente_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_certificaciones_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    expediente_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    numero: Mapped[str] = mapped_column(String(100), nullable=False)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    importe: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    estado: Mapped[str | None] = mapped_column(String(50))
    concepto: Mapped[str | None] = mapped_column(Text)
    # El formulario del legacy no las mostraba, pero los datos históricos sí
    # las tienen y el DSO se calcula con ellas.
    fecha_emision: Mapped[date | None] = mapped_column(Date)
    fecha_cobro: Mapped[date | None] = mapped_column(Date)


class Acta(_Timestamps, AuditoriaUsuarioMixin, Base):
    __tablename__ = "actas"
    __table_args__ = (
        CheckConstraint("btrim(resumen) <> ''", name="ck_actas_resumen"),
        Index("ix_actas_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_actas_asiento_expediente", "asiento_id", "expediente_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_actas_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    expediente_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    tipo: Mapped[str | None] = mapped_column(String(50))
    participantes: Mapped[str | None] = mapped_column(String(300))
    resumen: Mapped[str] = mapped_column(Text, nullable=False)
    # EX-20: origen de la propuesta aplicada (nullable, metadato interno).
    origen: Mapped[str | None] = mapped_column(Text)


class Licencia(_Timestamps, AuditoriaUsuarioMixin, Base):
    """``licencias`` ES la colección de trámites del legacy.

    No existe una colección ``tramites`` separada en la fuente: el formulario
    y la vista de Licencias son la misma entidad. Por eso no se crea una tabla
    nueva ni se normaliza el trámite aparte.
    """

    __tablename__ = "licencias"
    __table_args__ = (
        CheckConstraint("btrim(tramite) <> ''", name="ck_licencias_tramite"),
        Index("ix_licencias_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_licencias_asiento_expediente", "asiento_id", "expediente_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_licencias_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    expediente_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    tramite: Mapped[str] = mapped_column(String(200), nullable=False)
    organismo: Mapped[str | None] = mapped_column(String(200))
    fecha_solicitud: Mapped[date | None] = mapped_column(Date)
    ref_expediente: Mapped[str | None] = mapped_column(String(200))
    estado: Mapped[str | None] = mapped_column(String(50))
    notas: Mapped[str | None] = mapped_column(Text)
    # EX-20: origen de la propuesta aplicada (nullable, metadato interno).
    origen: Mapped[str | None] = mapped_column(Text)


class ActaEvaluacion(Base):
    """Una consulta del acta de evaluación (append-only por contrato de rutas)."""

    __tablename__ = "acta_evaluaciones"
    __table_args__ = (
        Index("ix_acta_evaluaciones_asiento_t", "asiento_id", "t", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_acta_evaluaciones_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    t: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    usuario: Mapped[str] = mapped_column(String(200), nullable=False)
    # Autor de la sesión (nullable para las filas importadas del legacy).
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_acta_evaluaciones_usuario_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    pregunta: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    respuesta: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    fuentes: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    valoracion: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    minutos_ahorrados: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))


class ActaEvaluacionPronunciamiento(Base):
    """Pronunciamiento único por asiento (se reemplaza al volver a emitirlo)."""

    __tablename__ = "acta_evaluacion_pronunciamientos"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('GO', 'GO CON AJUSTES', 'NO-GO')",
            name="ck_acta_pronunciamiento_decision",
        ),
    )

    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id",
            name="fk_acta_pronunciamientos_asiento_id",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    fecha: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    por: Mapped[str] = mapped_column(String(200), nullable=False)
    por_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_acta_pronunciamientos_por_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
