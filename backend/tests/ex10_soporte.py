"""Soporte de los tests de EX-10 (mesa de obra).

Inserta el escenario multi-asiento con todos los roles que el legacy permitía
usar en la mesa y expone tokens de sesión. Solo usa SQL textual y utilidades
ajenas al paquete (auth): así la fase roja puede ejecutarse aunque las tablas y
rutas de EX-10 todavía no existan.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddddd1")
ASIENTO_B = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddddd2")

ROLES_ASIENTO = ("gestor", "estudio", "socio", "tecnico", "delineante", "operator")
CLAVE = "clave-de-prueba-123"


@dataclass(frozen=True)
class EscenarioEx10:
    tokens: dict[str, str]
    a_gestor_id: uuid.UUID
    b_gestor_id: uuid.UUID
    b_gestor_token: str
    plataforma_token: str


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def confirmar(headers: dict[str, str] | None = None) -> dict[str, str]:
    return {**(headers or {}), "X-Confirmar": "SI"}


def _insertar_asiento(connection, asiento_id: uuid.UUID, codigo: str, nombre: str) -> None:
    connection.execute(
        text(
            """
            INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
            VALUES (CAST(:id AS uuid), :codigo, :nombre, true, now(), now())
            """
        ),
        {"id": str(asiento_id), "codigo": codigo, "nombre": nombre},
    )


def _insertar_usuario(
    connection,
    user_id: uuid.UUID,
    email: str,
    role: str,
    asiento_id: uuid.UUID | None,
    hashed_password: str,
) -> None:
    connection.execute(
        text(
            """
            INSERT INTO users (
                id, email, hashed_password, full_name, role, is_active,
                asiento_id, created_at, updated_at
            )
            VALUES (
                CAST(:id AS uuid), :email, :hashed_password, :full_name, :role, true,
                CAST(:asiento_id AS uuid), now(), now()
            )
            """
        ),
        {
            "id": str(user_id),
            "email": email,
            "hashed_password": hashed_password,
            "full_name": f"{role} EX-10",
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


@pytest.fixture
def escenario_ex10() -> EscenarioEx10:
    hashed = hash_password(CLAVE)
    tokens: dict[str, str] = {}
    ids: dict[str, uuid.UUID] = {}

    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "MES-A", "Asiento mesa A")
        _insertar_asiento(connection, ASIENTO_B, "MES-B", "Asiento mesa B")
        for indice, rol in enumerate(ROLES_ASIENTO):
            user_id = uuid.UUID(f"dddddddd-dddd-4ddd-8ddd-ddddddddaaa{indice}")
            ids[rol] = user_id
            _insertar_usuario(
                connection,
                user_id,
                f"{rol}-mesa@terralia.es",
                rol,
                ASIENTO_A,
                hashed,
            )
        b_gestor = uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddbb1")
        plataforma = uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddcc1")
        _insertar_usuario(
            connection, b_gestor, "gestor-mesa-b@terralia.es", "gestor", ASIENTO_B, hashed
        )
        insertar_platform_admin(
            connection,
            plataforma,
            "plataforma-mesa@terralia.es",
            "Plataforma",
            hashed,
        )

    for rol, user_id in ids.items():
        tokens[rol] = create_access_token(str(user_id))
    tokens["b_gestor"] = create_access_token(str(b_gestor))
    tokens["plataforma"] = token_platform_admin(plataforma)

    return EscenarioEx10(
        tokens=tokens,
        a_gestor_id=ids["gestor"],
        b_gestor_id=b_gestor,
        b_gestor_token=tokens["b_gestor"],
        plataforma_token=tokens["plataforma"],
    )
