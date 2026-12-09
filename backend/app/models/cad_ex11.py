"""CAD: geometría DXF y modelos FreeCAD (EX-11).

Decisiones de modelo:

* ``cad_dxf`` cuelga de ``planos`` (``plano_id`` es PK y FK): el binario DXF
  vive en ``PLANOS_DIR`` y la fila de ``planos`` guarda tipo, bytes y sha256.
  La geometría es un **documento JSONB** porque cada DXF trae un conjunto
  variable de capas, trazos, textos, recintos y bloques sin esquema fijo en la
  fuente; los escalares (unidades y resumen) se guardan en columnas propias.
  Se guarda el resultado del parser y no se reparsea en cada GET.
* ``freecad_modelos`` registra el informe de cada generación; los artefactos
  (``modelo.ifc``, ``modelo.FCStd`` e ``informe.json``) viven en
  ``FREECAD_DIR/{id}/``. RLS por asiento y sin DELETE: el modelo no se borra
  desde la aplicación.
* ``mediciones.ref`` identifica de forma estable una partida importada de DXF
  o FreeCAD. El índice único parcial por ``(asiento_id, proyecto_id, ref)``
  hace idempotente la importación y evita duplicados al recargar.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.asiento import utcnow


class CadDxf(Base):
    __tablename__ = "cad_dxf"
    __table_args__ = (
        Index("ix_cad_dxf_asiento_creado", "asiento_id", "creado_en", "plano_id"),
    )

    plano_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("planos.id", name="fk_cad_dxf_plano_id", ondelete="CASCADE"),
        primary_key=True,
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("asientos.id", name="fk_cad_dxf_asiento_id", ondelete="RESTRICT"),
        nullable=False,
    )
    unidades: Mapped[dict] = mapped_column(JSONB, nullable=False)
    geometria: Mapped[dict] = mapped_column(JSONB, nullable=False)
    resumen: Mapped[dict] = mapped_column(JSONB, nullable=False)
    avisos: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="'[]'::jsonb"
    )
    unidades_indicadas: Mapped[str | None] = mapped_column(Text, nullable=True)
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


class FreecadModelo(Base):
    __tablename__ = "freecad_modelos"
    __table_args__ = (
        CheckConstraint("btrim(nombre) <> ''", name="ck_freecad_modelos_nombre"),
        CheckConstraint(
            "char_length(nombre) <= 120", name="ck_freecad_modelos_nombre_largo"
        ),
        Index(
            "ix_freecad_modelos_asiento_creado", "asiento_id", "creado_en", "id"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    asiento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "asientos.id", name="fk_freecad_modelos_asiento_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    informe: Mapped[dict] = mapped_column(JSONB, nullable=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# El índice parcial se declara en ``mediciones`` (models/mesa_ex10.py); esta
# constante documenta el predicado para que modelo y migración no deriven.
REF_UNICA = text("ref IS NOT NULL")
