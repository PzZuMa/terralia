"""Registros de la oficina técnica (EX-04).

Tres colecciones con la misma doctrina que el resto del sistema: el asiento
nunca se deduce de la petición, se fija desde la sesión y RLS impone el
aislamiento. Los importes se guardan como ``NUMERIC`` (nunca ``float``) y las
fechas con zona horaria.

Los nombres de columna son ``snake_case``; la API expone los nombres del
legacy (``creadoEn``, ``clienteId``) mediante alias de Pydantic. No hay
restricciones UNIQUE de nombre ni de referencia: el sistema anterior permitía
duplicados y esa decisión está fijada en los tests.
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
    SmallInteger,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow
from app.models.auditoria_usuario import AuditoriaUsuarioMixin


class Cliente(AuditoriaUsuarioMixin, Base):
    __tablename__ = "clientes"
    __table_args__ = (
        CheckConstraint("btrim(nombre) <> ''", name="ck_clientes_nombre"),
        Index("ix_clientes_asiento_creado", "asiento_id", "creado_en", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id",
            name="fk_clientes_asiento_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    nif: Mapped[str | None] = mapped_column(String(40))
    contacto: Mapped[str | None] = mapped_column(String(200))
    telefono: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(254))
    direccion: Mapped[str | None] = mapped_column(Text)
    notas: Mapped[str | None] = mapped_column(Text)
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


class Expediente(AuditoriaUsuarioMixin, Base):
    __tablename__ = "expedientes"
    __table_args__ = (
        CheckConstraint("btrim(ref) <> ''", name="ck_expedientes_ref"),
        CheckConstraint("btrim(titulo) <> ''", name="ck_expedientes_titulo"),
        Index("ix_expedientes_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_expedientes_asiento_cliente", "asiento_id", "cliente_id"),
        Index("ix_expedientes_asiento_obra", "asiento_id", "obra_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id",
            name="fk_expedientes_asiento_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    # Sin FK: el legacy permitía referencias colgadas y la validación se hace
    # al escribir (cliente existente del mismo asiento), no en la base.
    cliente_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    # Enlace expediente↔obra decidido en EX-14: el expediente apunta a su
    # proyecto de mesa (nombre legacy ``obraId``). ``SET NULL`` conserva el
    # expediente si se borra la obra, como el legacy.
    obra_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "proyectos.id",
            name="fk_expedientes_obra_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    ref: Mapped[str] = mapped_column(String(100), nullable=False)
    titulo: Mapped[str] = mapped_column(String(300), nullable=False)
    direccion: Mapped[str | None] = mapped_column(Text)
    municipio: Mapped[str | None] = mapped_column(String(150))
    tipo: Mapped[str | None] = mapped_column(String(50))
    estado: Mapped[str | None] = mapped_column(String(50))
    honorarios: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # Horas previstas del expediente: dato de EX-04 que el panel de precio de
    # EX-13 necesita para «previstas vs consumidas». Aditivo y nullable.
    horas_previstas: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    notas: Mapped[str | None] = mapped_column(Text)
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


class Encargo(AuditoriaUsuarioMixin, Base):
    __tablename__ = "encargos"
    __table_args__ = (
        CheckConstraint("btrim(titulo) <> ''", name="ck_encargos_titulo"),
        CheckConstraint(
            "probabilidad IS NULL OR (probabilidad BETWEEN 0 AND 100)",
            name="ck_encargos_probabilidad",
        ),
        Index("ix_encargos_asiento_creado", "asiento_id", "creado_en", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id",
            name="fk_encargos_asiento_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    titulo: Mapped[str] = mapped_column(String(300), nullable=False)
    cliente: Mapped[str | None] = mapped_column(String(200))
    tipo: Mapped[str | None] = mapped_column(String(50))
    importe: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    probabilidad: Mapped[int | None] = mapped_column(SmallInteger)
    fecha: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[str | None] = mapped_column(String(50))
    # Horas estimadas de la licitación: EX-13 valora el coste de licitación
    # con ellas (20 por defecto si faltan, como el contrato anterior).
    horas_estimadas: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    notas: Mapped[str | None] = mapped_column(Text)
    # EX-20: trazabilidad de la propuesta aplicada (``organizacion:<dep>`` o
    # ``agente:<id>``). Nullable: los registros manuales no la llevan.
    origen: Mapped[str | None] = mapped_column(Text)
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
