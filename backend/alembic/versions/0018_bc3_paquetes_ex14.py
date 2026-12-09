"""BC3 y paquetes: enlace expediente↔obra y tipo de medición ``bc3`` (EX-14)

Revision ID: 0018_bc3_paquetes_ex14
Revises: 0017_contrato_economia_ex13
Create Date: 2026-10-22

Decisiones de modelo (documentadas en ``docs/HANDOFF_EX-01.md``):

* **Enlace expediente↔obra**: ``expedientes.obra_id`` nullable con FK a
  ``proyectos.id`` y ``ON DELETE SET NULL``. Se descarta
  ``proyectos.expediente_id``: el contrato del legacy ponía ``obraId`` en el
  expediente y un proyecto puede sobrevivir al expediente (el borrado del
  expediente no borra la mesa). RLS sigue aislando ambos lados; la validación
  en la API responde 404 ``PROYECTO_NO_EXISTE`` para ajeno o inexistente.
* **``mediciones.tipo='bc3'``**: una partida importada de BC3 no tiene
  geometría y trae cantidad/unidad explícitas (``valor_item`` ya las devuelve).
  Se recrea el CHECK ``ck_mediciones_tipo``. No se añaden columnas de capítulo
  ni de código: la referencia estable ``bc3:<código>`` vive en ``mediciones.ref``
  y el capítulo se pierde, como en el legacy.
* No hay tabla ``exportaciones``: el ZIP de descarga única es una caché en
  memoria con TTL (un trabajador Uvicorn). No hay seed de contrato: las rutas
  nuevas resuelven ``plataforma`` (fallback de la 0004) y las de BC3,
  ``mesa_obra``.

El downgrade elimina las mediciones ``bc3`` antes de restaurar el CHECK
antiguo: son datos creados por este paquete y no representables en el esquema
anterior.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018_bc3_paquetes_ex14"
down_revision: Union[str, None] = "0017_contrato_economia_ex13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("expedientes", sa.Column("obra_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_expedientes_obra_id",
        "expedientes",
        "proyectos",
        ["obra_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_expedientes_asiento_obra", "expedientes", ["asiento_id", "obra_id"]
    )

    op.drop_constraint("ck_mediciones_tipo", "mediciones", type_="check")
    op.create_check_constraint(
        "ck_mediciones_tipo",
        "mediciones",
        "tipo IN ('longitud', 'area', 'recuento', 'ifc', 'bc3')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM mediciones WHERE tipo = 'bc3'")
    op.drop_constraint("ck_mediciones_tipo", "mediciones", type_="check")
    op.create_check_constraint(
        "ck_mediciones_tipo",
        "mediciones",
        "tipo IN ('longitud', 'area', 'recuento', 'ifc')",
    )

    op.drop_index("ix_expedientes_asiento_obra", table_name="expedientes")
    op.drop_constraint(
        "fk_expedientes_obra_id", "expedientes", type_="foreignkey"
    )
    op.drop_column("expedientes", "obra_id")
