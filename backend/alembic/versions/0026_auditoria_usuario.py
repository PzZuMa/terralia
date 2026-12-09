"""trazabilidad por fila: creado por / actualizado por

Revision ID: 0026_auditoria_usuario
Revises: 0025_rol_gestor
Create Date: 2026-10-27

Añade a las entidades de oficina (y al plan, propuestas y política de
Economía) el usuario que creó y el que modificó cada fila. El ledger ya
guardaba la mutación; esto permite consultar la autoría directamente en la
tabla y mostrarla en la UI.

Las horas y las consultas del acta son inmutables: solo conservan su autor
original. El diario ya guarda ``usuario_id``/``usuario`` del alta y recibe
únicamente el par de actualización.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0026_auditoria_usuario"
down_revision: str | None = "0025_rol_gestor"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CON_ALTA_Y_EDICION = (
    "clientes",
    "expedientes",
    "encargos",
    "ordenes",
    "certificaciones",
    "actas",
    "licencias",
    "tareas",
    "lecciones",
    "peritaciones",
    "apuntes",
    "economia",
    "honorarios",
)
SOLO_EDICION = ("diario_obra", "politica_precio")


def _columnas_altas(tabla: str) -> None:
    op.add_column(tabla, sa.Column("creado_por_id", sa.Uuid(), nullable=True))
    op.add_column(tabla, sa.Column("creado_por", sa.Text(), nullable=True))
    op.create_foreign_key(
        f"fk_{tabla}_creado_por_id",
        tabla,
        "users",
        ["creado_por_id"],
        ["id"],
        ondelete="SET NULL",
    )


def _columnas_edicion(tabla: str) -> None:
    op.add_column(tabla, sa.Column("actualizado_por_id", sa.Uuid(), nullable=True))
    op.add_column(tabla, sa.Column("actualizado_por", sa.Text(), nullable=True))
    op.create_foreign_key(
        f"fk_{tabla}_actualizado_por_id",
        tabla,
        "users",
        ["actualizado_por_id"],
        ["id"],
        ondelete="SET NULL",
    )


def upgrade() -> None:
    for tabla in CON_ALTA_Y_EDICION:
        _columnas_altas(tabla)
        _columnas_edicion(tabla)

    for tabla in SOLO_EDICION:
        _columnas_edicion(tabla)

    op.add_column(
        "acta_evaluaciones", sa.Column("usuario_id", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        "fk_acta_evaluaciones_usuario_id",
        "acta_evaluaciones",
        "users",
        ["usuario_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "acta_evaluacion_pronunciamientos",
        sa.Column("por_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_acta_pronunciamientos_por_id",
        "acta_evaluacion_pronunciamientos",
        "users",
        ["por_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "politica_precio", sa.Column("aprobada_por_id", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        "fk_politica_precio_aprobada_por_id",
        "politica_precio",
        "users",
        ["aprobada_por_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_politica_precio_aprobada_por_id", "politica_precio", type_="foreignkey"
    )
    op.drop_column("politica_precio", "aprobada_por_id")
    op.drop_constraint(
        "fk_acta_pronunciamientos_por_id",
        "acta_evaluacion_pronunciamientos",
        type_="foreignkey",
    )
    op.drop_column("acta_evaluacion_pronunciamientos", "por_id")
    op.drop_constraint(
        "fk_acta_evaluaciones_usuario_id",
        "acta_evaluaciones",
        type_="foreignkey",
    )
    op.drop_column("acta_evaluaciones", "usuario_id")

    for tabla in SOLO_EDICION:
        op.drop_constraint(
            f"fk_{tabla}_actualizado_por_id", tabla, type_="foreignkey"
        )
        op.drop_column(tabla, "actualizado_por_id")
        op.drop_column(tabla, "actualizado_por")

    for tabla in CON_ALTA_Y_EDICION:
        op.drop_constraint(
            f"fk_{tabla}_actualizado_por_id", tabla, type_="foreignkey"
        )
        op.drop_column(tabla, "actualizado_por_id")
        op.drop_column(tabla, "actualizado_por")
        op.drop_constraint(
            f"fk_{tabla}_creado_por_id", tabla, type_="foreignkey"
        )
        op.drop_column(tabla, "creado_por_id")
        op.drop_column(tabla, "creado_por")
