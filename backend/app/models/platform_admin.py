"""Cuenta de administración de plataforma (EX-27).

Es una identidad separada de ``users``: no tiene asiento ni rol de estudio y
no se convierte en usuario de estudio (ni al revés). Solo la conexión de
propietario la usa; ``terralia_app`` no tiene privilegios sobre la tabla.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class PlatformAdmin(Base):
    __tablename__ = "platform_admins"
    __table_args__ = (
        CheckConstraint(
            "codigo IS NULL OR upper(codigo) LIKE 'TER-PLAT-%'",
            name="ck_platform_admins_codigo",
        ),
        Index("uq_platform_admins_email_lower", text("lower(email)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    codigo: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
