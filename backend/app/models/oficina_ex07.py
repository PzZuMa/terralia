"""Horas, diario de obra y adjuntos (EX-07).

* ``horas`` es una imputación inmutable: no tiene ``actualizado_en`` porque el
  contrato del legacy no permite editar una hora (no hay PUT).
* ``usuario_id`` es **nullable**: las filas importadas del legacy no tienen un
  usuario nuevo; se conserva la etiqueta ``usuario`` para mostrarlas y para el
  respaldo de visibilidad/borrado por etiqueta.
* ``expediente_id`` es una referencia lógica sin FK: la validación cruzada se
  hace al escribir (inexistente y ajeno → mismo 404).
* ``diario_adjuntos`` registra el binario que vive en disco (ruta relativa al
  directorio ``DIARIO_ADJUNTOS_DIR``). Borrar la entrada arrastra sus adjuntos
  por ``ON DELETE CASCADE``; el servicio borra además los ficheros.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow
from app.models.auditoria_usuario import ActualizadoPorMixin


class Hora(Base):
    __tablename__ = "horas"
    __table_args__ = (
        CheckConstraint("minutos >= 1 AND minutos <= 1440", name="ck_horas_minutos"),
        Index("ix_horas_asiento_t", "asiento_id", "t", "id"),
        Index("ix_horas_asiento_expediente", "asiento_id", "expediente_id"),
        Index("ix_horas_asiento_usuario", "asiento_id", "usuario_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_horas_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_horas_usuario_id", ondelete="SET NULL"),
        nullable=True,
    )
    usuario: Mapped[str | None] = mapped_column(Text)
    expediente_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    fase: Mapped[str] = mapped_column(
        Text, nullable=False, default="general", server_default="general"
    )
    tipo: Mapped[str] = mapped_column(
        Text, nullable=False, default="directa", server_default="directa"
    )
    minutos: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    nota: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    t: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class DiarioObra(ActualizadoPorMixin, Base):
    __tablename__ = "diario_obra"
    __table_args__ = (
        CheckConstraint("btrim(texto) <> ''", name="ck_diario_obra_texto"),
        Index("ix_diario_obra_asiento_fecha", "asiento_id", "fecha", "id"),
        Index("ix_diario_obra_asiento_expediente", "asiento_id", "expediente_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_diario_obra_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_diario_obra_usuario_id", ondelete="SET NULL"),
        nullable=True,
    )
    usuario: Mapped[str | None] = mapped_column(Text)
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    tipo: Mapped[str | None] = mapped_column(Text)
    texto: Mapped[str] = mapped_column(Text, nullable=False)
    expediente_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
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


class DiarioAdjunto(Base):
    __tablename__ = "diario_adjuntos"
    __table_args__ = (
        Index("ix_diario_adjuntos_asiento_diario", "asiento_id", "diario_id", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_diario_adjuntos_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    diario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "diario_obra.id",
            name="fk_diario_adjuntos_diario_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    nombre: Mapped[str | None] = mapped_column(Text)
    # Ruta relativa al directorio configurado; nunca se expone al cliente.
    ruta: Mapped[str] = mapped_column(Text, nullable=False)
    mime: Mapped[str] = mapped_column(Text, nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
