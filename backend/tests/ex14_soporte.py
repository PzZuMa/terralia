"""Soporte de los tests de EX-14 (BC3, exportación y paquetes).

Inserta dos asientos con todos los roles y expone tokens. No importa modelos
ni servicios del paquete que se está especificando: la fase roja debe fallar
por la ruta o la tabla que falta, no por un import incapaz de cargar el
módulo.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("ffffffff-ffff-4fff-8fff-fffffffffff1")
ASIENTO_B = uuid.UUID("ffffffff-ffff-4fff-8fff-fffffffffff2")

CODIGO_A = "PAQ-A"
CODIGO_B = "PAQ-B"

ROLES_ASIENTO = ("gestor", "estudio", "socio", "tecnico", "delineante", "operator")
ROLES_EXPORTACION = ("gestor", "estudio", "socio")
ROLES_SIN_EXPORTACION = ("tecnico", "delineante", "operator")

CLAVE = "clave-de-prueba-123"


@dataclass(frozen=True)
class EscenarioEx14:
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
            "full_name": f"{role} EX-14",
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


@pytest.fixture
def escenario_ex14() -> EscenarioEx14:
    hashed = hash_password(CLAVE)
    tokens: dict[str, str] = {}
    ids: dict[str, uuid.UUID] = {}

    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, CODIGO_A, "Asiento paquete A")
        _insertar_asiento(connection, ASIENTO_B, CODIGO_B, "Asiento paquete B")
        for indice, rol in enumerate(ROLES_ASIENTO):
            user_id = uuid.UUID(f"ffffffff-ffff-4fff-8fff-ffffffffaa{indice:02d}")
            ids[rol] = user_id
            _insertar_usuario(
                connection,
                user_id,
                f"{rol}-ex14@terralia.es",
                rol,
                ASIENTO_A,
                hashed,
            )
        b_gestor = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffff01")
        plataforma = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffff02")
        _insertar_usuario(
            connection, b_gestor, "gestor-ex14-b@terralia.es", "gestor", ASIENTO_B, hashed
        )
        insertar_platform_admin(
            connection,
            plataforma,
            "plataforma-ex14@terralia.es",
            "Plataforma",
            hashed,
        )

    for rol, user_id in ids.items():
        tokens[rol] = create_access_token(str(user_id))
    tokens["b_gestor"] = create_access_token(str(b_gestor))
    tokens["plataforma"] = token_platform_admin(plataforma)

    return EscenarioEx14(
        tokens=tokens,
        a_gestor_id=ids["gestor"],
        b_gestor_id=b_gestor,
        b_gestor_token=tokens["b_gestor"],
        plataforma_token=tokens["plataforma"],
    )


def crear_estudio_datos(asiento_id: uuid.UUID, nombre: str) -> None:
    """Inserta el documento del estudio con el rol propietario (sin RLS)."""
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO estudio_datos (
                    asiento_id, nombre, cif, direccion, telefono, email,
                    colegiado, poliza_rc, iban, creado_en, actualizado_en
                )
                VALUES (
                    CAST(:asiento AS uuid), :nombre, 'B00000000', 'Calle Estudio 1',
                    '600000000', 'estudio@terralia.es', 'CO-1', 'POL-1',
                    'ES0000000000000000000000', now(), now()
                )
                ON CONFLICT (asiento_id) DO UPDATE SET nombre = EXCLUDED.nombre
                """
            ),
            {"asiento": str(asiento_id), "nombre": nombre},
        )
