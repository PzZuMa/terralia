"""EX-27 · el gestor del estudio gestiona a su equipo (roles no-gestor).

Fija el alta, edición, reset de contraseña, baja y reactivación dentro del
propio estudio, el rechazo de objetivos ``gestor``, el aislamiento entre
estudios y que la RLS sigue activa.
"""

from __future__ import annotations

import pytest
from oficina_soporte import conexion_rls
from plataforma_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    EMAIL_GESTOR_A,
    EMAIL_GESTOR_B,
    EMAIL_OPERADOR_A,
    EMAIL_SOCIO_A,
    GESTOR_A,
    auth,
)

BASE = "/api/asientos/me/usuarios"
CLAVE_NUEVA = "clave-equipo-ex27-123"


def _crear(
    client,
    token: str,
    email: str,
    role: str = "tecnico",
    nombre: str = "Nuevo Usuario",
):
    return client.post(
        BASE,
        headers=auth(token),
        json={
            "email": email,
            "full_name": nombre,
            "password": CLAVE_NUEVA,
            "role": role,
        },
    )


def test_gestor_lista_usuarios_y_marca_los_gestionables(client, escenario_plataforma):
    respuesta = client.get(BASE, headers=auth(escenario_plataforma.a_gestor_token))
    assert respuesta.status_code == 200, respuesta.text
    filas = {fila["email"]: fila for fila in respuesta.json()}
    assert EMAIL_GESTOR_A in filas
    assert EMAIL_SOCIO_A in filas
    assert filas[EMAIL_GESTOR_A]["es_gestionable"] is False
    assert filas[EMAIL_SOCIO_A]["es_gestionable"] is True
    assert filas[EMAIL_GESTOR_A]["codigo"]
    assert filas[EMAIL_SOCIO_A]["asiento_id"] == str(ASIENTO_A)
    assert EMAIL_GESTOR_B not in filas


@pytest.mark.parametrize(
    "atributo",
    (
        "a_socio_token",
        "a_estudio_token",
        "a_tecnico_token",
        "a_delineante_token",
        "a_operador_token",
    ),
)
def test_solo_el_gestor_del_estudio_lista_los_usuarios(client, escenario_plataforma, atributo):
    respuesta = client.get(BASE, headers=auth(getattr(escenario_plataforma, atributo)))
    assert respuesta.status_code == 403


def test_gestor_crea_un_rol_distinto_de_gestor(client, escenario_plataforma):
    creado = _crear(
        client,
        escenario_plataforma.a_gestor_token,
        "tecnico-ex27@terralia.es",
        role="tecnico",
        nombre="Técnico EX27",
    )
    assert creado.status_code == 201, creado.text
    datos = creado.json()
    assert datos["role"] == "tecnico"
    assert datos["asiento_id"] == str(ASIENTO_A)
    assert datos["es_gestionable"] is True
    assert datos["codigo"].startswith("TER-PLA-A-")

    login = client.post(
        "/api/auth/login",
        json={"email": "tecnico-ex27@terralia.es", "password": CLAVE_NUEVA},
    )
    assert login.status_code == 200, login.text
    me = client.get("/api/auth/me", headers=auth(login.json()["access_token"]))
    assert me.status_code == 200
    assert me.json()["role"] == "tecnico"
    assert me.json()["asiento_id"] == str(ASIENTO_A)


def test_gestor_no_crea_ni_gestiona_gestors(client, escenario_plataforma):
    headers = auth(escenario_plataforma.a_gestor_token)

    como_gestor = _crear(
        client,
        escenario_plataforma.a_gestor_token,
        "gestor-nuevo-ex27@terralia.es",
        role="gestor",
    )
    assert como_gestor.status_code == 403
    assert como_gestor.json()["error"] == "USUARIO_NO_GESTIONABLE"

    como_plataforma = _crear(
        client,
        escenario_plataforma.a_gestor_token,
        "plat-nuevo-ex27@terralia.es",
        role="platform_admin",
    )
    assert como_plataforma.status_code == 422
    assert como_plataforma.json()["error"] == "ROL_INVALIDO"

    patch = client.patch(f"{BASE}/{GESTOR_A}", headers=headers, json={"full_name": "Intruso"})
    assert patch.status_code == 403
    assert patch.json()["error"] == "USUARIO_NO_GESTIONABLE"

    password = client.post(
        f"{BASE}/{GESTOR_A}/password",
        headers=headers,
        json={"password": "clave-intruso-123"},
    )
    assert password.status_code == 403

    baja = client.delete(f"{BASE}/{GESTOR_A}", headers=headers)
    assert baja.status_code == 403


def test_gestor_edita_resetea_desactiva_y_reactiva(client, escenario_plataforma):
    headers = auth(escenario_plataforma.a_gestor_token)
    creado = _crear(
        client,
        escenario_plataforma.a_gestor_token,
        "operador-ex27@terralia.es",
        role="operator",
        nombre="Operador EX27",
    )
    assert creado.status_code == 201, creado.text
    usuario_id = creado.json()["id"]

    editado = client.patch(
        f"{BASE}/{usuario_id}",
        headers=headers,
        json={"full_name": "Operador Editado", "role": "delineante"},
    )
    assert editado.status_code == 200, editado.text
    assert editado.json()["full_name"] == "Operador Editado"
    assert editado.json()["role"] == "delineante"

    password = client.post(
        f"{BASE}/{usuario_id}/password",
        headers=headers,
        json={"password": "clave-reseteada-123"},
    )
    assert password.status_code == 204

    baja = client.delete(f"{BASE}/{usuario_id}", headers=headers)
    assert baja.status_code == 204
    login_baja = client.post(
        "/api/auth/login",
        json={"email": "operador-ex27@terralia.es", "password": "clave-reseteada-123"},
    )
    assert login_baja.status_code == 403

    reactivar = client.patch(f"{BASE}/{usuario_id}", headers=headers, json={"is_active": True})
    assert reactivar.status_code == 200
    login_alta = client.post(
        "/api/auth/login",
        json={"email": "operador-ex27@terralia.es", "password": "clave-reseteada-123"},
    )
    assert login_alta.status_code == 200


def test_gestor_no_alcanza_otro_estudio(client, escenario_plataforma):
    creado = _crear(
        client,
        escenario_plataforma.a_gestor_token,
        "aislado-ex27@terralia.es",
    )
    assert creado.status_code == 201, creado.text
    usuario_id = creado.json()["id"]
    headers_b = auth(escenario_plataforma.b_gestor_token)

    listado_b = client.get(BASE, headers=headers_b)
    assert listado_b.status_code == 200
    assert "aislado-ex27@terralia.es" not in {fila["email"] for fila in listado_b.json()}

    patch_b = client.patch(f"{BASE}/{usuario_id}", headers=headers_b, json={"full_name": "Intruso"})
    assert patch_b.status_code == 404

    password_b = client.post(
        f"{BASE}/{usuario_id}/password",
        headers=headers_b,
        json={"password": "clave-intruso-123"},
    )
    assert password_b.status_code == 404

    baja_b = client.delete(f"{BASE}/{usuario_id}", headers=headers_b)
    assert baja_b.status_code == 404


def test_email_duplicado_en_otro_estudio_da_409(client, escenario_plataforma):
    respuesta = _crear(
        client,
        escenario_plataforma.a_gestor_token,
        EMAIL_GESTOR_B,
    )
    assert respuesta.status_code == 409
    assert respuesta.json()["error"] == "USUARIO_YA_EXISTE"


def test_codigos_unicos_y_con_prefijo_del_estudio(client, escenario_plataforma):
    primero = _crear(client, escenario_plataforma.a_gestor_token, "codigo-1-ex27@terralia.es")
    segundo = _crear(client, escenario_plataforma.a_gestor_token, "codigo-2-ex27@terralia.es")
    assert primero.status_code == 201, primero.text
    assert segundo.status_code == 201, segundo.text
    codigo_1 = primero.json()["codigo"]
    codigo_2 = segundo.json()["codigo"]
    assert codigo_1.startswith("TER-PLA-A-")
    assert codigo_2.startswith("TER-PLA-A-")
    assert codigo_1 != codigo_2


def test_rls_sigue_activa_para_los_usuarios_del_estudio(client, escenario_plataforma):
    creado = _crear(
        client,
        escenario_plataforma.a_gestor_token,
        "rls-ex27@terralia.es",
    )
    assert creado.status_code == 201, creado.text

    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT email FROM users ORDER BY email")
        emails_a = {fila[0] for fila in cursor.fetchall()}
    with conexion_rls(ASIENTO_B) as cursor:
        cursor.execute("SELECT email FROM users ORDER BY email")
        emails_b = {fila[0] for fila in cursor.fetchall()}

    assert "rls-ex27@terralia.es" in emails_a
    assert "rls-ex27@terralia.es" not in emails_b


def test_listado_incluye_codigo_y_ultimo_acceso(client, escenario_plataforma):
    respuesta = client.get(BASE, headers=auth(escenario_plataforma.a_gestor_token))
    assert respuesta.status_code == 200
    filas = {fila["email"]: fila for fila in respuesta.json()}
    assert "codigo" in filas[EMAIL_OPERADOR_A]
    assert "last_login" in filas[EMAIL_OPERADOR_A]
    assert "created_at" in filas[EMAIL_OPERADOR_A]
