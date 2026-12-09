"""Traza de uso de IA por asiento: ``ia_uso`` (EX-17)

Revision ID: 0019_ia_uso_ex17
Revises: 0018_bc3_paquetes_ex14
Create Date: 2026-10-23

Decisiones del paquete (documentadas en ``docs/HANDOFF_EX-01.md``):

* una fila por ejecución del copiloto, incluida la degradación sin LLM
  (``llm=false``), y una por llamada real al proveedor del chat de EX-16;
* solo metadatos: asiento, usuario, vista, skill, proveedor/modelo, conteos y
  duración. Nunca entrada, hechos, texto, propuestas, contexto ni claves;
* RLS por asiento con ``SELECT``/``INSERT``. ``terralia_app`` no recibe
  ``UPDATE``, ``DELETE`` ni ``TRUNCATE``: la traza es append-only. El
  propietario conserva esos privilegios para la limpieza de los tests, igual
  que en el resto de tablas de negocio;
* no hay seed de contrato: las rutas ``/api/ia/skill`` y ``/api/ia/skills``
  ya existen en el módulo ``copiloto_ia`` de la migración 0004.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0019_ia_uso_ex17"
down_revision: Union[str, None] = "0018_bc3_paquetes_ex14"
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
        "ia_uso",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=True),
        sa.Column("vista", sa.Text(), nullable=True),
        sa.Column("skill", sa.Text(), nullable=True),
        sa.Column(
            "llm", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("proveedor", sa.Text(), nullable=True),
        sa.Column("modelo", sa.Text(), nullable=True),
        sa.Column("propuestas", sa.Integer(), server_default="0", nullable=False),
        sa.Column("descartados", sa.Integer(), server_default="0", nullable=False),
        sa.Column("duracion_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "ok", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("duracion_ms >= 0", name="ck_ia_uso_duracion"),
        sa.CheckConstraint("propuestas >= 0", name="ck_ia_uso_propuestas"),
        sa.CheckConstraint("descartados >= 0", name="ck_ia_uso_descartados"),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_ia_uso_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"],
            ["users.id"],
            name="fk_ia_uso_usuario_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_ia_uso_asiento_creado", "ia_uso", ["asiento_id", "creado_en", "id"]
    )

    op.execute("ALTER TABLE ia_uso ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY ia_uso_tenant_select ON ia_uso FOR SELECT TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY ia_uso_tenant_insert ON ia_uso FOR INSERT TO {TENANT} "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute("REVOKE ALL PRIVILEGES ON ia_uso FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT ON ia_uso TO {TENANT}")
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON ia_uso FROM {TENANT}")

    # El capítulo de las partidas es lo que aplica la skill «Agrupar en
    # capítulos» con el PUT de la mesa. Es una columna nullable y aditiva: no
    # hay tabla nueva ni pérdida de datos. Sin ella la propuesta no podría
    # persistirse con las rutas CRUD existentes.
    op.add_column("mediciones", sa.Column("capitulo", sa.Text(), nullable=True))


def downgrade() -> None:
    op.execute("ALTER TABLE mediciones DROP COLUMN IF EXISTS capitulo")
    op.execute("DROP POLICY IF EXISTS ia_uso_tenant_insert ON ia_uso")
    op.execute("DROP POLICY IF EXISTS ia_uso_tenant_select ON ia_uso")
    op.drop_index("ix_ia_uso_asiento_creado", table_name="ia_uso")
    op.drop_table("ia_uso")
