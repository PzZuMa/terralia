"""EX-29 · Perfil autoservicio: datos personales y cambio de contraseña.

El perfil sirve a los dos tipos de identidad sin abrir un canal nuevo: usa el
token de la sesión, exige la contraseña actual para cambiarla y nunca devuelve
hashes ni contraseñas.
"""

from __future__ import annotations

from plataforma_soporte import (
    CLAVE,
    EMAIL_GESTOR_A,
    EMAIL_PLATAFORMA,
    GESTOR_A,
    PLATAFORMA,
    auth,
)
from sqlalchemy import select

from app.core.security import verify_password
from app.database.base import SessionLocal
from app.models.platform_admin import PlatformAdmin
from app.models.user import User


def _usuario(email: str) -> User | None:
    with SessionLocal() as db:
        return db.scalar(select(User).where(User.email == email))


def test_patch_me_actualiza_el_nombre_del_usuario_de_estudio(client, escenario_plataforma):
    headers = auth(escenario_plataforma.a_gestor_token)
    respuesta = client.patch(
        "/api/auth/me", headers=headers, json={"full_name": "  Gestor Renombrado  "}
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["full_name"] == "Gestor Renombrado"
    assert cuerpo["email"] == EMAIL_GESTOR_A
    assert "hashed_password" not in respuesta.text
    assert "password" not in respuesta.text

    with SessionLocal() as db:
        usuario = db.get(User, GESTOR_A)
        assert usuario is not None
        assert usuario.full_name == "Gestor Renombrado"

    releido = client.get("/api/auth/me", headers=headers).json()
    assert releido["full_name"] == "Gestor Renombrado"


def test_patch_me_actualiza_el_nombre_de_plataforma(client, escenario_plataforma):
    respuesta = client.patch(
        "/api/auth/me",
        headers=auth(escenario_plataforma.plataforma_token),
        json={"full_name": "Admin Renombrado"},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["role"] == "platform_admin"
    assert respuesta.json()["full_name"] == "Admin Renombrado"

    with SessionLocal() as db:
        admin = db.get(PlatformAdmin, PLATAFORMA)
        assert admin is not None
        assert admin.full_name == "Admin Renombrado"


def test_patch_me_rechaza_campos_desconocidos_y_nombre_vacio(client, escenario_plataforma):
    headers = auth(escenario_plataforma.a_gestor_token)
    assert (
        client.patch("/api/auth/me", headers=headers, json={"email": "x@y.es"}).status_code
        == 422
    )
    assert (
        client.patch("/api/auth/me", headers=headers, json={"full_name": "   "}).status_code
        == 422
    )


def test_cambio_de_password_exige_la_actual(client, escenario_plataforma):
    respuesta = client.post(
        "/api/auth/me/password",
        headers=auth(escenario_plataforma.a_gestor_token),
        json={
            "current_password": "no-es-la-clave",
            "new_password": "clave-nueva-perfil-123",
        },
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "PASSWORD_ACTUAL_INCORRECTA"

    with SessionLocal() as db:
        usuario = db.get(User, GESTOR_A)
        assert usuario is not None
        assert verify_password(CLAVE, usuario.hashed_password)


def test_cambio_de_password_valida_longitud_y_cambio_real(client, escenario_plataforma):
    headers = auth(escenario_plataforma.a_gestor_token)
    corta = client.post(
        "/api/auth/me/password",
        headers=headers,
        json={"current_password": CLAVE, "new_password": "corta"},
    )
    assert corta.status_code == 422

    igual = client.post(
        "/api/auth/me/password",
        headers=headers,
        json={"current_password": CLAVE, "new_password": CLAVE},
    )
    assert igual.status_code == 422
    assert igual.json()["error"] == "PASSWORD_SIN_CAMBIOS"

    nueva = "clave-nueva-perfil-123"
    cambio = client.post(
        "/api/auth/me/password",
        headers=headers,
        json={"current_password": CLAVE, "new_password": nueva},
    )
    assert cambio.status_code == 204, cambio.text
    assert cambio.content == b""

    with SessionLocal() as db:
        usuario = db.get(User, GESTOR_A)
        assert usuario is not None
        assert verify_password(nueva, usuario.hashed_password)
        assert not verify_password(CLAVE, usuario.hashed_password)

    # La sesión abierta sigue valiendo; no se devuelve ni se rota el token.
    assert client.get("/api/auth/me", headers=headers).status_code == 200


def test_plataforma_tambien_puede_cambiar_su_password(client, escenario_plataforma):
    nueva = "clave-plataforma-nueva-123"
    respuesta = client.post(
        "/api/auth/me/password",
        headers=auth(escenario_plataforma.plataforma_token),
        json={"current_password": CLAVE, "new_password": nueva},
    )
    assert respuesta.status_code == 204, respuesta.text

    with SessionLocal() as db:
        admin = db.get(PlatformAdmin, PLATAFORMA)
        assert admin is not None
        assert verify_password(nueva, admin.hashed_password)
        assert not verify_password(CLAVE, admin.hashed_password)


def test_perfil_exige_sesion(client, escenario_plataforma):
    assert client.patch("/api/auth/me", json={"full_name": "X"}).status_code == 401
    assert (
        client.post(
            "/api/auth/me/password",
            json={"current_password": "x", "new_password": "clave-nueva-perfil-123"},
        ).status_code
        == 401
    )


def test_el_email_del_perfil_es_solo_lectura(client, escenario_plataforma):
    headers = auth(escenario_plataforma.a_gestor_token)
    respuesta = client.patch(
        "/api/auth/me", headers=headers, json={"full_name": "Nombre", "email": "otro@x.es"}
    )
    assert respuesta.status_code == 422
    assert _usuario(EMAIL_GESTOR_A) is not None


def test_la_plataforma_conserva_su_email(client, escenario_plataforma):
    assert _usuario(EMAIL_PLATAFORMA) is None
    with SessionLocal() as db:
        admin = db.get(PlatformAdmin, PLATAFORMA)
        assert admin is not None
        assert admin.email == EMAIL_PLATAFORMA
