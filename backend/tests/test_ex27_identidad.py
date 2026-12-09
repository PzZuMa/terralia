"""EX-27 · identidad de plataforma separada de los usuarios de estudio.

Fija que ``platform_admins`` es una tabla independiente, que el login emite un
token con ámbito ``platform``, que los ámbitos no se cruzan, que no hay
conversión entre cuentas y que la unicidad de email/código se aplica en la
base.
"""

from __future__ import annotations

import uuid

import pytest
from oficina_soporte import conexion_rol
from plataforma_soporte import (
    ASIENTO_A,
    CLAVE,
    CODIGO_GESTOR_A,
    CODIGO_PLATAFORMA,
    EMAIL_GESTOR_A,
    EMAIL_PLATAFORMA,
    GESTOR_A,
    PLATAFORMA,
    auth,
)
from psycopg2 import errors
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.security import create_access_token, decode_token, verify_password
from app.database.base import SessionLocal, engine
from app.models.platform_admin import PlatformAdmin
from app.models.user import User
from scripts import seed_admin

RUTA = "/api/plataforma"


def test_platform_admins_es_una_tabla_independiente(client, escenario_plataforma):
    with SessionLocal() as db:
        assert db.get(PlatformAdmin, PLATAFORMA) is not None
        assert db.get(User, PLATAFORMA) is None
        assert db.scalar(text("SELECT count(*) FROM users WHERE asiento_id IS NULL")) == 0
        columnas = set(
            db.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'platform_admins'"
                )
            ).scalars()
        )
    assert "asiento_id" not in columnas
    assert "role" not in columnas


def test_terralia_app_no_puede_leer_platform_admins(client, escenario_plataforma):
    with pytest.raises(errors.InsufficientPrivilege):
        with conexion_rol("terralia_app") as cursor:
            cursor.execute("SELECT count(*) FROM platform_admins")


def test_login_de_plataforma_por_email_y_codigo(client, escenario_plataforma):
    por_email = client.post("/api/auth/login", json={"email": EMAIL_PLATAFORMA, "password": CLAVE})
    assert por_email.status_code == 200, por_email.text
    token_email = por_email.json()["access_token"]
    payload = decode_token(token_email, expected_type="access")
    assert payload is not None
    assert payload["scope"] == "platform"

    me_email = client.get("/api/auth/me", headers=auth(token_email))
    assert me_email.status_code == 200
    assert me_email.json()["role"] == "platform_admin"
    assert me_email.json()["asiento_id"] is None
    assert me_email.json()["email"] == EMAIL_PLATAFORMA

    por_codigo = client.post("/api/auth/login-codigo", json={"codigo": CODIGO_PLATAFORMA})
    assert por_codigo.status_code == 200, por_codigo.text
    payload_codigo = decode_token(por_codigo.json()["access_token"])
    assert payload_codigo is not None
    assert payload_codigo["scope"] == "platform"

    me_codigo = client.get("/api/auth/me", headers=auth(por_codigo.json()["access_token"]))
    assert me_codigo.status_code == 200
    assert me_codigo.json()["role"] == "platform_admin"


def test_scope_cruzado_da_403_y_scope_desconocido_401(client, escenario_plataforma):
    plataforma = auth(escenario_plataforma.plataforma_token)
    for ruta in ("/api/asientos/me", "/api/panel", "/api/oficina/clientes"):
        respuesta = client.get(ruta, headers=plataforma)
        assert respuesta.status_code == 403, (ruta, respuesta.text)

    estudio = auth(escenario_plataforma.a_gestor_token)
    for ruta in (f"{RUTA}/estado", f"{RUTA}/admins", f"{RUTA}/usuarios"):
        respuesta = client.get(ruta, headers=estudio)
        assert respuesta.status_code == 403, (ruta, respuesta.text)

    raro = create_access_token(str(PLATAFORMA), scope="otro")
    respuesta = client.get("/api/auth/me", headers=auth(raro))
    assert respuesta.status_code == 401


def test_email_unico_entre_plataforma_y_estudio(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)

    desde_plataforma = client.post(
        f"{RUTA}/admins",
        headers=headers,
        json={
            "email": EMAIL_GESTOR_A,
            "full_name": "Duplicado",
            "password": "clave-duplicada-123",
        },
    )
    assert desde_plataforma.status_code == 409
    assert desde_plataforma.json()["error"] == "USUARIO_YA_EXISTE"

    hacia_estudio = client.post(
        f"{RUTA}/usuarios",
        headers=headers,
        json={
            "email": EMAIL_PLATAFORMA,
            "full_name": "Duplicado",
            "password": "clave-duplicada-123",
            "role": "operator",
            "asiento_id": str(ASIENTO_A),
        },
    )
    assert hacia_estudio.status_code == 409
    assert hacia_estudio.json()["error"] == "USUARIO_YA_EXISTE"

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, email, codigo, hashed_password, "
                    "full_name, role, is_active, asiento_id, created_at, updated_at) "
                    "VALUES (CAST(:id AS uuid), :email, NULL, 'x', 'X', "
                    "'operator', true, CAST(:asiento AS uuid), now(), now())"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "email": EMAIL_PLATAFORMA,
                    "asiento": str(ASIENTO_A),
                },
            )


def test_codigos_de_plataforma_y_estudio_no_se_mezclan(client, escenario_plataforma):
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, email, codigo, hashed_password, "
                    "full_name, role, is_active, asiento_id, created_at, updated_at) "
                    "VALUES (CAST(:id AS uuid), :email, :codigo, 'x', 'X', "
                    "'operator', true, CAST(:asiento AS uuid), now(), now())"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "email": "codigo-cruzado-ex27@terralia.es",
                    "codigo": CODIGO_PLATAFORMA,
                    "asiento": str(ASIENTO_A),
                },
            )

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO platform_admins (id, email, codigo, "
                    "hashed_password, full_name, is_active, created_at, updated_at) "
                    "VALUES (CAST(:id AS uuid), :email, :codigo, 'x', 'X', "
                    "true, now(), now())"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "email": "codigo-cruzado-plat-ex27@terralia.es",
                    "codigo": CODIGO_GESTOR_A,
                },
            )

    headers = auth(escenario_plataforma.plataforma_token)
    reservado = client.post(
        f"{RUTA}/estudios",
        headers=headers,
        json={"codigo": "PLAT", "nombre": "Reservado"},
    )
    assert reservado.status_code == 422


def test_no_hay_conversion_entre_cuentas(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)

    asignar = client.post(
        f"{RUTA}/usuarios/{PLATAFORMA}/asiento",
        headers=headers,
        json={"asiento_id": str(ASIENTO_A)},
    )
    assert asignar.status_code == 409
    assert asignar.json()["error"] == "CUENTA_PLATAFORMA_NO_ASIGNABLE"

    promover = client.patch(
        f"{RUTA}/usuarios/{GESTOR_A}",
        headers=headers,
        json={"role": "platform_admin"},
    )
    assert promover.status_code == 422
    assert promover.json()["error"] == "ROL_INVALIDO"

    con_asiento = client.post(
        f"{RUTA}/admins",
        headers=headers,
        json={
            "email": "gestor-con-asiento-ex27@terralia.es",
            "full_name": "No válido",
            "password": "clave-no-valida-123",
            "asiento_id": str(ASIENTO_A),
        },
    )
    assert con_asiento.status_code == 422

    legacy = client.post(
        f"/api/asientos/{ASIENTO_A}/usuarios/{PLATAFORMA}",
        headers=headers,
    )
    assert legacy.status_code == 409
    assert legacy.json()["error"] == "CUENTA_PLATAFORMA_NO_ASIGNABLE"


def test_seed_admin_se_niega_a_convertir_un_usuario_de_estudio(
    client, escenario_plataforma, monkeypatch
):
    monkeypatch.setattr(settings, "ADMIN_EMAIL", EMAIL_GESTOR_A)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "clave-seed-nueva-123")
    monkeypatch.setattr(settings, "ADMIN_NAME", "Seed")

    assert seed_admin.main() == 1

    with SessionLocal() as db:
        usuario = db.get(User, GESTOR_A)
        assert usuario is not None
        assert usuario.role == "gestor"
        assert usuario.asiento_id == ASIENTO_A


def test_seed_admin_actualiza_la_cuenta_de_plataforma(client, escenario_plataforma, monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_EMAIL", EMAIL_PLATAFORMA)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "clave-seed-nueva-123")
    monkeypatch.setattr(settings, "ADMIN_NAME", "Seed Plataforma")

    assert seed_admin.main() == 0

    with SessionLocal() as db:
        admin = db.get(PlatformAdmin, PLATAFORMA)
        assert admin is not None
        assert admin.full_name == "Seed Plataforma"
        assert verify_password("clave-seed-nueva-123", admin.hashed_password)
        assert db.get(User, PLATAFORMA) is None


def test_plataforma_no_aparece_en_el_listado_de_usuarios_de_estudio(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    usuarios = client.get(f"{RUTA}/usuarios", headers=headers, params={"q": "plataforma-ex26"})
    assert usuarios.status_code == 200
    assert usuarios.json() == []

    admins = client.get(f"{RUTA}/admins", headers=headers)
    assert admins.status_code == 200
    assert [fila["id"] for fila in admins.json()] == [str(PLATAFORMA)]
