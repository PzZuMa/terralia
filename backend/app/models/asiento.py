import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Asiento(Base):
    """Espacio de trabajo aislado (tenant).

    El aislamiento efectivo no depende de este modelo: lo imponen las políticas
    RLS de la migración 0002 usando ``current_setting('app.asiento')``. Este
    objeto solo describe la tabla que administra la plataforma.
    """

    __tablename__ = "asientos"
    __table_args__ = (
        CheckConstraint("codigo ~ '^[A-Za-z0-9_-]{4,24}$'", name="ck_asientos_codigo"),
        CheckConstraint(
            "upper(codigo) <> 'PLAT' AND upper(codigo) NOT LIKE 'PLAT-%'",
            name="ck_asientos_codigo_no_plataforma",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    codigo: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
