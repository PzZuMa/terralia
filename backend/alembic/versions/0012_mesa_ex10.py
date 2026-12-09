"""proyectos, mediciones y planos de la mesa (EX-10)

Revision ID: 0012_mesa_ex10
Revises: 0011_estudio_formularios
Create Date: 2026-10-22

* ``planos``: registro del binario en disco (nombre generado por el servidor,
  tipo derivado de los magic bytes, sha256). RLS por asiento con SELECT/INSERT;
  ``terralia_app`` no recibe UPDATE, DELETE ni TRUNCATE: un plano es dato del
  asiento y solo se sirve por la ruta autenticada.
* ``proyectos``: metadatos de la mesa y estado (escala metros/píxel, sistema,
  página, zona, comprobaciones, conversación y coordinaciones). RLS por asiento
  con SELECT/INSERT/UPDATE/DELETE.
* ``mediciones``: escalares normalizados y geometría en JSONB (variable por
  tipo; el legacy no tenía esquema de campos). FK a proyecto con
  ``ON DELETE CASCADE``. RLS por asiento con SELECT/INSERT/UPDATE/DELETE.
* No se crea tabla de snapshots ni de trazas: el borrado no guarda snapshot
  (EX-25) y la vista de trazas lee ``auditoria_eventos`` (EX-02).
* No hay seed de contrato: ``/api/proyectos`` y ``/api/planos`` ya resuelven
  ``mesa_obra`` en la 0004; las rutas de consulta (calibrar/sugerencias) van
  bajo ``/api/proyectos`` para no necesitar una migración de seed.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_mesa_ex10"
down_revision: Union[str, None] = "0011_estudio_formularios"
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


def _politicas(tabla: str, acciones: tuple[str, ...]) -> None:
    op.execute(f"ALTER TABLE {tabla} ENABLE ROW LEVEL SECURITY")
    for accion in acciones:
        clausula = {
            "SELECT": f"USING (asiento_id = {ASIENTO_ACTUAL})",
            "INSERT": f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})",
            "UPDATE": (
                f"USING (asiento_id = {ASIENTO_ACTUAL}) "
                f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
            ),
            "DELETE": f"USING (asiento_id = {ASIENTO_ACTUAL})",
        }[accion]
        op.execute(
            f"CREATE POLICY {tabla}_tenant_{accion.lower()} ON {tabla} "
            f"FOR {accion} TO {TENANT} {clausula}"
        )


def upgrade() -> None:
    _exigir_rol_de_ejecucion()
    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")

    # --- Planos: binario en disco, metadatos en la base -------------------
    op.create_table(
        "planos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("archivo", sa.Text(), nullable=False),
        sa.Column("tipo", sa.Text(), nullable=False),
        sa.Column("original", sa.Text(), nullable=True),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_planos_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_planos_archivo", "planos", ["archivo"], unique=True)
    op.create_index(
        "ix_planos_asiento_creado", "planos", ["asiento_id", "creado_en", "id"]
    )
    # SELECT/INSERT con RLS; sin UPDATE ni DELETE (el binario no se reescribe).
    op.execute("ALTER TABLE planos ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY planos_tenant_select ON planos "
        f"FOR SELECT TO {TENANT} USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY planos_tenant_insert ON planos "
        f"FOR INSERT TO {TENANT} WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(f"REVOKE ALL PRIVILEGES ON planos FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT ON planos TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON planos FROM {TENANT}")

    # --- Proyectos --------------------------------------------------------
    op.create_table(
        "proyectos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("escala", sa.Double(), nullable=True),
        sa.Column("sistema", sa.Text(), server_default="m", nullable=False),
        sa.Column("pagina", sa.Integer(), server_default="1", nullable=False),
        sa.Column("zona", sa.Text(), server_default="", nullable=False),
        sa.Column("plano_id", sa.Uuid(), nullable=True),
        sa.Column(
            "comprobaciones",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "conversacion",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "coordinaciones",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        *_timestamps(),
        sa.CheckConstraint("btrim(nombre) <> ''", name="ck_proyectos_nombre"),
        sa.CheckConstraint(
            "char_length(nombre) <= 120", name="ck_proyectos_nombre_largo"
        ),
        sa.CheckConstraint(
            "escala IS NULL OR escala > 0", name="ck_proyectos_escala"
        ),
        sa.CheckConstraint("sistema IN ('m', 'ft')", name="ck_proyectos_sistema"),
        sa.CheckConstraint("pagina >= 1", name="ck_proyectos_pagina"),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_proyectos_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["plano_id"],
            ["planos.id"],
            name="fk_proyectos_plano_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_proyectos_asiento_actualizado",
        "proyectos",
        ["asiento_id", "actualizado_en", "id"],
    )
    op.create_index(
        "ix_proyectos_asiento_plano", "proyectos", ["asiento_id", "plano_id"]
    )
    _politicas("proyectos", ("SELECT", "INSERT", "UPDATE", "DELETE"))
    op.execute(f"REVOKE ALL PRIVILEGES ON proyectos FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON proyectos TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON proyectos FROM {TENANT}")

    # --- Mediciones -------------------------------------------------------
    op.create_table(
        "mediciones",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("proyecto_id", sa.Uuid(), nullable=False),
        sa.Column("tipo", sa.Text(), nullable=False),
        sa.Column("etiqueta", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "puntos",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "precio", sa.Numeric(14, 2), server_default="0", nullable=False
        ),
        sa.Column(
            "desperdicio", sa.Numeric(6, 2), server_default="0", nullable=False
        ),
        sa.Column("origen", sa.Text(), server_default="manual", nullable=False),
        sa.Column("confianza", sa.Double(), nullable=True),
        sa.Column("cantidad", sa.Numeric(14, 4), nullable=True),
        sa.Column("unidad", sa.Text(), nullable=True),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("pagina", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "tipo IN ('longitud', 'area', 'recuento', 'ifc')",
            name="ck_mediciones_tipo",
        ),
        sa.CheckConstraint("orden >= 0", name="ck_mediciones_orden"),
        sa.CheckConstraint("pagina >= 1", name="ck_mediciones_pagina"),
        sa.CheckConstraint("precio >= 0", name="ck_mediciones_precio"),
        sa.CheckConstraint(
            "desperdicio >= 0", name="ck_mediciones_desperdicio"
        ),
        sa.CheckConstraint(
            "confianza IS NULL OR (confianza >= 0 AND confianza <= 1)",
            name="ck_mediciones_confianza",
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_mediciones_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["proyecto_id"],
            ["proyectos.id"],
            name="fk_mediciones_proyecto_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_mediciones_asiento_proyecto_orden",
        "mediciones",
        ["asiento_id", "proyecto_id", "orden"],
    )
    _politicas("mediciones", ("SELECT", "INSERT", "UPDATE", "DELETE"))
    op.execute("REVOKE ALL PRIVILEGES ON mediciones FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON mediciones TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON mediciones FROM {TENANT}")


def downgrade() -> None:
    for accion in ("delete", "update", "insert", "select"):
        op.execute(f"DROP POLICY IF EXISTS mediciones_tenant_{accion} ON mediciones")
    op.drop_table("mediciones")

    for accion in ("delete", "update", "insert", "select"):
        op.execute(f"DROP POLICY IF EXISTS proyectos_tenant_{accion} ON proyectos")
    op.drop_table("proyectos")

    for accion in ("insert", "select"):
        op.execute(f"DROP POLICY IF EXISTS planos_tenant_{accion} ON planos")
    op.drop_table("planos")
