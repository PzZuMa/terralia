"""contrato: /api/backlog pasa al módulo oficina (EX-06)

Revision ID: 0009_contrato_oficina_ex06
Revises: 0008_oficina_ex06
Create Date: 2026-10-22

El backlog es un documento por asiento (máximo 12 ítems) pero su prefijo no
caía bajo ``/api/oficina`` y el contrato lo atribuía a ``plataforma``. Se
decide que pertenezca a ``oficina``: sus mutaciones se auditan con ese módulo
y el gate humano de borrados no cambia (la ruta no tiene DELETE). La
modificación se hace aquí como seed nuevo; la 0004 y la 0007 no se editan.
``/api/calendario.ics`` **no** entra: es una ruta sin sesión y sigue
resolviendo ``plataforma`` (gate false).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_contrato_oficina_ex06"
down_revision: Union[str, None] = "0008_oficina_ex06"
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
        '["/api/oficina", "/api/horas", "/api/acta-evaluacion", "/api/backlog"]',
        "1.3.0",
    )


def downgrade() -> None:
    _actualizar(
        '["/api/oficina", "/api/horas", "/api/acta-evaluacion"]', "1.2.0"
    )
