"""Traza de uso de IA por asiento (EX-17).

Una fila por **ejecución** del copiloto (también sin LLM) y una por llamada
real al proveedor del chat de EX-16. La tabla es deliberadamente estrecha:
nunca guarda entrada, hechos, texto generado, propuestas, contexto ni claves.

``vista`` vale ``chat`` para el asistente (donde ``skill`` es ``asistente``) y
la vista real del banco para las skills. ``error`` guarda solo el código
estable (``CUOTA_LLM``, ``LLM_NO_DISPONIBLE``, ``LLM_TIMEOUT``…).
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
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow


class IaUso(Base):
    __tablename__ = "ia_uso"
    __table_args__ = (
        CheckConstraint("duracion_ms >= 0", name="ck_ia_uso_duracion"),
        CheckConstraint("propuestas >= 0", name="ck_ia_uso_propuestas"),
        CheckConstraint("descartados >= 0", name="ck_ia_uso_descartados"),
        Index("ix_ia_uso_asiento_creado", "asiento_id", "creado_en", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_ia_uso_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_ia_uso_usuario_id", ondelete="SET NULL"),
        nullable=True,
    )
    vista: Mapped[str | None] = mapped_column(Text)
    skill: Mapped[str | None] = mapped_column(Text)
    llm: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    proveedor: Mapped[str | None] = mapped_column(Text)
    modelo: Mapped[str | None] = mapped_column(Text)
    propuestas: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    descartados: Mapped[int] = mapped_column(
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
