"""oficina: clientes, expedientes y encargos con RLS por asiento (EX-04)

Revision ID: 0005_oficina_ex04
Revises: 0004_modulos_contrato
Create Date: 2026-10-21

Tres tablas de negocio con la misma disciplina que 0002:

* ``asiento_id`` es NOT NULL y FK a ``asientos``. La app fija el asiento desde
  la sesión (nunca desde la query); las políticas RLS lo verifican.
* ``terralia_app`` recibe SELECT/INSERT/UPDATE/DELETE y ninguna política le
  permite ver ni mover filas de otro asiento. TRUNCATE queda fuera.
* Los importes son ``NUMERIC(14,2)``; ``probabilidad`` es ``SMALLINT`` con
  CHECK 0-100. ``notas`` y ``direccion`` son TEXT (no se necesita JSONB).
* No hay UNIQUE de ``nombre`` ni de ``ref``: el legacy permitía duplicados y
  los tests fijan esa decisión. ``expedientes.cliente_id`` tampoco lleva FK:
  la validación cruzada se hace al escribir, como en la ruta de horas del
  legacy, y un cliente borrado no arrastra ni bloquea el expediente.

La migración exige el mismo rol de ejecución que 0002-0004 (existe, no es
superusuario, no tiene BYPASSRLS y es miembro de ``terralia_user``).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_oficina_ex04"
down_revision: Union[str, None] = "0004_modulos_contrato"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "terralia_app"
ASIENTO_ACTUAL = "nullif(current_setting('app.asiento', true), '')::uuid"
TABLAS = ("clientes", "expedientes", "encargos")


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


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "actualizado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def _aplicar_rls(tabla: str) -> None:
    op.execute(f"ALTER TABLE {tabla} ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabla}_tenant_select ON {tabla} FOR SELECT TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY {tabla}_tenant_insert ON {tabla} FOR INSERT TO {TENANT} "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY {tabla}_tenant_update ON {tabla} FOR UPDATE TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL}) "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY {tabla}_tenant_delete ON {tabla} FOR DELETE TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )

    op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tabla} TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON {tabla} FROM {TENANT}")


def upgrade() -> None:
    _exigir_rol_de_ejecucion()

    op.create_table(
        "clientes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("nombre", sa.String(length=200), nullable=False),
        sa.Column("nif", sa.String(length=40), nullable=True),
        sa.Column("contacto", sa.String(length=200), nullable=True),
        sa.Column("telefono", sa.String(length=50), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("direccion", sa.Text(), nullable=True),
        sa.Column("notas", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("btrim(nombre) <> ''", name="ck_clientes_nombre"),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_clientes_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_clientes_asiento_creado",
        "clientes",
        ["asiento_id", "creado_en", "id"],
    )

    op.create_table(
        "expedientes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("cliente_id", sa.Uuid(), nullable=True),
        sa.Column("ref", sa.String(length=100), nullable=False),
        sa.Column("titulo", sa.String(length=300), nullable=False),
        sa.Column("direccion", sa.Text(), nullable=True),
        sa.Column("municipio", sa.String(length=150), nullable=True),
        sa.Column("tipo", sa.String(length=50), nullable=True),
        sa.Column("estado", sa.String(length=50), nullable=True),
        sa.Column("honorarios", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("notas", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("btrim(ref) <> ''", name="ck_expedientes_ref"),
        sa.CheckConstraint("btrim(titulo) <> ''", name="ck_expedientes_titulo"),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_expedientes_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_expedientes_asiento_creado",
        "expedientes",
        ["asiento_id", "creado_en", "id"],
    )
    op.create_index(
        "ix_expedientes_asiento_cliente",
        "expedientes",
        ["asiento_id", "cliente_id"],
    )

    op.create_table(
        "encargos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("titulo", sa.String(length=300), nullable=False),
        sa.Column("cliente", sa.String(length=200), nullable=True),
        sa.Column("tipo", sa.String(length=50), nullable=True),
        sa.Column("importe", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("probabilidad", sa.SmallInteger(), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=True),
        sa.Column("estado", sa.String(length=50), nullable=True),
        sa.Column("notas", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("btrim(titulo) <> ''", name="ck_encargos_titulo"),
        sa.CheckConstraint(
            "probabilidad IS NULL OR (probabilidad BETWEEN 0 AND 100)",
            name="ck_encargos_probabilidad",
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_encargos_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_encargos_asiento_creado",
        "encargos",
        ["asiento_id", "creado_en", "id"],
    )

    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")
    for tabla in TABLAS:
        _aplicar_rls(tabla)


def downgrade() -> None:
    for tabla in reversed(TABLAS):
        op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM {TENANT}")
        op.drop_table(tabla)
