"""CAD: geometría DXF, modelos FreeCAD y refs de medición (EX-11)

Revision ID: 0013_cad_ex11
Revises: 0012_mesa_ex10
Create Date: 2026-10-22

* ``cad_dxf``: documento del parser colgado de ``planos`` (PK/FK). ``unidades``,
  ``geometria``, ``resumen`` y ``avisos`` van en JSONB porque el conjunto de
  capas/trazos/textos/recintos/bloques es variable y no tiene esquema fijo en
  la fuente. RLS por asiento con SELECT/INSERT/UPDATE; ``terralia_app`` no
  recibe DELETE ni TRUNCATE.
* ``freecad_modelos``: informe de cada modelo; los binarios viven en
  ``FREECAD_DIR/{id}/``. RLS SELECT/INSERT.
* ``mediciones.ref``: referencia estable de importación, con índice único
  parcial ``(asiento_id, proyecto_id, ref) WHERE ref IS NOT NULL``.
* No se toca ninguna migración anterior.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_cad_ex11"
down_revision: Union[str, None] = "0012_mesa_ex10"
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
        }[accion]
        op.execute(
            f"CREATE POLICY {tabla}_tenant_{accion.lower()} ON {tabla} "
            f"FOR {accion} TO {TENANT} {clausula}"
        )


def upgrade() -> None:
    _exigir_rol_de_ejecucion()
    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")

    # --- Geometría DXF ----------------------------------------------------
    op.create_table(
        "cad_dxf",
        sa.Column("plano_id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("unidades", postgresql.JSONB(), nullable=False),
        sa.Column("geometria", postgresql.JSONB(), nullable=False),
        sa.Column("resumen", postgresql.JSONB(), nullable=False),
        sa.Column(
            "avisos",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("unidades_indicadas", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["plano_id"],
            ["planos.id"],
            name="fk_cad_dxf_plano_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_cad_dxf_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("plano_id"),
    )
    op.create_index(
        "ix_cad_dxf_asiento_creado", "cad_dxf", ["asiento_id", "creado_en", "plano_id"]
    )
    _politicas("cad_dxf", ("SELECT", "INSERT", "UPDATE"))
    op.execute("REVOKE ALL PRIVILEGES ON cad_dxf FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON cad_dxf TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON cad_dxf FROM {TENANT}")

    # --- Modelos FreeCAD --------------------------------------------------
    op.create_table(
        "freecad_modelos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("informe", postgresql.JSONB(), nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "btrim(nombre) <> ''", name="ck_freecad_modelos_nombre"
        ),
        sa.CheckConstraint(
            "char_length(nombre) <= 120", name="ck_freecad_modelos_nombre_largo"
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_freecad_modelos_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_freecad_modelos_asiento_creado",
        "freecad_modelos",
        ["asiento_id", "creado_en", "id"],
    )
    _politicas("freecad_modelos", ("SELECT", "INSERT"))
    op.execute("REVOKE ALL PRIVILEGES ON freecad_modelos FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT ON freecad_modelos TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON freecad_modelos FROM {TENANT}")

    # --- Referencia estable de mediciones --------------------------------
    op.add_column("mediciones", sa.Column("ref", sa.Text(), nullable=True))
    op.create_index(
        "uq_mediciones_asiento_proyecto_ref",
        "mediciones",
        ["asiento_id", "proyecto_id", "ref"],
        unique=True,
        postgresql_where=sa.text("ref IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_mediciones_asiento_proyecto_ref", table_name="mediciones"
    )
    op.drop_column("mediciones", "ref")

    for accion in ("insert", "select"):
        op.execute(
            f"DROP POLICY IF EXISTS freecad_modelos_tenant_{accion} "
            "ON freecad_modelos"
        )
    op.drop_table("freecad_modelos")

    for accion in ("update", "insert", "select"):
        op.execute(
            f"DROP POLICY IF EXISTS cad_dxf_tenant_{accion} ON cad_dxf"
        )
    op.drop_table("cad_dxf")
