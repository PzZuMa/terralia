"""oficina EX-05: órdenes, certificaciones, actas, licencias y acta de evaluación

Revision ID: 0006_oficina_ex05
Revises: 0005_oficina_ex04
Create Date: 2026-10-21

* Cuatro colecciones con ``asiento_id`` NOT NULL y FK a ``asientos``;
  ``expediente_id`` es una referencia lógica sin FK (la validación cruzada se
  hace al escribir, como en EX-04).
* ``acta_evaluaciones`` guarda una consulta por fila; sus ``fuentes`` son JSONB
  porque el contrato admite valores arbitrarios. El pronunciamiento único vive
  en ``acta_evaluacion_pronunciamientos`` (PK ``asiento_id``) con CHECK de las
  tres decisiones.
* RLS por asiento en las seis tablas, con ``terralia_app`` limitado a
  SELECT/INSERT/UPDATE/DELETE (sin TRUNCATE).
* No se crea una tabla ``tramites``: en el legacy ``licencias`` ES la colección
  de trámites. Tampoco hay UNIQUE de ``numero``: la numeración repetida es un
  hecho detectable, no una restricción.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_oficina_ex05"
down_revision: Union[str, None] = "0005_oficina_ex04"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "terralia_app"
ASIENTO_ACTUAL = "nullif(current_setting('app.asiento', true), '')::uuid"
TABLAS = (
    "ordenes",
    "certificaciones",
    "actas",
    "licencias",
    "acta_evaluaciones",
    "acta_evaluacion_pronunciamientos",
)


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


def _asiento_fk(nombre: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["asiento_id"], ["asientos.id"], name=nombre, ondelete="RESTRICT"
    )


def _tabla_base(nombre: str, columnas: list[sa.Column], constraints: list) -> None:
    op.create_table(
        nombre,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        *columnas,
        *_timestamps(),
        *constraints,
        _asiento_fk(f"fk_{nombre}_asiento_id"),
        sa.PrimaryKeyConstraint("id"),
    )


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

    _tabla_base(
        "ordenes",
        [
            sa.Column("expediente_id", sa.Uuid(), nullable=False),
            sa.Column("fecha", sa.Date(), nullable=False),
            sa.Column("tipo", sa.String(length=50), nullable=True),
            sa.Column("descripcion", sa.Text(), nullable=False),
        ],
        [
            sa.CheckConstraint(
                "btrim(descripcion) <> ''", name="ck_ordenes_descripcion"
            )
        ],
    )
    op.create_index(
        "ix_ordenes_asiento_creado", "ordenes", ["asiento_id", "creado_en", "id"]
    )
    op.create_index(
        "ix_ordenes_asiento_expediente", "ordenes", ["asiento_id", "expediente_id"]
    )

    _tabla_base(
        "certificaciones",
        [
            sa.Column("expediente_id", sa.Uuid(), nullable=False),
            sa.Column("numero", sa.String(length=100), nullable=False),
            sa.Column("fecha", sa.Date(), nullable=False),
            sa.Column("importe", sa.Numeric(precision=14, scale=2), nullable=True),
            sa.Column("estado", sa.String(length=50), nullable=True),
            sa.Column("concepto", sa.Text(), nullable=True),
            sa.Column("fecha_emision", sa.Date(), nullable=True),
            sa.Column("fecha_cobro", sa.Date(), nullable=True),
        ],
        [
            sa.CheckConstraint(
                "btrim(numero) <> ''", name="ck_certificaciones_numero"
            )
        ],
    )
    op.create_index(
        "ix_certificaciones_asiento_creado",
        "certificaciones",
        ["asiento_id", "creado_en", "id"],
    )
    op.create_index(
        "ix_certificaciones_asiento_expediente",
        "certificaciones",
        ["asiento_id", "expediente_id"],
    )

    _tabla_base(
        "actas",
        [
            sa.Column("expediente_id", sa.Uuid(), nullable=False),
            sa.Column("fecha", sa.Date(), nullable=False),
            sa.Column("tipo", sa.String(length=50), nullable=True),
            sa.Column("participantes", sa.String(length=300), nullable=True),
            sa.Column("resumen", sa.Text(), nullable=False),
        ],
        [sa.CheckConstraint("btrim(resumen) <> ''", name="ck_actas_resumen")],
    )
    op.create_index(
        "ix_actas_asiento_creado", "actas", ["asiento_id", "creado_en", "id"]
    )
    op.create_index(
        "ix_actas_asiento_expediente", "actas", ["asiento_id", "expediente_id"]
    )

    _tabla_base(
        "licencias",
        [
            sa.Column("expediente_id", sa.Uuid(), nullable=False),
            sa.Column("tramite", sa.String(length=200), nullable=False),
            sa.Column("organismo", sa.String(length=200), nullable=True),
            sa.Column("fecha_solicitud", sa.Date(), nullable=True),
            sa.Column("ref_expediente", sa.String(length=200), nullable=True),
            sa.Column("estado", sa.String(length=50), nullable=True),
            sa.Column("notas", sa.Text(), nullable=True),
        ],
        [sa.CheckConstraint("btrim(tramite) <> ''", name="ck_licencias_tramite")],
    )
    op.create_index(
        "ix_licencias_asiento_creado", "licencias", ["asiento_id", "creado_en", "id"]
    )
    op.create_index(
        "ix_licencias_asiento_expediente",
        "licencias",
        ["asiento_id", "expediente_id"],
    )

    op.create_table(
        "acta_evaluaciones",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column(
            "t",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("usuario", sa.String(length=200), nullable=False),
        sa.Column("pregunta", sa.Text(), server_default="", nullable=False),
        sa.Column("respuesta", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "fuentes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("valoracion", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column(
            "minutos_ahorrados", sa.Numeric(precision=12, scale=2), nullable=True
        ),
        _asiento_fk("fk_acta_evaluaciones_asiento_id"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_acta_evaluaciones_asiento_t",
        "acta_evaluaciones",
        ["asiento_id", "t", "id"],
    )

    op.create_table(
        "acta_evaluacion_pronunciamientos",
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column(
            "fecha",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("por", sa.String(length=200), nullable=False),
        sa.CheckConstraint(
            "decision IN ('GO', 'GO CON AJUSTES', 'NO-GO')",
            name="ck_acta_pronunciamiento_decision",
        ),
        _asiento_fk("fk_acta_pronunciamientos_asiento_id"),
        sa.PrimaryKeyConstraint("asiento_id"),
    )

    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")
    for tabla in TABLAS:
        _aplicar_rls(tabla)


def downgrade() -> None:
    for tabla in reversed(TABLAS):
        op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM {TENANT}")
        op.drop_table(tabla)
