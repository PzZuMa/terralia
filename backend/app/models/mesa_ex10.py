"""Proyectos, mediciones y planos de la mesa de obra (EX-10).

Decisiones de modelo:

* ``proyectos`` guarda los metadatos y el estado de la mesa (escala
  metros/píxel, sistema, página, zona, comprobaciones, conversación y
  coordinaciones). El asiento es siempre el de la sesión.
* ``mediciones`` normaliza los escalares (tipo, etiqueta, precio,
  desperdicio, origen, confianza, cantidad/unidad IFC, orden y página) y deja
  ``puntos`` en JSONB: la geometría es variable por tipo (2..n vértices, o
  ninguno para IFC) y el legacy no tenía esquema de campos; un modelo
  relacional de vértices no aporta validación que no haga ya el servicio.
* ``planos`` registra el binario que vive en disco (``PLANOS_DIR``). El nombre
  lo genera el servidor (UUID + extensión real) y el tipo se deriva de los
  magic bytes, no de lo que declare el cliente. El asiento es dueño del plano;
  la descarga pasa por una ruta autenticada con RLS.
* Borrar un proyecto arrastra sus mediciones (``ON DELETE CASCADE``) pero no el
  plano ni su fichero: el legacy dejaba el binario y la limpieza de huérfanos
  no es de este paquete.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow

TIPOS_MEDICION = ("longitud", "area", "recuento", "ifc", "bc3")
SISTEMAS = ("m", "ft")


class Plano(Base):
    __tablename__ = "planos"
    __table_args__ = (
        Index("uq_planos_archivo", "archivo", unique=True),
        Index("ix_planos_asiento_creado", "asiento_id", "creado_en", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_planos_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    archivo: Mapped[str] = mapped_column(Text, nullable=False)
    tipo: Mapped[str] = mapped_column(Text, nullable=False)
    original: Mapped[str | None] = mapped_column(Text)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class Proyecto(Base):
    __tablename__ = "proyectos"
    __table_args__ = (
        CheckConstraint("btrim(nombre) <> ''", name="ck_proyectos_nombre"),
        CheckConstraint("char_length(nombre) <= 120", name="ck_proyectos_nombre_largo"),
        CheckConstraint("escala IS NULL OR escala > 0", name="ck_proyectos_escala"),
        CheckConstraint("sistema IN ('m', 'ft')", name="ck_proyectos_sistema"),
        CheckConstraint("pagina >= 1", name="ck_proyectos_pagina"),
        Index("ix_proyectos_asiento_actualizado", "asiento_id", "actualizado_en", "id"),
        Index("ix_proyectos_asiento_plano", "asiento_id", "plano_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_proyectos_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    escala: Mapped[float | None] = mapped_column(Float, nullable=True)
    sistema: Mapped[str] = mapped_column(
        Text, nullable=False, default="m", server_default="m"
    )
    pagina: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    zona: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    plano_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("planos.id", name="fk_proyectos_plano_id", ondelete="SET NULL"),
        nullable=True,
    )
    comprobaciones: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="'[]'::jsonb"
    )
    conversacion: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="'[]'::jsonb"
    )
    coordinaciones: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="'[]'::jsonb"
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


class Medicion(Base):
    __tablename__ = "mediciones"
    __table_args__ = (
        CheckConstraint(
            "tipo IN ('longitud', 'area', 'recuento', 'ifc', 'bc3')",
            name="ck_mediciones_tipo",
        ),
        CheckConstraint("orden >= 0", name="ck_mediciones_orden"),
        CheckConstraint("pagina >= 1", name="ck_mediciones_pagina"),
        CheckConstraint("precio >= 0", name="ck_mediciones_precio"),
        CheckConstraint("desperdicio >= 0", name="ck_mediciones_desperdicio"),
        CheckConstraint(
            "confianza IS NULL OR (confianza >= 0 AND confianza <= 1)",
            name="ck_mediciones_confianza",
        ),
        Index("ix_mediciones_asiento_proyecto_orden", "asiento_id", "proyecto_id", "orden"),
        Index(
            "uq_mediciones_asiento_proyecto_ref",
            "asiento_id",
            "proyecto_id",
            "ref",
            unique=True,
            postgresql_where=text("ref IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_mediciones_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    proyecto_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "proyectos.id", name="fk_mediciones_proyecto_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    tipo: Mapped[str] = mapped_column(Text, nullable=False)
    etiqueta: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    puntos: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="'[]'::jsonb"
    )
    precio: Mapped[float] = mapped_column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    desperdicio: Mapped[float] = mapped_column(
        Numeric(6, 2), nullable=False, default=0, server_default="0"
    )
    origen: Mapped[str] = mapped_column(
        Text, nullable=False, default="manual", server_default="manual"
    )
    ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    confianza: Mapped[float | None] = mapped_column(Float, nullable=True)
    cantidad: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    unidad: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Capítulo de presupuesto (EX-17). El legacy lo guardaba en la partida y la
    # skill «Agrupar en capítulos» lo propone; null = sin capítulo.
    capitulo: Mapped[str | None] = mapped_column(Text, nullable=True)
    orden: Mapped[int] = mapped_column(Integer, nullable=False)
    pagina: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
