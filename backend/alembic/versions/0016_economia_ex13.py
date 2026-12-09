"""economía: plan, propuestas, política y panel de precio (EX-13)

Revision ID: 0016_economia_ex13
Revises: 0015_bcf_ex12
Create Date: 2026-10-22

Decisiones del paquete:

* el **plan económico** es un documento JSONB por asiento (PK ``asiento_id``).
  El GET devuelve la semilla sin persistir; el primer PUT guarda.
* ``honorarios`` son las propuestas (antigua colección genérica). Tienen UUID,
  estado cerrado y DELETE gateado por EX-03.
* ``politica_precio`` es una fila por asiento con el último cálculo aprobado.
* ``panel_precio`` es una **foto** del último panel calculado (una fila por
  asiento), no un histórico: el panel se deriva de las tablas de EX-04…EX-07 y
  la foto sirve de caché auditable.
* se añaden dos columnas nullable que el panel necesita y el modelo de EX-04
  no tenía: ``expedientes.horas_previstas`` y ``encargos.horas_estimadas``.
  Es un cambio aditivo, documentado en el handoff; no se edita ninguna
  migración anterior.

Todas las tablas llevan RLS por asiento. ``terralia_app`` no puede borrar el
plan, la política ni la foto del panel; las propuestas sí se borran (con gate
humano). Nunca se concede TRUNCATE.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0016_economia_ex13"
down_revision: Union[str, None] = "0015_bcf_ex12"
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


def _rls(tabla: str, acciones: tuple[str, ...]) -> None:
    op.execute(f"ALTER TABLE {tabla} ENABLE ROW LEVEL SECURITY")
    for accion in acciones:
        using = f" USING (asiento_id = {ASIENTO_ACTUAL})" if accion != "INSERT" else ""
        check = (
            f" WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
            if accion in ("INSERT", "UPDATE")
            else ""
        )
        op.execute(
            f"CREATE POLICY {tabla}_tenant_{accion.lower()} ON {tabla} "
            f"FOR {accion} TO {TENANT}{using}{check}"
        )


def upgrade() -> None:
    _exigir_rol_de_ejecucion()
    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")

    # ------------------------------------------------------------------
    # Plan económico: un documento por asiento.
    # ------------------------------------------------------------------
    op.create_table(
        "economia",
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column(
            "documento",
            sa.dialects.postgresql.JSONB(),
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
            "jsonb_typeof(documento) = 'object'", name="ck_economia_documento"
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_economia_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("asiento_id"),
    )
    _rls("economia", ("SELECT", "INSERT", "UPDATE"))
    op.execute("REVOKE ALL PRIVILEGES ON economia FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON economia TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON economia FROM {TENANT}")

    # ------------------------------------------------------------------
    # Propuestas de honorarios: antes colección genérica.
    # ------------------------------------------------------------------
    op.create_table(
        "honorarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("titulo", sa.Text(), nullable=False),
        sa.Column("horas", sa.Numeric(12, 2), server_default="0", nullable=False),
        sa.Column(
            "coste_directo", sa.Numeric(14, 2), server_default="0", nullable=False
        ),
        sa.Column(
            "honorarios", sa.Numeric(14, 2), server_default="0", nullable=False
        ),
        sa.Column(
            "coste_estructural",
            sa.Numeric(14, 2),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "beneficio_bruto", sa.Numeric(14, 2), server_default="0", nullable=False
        ),
        sa.Column(
            "suelo_negociacion",
            sa.Numeric(14, 2),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "estado",
            sa.Text(),
            server_default="borrador",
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
        sa.CheckConstraint("btrim(titulo) <> ''", name="ck_honorarios_titulo"),
        sa.CheckConstraint(
            "char_length(titulo) <= 300", name="ck_honorarios_titulo_largo"
        ),
        sa.CheckConstraint(
            "estado IN ('borrador', 'presentada', 'aceptada', 'rechazada')",
            name="ck_honorarios_estado",
        ),
        sa.CheckConstraint("horas >= 0", name="ck_honorarios_horas"),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_honorarios_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_honorarios_asiento_creado",
        "honorarios",
        ["asiento_id", "creado_en", "id"],
    )
    _rls("honorarios", ("SELECT", "INSERT", "UPDATE", "DELETE"))
    op.execute("REVOKE ALL PRIVILEGES ON honorarios FROM PUBLIC")
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON honorarios TO {TENANT}"
    )
    op.execute(f"REVOKE TRUNCATE ON honorarios FROM {TENANT}")

    # ------------------------------------------------------------------
    # Política de precio: última aprobada por asiento.
    # ------------------------------------------------------------------
    op.create_table(
        "politica_precio",
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column(
            "documento", sa.dialects.postgresql.JSONB(), nullable=False
        ),
        sa.Column(
            "aprobada_por",
            sa.Text(),
            server_default="",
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
            "jsonb_typeof(documento) = 'object'",
            name="ck_politica_precio_documento",
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_politica_precio_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("asiento_id"),
    )
    _rls("politica_precio", ("SELECT", "INSERT", "UPDATE"))
    op.execute("REVOKE ALL PRIVILEGES ON politica_precio FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON politica_precio TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON politica_precio FROM {TENANT}")

    # ------------------------------------------------------------------
    # Panel de precio: última foto calculada (no histórico).
    # ------------------------------------------------------------------
    op.create_table(
        "panel_precio",
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column(
            "documento", sa.dialects.postgresql.JSONB(), nullable=False
        ),
        sa.Column(
            "calculado_en", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "jsonb_typeof(documento) = 'object'",
            name="ck_panel_precio_documento",
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_panel_precio_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("asiento_id"),
    )
    _rls("panel_precio", ("SELECT", "INSERT", "UPDATE"))
    op.execute("REVOKE ALL PRIVILEGES ON panel_precio FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON panel_precio TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON panel_precio FROM {TENANT}")

    # ------------------------------------------------------------------
    # Campos de EX-04 que el panel necesita (aditivos, nullable).
    # ------------------------------------------------------------------
    op.add_column(
        "expedientes", sa.Column("horas_previstas", sa.Numeric(12, 2), nullable=True)
    )
    op.add_column(
        "encargos", sa.Column("horas_estimadas", sa.Numeric(12, 2), nullable=True)
    )
    op.create_check_constraint(
        "ck_expedientes_horas_previstas",
        "expedientes",
        "horas_previstas IS NULL OR horas_previstas >= 0",
    )
    op.create_check_constraint(
        "ck_encargos_horas_estimadas",
        "encargos",
        "horas_estimadas IS NULL OR horas_estimadas >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_encargos_horas_estimadas", "encargos", type_="check"
    )
    op.drop_constraint(
        "ck_expedientes_horas_previstas", "expedientes", type_="check"
    )
    op.drop_column("encargos", "horas_estimadas")
    op.drop_column("expedientes", "horas_previstas")

    op.execute("DROP POLICY IF EXISTS panel_precio_tenant_update ON panel_precio")
    op.execute("DROP POLICY IF EXISTS panel_precio_tenant_insert ON panel_precio")
    op.execute("DROP POLICY IF EXISTS panel_precio_tenant_select ON panel_precio")
    op.drop_table("panel_precio")

    op.execute(
        "DROP POLICY IF EXISTS politica_precio_tenant_update ON politica_precio"
    )
    op.execute(
        "DROP POLICY IF EXISTS politica_precio_tenant_insert ON politica_precio"
    )
    op.execute(
        "DROP POLICY IF EXISTS politica_precio_tenant_select ON politica_precio"
    )
    op.drop_table("politica_precio")

    op.execute("DROP POLICY IF EXISTS honorarios_tenant_delete ON honorarios")
    op.execute("DROP POLICY IF EXISTS honorarios_tenant_update ON honorarios")
    op.execute("DROP POLICY IF EXISTS honorarios_tenant_insert ON honorarios")
    op.execute("DROP POLICY IF EXISTS honorarios_tenant_select ON honorarios")
    op.drop_index("ix_honorarios_asiento_creado", table_name="honorarios")
    op.drop_table("honorarios")

    op.execute("DROP POLICY IF EXISTS economia_tenant_update ON economia")
    op.execute("DROP POLICY IF EXISTS economia_tenant_insert ON economia")
    op.execute("DROP POLICY IF EXISTS economia_tenant_select ON economia")
    op.drop_table("economia")
