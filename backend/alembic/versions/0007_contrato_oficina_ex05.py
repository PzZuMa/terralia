"""contrato: /api/acta-evaluacion pasa al módulo oficina (EX-05)

Revision ID: 0007_contrato_oficina_ex05
Revises: 0006_oficina_ex05
Create Date: 2026-10-21

El acta de evaluación es una ruta de oficina (documento por asiento), pero su
prefijo no caía bajo ``/api/oficina`` y el contrato la atribuía a
``plataforma``. Se decide que pertenezca a ``oficina``: sus mutaciones se
auditan con ese módulo y el gate de borrados no cambia (la ruta no tiene
DELETE). La modificación se hace aquí como seed nuevo; la 0004 no se edita.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_contrato_oficina_ex05"
down_revision: Union[str, None] = "0006_oficina_ex05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _actualizar(prefijos: str, version: str) -> None:
    resultado = op.get_bind().execute(
        sa.text(
            """
            UPDATE modulos_contrato
            SET prefijos_ruta = CAST(:prefijos AS jsonb), version = :version
            WHERE id = 'oficina'
            """
        ),
        {"prefijos": prefijos, "version": version},
    )
    if resultado.rowcount != 1:
        raise RuntimeError(
            "No existe el módulo 'oficina' en modulos_contrato; "
            "aplica primero la migración 0004."
        )


def upgrade() -> None:
    _actualizar(
        '["/api/oficina", "/api/horas", "/api/acta-evaluacion"]', "1.2.0"
    )


def downgrade() -> None:
    _actualizar('["/api/oficina", "/api/horas"]', "1.1.0")
