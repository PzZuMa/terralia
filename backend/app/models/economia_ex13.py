"""Economía del estudio (EX-13): plan, propuestas, política y panel de precio.

* ``economia`` — un documento JSONB por asiento. El plan es una estructura
  abierta (equipo, ventas, presupuesto, tesorería, honorarios y propuesta) que
  el legacy guardaba entera; JSONB conserva esa forma sin inventar columnas.
* ``honorarios`` — propuestas de honorarios con estado cerrado. Sustituye a la
  colección genérica del sistema anterior.
* ``politica_precio`` — última política aprobada por asiento. Una fila por
  asiento, con el documento y quién la aprobó.
* ``panel_precio`` — última foto del panel calculado. No es histórico: se
  reemplaza en cada cálculo y guarda ``calculado_en`` para saber su edad.

Todas las tablas llevan RLS por asiento. El plan, la política y el panel no
admiten DELETE desde la aplicación; las propuestas sí (con el gate humano de
EX-03).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow
from app.models.auditoria_usuario import ActualizadoPorMixin, AuditoriaUsuarioMixin

ESTADOS_PROPUESTA = ("borrador", "presentada", "aceptada", "rechazada")


class Economia(AuditoriaUsuarioMixin, Base):
    __tablename__ = "economia"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(documento) = 'object'", name="ck_economia_documento"
        ),
    )

    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_economia_asiento_id", ondelete="RESTRICT"),
        primary_key=True,
    )
    documento: Mapped[dict] = mapped_column(JSONB, nullable=False)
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


class PropuestaHonorarios(AuditoriaUsuarioMixin, Base):
    __tablename__ = "honorarios"
    __table_args__ = (
        CheckConstraint("btrim(titulo) <> ''", name="ck_honorarios_titulo"),
        CheckConstraint(
            "char_length(titulo) <= 300", name="ck_honorarios_titulo_largo"
        ),
        CheckConstraint(
            "estado IN ('borrador', 'presentada', 'aceptada', 'rechazada')",
            name="ck_honorarios_estado",
        ),
        CheckConstraint("horas >= 0", name="ck_honorarios_horas"),
        Index("ix_honorarios_asiento_creado", "asiento_id", "creado_en", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_honorarios_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    titulo: Mapped[str] = mapped_column(Text, nullable=False)
    horas: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    coste_directo: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    honorarios: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    coste_estructural: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    beneficio_bruto: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    suelo_negociacion: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    estado: Mapped[str] = mapped_column(
        Text, nullable=False, default="borrador", server_default="borrador"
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


class PoliticaPrecio(ActualizadoPorMixin, Base):
    __tablename__ = "politica_precio"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(documento) = 'object'",
            name="ck_politica_precio_documento",
        ),
    )

    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_politica_precio_asiento_id", ondelete="RESTRICT"
        ),
        primary_key=True,
    )
    documento: Mapped[dict] = mapped_column(JSONB, nullable=False)
    aprobada_por: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    aprobada_por_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_politica_precio_aprobada_por_id",
            ondelete="SET NULL",
        ),
        nullable=True,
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


class PanelPrecio(Base):
    __tablename__ = "panel_precio"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(documento) = 'object'", name="ck_panel_precio_documento"
        ),
    )

    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_panel_precio_asiento_id", ondelete="RESTRICT"
        ),
        primary_key=True,
    )
    documento: Mapped[dict] = mapped_column(JSONB, nullable=False)
    calculado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
