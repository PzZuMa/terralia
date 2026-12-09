"""Agentes y su traza de uso (EX-21).

``agentes`` guarda **solo** el hash SHA-256 con sal del token: el valor se
muestra una vez al crearlo y no se puede recuperar. ``agentes_uso`` es la traza
por llamada (GET y POST) con la identidad del agente; nunca guarda el token, el
cuerpo, los hechos ni el texto generado.

Las dos tablas tienen RLS por asiento. La verificación del token se hace con el
rol propietario (el token no tiene asiento hasta que se resuelve); la traza de
uso se escribe ya con el contexto RLS del asiento del agente.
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


class Agente(Base):
    __tablename__ = "agentes"
    __table_args__ = (
        CheckConstraint("btrim(nombre) <> ''", name="ck_agentes_nombre"),
        CheckConstraint("char_length(nombre) <= 60", name="ck_agentes_nombre_largo"),
        CheckConstraint(
            "seccion IS NULL OR char_length(seccion) <= 60", name="ck_agentes_seccion"
        ),
        CheckConstraint(
            "jsonb_typeof(ambitos) = 'array'", name="ck_agentes_ambitos_tipo"
        ),
        CheckConstraint(
            "jsonb_array_length(ambitos) BETWEEN 1 AND 30",
            name="ck_agentes_ambitos_cantidad",
        ),
        CheckConstraint(
            "pg_column_size(ambitos) <= 8192", name="ck_agentes_ambitos_tamano"
        ),
        CheckConstraint("sal ~ '^[0-9a-f]{16,128}$'", name="ck_agentes_sal"),
        CheckConstraint("hash ~ '^[0-9a-f]{64}$'", name="ck_agentes_hash"),
        CheckConstraint(
            "(revocado = false AND revocado_en IS NULL) "
            "OR (revocado = true AND revocado_en IS NOT NULL)",
            name="ck_agentes_revocado",
        ),
        Index("ix_agentes_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_agentes_asiento_revocado", "asiento_id", "revocado", "creado_en"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_agentes_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    ambitos: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    seccion: Mapped[str | None] = mapped_column(Text)
    sal: Mapped[str] = mapped_column(Text, nullable=False)
    hash: Mapped[str] = mapped_column(Text, nullable=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    ultimo_uso: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revocado: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    revocado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgenteUso(Base):
    __tablename__ = "agentes_uso"
    __table_args__ = (
        CheckConstraint("metodo IN ('GET', 'POST')", name="ck_agentes_uso_metodo"),
        CheckConstraint("char_length(ruta) <= 200", name="ck_agentes_uso_ruta"),
        CheckConstraint("estado BETWEEN 100 AND 599", name="ck_agentes_uso_estado"),
        CheckConstraint("duracion_ms >= 0", name="ck_agentes_uso_duracion"),
        CheckConstraint("propuestas >= 0", name="ck_agentes_uso_propuestas"),
        CheckConstraint("descartados >= 0", name="ck_agentes_uso_descartados"),
        CheckConstraint(
            "vista IS NULL OR char_length(vista) <= 80", name="ck_agentes_uso_vista"
        ),
        CheckConstraint(
            "skill IS NULL OR char_length(skill) <= 120", name="ck_agentes_uso_skill"
        ),
        CheckConstraint(
            "error IS NULL OR char_length(error) <= 80", name="ck_agentes_uso_error"
        ),
        Index("ix_agentes_uso_asiento_creado", "asiento_id", "creado_en", "id"),
        Index(
            "ix_agentes_uso_asiento_agente", "asiento_id", "agente_id", "creado_en"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_agentes_uso_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    # Sin FK: la traza sobrevive al agente y conserva su identificador.
    agente_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    metodo: Mapped[str] = mapped_column(Text, nullable=False)
    ruta: Mapped[str] = mapped_column(Text, nullable=False)
    estado: Mapped[int] = mapped_column(Integer, nullable=False)
    ok: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    error: Mapped[str | None] = mapped_column(Text)
    duracion_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    vista: Mapped[str | None] = mapped_column(Text)
    skill: Mapped[str | None] = mapped_column(Text)
    llm: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    propuestas: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    descartados: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
