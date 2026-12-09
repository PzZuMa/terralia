"""Soporte de los tests de EX-26 (backoffice de plataforma).

No importa el router ni los esquemas nuevos: la especificación se ejecuta en
rojo (404) sin un error de importación que oculte el fallo real.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("f26a0000-0000-4000-8000-000000000001")
ASIENTO_B = uuid.UUID("f26a0000-0000-4000-8000-000000000002")
ASIENTO_INACTIVO = uuid.UUID("f26a0000-0000-4000-8000-000000000003")

PLATAFORMA = uuid.UUID("f26a0000-0000-4000-8000-000000000101")
GESTOR_A = uuid.UUID("f26a0000-0000-4000-8000-000000000201")
SOCIO_A = uuid.UUID("f26a0000-0000-4000-8000-000000000202")
ESTUDIO_A = uuid.UUID("f26a0000-0000-4000-8000-000000000203")
TECNICO_A = uuid.UUID("f26a0000-0000-4000-8000-000000000204")
DELINEANTE_A = uuid.UUID("f26a0000-0000-4000-8000-000000000205")
OPERADOR_A = uuid.UUID("f26a0000-0000-4000-8000-000000000206")
GESTOR_B = uuid.UUID("f26a0000-0000-4000-8000-000000000301")
GESTOR_INACTIVO = uuid.UUID("f26a0000-0000-4000-8000-000000000401")

EMAIL_PLATAFORMA = "plataforma-ex26@terralia.es"
EMAIL_GESTOR_A = "gestor-a-ex26@terralia.es"
EMAIL_SOCIO_A = "socio-a-ex26@terralia.es"
EMAIL_ESTUDIO_A = "estudio-a-ex26@terralia.es"
EMAIL_TECNICO_A = "tecnico-a-ex26@terralia.es"
EMAIL_DELINEANTE_A = "delineante-a-ex26@terralia.es"
EMAIL_OPERADOR_A = "operador-a-ex26@terralia.es"
EMAIL_GESTOR_B = "gestor-b-ex26@terralia.es"
EMAIL_GESTOR_INACTIVO = "gestor-inactivo-ex26@terralia.es"

CLAVE = "clave-plataforma-123"
CODIGO_PLATAFORMA = "TER-PLAT-ABCDEFGHIJ"
CODIGO_GESTOR_A = "TER-PLA-A-ABCDEFGHIJ"


@dataclass(frozen=True)
class EscenarioPlataforma:
    plataforma_token: str
    a_gestor_token: str
    a_socio_token: str
    a_estudio_token: str
    a_tecnico_token: str
    a_delineante_token: str
    a_operador_token: str
    b_gestor_token: str
    inactivo_gestor_token: str


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _insertar_asiento(
    connection, asiento_id: uuid.UUID, codigo: str, nombre: str, activo: bool
) -> None:
    connection.execute(
        text(
            """
            INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
            VALUES (CAST(:id AS uuid), :codigo, :nombre, :activo, now(), now())
            """
        ),
        {
            "id": str(asiento_id),
            "codigo": codigo,
            "nombre": nombre,
            "activo": activo,
        },
    )


def _insertar_usuario(
    connection,
    user_id: uuid.UUID,
    email: str,
    full_name: str,
    role: str,
    asiento_id: uuid.UUID | None,
    hashed_password: str,
    activo: bool = True,
    codigo: str | None = None,
) -> None:
    connection.execute(
        text(
            """
            INSERT INTO users (
                id, email, codigo, hashed_password, full_name, role, is_active,
                asiento_id, created_at, updated_at
            )
            VALUES (
                CAST(:id AS uuid), :email, :codigo, :hashed_password,
                :full_name, :role, :activo, CAST(:asiento_id AS uuid),
                now(), now()
            )
            """
        ),
        {
            "id": str(user_id),
            "email": email,
            "codigo": codigo,
            "hashed_password": hashed_password,
            "full_name": full_name,
            "role": role,
            "activo": activo,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


@pytest.fixture
def escenario_plataforma() -> EscenarioPlataforma:
    hashed = hash_password(CLAVE)
    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "PLA-A", "Asiento plataforma A", True)
        _insertar_asiento(connection, ASIENTO_B, "PLA-B", "Asiento plataforma B", True)
        _insertar_asiento(connection, ASIENTO_INACTIVO, "PLA-C", "Asiento plataforma C", False)
        insertar_platform_admin(
            connection,
            PLATAFORMA,
            EMAIL_PLATAFORMA,
            "Admin Plataforma",
            hashed,
            codigo=CODIGO_PLATAFORMA,
        )
        _insertar_usuario(
            connection,
            GESTOR_A,
            EMAIL_GESTOR_A,
            "Gestor A",
            "gestor",
            ASIENTO_A,
            hashed,
            codigo=CODIGO_GESTOR_A,
        )
        _insertar_usuario(connection, SOCIO_A, EMAIL_SOCIO_A, "Socio A", "socio", ASIENTO_A, hashed)
        _insertar_usuario(
            connection, ESTUDIO_A, EMAIL_ESTUDIO_A, "Estudio A", "estudio", ASIENTO_A, hashed
        )
        _insertar_usuario(
            connection, TECNICO_A, EMAIL_TECNICO_A, "Tecnico A", "tecnico", ASIENTO_A, hashed
        )
        _insertar_usuario(
            connection,
            DELINEANTE_A,
            EMAIL_DELINEANTE_A,
            "Delineante A",
            "delineante",
            ASIENTO_A,
            hashed,
        )
        _insertar_usuario(
            connection, OPERADOR_A, EMAIL_OPERADOR_A, "Operador A", "operator", ASIENTO_A, hashed
        )
        _insertar_usuario(
            connection, GESTOR_B, EMAIL_GESTOR_B, "Gestor B", "gestor", ASIENTO_B, hashed
        )
        _insertar_usuario(
            connection,
            GESTOR_INACTIVO,
            EMAIL_GESTOR_INACTIVO,
            "Gestor Inactivo",
            "gestor",
            ASIENTO_INACTIVO,
            hashed,
        )

    return EscenarioPlataforma(
        plataforma_token=token_platform_admin(PLATAFORMA),
        a_gestor_token=create_access_token(str(GESTOR_A)),
        a_socio_token=create_access_token(str(SOCIO_A)),
        a_estudio_token=create_access_token(str(ESTUDIO_A)),
        a_tecnico_token=create_access_token(str(TECNICO_A)),
        a_delineante_token=create_access_token(str(DELINEANTE_A)),
        a_operador_token=create_access_token(str(OPERADOR_A)),
        b_gestor_token=create_access_token(str(GESTOR_B)),
        inactivo_gestor_token=create_access_token(str(GESTOR_INACTIVO)),
    )


def filas_ledger() -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT seq, request_id, evento, metodo, ruta, estado, "
                    "asiento_id, actor_id, modulo, payload "
                    "FROM auditoria_eventos ORDER BY seq"
                )
            ).mappings()
        ]
