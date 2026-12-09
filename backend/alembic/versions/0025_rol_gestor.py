"""normaliza el rol de estudio a ``gestor``

Revision ID: 0025_rol_gestor
Revises: 0024_identidad_plataforma
Create Date: 2026-10-27

Convierte los valores heredados del rol de estudio al valor canónico
``gestor`` antes de recrear la restricción ``ck_users_role``. La cuenta de
plataforma sigue siendo independiente (``platform_admins``) y no se ve
afectada.

Downgrade inverso: restaura el valor heredado.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0025_rol_gestor"
down_revision: str | None = "0024_identidad_plataforma"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES_ANTERIORES = (
    "socio",
    "estudio",
    "admin",
    "tecnico",
    "delineante",
    "operator",
)
ROLES_NUEVOS = (
    "socio",
    "estudio",
    "gestor",
    "tecnico",
    "delineante",
    "operator",
)


def _roles_sql(roles: tuple[str, ...]) -> str:
    return "role IN (" + ",".join(f"'{rol}'" for rol in roles) + ")"


def upgrade() -> None:
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_role")
    op.execute("UPDATE users SET role = 'gestor' WHERE role = 'admin'")
    op.create_check_constraint("ck_users_role", "users", _roles_sql(ROLES_NUEVOS))


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_role")
    op.execute("UPDATE users SET role = 'admin' WHERE role = 'gestor'")
    op.create_check_constraint("ck_users_role", "users", _roles_sql(ROLES_ANTERIORES))
