"""EX-26 · seguridad del backoffice de plataforma.

Fija la matriz 401/403, la separación plataforma/oficina, la ausencia de
secretos en respuestas y ledger, la auditoría con módulo ``plataforma``, la
protección del último admin y que la RLS de las rutas de asiento sigue
intacta.

La excepción de conexión de propietario en ``/api/plataforma`` está acotada a
``require_platform_admin``: un gestor, un rol de asiento o un usuario sin rol
de plataforma reciben 403 y no pueden leer ni mutar otros asientos.
"""

from __future__ import annotations

import json

import pytest
from oficina_soporte import conexion_rls
from plataforma_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    CLAVE,
    EMAIL_GESTOR_A,
    EMAIL_GESTOR_INACTIVO,
    GESTOR_A,
    PLATAFORMA,
    auth,
    filas_ledger,
)

RUTA = "/api/plataforma"

RUTAS_PLATAFORMA = (
    ("GET", f"{RUTA}/estado", None),
    ("GET", f"{RUTA}/estudios", None),
    (
        "POST",
        f"{RUTA}/estudios",
        {
            "codigo": "SEG-01",
            "nombre": "Estudio seguridad",
            "gestor": {
                "email": "seguridad-gestor@terralia.es",
                "full_name": "Gestor Seguridad",
                "password": "clave-seguridad-123",
            },
        },
    ),
    ("GET", f"{RUTA}/estudios/{ASIENTO_A}", None),
    ("GET", f"{RUTA}/estudios/{ASIENTO_A}/borrado", None),
    (
        "DELETE",
        f"{RUTA}/estudios/{ASIENTO_A}?confirmar=PLA-A",
        None,
    ),
    ("PATCH", f"{RUTA}/estudios/{ASIENTO_A}", {"nombre": "Intruso"}),
    ("GET", f"{RUTA}/estudios/{ASIENTO_A}/usuarios", None),
    (
        "POST",
        f"{RUTA}/estudios/{ASIENTO_A}/usuarios",
        {
            "email": "intruso-estudio@terralia.es",
            "full_name": "Intruso",
            "password": "clave-intruso-123",
            "role": "gestor",
        },
    ),
    ("GET", f"{RUTA}/usuarios", None),
    ("PATCH", f"{RUTA}/usuarios/{GESTOR_A}", {"full_name": "Intruso"}),
    (
        "POST",
        f"{RUTA}/usuarios/{GESTOR_A}/password",
        {"password": "clave-intruso-123"},
    ),
    ("POST", f"{RUTA}/usuarios/{GESTOR_A}/asiento", {"asiento_id": str(ASIENTO_B)}),
    ("DELETE", f"{RUTA}/usuarios/{GESTOR_A}", None),
    ("DELETE", f"{RUTA}/usuarios/{GESTOR_A}/definitivo", None),
    (
        "POST",
        f"{RUTA}/usuarios",
        {
            "email": "intruso-estudio-alta@terralia.es",
            "full_name": "Intruso",
            "password": "clave-intruso-123",
            "role": "operator",
            "asiento_id": str(ASIENTO_A),
        },
    ),
    ("GET", f"{RUTA}/admins", None),
    (
        "POST",
        f"{RUTA}/admins",
        {
            "email": "intruso-plataforma@terralia.es",
            "full_name": "Intruso",
            "password": "clave-intruso-123",
        },
    ),
    ("PATCH", f"{RUTA}/admins/{PLATAFORMA}", {"full_name": "Intruso"}),
    (
        "POST",
        f"{RUTA}/admins/{PLATAFORMA}/password",
        {"password": "clave-intruso-123"},
    ),
    ("DELETE", f"{RUTA}/admins/{PLATAFORMA}", None),
    ("DELETE", f"{RUTA}/admins/{PLATAFORMA}/definitivo", None),
)


def _peticion(client, metodo: str, ruta: str, payload, headers=None):
    return client.request(metodo, ruta, json=payload, headers=headers)


def _error(respuesta) -> str:
    return respuesta.json().get("error", "")


# ---------------------------------------------------------------------------
# 401 / 403
# ---------------------------------------------------------------------------


def test_sin_sesion_401_en_todas_las_rutas(client, escenario_plataforma):
    for metodo, ruta, payload in RUTAS_PLATAFORMA:
        respuesta = _peticion(client, metodo, ruta, payload)
        assert respuesta.status_code == 401, (metodo, ruta, respuesta.text)


@pytest.mark.parametrize(
    "atributo",
    (
        "a_gestor_token",
        "a_socio_token",
        "a_estudio_token",
        "a_tecnico_token",
        "a_delineante_token",
        "a_operador_token",
        "b_gestor_token",
    ),
)
def test_no_admin_de_plataforma_403_en_todas_las_rutas(client, escenario_plataforma, atributo):
    headers = auth(getattr(escenario_plataforma, atributo))
    for metodo, ruta, payload in RUTAS_PLATAFORMA:
        respuesta = _peticion(client, metodo, ruta, payload, headers)
        assert respuesta.status_code == 403, (atributo, metodo, ruta, respuesta.text)


def test_las_denegaciones_no_mutan_nada(client, escenario_plataforma):
    headers = auth(escenario_plataforma.a_gestor_token)
    antes = client.get(
        f"{RUTA}/usuarios", headers=auth(escenario_plataforma.plataforma_token)
    ).json()
    respuesta = client.post(
        f"{RUTA}/estudios",
        headers=headers,
        json={
            "codigo": "SEG-02",
            "nombre": "No debe existir",
            "gestor": {
                "email": "no-debe@terralia.es",
                "full_name": "No debe",
                "password": "clave-no-debe-123",
            },
        },
    )
    assert respuesta.status_code == 403
    despues = client.get(
        f"{RUTA}/usuarios", headers=auth(escenario_plataforma.plataforma_token)
    ).json()
    assert [item["id"] for item in antes] == [item["id"] for item in despues]


def test_plataforma_no_lee_datos_de_negocio_de_ningun_asiento(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    for ruta in (
        "/api/panel",
        "/api/estado",
        "/api/oficina/clientes",
        "/api/estudio-datos",
        "/api/economia",
    ):
        respuesta = client.get(ruta, headers=headers)
        assert respuesta.status_code == 403, (ruta, respuesta.text)


def test_un_gestor_no_puede_leer_otro_asiento(client, escenario_plataforma):
    headers = auth(escenario_plataforma.a_gestor_token)
    respuesta = client.get(
        f"{RUTA}/usuarios", headers=headers, params={"asiento_id": str(ASIENTO_B)}
    )
    assert respuesta.status_code == 403
    respuesta = client.get(f"{RUTA}/estudios/{ASIENTO_B}", headers=headers)
    assert respuesta.status_code == 403


# ---------------------------------------------------------------------------
# Secretos en respuestas y ledger
# ---------------------------------------------------------------------------


def _sin_secretos(texto: str, *secretos: str) -> None:
    for secreto in secretos:
        assert secreto not in texto
    assert "hashed_password" not in texto
    assert "$2b$" not in texto


def test_respuestas_nunca_devuelven_password_ni_hash(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    password = "clave-respuesta-123"
    creado = client.post(
        f"{RUTA}/estudios",
        headers=headers,
        json={
            "codigo": "SEG-SEC",
            "nombre": "Estudio secreto",
            "gestor": {
                "email": "secreto@terralia.es",
                "full_name": "Gestor Secreto",
                "password": password,
            },
        },
    )
    assert creado.status_code == 201
    _sin_secretos(creado.text, password)

    listado = client.get(f"{RUTA}/estudios", headers=headers)
    _sin_secretos(listado.text, password)
    usuarios = client.get(f"{RUTA}/usuarios", headers=headers)
    _sin_secretos(usuarios.text, password)

    gestor_id = client.get(
        f"{RUTA}/estudios/{creado.json()['id']}/usuarios", headers=headers
    ).json()[0]["id"]
    reset = client.post(
        f"{RUTA}/usuarios/{gestor_id}/password",
        headers=headers,
        json={"password": "otra-clave-segura-123"},
    )
    assert reset.status_code == 204
    assert reset.text == ""
    assert "otra-clave-segura-123" not in reset.text


def test_ledger_audita_plataforma_sin_secretos(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    password = "clave-ledger-123"
    creado = client.post(
        f"{RUTA}/estudios",
        headers=headers,
        json={
            "codigo": "SEG-LED",
            "nombre": "Estudio ledger",
            "gestor": {
                "email": "ledger@terralia.es",
                "full_name": "Gestor Ledger",
                "password": password,
            },
        },
    )
    assert creado.status_code == 201
    usuario_id = client.get(
        f"{RUTA}/estudios/{creado.json()['id']}/usuarios", headers=headers
    ).json()[0]["id"]

    assert (
        client.post(
            f"{RUTA}/usuarios/{usuario_id}/password",
            headers=headers,
            json={"password": "clave-ledger-nueva-123"},
        ).status_code
        == 204
    )
    assert (
        client.patch(
            f"{RUTA}/usuarios/{usuario_id}",
            headers=headers,
            json={"full_name": "Gestor Ledger 2"},
        ).status_code
        == 200
    )
    assert client.delete(f"{RUTA}/usuarios/{usuario_id}", headers=headers).status_code == 204

    eventos = [fila for fila in filas_ledger() if fila["modulo"] == "plataforma"]
    assert eventos
    assert all(fila["actor_id"] == PLATAFORMA for fila in eventos)
    assert all(fila["asiento_id"] is None for fila in eventos)
    assert all(set(fila["payload"]) <= {"duracion_ms"} for fila in eventos)

    serializado = json.dumps(eventos, default=str)
    _sin_secretos(
        serializado,
        password,
        "clave-ledger-nueva-123",
        "ledger@terralia.es",
    )
    assert "Gestor Ledger" not in serializado


def test_los_get_de_plataforma_no_se_auditan(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    antes = len(filas_ledger())
    for ruta in (
        f"{RUTA}/estado",
        f"{RUTA}/estudios",
        f"{RUTA}/estudios/{ASIENTO_A}",
        f"{RUTA}/estudios/{ASIENTO_A}/usuarios",
        f"{RUTA}/usuarios",
    ):
        assert client.get(ruta, headers=headers).status_code == 200, ruta
    assert len(filas_ledger()) == antes


def test_delete_no_exige_confirmacion_humana(client, escenario_plataforma):
    # El módulo ``plataforma`` tiene el gate de borrado desactivado; la baja
    # lógica no necesita ``X-Confirmar``.
    headers = auth(escenario_plataforma.plataforma_token)
    creado = client.post(
        f"{RUTA}/estudios/{ASIENTO_A}/usuarios",
        headers=headers,
        json={
            "email": "baja-sin-confirmar@terralia.es",
            "full_name": "Baja sin confirmar",
            "password": "clave-baja-123",
            "role": "operador",
        },
    )
    assert creado.status_code == 201
    respuesta = client.delete(f"{RUTA}/usuarios/{creado.json()['id']}", headers=headers)
    assert respuesta.status_code == 204


# ---------------------------------------------------------------------------
# RLS de las rutas de asiento
# ---------------------------------------------------------------------------


def test_rls_de_las_rutas_de_asiento_sigue_intacta(client, escenario_plataforma):
    headers_a = auth(escenario_plataforma.a_gestor_token)
    usuarios_a = client.get("/api/asientos/me/usuarios", headers=headers_a)
    assert usuarios_a.status_code == 200
    emails = {item["email"] for item in usuarios_a.json()}
    assert EMAIL_GESTOR_A in emails
    assert "gestor-b-ex26@terralia.es" not in emails

    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT email FROM users ORDER BY email")
        emails_sql = {fila[0] for fila in cursor.fetchall()}
    assert EMAIL_GESTOR_A in emails_sql
    assert "gestor-b-ex26@terralia.es" not in emails_sql

    # El admin de plataforma puede listar ambos asientos desde su API, pero no
    # puede entrar en la oficina de ninguno.
    headers_plataforma = auth(escenario_plataforma.plataforma_token)
    todos = client.get(f"{RUTA}/usuarios", headers=headers_plataforma)
    assert {item["asiento_codigo"] for item in todos.json()} >= {"PLA-A", "PLA-B"}
    assert client.get("/api/asientos/me/usuarios", headers=headers_plataforma).status_code == 403


# ---------------------------------------------------------------------------
# Estudio inactivo y último admin
# ---------------------------------------------------------------------------


def test_estudio_inactivo_no_permite_mutar(client, escenario_plataforma):
    login = client.post(
        "/api/auth/login",
        json={"email": EMAIL_GESTOR_INACTIVO, "password": CLAVE},
    )
    assert login.status_code == 200
    headers = auth(login.json()["access_token"])

    respuesta = client.post(
        "/api/oficina/clientes",
        headers=headers,
        json={"nombre": "Cliente que no debe existir"},
    )
    assert respuesta.status_code == 403
    assert _error(respuesta) == "ASIENTO_INACTIVO"

    headers_plataforma = auth(escenario_plataforma.plataforma_token)
    listado = client.get(f"{RUTA}/estudios/{ASIENTO_A}/usuarios", headers=headers_plataforma)
    assert listado.status_code == 200


def test_ultimo_admin_no_se_queda_sin_gestor_por_ninguna_via(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    intentos = (
        client.delete(f"{RUTA}/admins/{PLATAFORMA}", headers=headers),
        client.patch(f"{RUTA}/admins/{PLATAFORMA}", headers=headers, json={"is_active": False}),
        client.patch(
            f"{RUTA}/admins/{PLATAFORMA}",
            headers=headers,
            json={"full_name": "Admin Plataforma"},
        ),
        client.post(
            f"{RUTA}/usuarios/{PLATAFORMA}/asiento",
            headers=headers,
            json={"asiento_id": str(ASIENTO_A)},
        ),
    )
    assert intentos[0].status_code == 409
    assert intentos[1].status_code == 409
    # Cambiar el nombre no es una degradación: es un no-op válido.
    assert intentos[2].status_code == 200
    assert intentos[3].status_code == 409
    for respuesta in (intentos[0], intentos[1]):
        assert _error(respuesta) == "ULTIMO_ADMIN_PLATAFORMA"
    assert _error(intentos[3]) == "CUENTA_PLATAFORMA_NO_ASIGNABLE"


# ---------------------------------------------------------------------------
# Ids malformados
# ---------------------------------------------------------------------------


def test_ids_malformados_no_rompen_el_servidor(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    peticiones = (
        client.get(f"{RUTA}/estudios/no-es-uuid", headers=headers),
        client.patch(f"{RUTA}/estudios/no-es-uuid", headers=headers, json={"nombre": "X"}),
        client.get(f"{RUTA}/estudios/no-es-uuid/usuarios", headers=headers),
        client.patch(f"{RUTA}/usuarios/no-es-uuid", headers=headers, json={"full_name": "X"}),
        client.post(
            f"{RUTA}/usuarios/no-es-uuid/password",
            headers=headers,
            json={"password": "clave-malformada-123"},
        ),
        client.post(
            f"{RUTA}/usuarios/no-es-uuid/asiento",
            headers=headers,
            json={"asiento_id": str(ASIENTO_A)},
        ),
        client.delete(f"{RUTA}/usuarios/no-es-uuid", headers=headers),
        client.patch(f"{RUTA}/admins/no-es-uuid", headers=headers, json={"full_name": "X"}),
        client.post(
            f"{RUTA}/admins/no-es-uuid/password",
            headers=headers,
            json={"password": "clave-malformada-123"},
        ),
        client.delete(f"{RUTA}/admins/no-es-uuid", headers=headers),
        client.delete(f"{RUTA}/admins/no-es-uuid/definitivo", headers=headers),
    )
    assert all(respuesta.status_code == 404 for respuesta in peticiones)
    assert all(
        respuesta.json().get("error")
        in {"ESTUDIO_NO_EXISTE", "USUARIO_NO_EXISTE", "ADMIN_NO_EXISTE"}
        for respuesta in peticiones
    )
