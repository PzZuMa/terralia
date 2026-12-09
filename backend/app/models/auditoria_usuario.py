"""Trazabilidad por fila: quién creó y quién modificó cada entidad.

El ledger de auditoría ya guarda cada mutación con actor y asiento, pero las
tablas de negocio no sabían quién había tocado cada fila. Estos mixins añaden
dos pares de columnas:

* ``creado_por_id`` / ``creado_por``: usuario y etiqueta en el momento del
  alta. El FK usa ``ON DELETE SET NULL`` para no bloquear el borrado de una
  cuenta; la etiqueta se conserva como rastro histórico.
* ``actualizado_por_id`` / ``actualizado_por``: lo mismo en la última edición.

Las tablas inmutables (horas, consultas del acta) usan como autor su columna
``usuario_id``/``usuario`` ya existente; el diario, que sí se edita, añade
solo el par de actualización y conserva su autor original.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Text, Uuid
from sqlalchemy.orm import Mapped, declared_attr, mapped_column


class AuditoriaUsuarioMixin:
    """Par de creación y par de actualización, con FK a ``users``."""

    @declared_attr
    def creado_por_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(
            Uuid(as_uuid=True),
            ForeignKey(
                "users.id",
                name=f"fk_{cls.__tablename__}_creado_por_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        )

    @declared_attr
    def creado_por(cls) -> Mapped[str | None]:
        return mapped_column(Text, nullable=True)

    @declared_attr
    def actualizado_por_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(
            Uuid(as_uuid=True),
            ForeignKey(
                "users.id",
                name=f"fk_{cls.__tablename__}_actualizado_por_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        )

    @declared_attr
    def actualizado_por(cls) -> Mapped[str | None]:
        return mapped_column(Text, nullable=True)


class ActualizadoPorMixin:
    """Solo la última edición, para tablas que ya guardan su autor original."""

    @declared_attr
    def actualizado_por_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(
            Uuid(as_uuid=True),
            ForeignKey(
                "users.id",
                name=f"fk_{cls.__tablename__}_actualizado_por_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        )

    @declared_attr
    def actualizado_por(cls) -> Mapped[str | None]:
        return mapped_column(Text, nullable=True)
