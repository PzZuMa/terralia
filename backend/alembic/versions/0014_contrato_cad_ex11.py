"""contrato: /api/freecad pasa al módulo cad (EX-11)

Revision ID: 0014_contrato_cad_ex11
Revises: 0013_cad_ex11
Create Date: 2026-10-22

``/api/freecad`` no estaba en el seed de la 0004 y resolvía ``plataforma``. El
modelo 3D pertenece al módulo ``cad``: sus mutaciones se auditan con ese
módulo y el gate humano no cambia (no hay DELETE). Se añade el prefijo y se
sube la versión a 1.1.0; la 0004 no se edita.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0014_contrato_cad_ex11"
down_revision: Union[str, None] = "0013_cad_ex11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _actualizar(prefijos: str, version: str) -> None:
    resultado = op.get_bind().execute(
        sa.text(
            """
            UPDATE modulos_contrato
            SET prefijos_ruta = CAST(:prefijos AS jsonb), version = :version
            WHERE id = 'cad'
            """
        ),
        {"prefijos": prefijos, "version": version},
    )
    if resultado.rowcount != 1:
        raise RuntimeError(
            "No existe el módulo 'cad' en modulos_contrato; "
            "aplica primero la migración 0004."
        )


def upgrade() -> None:
    _actualizar('["/api/cad", "/api/freecad"]', "1.1.0")


def downgrade() -> None:
    _actualizar('["/api/cad"]', "1.0.0")
