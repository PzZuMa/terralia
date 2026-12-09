"""Organización virtual: ciclos, bandeja, estado y uso (EX-20).

La decisión del paquete sustituye el worker Arq del plan (no hay Arq ni Redis
en el host) por un **runner en proceso con lock y cola en PostgreSQL**:

* ``org_ciclos`` es a la vez registro y cola: el índice único parcial
  ``uq_org_ciclos_en_curso`` garantiza **un solo ciclo activo por asiento** y
  ``latido`` implementa el liveness de 30 minutos;
* ``org_bandeja`` guarda las propuestas con un índice único parcial por
  ``(asiento_id, clave_dedupe)`` cuando están pendientes, de modo que 20
  escritores concurrentes no pueden duplicar ni perder nada;
* ``org_estado`` es una fila por asiento con los ajustes humanos de cadencia y
  las últimas ejecuciones por tarea. Es el equivalente justificado de
  ``org_patrones``: los patrones **se derivan** de la bandeja al leer, no se
  persisten (una copia se quedaría obsoleta y duplicaría la fuente de verdad);
* ``org_uso`` traza un ciclo por fila para ``GET /api/ia-uso``. Nunca guarda
  claves, URL base, entrada, hechos, texto ni propuestas.

Los JSONB están acotados por ``CHECK`` y por la lista blanca de saneado. Las
tablas tienen RLS por asiento y ``terralia_app`` recibe ``SELECT/INSERT/UPDATE/
DELETE`` sin ``TRUNCATE``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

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
from app.models.asiento import utcnow

ASIENTO_ACTUAL = "nullif(current_setting('app.asiento', true), '')::uuid"

ESTADOS_CICLO = ("en_curso", "ok", "error", "interrumpido")
ESTADOS_PROPUESTA = ("pendiente", "aplicada", "descartada")
COLECCIONES_PROPUESTA = (
    "tareas",
    "actas",
    "ordenes",
    "lecciones",
    "licencias",
    "encargos",
)


class OrgCiclo(Base):
    __tablename__ = "org_ciclos"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('en_curso', 'ok', 'error', 'interrumpido')",
            name="ck_org_ciclos_estado",
        ),
        CheckConstraint("llamadas >= 0", name="ck_org_ciclos_llamadas"),
        CheckConstraint("propuestas >= 0", name="ck_org_ciclos_propuestas"),
        CheckConstraint("errores >= 0", name="ck_org_ciclos_errores"),
        CheckConstraint(
            "pg_column_size(informe) <= 1048576", name="ck_org_ciclos_informe"
        ),
        Index("ix_org_ciclos_asiento_inicio", "asiento_id", "inicio", "id"),
        Index(
            "uq_org_ciclos_en_curso",
            "asiento_id",
            unique=True,
            postgresql_where=text("estado = 'en_curso'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_org_ciclos_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    estado: Mapped[str] = mapped_column(
        Text, nullable=False, default="en_curso", server_default="en_curso"
    )
    inicio: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    fin: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latido: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    motor: Mapped[str | None] = mapped_column(Text)
    investigacion: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    llamadas: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    propuestas: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    errores: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    ok: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    informe: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class OrgBandeja(Base):
    __tablename__ = "org_bandeja"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('pendiente', 'aplicada', 'descartada')",
            name="ck_org_bandeja_estado",
        ),
        CheckConstraint(
            "col IN ('tareas', 'actas', 'ordenes', 'lecciones', 'licencias', 'encargos')",
            name="ck_org_bandeja_col",
        ),
        CheckConstraint("btrim(departamento) <> ''", name="ck_org_bandeja_departamento"),
        CheckConstraint("char_length(clave_dedupe) <= 600", name="ck_org_bandeja_clave"),
        CheckConstraint(
            "jsonb_typeof(origen) = 'object'", name="ck_org_bandeja_origen_tipo"
        ),
        CheckConstraint(
            "pg_column_size(origen) <= 16384", name="ck_org_bandeja_origen_tamano"
        ),
        CheckConstraint("jsonb_typeof(item) = 'object'", name="ck_org_bandeja_item_tipo"),
        CheckConstraint(
            "pg_column_size(item) <= 65536", name="ck_org_bandeja_item_tamano"
        ),
        Index("ix_org_bandeja_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_org_bandeja_asiento_estado", "asiento_id", "estado", "creado_en"),
        Index("ix_org_bandeja_ciclo", "asiento_id", "ciclo_id"),
        Index(
            "uq_org_bandeja_pendiente",
            "asiento_id",
            "clave_dedupe",
            unique=True,
            postgresql_where=text("estado = 'pendiente'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_org_bandeja_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    ciclo_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("org_ciclos.id", name="fk_org_bandeja_ciclo_id", ondelete="SET NULL"),
    )
    departamento: Mapped[str] = mapped_column(Text, nullable=False)
    origen: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    col: Mapped[str] = mapped_column(Text, nullable=False)
    item: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    clave_dedupe: Mapped[str] = mapped_column(Text, nullable=False)
    estado: Mapped[str] = mapped_column(
        Text, nullable=False, default="pendiente", server_default="pendiente"
    )
    registro_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    decidido_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decidido_por: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class OrgEstado(Base):
    __tablename__ = "org_estado"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(ajustes) = 'object'", name="ck_org_estado_ajustes"),
        CheckConstraint(
            "pg_column_size(ajustes) <= 8192", name="ck_org_estado_ajustes_tamano"
        ),
        CheckConstraint("jsonb_typeof(ultimas) = 'object'", name="ck_org_estado_ultimas"),
        CheckConstraint(
            "pg_column_size(ultimas) <= 131072", name="ck_org_estado_ultimas_tamano"
        ),
        CheckConstraint(
            "jsonb_typeof(historial_cadencia) = 'array'",
            name="ck_org_estado_historial_tipo",
        ),
        CheckConstraint(
            "pg_column_size(historial_cadencia) <= 65536",
            name="ck_org_estado_historial_tamano",
        ),
    )

    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_org_estado_asiento_id", ondelete="RESTRICT"
        ),
        primary_key=True,
    )
    ajustes: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    ultimas: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    historial_cadencia: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class OrgUso(Base):
    __tablename__ = "org_uso"
    __table_args__ = (
        CheckConstraint("llamadas >= 0", name="ck_org_uso_llamadas"),
        CheckConstraint("propuestas >= 0", name="ck_org_uso_propuestas"),
        CheckConstraint("errores >= 0", name="ck_org_uso_errores"),
        CheckConstraint("duracion_ms >= 0", name="ck_org_uso_duracion"),
        Index("ix_org_uso_asiento_creado", "asiento_id", "creado_en", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_org_uso_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    ciclo_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("org_ciclos.id", name="fk_org_uso_ciclo_id", ondelete="SET NULL"),
    )
    motor: Mapped[str | None] = mapped_column(Text)
    llamadas: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    propuestas: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    errores: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    duracion_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    ok: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    error: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
