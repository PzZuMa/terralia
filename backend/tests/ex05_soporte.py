"""Soporte compartido de los tests de EX-05.

Escenario multi-asiento con los roles que el contrato necesita:

* ``gestor``, ``operator`` y ``delineante`` del asiento A;
* ``socio`` y ``estudio`` del asiento A (pueden emitir el pronunciamiento);
* un ``gestor`` y un ``socio`` del asiento B para probar el aislamiento;
* un administrador de plataforma (sin asiento) para el 403.

No importa modelos ni routers de la funcionalidad que se especifica: los tests
pueden ejecutarse en rojo (tablas y rutas inexistentes) sin que un error de
importación oculte el fallo real.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

# Mismos asientos que EX-04: la base se limpia entre tests y cada escenario
# vuelve a insertarlos.
ASIENTO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee1")
ASIENTO_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee2")

GESTOR_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeee0a001")
SOCIO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeee0a002")
ESTUDIO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeee0a003")
DELINEANTE_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeee0a004")
OPERADOR_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeee0a005")
GESTOR_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeee0b001")
SOCIO_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeee0b002")
PLATAFORMA = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeee0c001")

EMAIL_GESTOR_A = "gestor-ex05@terralia.es"
EMAIL_SOCIO_A = "socio-ex05@terralia.es"
EMAIL_ESTUDIO_A = "estudio-ex05@terralia.es"
EMAIL_DELINEANTE_A = "delineante-ex05@terralia.es"
EMAIL_OPERADOR_A = "operador-ex05@terralia.es"
EMAIL_GESTOR_B = "gestor-ex05-b@terralia.es"
EMAIL_SOCIO_B = "socio-ex05-b@terralia.es"
EMAIL_PLATAFORMA = "plataforma-ex05@terralia.es"

CLAVE = "clave-de-prueba-123"

TABLAS_EX05 = (
    "ordenes",
    "certificaciones",
    "actas",
    "licencias",
    "acta_evaluaciones",
    "acta_evaluacion_pronunciamientos",
)


@dataclass(frozen=True)
class EscenarioEx05:
    a_gestor_token: str
    a_socio_token: str
    a_estudio_token: str
    a_delineante_token: str
    a_operador_token: str
    b_gestor_token: str
    b_socio_token: str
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
            "full_name": email.split("@")[0],
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


@pytest.fixture
def escenario_ex05() -> EscenarioEx05:
    hashed = hash_password(CLAVE)
    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "EX5-A", "Asiento EX-05 A")
        _insertar_asiento(connection, ASIENTO_B, "EX5-B", "Asiento EX-05 B")
        _insertar_usuario(connection, GESTOR_A, EMAIL_GESTOR_A, "gestor", ASIENTO_A, hashed)
        _insertar_usuario(connection, SOCIO_A, EMAIL_SOCIO_A, "socio", ASIENTO_A, hashed)
        _insertar_usuario(connection, ESTUDIO_A, EMAIL_ESTUDIO_A, "estudio", ASIENTO_A, hashed)
        _insertar_usuario(
            connection, DELINEANTE_A, EMAIL_DELINEANTE_A, "delineante", ASIENTO_A, hashed
        )
        _insertar_usuario(connection, OPERADOR_A, EMAIL_OPERADOR_A, "operator", ASIENTO_A, hashed)
        _insertar_usuario(connection, GESTOR_B, EMAIL_GESTOR_B, "gestor", ASIENTO_B, hashed)
        _insertar_usuario(connection, SOCIO_B, EMAIL_SOCIO_B, "socio", ASIENTO_B, hashed)
        insertar_platform_admin(connection, PLATAFORMA, EMAIL_PLATAFORMA, "Plataforma", hashed)

    return EscenarioEx05(
        a_gestor_token=create_access_token(str(GESTOR_A)),
        a_socio_token=create_access_token(str(SOCIO_A)),
        a_estudio_token=create_access_token(str(ESTUDIO_A)),
        a_delineante_token=create_access_token(str(DELINEANTE_A)),
        a_operador_token=create_access_token(str(OPERADOR_A)),
        b_gestor_token=create_access_token(str(GESTOR_B)),
        b_socio_token=create_access_token(str(SOCIO_B)),
        plataforma_token=token_platform_admin(PLATAFORMA),
    )
