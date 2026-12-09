"""Soporte de identidad de plataforma (EX-27).

Las cuentas de plataforma viven en ``platform_admins`` y usan tokens con
``scope='platform'``. Los tests que necesiten una cuenta de plataforma deben
usar estos helpers en lugar de insertarla en ``users``.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text

from app.core.security import SCOPE_PLATAFORMA, create_access_token


def insertar_platform_admin(
    connection,
    gestor_id: uuid.UUID,
    email: str,
    full_name: str,
    hashed_password: str,
    activo: bool = True,
    codigo: str | None = None,
) -> None:
    connection.execute(
        text(
            """
            INSERT INTO platform_admins (
                id, email, codigo, hashed_password, full_name, is_active,
                created_at, updated_at
            )
            VALUES (
                CAST(:id AS uuid), :email, :codigo, :hashed_password,
                :full_name, :activo, now(), now()
            )
            """
        ),
        {
            "id": str(gestor_id),
            "email": email,
            "codigo": codigo,
            "hashed_password": hashed_password,
            "full_name": full_name,
            "activo": activo,
        },
    )


def token_platform_admin(gestor_id: uuid.UUID) -> str:
    return create_access_token(str(gestor_id), scope=SCOPE_PLATAFORMA)
