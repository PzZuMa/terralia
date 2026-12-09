import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class AuditoriaEvento(Base):
    """Evento del ledger global append-only.

    La tabla no tiene RLS: la cadena es única para toda la plataforma y las
    políticas de asiento no aplican. Los privilegios (solo INSERT/SELECT para
    ``terralia_app``) y el trigger de la migración 0003 impiden modificarla.
    """

    __tablename__ = "auditoria_eventos"
    __table_args__ = (
        CheckConstraint("evento IN ('intent', 'result')", name="ck_auditoria_evento"),
        CheckConstraint(
            "metodo IN ('POST', 'PUT', 'PATCH', 'DELETE')",
            name="ck_auditoria_metodo",
        ),
        CheckConstraint(
            "estado IS NULL OR (estado >= 100 AND estado <= 599)",
            name="ck_auditoria_estado",
        ),
        CheckConstraint(
            "event_hash ~ '^[0-9a-f]{64}$'", name="ck_auditoria_event_hash"
        ),
        CheckConstraint(
            "prev_hash = 'GENESIS' OR prev_hash ~ '^[0-9a-f]{64}$'",
            name="ck_auditoria_prev_hash",
        ),
        UniqueConstraint("event_hash", name="uq_auditoria_event_hash"),
        UniqueConstraint("prev_hash", name="uq_auditoria_prev_hash"),
    )

    # Orden de la cadena. Fuera del hash: es almacenamiento, no contenido.
    seq: Mapped[int] = mapped_column(
        BigInteger, Identity(always=False), primary_key=True
    )
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, index=True
    )
    evento: Mapped[str] = mapped_column(String(10), nullable=False)
    metodo: Mapped[str] = mapped_column(String(10), nullable=False)
    ruta: Mapped[str] = mapped_column(Text, nullable=False)
    estado: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    asiento_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    modulo: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    prev_hash: Mapped[str] = mapped_column(Text, nullable=False)
    event_hash: Mapped[str] = mapped_column(Text, nullable=False)
