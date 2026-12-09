"""Soporte compartido de los tests de EX-04.

Contiene el escenario multi-asiento (usuarios y tokens), conexiones con el rol
de ejecución ``terralia_app`` y lectores del ledger. No importa modelos de la
funcionalidad que se está especificando: así los tests pueden ejecutarse en
rojo (tablas y rutas inexistentes) sin un error de importación que oculte el
fallo real.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg2
import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.config import settings
from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee1")
ASIENTO_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee2")

GESTOR_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeaaa1")
OPERADOR_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeaaa2")
GESTOR_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeebbb1")
OPERADOR_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeebbb2")
PLATAFORMA = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeec1")

EMAIL_GESTOR_A = "gestor-oficina@terralia.es"
EMAIL_OPERADOR_A = "operador-oficina@terralia.es"
EMAIL_GESTOR_B = "gestor-oficina-b@terralia.es"
EMAIL_OPERADOR_B = "operador-oficina-b@terralia.es"
EMAIL_PLATAFORMA = "plataforma-oficina@terralia.es"

CLAVE = "clave-de-prueba-123"
TABLAS_OFICINA = ("clientes", "expedientes", "encargos")


@dataclass(frozen=True)
class EscenarioOficina:
    a_gestor_token: str
    a_operador_token: str
    b_gestor_token: str
    b_operador_token: str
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
def escenario_oficina() -> EscenarioOficina:
    hashed = hash_password(CLAVE)
    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "OFI-A", "Asiento oficina A")
        _insertar_asiento(connection, ASIENTO_B, "OFI-B", "Asiento oficina B")
        _insertar_usuario(connection, GESTOR_A, EMAIL_GESTOR_A, "gestor", ASIENTO_A, hashed)
        _insertar_usuario(connection, OPERADOR_A, EMAIL_OPERADOR_A, "operator", ASIENTO_A, hashed)
        _insertar_usuario(connection, GESTOR_B, EMAIL_GESTOR_B, "gestor", ASIENTO_B, hashed)
        _insertar_usuario(connection, OPERADOR_B, EMAIL_OPERADOR_B, "operator", ASIENTO_B, hashed)
        insertar_platform_admin(connection, PLATAFORMA, EMAIL_PLATAFORMA, "Plataforma", hashed)

    return EscenarioOficina(
        a_gestor_token=create_access_token(str(GESTOR_A)),
        a_operador_token=create_access_token(str(OPERADOR_A)),
        b_gestor_token=create_access_token(str(GESTOR_B)),
        b_operador_token=create_access_token(str(OPERADOR_B)),
        plataforma_token=token_platform_admin(PLATAFORMA),
    )


@contextmanager
def conexion_rol(rol: str):
    connection = psycopg2.connect(settings.effective_database_url)
    try:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute(f"SET LOCAL ROLE {rol}")
                yield cursor
    finally:
        connection.close()


@contextmanager
def conexion_rls(asiento_id: uuid.UUID | None):
    connection = psycopg2.connect(settings.effective_database_url)
    try:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE terralia_app")
                if asiento_id is not None:
                    cursor.execute("SELECT set_config('app.asiento', %s, true)", (str(asiento_id),))
                yield cursor
    finally:
        connection.close()


def contar(tabla: str) -> int:
    """Cuenta con el rol propietario, sin RLS: comprueba lo que hay de verdad."""
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {tabla}")).scalar_one()


def filas_ledger() -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT seq, request_id, evento, metodo, ruta, estado, "
                    "asiento_id, actor_id, modulo "
                    "FROM auditoria_eventos ORDER BY seq"
                )
            ).mappings()
        ]
