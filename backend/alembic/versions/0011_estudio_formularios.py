"""estudio, formularios públicos y accesos (EX-09)

Revision ID: 0011_estudio_formularios
Revises: 0010_oficina_ex07
Create Date: 2026-10-22

* ``estudio_datos``: una fila por asiento (PK ``asiento_id``) con los ocho
  campos de ``ESTUDIO_CAMPOS``. RLS por asiento con SELECT/INSERT/UPDATE;
  ``terralia_app`` no recibe DELETE ni TRUNCATE (el PUT reemplaza el
  documento, no lo borra).
* ``diagnostico_codigos`` y ``formulario2_codigos``: globales, sin RLS.
  ``terralia_app`` solo tiene SELECT; la gestión es por seed/SQL/importación,
  como en la fuente (no había rutas de alta ni revocación).
* ``diagnostico_respuestas`` y ``formulario2_respuestas``: globales por
  código. Las secciones viven en JSONB porque el contrato del servidor es
  merge por sección y el conjunto de campos vive en el formulario; el legacy
  no validaba campo a campo. El diagnóstico distingue la ronda vigente
  (``archivada=false``, única por código) de las archivadas (``ronda>=1``).
  ``terralia_app`` tiene SELECT/INSERT/UPDATE, sin DELETE ni TRUNCATE.
* ``formulario_accesos``: append-only. ``terralia_app`` solo SELECT/INSERT.
  ``formulario`` separa diagnóstico de Formulario 2 y ``origen`` separa los
  accesos nuevos de los históricos importados.
* No se crea tabla de trazas: la vista lee ``auditoria_eventos`` (EX-02).
* No hay seed de contrato: ``/api/oficina/estudio|trazas`` ya resuelven
  ``oficina`` y los formularios resuelven sus módulos en la 0004.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_estudio_formularios"
down_revision: Union[str, None] = "0010_oficina_ex07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "terralia_app"
ASIENTO_ACTUAL = "nullif(current_setting('app.asiento', true), '')::uuid"
TABLAS_GLOBALES_LECTURA = ("diagnostico_codigos", "formulario2_codigos")
TABLAS_GLOBALES_ESCRITURA = (
    "diagnostico_respuestas",
    "formulario2_respuestas",
)
TABLA_ACCESOS = "formulario_accesos"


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


def upgrade() -> None:
    _exigir_rol_de_ejecucion()
    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")

    # --- Estudio: un documento por asiento, con RLS ----------------------
    op.create_table(
        "estudio_datos",
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("cif", sa.Text(), server_default="", nullable=False),
        sa.Column("direccion", sa.Text(), server_default="", nullable=False),
        sa.Column("telefono", sa.Text(), server_default="", nullable=False),
        sa.Column("email", sa.Text(), server_default="", nullable=False),
        sa.Column("colegiado", sa.Text(), server_default="", nullable=False),
        sa.Column("poliza_rc", sa.Text(), server_default="", nullable=False),
        sa.Column("iban", sa.Text(), server_default="", nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "btrim(nombre) <> ''", name="ck_estudio_datos_nombre"
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_estudio_datos_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("asiento_id"),
    )
    op.execute("ALTER TABLE estudio_datos ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY estudio_datos_tenant_select ON estudio_datos "
        f"FOR SELECT TO {TENANT} USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY estudio_datos_tenant_insert ON estudio_datos "
        f"FOR INSERT TO {TENANT} WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY estudio_datos_tenant_update ON estudio_datos "
        f"FOR UPDATE TO {TENANT} USING (asiento_id = {ASIENTO_ACTUAL}) "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute("REVOKE ALL PRIVILEGES ON estudio_datos FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON estudio_datos TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON estudio_datos FROM {TENANT}")

    # --- Códigos: globales y solo lectura para la app --------------------
    for tabla in ("diagnostico_codigos", "formulario2_codigos"):
        op.create_table(
            tabla,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("codigo", sa.Text(), nullable=False),
            sa.Column("empresa", sa.Text(), nullable=False),
            sa.Column(
                "rol", sa.Text(), server_default="empresa", nullable=False
            ),
            *_timestamps(),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(f"uq_{tabla}_codigo", tabla, ["codigo"], unique=True)
        op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM PUBLIC")
        op.execute(f"GRANT SELECT ON {tabla} TO {TENANT}")
        op.execute(f"REVOKE TRUNCATE ON {tabla} FROM {TENANT}")

    # --- Respuestas del diagnóstico (vigente + rondas archivadas) --------
    op.create_table(
        "diagnostico_respuestas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("codigo", sa.Text(), nullable=False),
        sa.Column(
            "datos",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "archivada", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("ronda", sa.Integer(), server_default="0", nullable=False),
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
            "archivada OR ronda = 0", name="ck_diag_resp_ronda_vigente"
        ),
        sa.CheckConstraint(
            "NOT archivada OR ronda >= 1", name="ck_diag_resp_ronda_archivada"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_diag_resp_codigo_ronda", "diagnostico_respuestas", ["codigo", "ronda"])
    op.create_index(
        "uq_diag_resp_vigente",
        "diagnostico_respuestas",
        ["codigo"],
        unique=True,
        postgresql_where=sa.text("NOT archivada"),
    )

    op.create_table(
        "formulario2_respuestas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("codigo", sa.Text(), nullable=False),
        sa.Column(
            "datos",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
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
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_f2_resp_codigo", "formulario2_respuestas", ["codigo"], unique=True
    )

    for tabla in TABLAS_GLOBALES_ESCRITURA:
        op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM PUBLIC")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {tabla} TO {TENANT}")
        op.execute(f"REVOKE TRUNCATE ON {tabla} FROM {TENANT}")

    # --- Accesos: append-only --------------------------------------------
    op.create_table(
        TABLA_ACCESOS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("formulario", sa.Text(), nullable=False),
        sa.Column("codigo", sa.Text(), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("empresa", sa.Text(), nullable=True),
        sa.Column(
            "t",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "origen", sa.Text(), server_default="api", nullable=False
        ),
        sa.CheckConstraint(
            "formulario IN ('diagnostico', 'formulario2')",
            name="ck_formulario_accesos_formulario",
        ),
        sa.CheckConstraint(
            "origen IN ('api', 'importado')",
            name="ck_formulario_accesos_origen",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_formulario_accesos_formulario_t",
        TABLA_ACCESOS,
        ["formulario", "t", "id"],
    )
    op.execute(f"REVOKE ALL PRIVILEGES ON {TABLA_ACCESOS} FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT ON {TABLA_ACCESOS} TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON {TABLA_ACCESOS} FROM {TENANT}")


def downgrade() -> None:
    op.drop_table(TABLA_ACCESOS)
    for tabla in reversed(TABLAS_GLOBALES_ESCRITURA):
        op.drop_table(tabla)
    for tabla in reversed(TABLAS_GLOBALES_LECTURA):
        op.drop_table(tabla)
    op.execute("DROP POLICY IF EXISTS estudio_datos_tenant_update ON estudio_datos")
    op.execute("DROP POLICY IF EXISTS estudio_datos_tenant_insert ON estudio_datos")
    op.execute("DROP POLICY IF EXISTS estudio_datos_tenant_select ON estudio_datos")
    op.drop_table("estudio_datos")
