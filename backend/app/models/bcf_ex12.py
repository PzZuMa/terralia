"""Modelo de propiedad de los modelos IFC subidos al sidecar BCF (EX-12).

``bcf_modelos`` es el registro local que dice qué asiento subió cada modelo.
El modelo en sí vive en ``obra-bcf-core`` (servicio externo): aquí solo se
guarda su id, el nombre, el esquema, el recuento de elementos y la fecha.
RLS por asiento con SELECT/INSERT; la aplicación no actualiza ni borra filas.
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
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow


class BcfModelo(Base):
    __tablename__ = "bcf_modelos"
    __table_args__ = (
        CheckConstraint("btrim(nombre) <> ''", name="ck_bcf_modelos_nombre"),
        CheckConstraint(
            "char_length(nombre) <= 120", name="ck_bcf_modelos_nombre_largo"
        ),
        CheckConstraint("element_count >= 0", name="ck_bcf_modelos_element_count"),
        Index("ix_bcf_modelos_asiento_creado", "asiento_id", "creado_en"),
    )

    # Id del sidecar BCF. No es UUID: obra-bcf-core usa sus propios ids.
    model_id: Mapped[str] = mapped_column(Text, primary_key=True)
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_bcf_modelos_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    schema: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    element_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )
