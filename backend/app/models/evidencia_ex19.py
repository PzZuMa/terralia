"""Evidencias normativas del asiento (EX-19).

La API de UrbaLex no conoce los vínculos con la obra: aquí se anclan a
expediente, obra, modelo IFC y GUID. La revisión por cambio de corpus **no se
guarda como afirmación**: solo se almacena ``vigente``/``revisada`` y la
generación del corpus en el momento de crearla; ``pendiente_revision`` se
deriva al leer comparando generaciones.

El ``payload`` es JSONB acotado y solo admite una lista blanca de campos
(pregunta, abstención, fuentes, verificación, avisos…). Nunca guarda la
respuesta cruda del sidecar ni claves o URLs internas.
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
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow

TIPOS = ("consulta", "vigencia", "certificado", "jurisprudencia")
REVISIONES = ("vigente", "revisada")
MAX_RESUMEN = 300
MAX_PAYLOAD_BYTES = 64 * 1024
MAX_ARCHIVO_BYTES = 32 * 1024


class Evidencia(Base):
    __tablename__ = "evidencias"
    __table_args__ = (
        CheckConstraint(
            "tipo IN ('consulta', 'vigencia', 'certificado', 'jurisprudencia')",
            name="ck_evidencias_tipo",
        ),
        CheckConstraint(
            "revision IN ('vigente', 'revisada')",
            name="ck_evidencias_revision",
        ),
        CheckConstraint(
            "char_length(resumen) <= 300", name="ck_evidencias_resumen"
        ),
        CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name="ck_evidencias_payload_tipo"
        ),
        CheckConstraint(
            f"pg_column_size(payload) <= {MAX_PAYLOAD_BYTES}",
            name="ck_evidencias_payload_tamano",
        ),
        CheckConstraint(
            "jsonb_typeof(archivo) = 'array'", name="ck_evidencias_archivo_tipo"
        ),
        CheckConstraint(
            f"pg_column_size(archivo) <= {MAX_ARCHIVO_BYTES}",
            name="ck_evidencias_archivo_tamano",
        ),
        Index("ix_evidencias_asiento_creado", "asiento_id", "creado_en", "id"),
        Index("ix_evidencias_expediente", "expediente_id"),
        Index(
            "ix_evidencias_asiento_expediente", "asiento_id", "expediente_id"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_evidencias_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_evidencias_usuario_id", ondelete="SET NULL"),
        nullable=True,
    )
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    expediente_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "expedientes.id",
            name="fk_evidencias_expediente_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    obra_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "proyectos.id", name="fk_evidencias_obra_id", ondelete="SET NULL"
        ),
        nullable=True,
    )
    ifc_model_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    ifc_guid: Mapped[str | None] = mapped_column(String(64))
    norm_id: Mapped[str | None] = mapped_column(String(40))
    article: Mapped[str | None] = mapped_column(String(24))
    certificado_id: Mapped[str | None] = mapped_column(String(128))
    resumen: Mapped[str] = mapped_column(
        String(MAX_RESUMEN), nullable=False, default="", server_default=""
    )
    payload: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    revision: Mapped[str] = mapped_column(
        String(20), nullable=False, default="vigente", server_default="vigente"
    )
    generacion: Mapped[str | None] = mapped_column(String(80))
    dossier: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    archivo: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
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
