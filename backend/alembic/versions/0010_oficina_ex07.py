"""oficina EX-07: horas, diario de obra y adjuntos

Revision ID: 0010_oficina_ex07
Revises: 0009_contrato_oficina_ex06
Create Date: 2026-10-22

* ``horas`` es inmutable (sin ``actualizado_en``): el legacy no tenía PUT.
  ``usuario_id`` es nullable porque las filas importadas conservan solo la
  etiqueta ``usuario``; ``expediente_id`` es referencia lógica sin FK.
  ``minutos`` es ``SMALLINT`` con CHECK 1..1440.
* ``diario_obra`` conserva el texto libre del legacy y el ``expediente_id``
  lógico; ``texto`` tiene CHECK de no vacío.
* ``diario_adjuntos`` registra los binarios que viven en disco (ruta relativa):
  el plan de exportación sustituye los dataURL del legacy por ficheros en un
  volumen persistente. ``ON DELETE CASCADE`` desde la entrada.
* Las tres tablas llevan RLS por asiento; ``terralia_app`` recibe
  SELECT/INSERT/UPDATE/DELETE sin TRUNCATE.
* No hay seed de contrato: ``/api/horas`` y ``/api/oficina/...`` ya resuelven
  el módulo ``oficina`` con gate humano (migración 0009).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_oficina_ex07"
down_revision: Union[str, None] = "0009_contrato_oficina_ex06"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "terralia_app"
ASIENTO_ACTUAL = "nullif(current_setting('app.asiento', true), '')::uuid"
TABLAS_NEGOCIO = ("horas", "diario_obra", "diario_adjuntos")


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
        "horas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=True),
        sa.Column("usuario", sa.Text(), nullable=True),
        sa.Column("expediente_id", sa.Uuid(), nullable=True),
        sa.Column("fase", sa.Text(), server_default="general", nullable=False),
        sa.Column("tipo", sa.Text(), server_default="directa", nullable=False),
        sa.Column("minutos", sa.SmallInteger(), nullable=False),
        sa.Column("nota", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "t",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "minutos >= 1 AND minutos <= 1440", name="ck_horas_minutos"
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"], ["asientos.id"], name="fk_horas_asiento_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"], ["users.id"], name="fk_horas_usuario_id", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_horas_asiento_t", "horas", ["asiento_id", "t", "id"])
    op.create_index(
        "ix_horas_asiento_expediente", "horas", ["asiento_id", "expediente_id"]
    )
    op.create_index(
        "ix_horas_asiento_usuario", "horas", ["asiento_id", "usuario_id"]
    )

    op.create_table(
        "diario_obra",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=True),
        sa.Column("usuario", sa.Text(), nullable=True),
        sa.Column("fecha", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tipo", sa.Text(), nullable=True),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("expediente_id", sa.Uuid(), nullable=True),
        sa.Column("origen", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("btrim(texto) <> ''", name="ck_diario_obra_texto"),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_diario_obra_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"],
            ["users.id"],
            name="fk_diario_obra_usuario_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_diario_obra_asiento_fecha", "diario_obra", ["asiento_id", "fecha", "id"]
    )
    op.create_index(
        "ix_diario_obra_asiento_expediente",
        "diario_obra",
        ["asiento_id", "expediente_id"],
    )

    op.create_table(
        "diario_adjuntos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("diario_id", sa.Uuid(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=True),
        sa.Column("ruta", sa.Text(), nullable=False),
        sa.Column("mime", sa.Text(), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_diario_adjuntos_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["diario_id"],
            ["diario_obra.id"],
            name="fk_diario_adjuntos_diario_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_diario_adjuntos_asiento_diario",
        "diario_adjuntos",
        ["asiento_id", "diario_id", "id"],
    )

    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")
    for tabla in TABLAS_NEGOCIO:
        _aplicar_rls(tabla)


def downgrade() -> None:
    for tabla in reversed(TABLAS_NEGOCIO):
        op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM {TENANT}")
        op.drop_table(tabla)
