"""Soporte compartido de los tests de importación EX-23.

Dos asientos sintéticos (el de la importación y otro para comprobar el
aislamiento), un cliente del otro asiento ya existente y un usuario del
asiento destino para resolver ``usuario`` del histórico de auditoría. Los
binarios de planos, FreeCAD y diario se redirigen a ``tmp_path``.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.core.security import hash_password
from app.database.base import engine

ASIENTO = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddee23")
CODIGO = "IMP-E23"
OTRO = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddee24")
CODIGO_OTRO = "OTRO-E23"
CLIENTE_AJENO = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeee23")
# El histórico sintético referencia el correo de la cuenta admin legacy; el
# usuario que lo resuelve usa un rol válido del modelo actual (EX-27).
ACTOR_ID = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa23")
ACTOR_EMAIL = "admin@terralia.es"


@pytest.fixture
def escenario_import_ex23(tmp_path, monkeypatch):
    planos = tmp_path / "planos"
    freecad = tmp_path / "freecad"
    diario = tmp_path / "diario"
    for directorio in (planos, freecad, diario):
        directorio.mkdir()
    monkeypatch.setenv("PLANOS_DIR", str(planos))
    monkeypatch.setenv("FREECAD_DIR", str(freecad))
    monkeypatch.setenv("DIARIO_ADJUNTOS_DIR", str(diario))

    with engine.begin() as connection:
        for asiento_id, codigo, nombre in (
            (ASIENTO, CODIGO, "Importación EX-23"),
            (OTRO, CODIGO_OTRO, "Otro asiento EX-23"),
        ):
            connection.execute(
                text(
                    "INSERT INTO asientos "
                    "(id, codigo, nombre, activo, created_at, updated_at) "
                    "VALUES (:id, :codigo, :nombre, true, now(), now())"
                ),
                {"id": asiento_id, "codigo": codigo, "nombre": nombre},
            )
        connection.execute(
            text(
                "INSERT INTO clientes (id, asiento_id, nombre, creado_en, actualizado_en) "
                "VALUES (:id, :asiento, 'Cliente del otro asiento', now(), now())"
            ),
            {"id": CLIENTE_AJENO, "asiento": OTRO},
        )
        connection.execute(
            text(
                "INSERT INTO users "
                "(id, email, hashed_password, full_name, role, is_active, "
                "asiento_id, created_at, updated_at) "
                "VALUES (:id, :email, :hash, 'Gestor Sintético', "
                "'gestor', true, :asiento, now(), now())"
            ),
            {
                "id": ACTOR_ID,
                "email": ACTOR_EMAIL,
                "hash": hash_password("clave-sintetica-ex23"),
                "asiento": ASIENTO,
            },
        )
    return {
        "planos": planos,
        "freecad": freecad,
        "diario": diario,
        "tmp": tmp_path,
    }


def contar(tabla: str, where: str = "", parametros: dict | None = None) -> int:
    with engine.connect() as connection:
        consulta = f"SELECT count(*) FROM {tabla}"
        if where:
            consulta += f" WHERE {where}"
        return connection.execute(text(consulta), parametros or {}).scalar_one()


def fila(tabla: str, where: str, parametros: dict) -> dict:
    with engine.connect() as connection:
        return dict(
            connection.execute(text(f"SELECT * FROM {tabla} WHERE {where}"), parametros)
            .mappings()
            .one()
        )


def filas(tabla: str, where: str = "", parametros: dict | None = None) -> list[dict]:
    with engine.connect() as connection:
        consulta = f"SELECT * FROM {tabla}"
        if where:
            consulta += f" WHERE {where}"
        return [
            dict(fila) for fila in connection.execute(text(consulta), parametros or {}).mappings()
        ]
