"""Soporte compartido de los tests de EX-09.

Contiene el escenario multi-asiento y multi-rol (estudio, gestor, socio,
delineante, técnico, operator y usuario de plataforma), los códigos de los
formularios y helpers para sembrar respuestas y accesos directamente en las
tablas globales.

Igual que en EX-04…EX-08, el módulo no importa los modelos de la funcionalidad
que se está especificando: así los tests pueden ejecutarse en rojo (tablas y
rutas inexistentes) sin que un error de importación oculte el fallo real.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee1")
ASIENTO_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee2")

ESTUDIO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeaaa0")
GESTOR_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeaaa1")
SOCIO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeaaa3")
DELINEANTE_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeaaa4")
TECNICO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeaaa5")
OPERADOR_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeaaa2")
OPERADOR_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeebbb2")
PLATAFORMA = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeec1")

EMAILS = {
    ESTUDIO_A: "estudio-ex09@terralia.es",
    GESTOR_A: "gestor-ex09@terralia.es",
    SOCIO_A: "socio-ex09@terralia.es",
    DELINEANTE_A: "delineante-ex09@terralia.es",
    TECNICO_A: "tecnico-ex09@terralia.es",
    OPERADOR_A: "operator-ex09@terralia.es",
    OPERADOR_B: "operator-b-ex09@terralia.es",
}

ROLES = {
    ESTUDIO_A: "estudio",
    GESTOR_A: "gestor",
    SOCIO_A: "socio",
    DELINEANTE_A: "delineante",
    TECNICO_A: "tecnico",
    OPERADOR_A: "operator",
    OPERADOR_B: "operator",
}

CLAVE = "clave-de-prueba-ex09-123"

CODIGO_DIAG_A = "DIAG-AAAA-1111"
CODIGO_DIAG_B = "DIAG-BBBB-2222"
CODIGO_DIAG_ADMIN = "DIAG-ADMN-9999"
CODIGO_F2_A = "F2-AAAA-1111"
CODIGO_F2_B = "F2-BBBB-2222"

EMPRESA_A = "Estudio Alfa S.L."
EMPRESA_B = "Estudio Beta S.L."
EMPRESA_ADMIN = "administrador"

SECCIONES_DIAG = (
    "empresa",
    "equipo",
    "actividades",
    "clientes",
    "herramientas",
    "gestion",
    "contabilidad",
    "honorarios",
)
SECCIONES_F2 = (
    "estudio",
    "socios",
    "gastos",
    "clientes",
    "expedientes",
    "encargos",
    "precios",
    "actividad",
)


@dataclass(frozen=True)
class EscenarioEx09:
    estudio_token: str
    gestor_token: str
    socio_token: str
    delineante_token: str
    tecnico_token: str
    operador_token: str
    operador_b_token: str
    plataforma_token: str


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def headers_diag(token: str) -> dict[str, str]:
    return {"X-Diag-Session": token}


def headers_f2(token: str) -> dict[str, str]:
    return {"X-F2-Session": token}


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
    role: str,
    asiento_id: uuid.UUID | None,
    hashed_password: str,
) -> None:
    email = EMAILS[user_id]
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
def escenario_ex09() -> EscenarioEx09:
    hashed = hash_password(CLAVE)
    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "EX9-A", "Asiento EX-09 A")
        _insertar_asiento(connection, ASIENTO_B, "EX9-B", "Asiento EX-09 B")
        for user_id, asiento in (
            (ESTUDIO_A, ASIENTO_A),
            (GESTOR_A, ASIENTO_A),
            (SOCIO_A, ASIENTO_A),
            (DELINEANTE_A, ASIENTO_A),
            (TECNICO_A, ASIENTO_A),
            (OPERADOR_A, ASIENTO_A),
            (OPERADOR_B, ASIENTO_B),
        ):
            _insertar_usuario(connection, user_id, ROLES[user_id], asiento, hashed)
        insertar_platform_admin(
            connection,
            PLATAFORMA,
            "plataforma-ex09@terralia.es",
            "Plataforma",
            hashed,
        )

    tokens = {user_id: create_access_token(str(user_id)) for user_id in EMAILS}
    tokens[PLATAFORMA] = token_platform_admin(PLATAFORMA)
    return EscenarioEx09(
        estudio_token=tokens[ESTUDIO_A],
        gestor_token=tokens[GESTOR_A],
        socio_token=tokens[SOCIO_A],
        delineante_token=tokens[DELINEANTE_A],
        tecnico_token=tokens[TECNICO_A],
        operador_token=tokens[OPERADOR_A],
        operador_b_token=tokens[OPERADOR_B],
        plataforma_token=tokens[PLATAFORMA],
    )


# ---------------------------------------------------------------------------
# Códigos y respuestas (tablas globales)
# ---------------------------------------------------------------------------


def sembrar_codigos(
    *,
    diag: tuple[tuple[str, str, str], ...] = (
        (CODIGO_DIAG_A, EMPRESA_A, "empresa"),
        (CODIGO_DIAG_B, EMPRESA_B, "empresa"),
        (CODIGO_DIAG_ADMIN, EMPRESA_ADMIN, "admin"),
    ),
    f2: tuple[tuple[str, str, str], ...] = (
        (CODIGO_F2_A, EMPRESA_A, "empresa"),
        (CODIGO_F2_B, EMPRESA_B, "empresa"),
    ),
) -> None:
    with engine.begin() as connection:
        for tabla, filas in (
            ("diagnostico_codigos", diag),
            ("formulario2_codigos", f2),
        ):
            for codigo, empresa, rol in filas:
                connection.execute(
                    text(
                        f"""
                        INSERT INTO {tabla} (id, codigo, empresa, rol)
                        VALUES (gen_random_uuid(), :codigo, :empresa, :rol)
                        """
                    ),
                    {"codigo": codigo, "empresa": empresa, "rol": rol},
                )


def _json(valor) -> str:
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":"))


def sembrar_respuesta_diag(
    codigo: str,
    datos: dict,
    *,
    archivada: bool = False,
    ronda: int = 0,
    actualizado_en: str | None = None,
) -> uuid.UUID:
    identificador = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO diagnostico_respuestas (
                    id, codigo, datos, archivada, ronda, actualizado_en, creado_en
                )
                VALUES (
                    CAST(:id AS uuid), :codigo, CAST(:datos AS jsonb),
                    :archivada, :ronda,
                    COALESCE(CAST(:actualizado_en AS timestamptz), now()), now()
                )
                """
            ),
            {
                "id": str(identificador),
                "codigo": codigo,
                "datos": _json(datos),
                "archivada": archivada,
                "ronda": ronda,
                "actualizado_en": actualizado_en,
            },
        )
    return identificador


def sembrar_respuesta_f2(
    codigo: str,
    datos: dict,
    *,
    actualizado_en: str | None = None,
) -> uuid.UUID:
    identificador = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO formulario2_respuestas (
                    id, codigo, datos, actualizado_en, creado_en
                )
                VALUES (
                    CAST(:id AS uuid), :codigo, CAST(:datos AS jsonb),
                    COALESCE(CAST(:actualizado_en AS timestamptz), now()), now()
                )
                """
            ),
            {
                "id": str(identificador),
                "codigo": codigo,
                "datos": _json(datos),
                "actualizado_en": actualizado_en,
            },
        )
    return identificador


def ledger_crudo() -> list[dict]:
    """El ledger completo, con el payload serializado, para probar que no
    guarda cuerpos ni códigos."""
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT seq, evento, metodo, ruta, estado, asiento_id, "
                    "actor_id, modulo, payload::text AS payload "
                    "FROM auditoria_eventos ORDER BY seq"
                )
            ).mappings()
        ]


def filas_accesos(formulario: str | None = None) -> list[dict]:
    with engine.connect() as connection:
        consulta = "SELECT formulario, codigo, ok, empresa, t, origen FROM formulario_accesos"
        parametros: dict[str, str] = {}
        if formulario is not None:
            consulta += " WHERE formulario = :formulario"
            parametros["formulario"] = formulario
        consulta += " ORDER BY t, id"
        return [dict(fila) for fila in connection.execute(text(consulta), parametros).mappings()]
