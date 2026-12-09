"""asientos y aislamiento por Row-Level Security

Revision ID: 0002_asientos_rls
Revises: 0001_initial_users
Create Date: 2026-10-21

Dos capas deliberadas:

* ``terralia_user`` (propietario) se salta RLS. Se usa solo para autenticar
  (buscar el usuario por email/token antes de conocer su asiento) y para las
  operaciones de plataforma (crear asientos, asignar usuarios).
* ``terralia_app`` (sin LOGIN, sin BYPASSRLS) es el rol efectivo de toda
  petición con asiento. Las políticas lo limitan a las filas de
  ``current_setting('app.asiento')``.

Sobre ``asientos`` se revocan INSERT/UPDATE/DELETE: la app solo puede leer el
suyo; crear o modificar asientos es una operación de plataforma.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_asientos_rls"
down_revision: Union[str, None] = "0001_initial_users"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "terralia_app"
ASIENTO_ACTUAL = "nullif(current_setting('app.asiento', true), '')::uuid"


def _exigir_rol_de_ejecucion() -> None:
    bind = op.get_bind()
    rol = bind.execute(
        sa.text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :rol"),
        {"rol": TENANT},
    ).one_or_none()
    if rol is None:
        raise RuntimeError(
            f"Falta el rol {TENANT}. Ejecuta el paso 2 de README-OPS antes de migrar."
        )
    if rol[0] or rol[1]:
        raise RuntimeError(
            f"{TENANT} es superusuario o tiene BYPASSRLS: anularía el aislamiento. "
            "Recréalo con NOSUPERUSER NOBYPASSRLS."
        )
    miembro = bind.execute(
        sa.text("SELECT pg_has_role('terralia_user', :rol, 'member')"),
        {"rol": TENANT},
    ).scalar()
    if not miembro:
        raise RuntimeError(
            "terralia_user debe ser miembro de terralia_app "
            "(GRANT terralia_app TO terralia_user; ver README-OPS paso 2)."
        )


def upgrade() -> None:
    _exigir_rol_de_ejecucion()

    op.create_table(
        "asientos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("codigo", sa.String(length=24), nullable=False),
        sa.Column("nombre", sa.String(length=200), nullable=False),
        sa.Column("activo", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "codigo ~ '^[A-Za-z0-9_-]{4,24}$'", name="ck_asientos_codigo"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_asientos_codigo"), "asientos", ["codigo"], unique=True)

    op.add_column("users", sa.Column("asiento_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_users_asiento_id"), "users", ["asiento_id"], unique=False)
    op.create_foreign_key(
        "fk_users_asiento_id",
        "users",
        "asientos",
        ["asiento_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE asientos ENABLE ROW LEVEL SECURITY")

    op.execute(
        f"CREATE POLICY users_tenant_select ON users FOR SELECT TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY users_tenant_insert ON users FOR INSERT TO {TENANT} "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY users_tenant_update ON users FOR UPDATE TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL}) "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY users_tenant_delete ON users FOR DELETE TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY asientos_tenant_select ON asientos FOR SELECT TO {TENANT} "
        f"USING (id = {ASIENTO_ACTUAL})"
    )

    op.execute("REVOKE ALL PRIVILEGES ON users FROM PUBLIC")
    op.execute("REVOKE ALL PRIVILEGES ON asientos FROM PUBLIC")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON users TO {TENANT}")
    op.execute(f"REVOKE ALL PRIVILEGES ON asientos FROM {TENANT}")
    op.execute(f"GRANT SELECT ON asientos TO {TENANT}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS asientos_tenant_select ON asientos")
    op.execute("DROP POLICY IF EXISTS users_tenant_delete ON users")
    op.execute("DROP POLICY IF EXISTS users_tenant_update ON users")
    op.execute("DROP POLICY IF EXISTS users_tenant_insert ON users")
    op.execute("DROP POLICY IF EXISTS users_tenant_select ON users")

    op.execute(f"REVOKE ALL PRIVILEGES ON users FROM {TENANT}")
    op.execute(f"REVOKE ALL PRIVILEGES ON asientos FROM {TENANT}")

    op.drop_constraint("fk_users_asiento_id", "users", type_="foreignkey")
    op.drop_index(op.f("ix_users_asiento_id"), table_name="users")
    op.drop_column("users", "asiento_id")

    op.drop_index(op.f("ix_asientos_codigo"), table_name="asientos")
    op.drop_table("asientos")
