"""Evidencias normativas por asiento: ``evidencias`` (EX-19)

Revision ID: 0020_evidencias_ex19
Revises: 0019_ia_uso_ex17
Create Date: 2026-10-23

Decisiones del paquete (documentadas en ``docs/HANDOFF_EX-01.md``):

* tabla ``evidencias`` con RLS por asiento. La API de UrbaLex no conoce los
  vínculos con la obra: aquí se anclan a expediente, obra, modelo IFC y GUID;
* ``revision`` solo admite ``vigente``/``revisada``. ``pendiente_revision`` se
  **deriva** al leer comparando ``generacion`` con ``sentinel/status``; no se
  guarda como afirmación;
* ``payload`` y ``archivo`` son JSONB acotados (64 KB y 32 KB) y solo con
  lista blanca de campos; nunca la respuesta cruda del sidecar;
* ``terralia_app`` recibe ``SELECT/INSERT/UPDATE/DELETE`` y **no** ``TRUNCATE``
  (el borrado pasa por el gate humano de EX-03). El propietario conserva
  ``TRUNCATE`` para la limpieza de los tests;
* no se crea ``urbalex_uso``: la consulta UrbaLex no es IA generativa. Solo la
  llamada real al redactor LLM se traza en ``ia_uso`` (``vista='UrbaLex'``,
  ``skill='redactor'``), tabla que ya existe en la 0019;
* no hay seed de contrato: ``/api/urbalex`` y ``/api/evidencias`` ya resuelven
  el módulo ``urbaLex`` de la migración 0004.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020_evidencias_ex19"
down_revision: Union[str, None] = "0019_ia_uso_ex17"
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
        "evidencias",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=True),
        sa.Column("tipo", sa.String(length=20), nullable=False),
        sa.Column("expediente_id", sa.Uuid(), nullable=True),
        sa.Column("obra_id", sa.Uuid(), nullable=True),
        sa.Column("ifc_model_id", sa.Uuid(), nullable=True),
        sa.Column("ifc_guid", sa.String(length=64), nullable=True),
        sa.Column("norm_id", sa.String(length=40), nullable=True),
        sa.Column("article", sa.String(length=24), nullable=True),
        sa.Column("certificado_id", sa.String(length=128), nullable=True),
        sa.Column("resumen", sa.String(length=300), server_default="", nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "revision",
            sa.String(length=20),
            server_default="vigente",
            nullable=False,
        ),
        sa.Column("generacion", sa.String(length=80), nullable=True),
        sa.Column(
            "dossier",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "archivo",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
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
        sa.CheckConstraint(
            "tipo IN ('consulta', 'vigencia', 'certificado', 'jurisprudencia')",
            name="ck_evidencias_tipo",
        ),
        sa.CheckConstraint(
            "revision IN ('vigente', 'revisada')",
            name="ck_evidencias_revision",
        ),
        sa.CheckConstraint(
            "char_length(resumen) <= 300", name="ck_evidencias_resumen"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'",
            name="ck_evidencias_payload_tipo",
        ),
        sa.CheckConstraint(
            "pg_column_size(payload) <= 65536",
            name="ck_evidencias_payload_tamano",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(archivo) = 'array'",
            name="ck_evidencias_archivo_tipo",
        ),
        sa.CheckConstraint(
            "pg_column_size(archivo) <= 32768",
            name="ck_evidencias_archivo_tamano",
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_evidencias_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"],
            ["users.id"],
            name="fk_evidencias_usuario_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["expediente_id"],
            ["expedientes.id"],
            name="fk_evidencias_expediente_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["obra_id"],
            ["proyectos.id"],
            name="fk_evidencias_obra_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_evidencias_asiento_creado", "evidencias", ["asiento_id", "creado_en", "id"]
    )
    op.create_index("ix_evidencias_expediente", "evidencias", ["expediente_id"])
    op.create_index(
        "ix_evidencias_asiento_expediente",
        "evidencias",
        ["asiento_id", "expediente_id"],
    )

    op.execute("ALTER TABLE evidencias ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY evidencias_tenant_select ON evidencias FOR SELECT TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY evidencias_tenant_insert ON evidencias FOR INSERT TO {TENANT} "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY evidencias_tenant_update ON evidencias FOR UPDATE TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL}) "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY evidencias_tenant_delete ON evidencias FOR DELETE TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute("REVOKE ALL PRIVILEGES ON evidencias FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON evidencias TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON evidencias FROM {TENANT}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS evidencias_tenant_delete ON evidencias")
    op.execute("DROP POLICY IF EXISTS evidencias_tenant_update ON evidencias")
    op.execute("DROP POLICY IF EXISTS evidencias_tenant_insert ON evidencias")
    op.execute("DROP POLICY IF EXISTS evidencias_tenant_select ON evidencias")
    op.drop_index("ix_evidencias_asiento_expediente", table_name="evidencias")
    op.drop_index("ix_evidencias_expediente", table_name="evidencias")
    op.drop_index("ix_evidencias_asiento_creado", table_name="evidencias")
    op.drop_table("evidencias")
