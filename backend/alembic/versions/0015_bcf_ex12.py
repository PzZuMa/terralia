"""bcf_modelos: propiedad de los modelos IFC del sidecar (EX-12)

Revision ID: 0015_bcf_ex12
Revises: 0014_contrato_cad_ex11
Create Date: 2026-10-22

* ``bcf_modelos`` registra qué asiento subió cada modelo al sidecar externo
  ``obra-bcf-core``. El modelo no se copia: solo se guarda su id y metadatos.
* RLS por asiento con SELECT/INSERT; ``terralia_app`` no recibe UPDATE, DELETE
  ni TRUNCATE (la propiedad no se reescribe desde la aplicación).
* Índice ``(asiento_id, creado_en)`` para listar los modelos propios.
* No se toca ninguna migración anterior ni se añade seed de contrato:
  ``/api/bcf`` ya resuelve el módulo ``bcf`` en la 0004 y ``/api/ifc`` se
  clasifica como POST de consulta (sin ledger), así que no necesita seed.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015_bcf_ex12"
down_revision: Union[str, None] = "0014_contrato_cad_ex11"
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
    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")

    op.create_table(
        "bcf_modelos",
        sa.Column("model_id", sa.Text(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("schema", sa.Text(), server_default="", nullable=False),
        sa.Column("element_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(nombre) <> ''", name="ck_bcf_modelos_nombre"),
        sa.CheckConstraint(
            "char_length(nombre) <= 120", name="ck_bcf_modelos_nombre_largo"
        ),
        sa.CheckConstraint(
            "element_count >= 0", name="ck_bcf_modelos_element_count"
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_bcf_modelos_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("model_id"),
    )
    op.create_index(
        "ix_bcf_modelos_asiento_creado",
        "bcf_modelos",
        ["asiento_id", "creado_en"],
    )

    op.execute("ALTER TABLE bcf_modelos ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY bcf_modelos_tenant_select ON bcf_modelos "
        f"FOR SELECT TO {TENANT} USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY bcf_modelos_tenant_insert ON bcf_modelos "
        f"FOR INSERT TO {TENANT} WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute("REVOKE ALL PRIVILEGES ON bcf_modelos FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT ON bcf_modelos TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON bcf_modelos FROM {TENANT}")


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS bcf_modelos_tenant_insert ON bcf_modelos"
    )
    op.execute(
        "DROP POLICY IF EXISTS bcf_modelos_tenant_select ON bcf_modelos"
    )
    op.drop_index("ix_bcf_modelos_asiento_creado", table_name="bcf_modelos")
    op.drop_table("bcf_modelos")
