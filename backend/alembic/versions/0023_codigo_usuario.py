"""códigos de acceso únicos por usuario

Revision ID: 0023_codigo_usuario
Revises: 0022_agentes_ex21
Create Date: 2026-10-24

Añade ``users.codigo`` con formato ``TER-<código estudio>-<10 caracteres>``.
Los usuarios existentes se rellenan en la misma migración; los admins de
plataforma (sin asiento) usan el prefijo ``PLAT``. La columna queda nullable
para no romper importaciones o altas históricas que no conozcan el código; las
altas nuevas del backoffice siempre lo generan.
"""

from __future__ import annotations

import secrets
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0023_codigo_usuario"
down_revision: Union[str, None] = "0022_agentes_ex21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _generar(prefijo: str) -> str:
    generado = "".join(secrets.choice(ALFABETO) for _ in range(10))
    return f"TER-{prefijo.upper()}-{generado}"


def upgrade() -> None:
    op.add_column("users", sa.Column("codigo", sa.String(length=64), nullable=True))

    bind = op.get_bind()
    filas = bind.execute(
        sa.text(
            "SELECT u.id, a.codigo AS estudio "
            "FROM users u LEFT JOIN asientos a ON a.id = u.asiento_id"
        )
    ).all()

    usados: set[str] = set()
    for usuario_id, estudio in filas:
        prefijo = estudio if estudio else "PLAT"
        while True:
            codigo = _generar(prefijo)
            if codigo not in usados:
                break
        usados.add(codigo)
        bind.execute(
            sa.text(
                "UPDATE users SET codigo = :codigo WHERE id = CAST(:id AS uuid)"
            ),
            {"codigo": codigo, "id": str(usuario_id)},
        )

    op.create_index(op.f("ix_users_codigo"), "users", ["codigo"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_users_codigo"), table_name="users")
    op.drop_column("users", "codigo")
