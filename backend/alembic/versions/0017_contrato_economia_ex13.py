"""contrato: /api/politica-precio y /api/panel-precio al módulo economia (EX-13)

Revision ID: 0017_contrato_economia_ex13
Revises: 0016_economia_ex13
Create Date: 2026-10-22

El contrato de la 0004 declaraba ``economia`` con el prefijo ``/api/economia``.
Se conservan las rutas del sistema anterior ``/api/politica-precio`` y
``/api/panel-precio`` (el contrato manda) y se añaden a ``economia`` para que
sus mutaciones se auditen con ese módulo y el 428 del gate humano resuelva
``economia``. La versión sube a 1.2.0; la 0004 no se edita.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0017_contrato_economia_ex13"
down_revision: Union[str, None] = "0016_economia_ex13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _actualizar(prefijos: str, version: str) -> None:
    resultado = op.get_bind().execute(
        sa.text(
            """
            UPDATE modulos_contrato
            SET prefijos_ruta = CAST(:prefijos AS jsonb), version = :version
            WHERE id = 'economia'
            """
        ),
        {"prefijos": prefijos, "version": version},
    )
    if resultado.rowcount != 1:
        raise RuntimeError(
            "No existe el módulo 'economia' en modulos_contrato; "
            "aplica primero la migración 0004."
        )


def upgrade() -> None:
    _actualizar(
        '["/api/economia", "/api/politica-precio", "/api/panel-precio"]',
        "1.2.0",
    )


def downgrade() -> None:
    _actualizar('["/api/economia"]', "1.1.0")
