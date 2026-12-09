from sqlalchemy import (
    Boolean,
    CheckConstraint,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ModuloContrato(Base):
    """Contrato global de un módulo: prefijos, autonomía y gate de borrado.

    Es dato de plataforma (sin RLS). ``terralia_app`` solo tiene SELECT; los
    cambios llegan por migración, nunca por la API.
    """

    __tablename__ = "modulos_contrato"
    __table_args__ = (
        UniqueConstraint("orden", name="uq_modulos_contrato_orden"),
        CheckConstraint("autonomia BETWEEN 0 AND 2", name="ck_modulos_contrato_autonomia"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    orden: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    prefijos_ruta: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    autonomia: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    permite: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    gate_humano_borrado: Mapped[bool] = mapped_column(Boolean, nullable=False)
