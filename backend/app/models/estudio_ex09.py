"""Estudio, códigos y respuestas de los formularios públicos (EX-09).

* ``estudio_datos`` es un documento por asiento (PK ``asiento_id``) con los
  ocho campos de ``ESTUDIO_CAMPOS``; el PUT reemplaza el documento entero.
  Lleva RLS por asiento con SELECT/INSERT/UPDATE; no hay DELETE.
* ``diagnostico_codigos`` y ``formulario2_codigos`` son globales, sin RLS: el
  acceso a los formularios no tiene asiento de plataforma y se autoriza por
  código. ``terralia_app`` solo puede leerlas; la gestión es por seed/SQL.
* ``diagnostico_respuestas`` y ``formulario2_respuestas`` guardan las
  secciones en JSONB. El contrato del servidor es *merge por sección* y el
  conjunto de campos vive en el formulario HTML, así que normalizar cada
  campo sería inventar un esquema que la fuente no validaba. El diagnóstico
  conserva las rondas archivadas (``archivada``/``ronda``); la ronda vigente
  es única por código.
* ``formulario_accesos`` es append-only (solo SELECT/INSERT para
  ``terralia_app``). ``formulario`` distingue diagnóstico de Formulario 2 y
  ``origen`` separa los accesos nuevos (``api``) de los históricos
  importados (``importado``).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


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


class EstudioDatos(_Timestamps, Base):
    __tablename__ = "estudio_datos"
    __table_args__ = (
        CheckConstraint("btrim(nombre) <> ''", name="ck_estudio_datos_nombre"),
    )

    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_estudio_datos_asiento_id", ondelete="RESTRICT"
        ),
        primary_key=True,
    )
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    cif: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    direccion: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    telefono: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    email: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    colegiado: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    poliza_rc: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    iban: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class DiagnosticoCodigo(_Timestamps, Base):
    __tablename__ = "diagnostico_codigos"
    __table_args__ = (
        Index("uq_diagnostico_codigos_codigo", "codigo", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    empresa: Mapped[str] = mapped_column(Text, nullable=False)
    rol: Mapped[str] = mapped_column(
        Text, nullable=False, default="empresa", server_default="empresa"
    )


class Formulario2Codigo(_Timestamps, Base):
    __tablename__ = "formulario2_codigos"
    __table_args__ = (
        Index("uq_formulario2_codigos_codigo", "codigo", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    empresa: Mapped[str] = mapped_column(Text, nullable=False)
    rol: Mapped[str] = mapped_column(
        Text, nullable=False, default="empresa", server_default="empresa"
    )


class DiagnosticoRespuesta(Base):
    """Ronda vigente (``archivada=false``, ``ronda=0``) o archivada (>=1)."""

    __tablename__ = "diagnostico_respuestas"
    __table_args__ = (
        CheckConstraint(
            "archivada OR ronda = 0", name="ck_diag_resp_ronda_vigente"
        ),
        CheckConstraint(
            "NOT archivada OR ronda >= 1", name="ck_diag_resp_ronda_archivada"
        ),
        Index(
            "uq_diag_resp_vigente",
            "codigo",
            unique=True,
            postgresql_where=text("NOT archivada"),
        ),
        Index("ix_diag_resp_codigo_ronda", "codigo", "ronda"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    datos: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    archivada: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    ronda: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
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


class Formulario2Respuesta(Base):
    __tablename__ = "formulario2_respuestas"
    __table_args__ = (Index("uq_f2_resp_codigo", "codigo", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    datos: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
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


class FormularioAcceso(Base):
    """Intento de login de un formulario; append-only por privilegios."""

    __tablename__ = "formulario_accesos"
    __table_args__ = (
        CheckConstraint(
            "formulario IN ('diagnostico', 'formulario2')",
            name="ck_formulario_accesos_formulario",
        ),
        CheckConstraint(
            "origen IN ('api', 'importado')",
            name="ck_formulario_accesos_origen",
        ),
        Index("ix_formulario_accesos_formulario_t", "formulario", "t", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    formulario: Mapped[str] = mapped_column(Text, nullable=False)
    codigo: Mapped[str] = mapped_column(Text, nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    empresa: Mapped[str | None] = mapped_column(Text)
    t: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    origen: Mapped[str] = mapped_column(
        Text, nullable=False, default="api", server_default="api"
    )
