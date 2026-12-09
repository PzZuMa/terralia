"""Matriz de aislamiento entre asientos (especificación ejecutable de EX-01).

Se deriva de la matriz adversarial del sistema anterior, adaptada a la
arquitectura nueva: el aislamiento ya no se revalida en cada ruta, vive en
políticas RLS de PostgreSQL. Los tests cubren el mismo comportamiento por dos
capas:

* SQL: el rol de ejecución ``terralia_app`` no puede leer, insertar, mover ni
  borrar filas de otro asiento, aunque conozca sus identificadores.
* API: dos asientos no se ven, la mutación con identificador ajeno devuelve
  404, los ids maliciosos no rompen el servidor y el HTML almacenado viaja
  como dato JSON sin alterarse.

El escapado al pintar en el navegador se prueba en la puerta de UI; aquí se
verifica que el dato se guarda y se devuelve íntegro y tipado como JSON.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import quote

import psycopg2
import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from psycopg2 import errors
from sqlalchemy import func, select, text

from app.config import settings
from app.core.security import create_access_token, hash_password
from app.database.base import SessionLocal, engine
from app.database.rls import apply_tenant_context
from app.models.user import User

ASIENTO_A = uuid.UUID("11111111-1111-4111-8111-111111111111")
ASIENTO_B = uuid.UUID("22222222-2222-4222-8222-222222222222")

GESTOR_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
OPERADOR_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2")
HTML_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3")
GESTOR_B = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1")
OPERADOR_B = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2")
PLATAFORMA = uuid.UUID("cccccccc-cccc-4ccc-8ccc-ccccccccccc1")

EMAIL_GESTOR_A = "gestor-a@terralia.es"
EMAIL_OPERADOR_A = "operador-a@terralia.es"
EMAIL_HTML_A = "html-a@terralia.es"
EMAIL_GESTOR_B = "gestor-b@terralia.es"
EMAIL_OPERADOR_B = "operador-b@terralia.es"
EMAIL_PLATAFORMA = "plataforma@terralia.es"

NOMBRE_OPERADOR_B = "Operador B"
HTML_PAYLOAD = '<img src=x onerror="window.__xss=true"><b>negrita</b>'


@dataclass(frozen=True)
class Escenario:
    a_gestor_token: str
    a_operador_token: str
    a_html_token: str
    b_gestor_token: str
    b_operador_token: str
    plataforma_token: str


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _insert_asiento(connection, asiento_id: uuid.UUID, codigo: str, nombre: str) -> None:
    connection.execute(
        text(
            """
            INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
            VALUES (CAST(:id AS uuid), :codigo, :nombre, true, now(), now())
            """
        ),
        {"id": str(asiento_id), "codigo": codigo, "nombre": nombre},
    )


def _insert_usuario(
    connection,
    user_id: uuid.UUID,
    email: str,
    full_name: str,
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
            "full_name": full_name,
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


@pytest.fixture
def escenario() -> Escenario:
    hashed = hash_password("clave-de-prueba-123")
    with engine.begin() as connection:
        _insert_asiento(connection, ASIENTO_A, "AS-A", "Asiento A")
        _insert_asiento(connection, ASIENTO_B, "AS-B", "Asiento B")
        _insert_usuario(connection, GESTOR_A, EMAIL_GESTOR_A, "Gestor A", "gestor", ASIENTO_A, hashed)
        _insert_usuario(
            connection, OPERADOR_A, EMAIL_OPERADOR_A, "Operador A", "operator", ASIENTO_A, hashed
        )
        _insert_usuario(
            connection, HTML_A, EMAIL_HTML_A, HTML_PAYLOAD, "operator", ASIENTO_A, hashed
        )
        _insert_usuario(connection, GESTOR_B, EMAIL_GESTOR_B, "Gestor B", "gestor", ASIENTO_B, hashed)
        _insert_usuario(
            connection,
            OPERADOR_B,
            EMAIL_OPERADOR_B,
            NOMBRE_OPERADOR_B,
            "operator",
            ASIENTO_B,
            hashed,
        )
        insertar_platform_admin(connection, PLATAFORMA, EMAIL_PLATAFORMA, "Plataforma", hashed)

    return Escenario(
        a_gestor_token=create_access_token(str(GESTOR_A)),
        a_operador_token=create_access_token(str(OPERADOR_A)),
        a_html_token=create_access_token(str(HTML_A)),
        b_gestor_token=create_access_token(str(GESTOR_B)),
        b_operador_token=create_access_token(str(OPERADOR_B)),
        plataforma_token=token_platform_admin(PLATAFORMA),
    )


@contextmanager
def _role_connection(role: str):
    connection = psycopg2.connect(settings.effective_database_url)
    try:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute(f"SET LOCAL ROLE {role}")
                yield cursor
    finally:
        connection.close()


@contextmanager
def _rls_connection(asiento_id: uuid.UUID | None):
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


# ---------------------------------------------------------------------------
# Nivel SQL: la política vive en la base, no en el código de la ruta.
# ---------------------------------------------------------------------------


def test_rls_dos_asientos_no_se_ven_sql(escenario):
    with _rls_connection(ASIENTO_A) as cursor:
        cursor.execute("SELECT codigo FROM asientos ORDER BY codigo")
        assert [row[0] for row in cursor.fetchall()] == ["AS-A"]

        cursor.execute("SELECT email FROM users ORDER BY email")
        emails = {row[0] for row in cursor.fetchall()}
        assert emails == {EMAIL_GESTOR_A, EMAIL_OPERADOR_A, EMAIL_HTML_A}

        cursor.execute("SELECT count(*) FROM users WHERE id = CAST(%s AS uuid)", (str(OPERADOR_B),))
        assert cursor.fetchone()[0] == 0

    with _rls_connection(ASIENTO_B) as cursor:
        cursor.execute("SELECT codigo FROM asientos ORDER BY codigo")
        assert [row[0] for row in cursor.fetchall()] == ["AS-B"]

        cursor.execute("SELECT email FROM users ORDER BY email")
        emails = {row[0] for row in cursor.fetchall()}
        assert emails == {EMAIL_GESTOR_B, EMAIL_OPERADOR_B}


def test_rls_sin_contexto_de_asiento_no_devuelve_nada(escenario):
    with _rls_connection(None) as cursor:
        cursor.execute("SELECT count(*) FROM users")
        assert cursor.fetchone()[0] == 0

        cursor.execute("SELECT count(*) FROM asientos")
        assert cursor.fetchone()[0] == 0


def test_el_contexto_rls_sigue_activo_tras_un_commit(escenario):
    """Un commit intermedio no debe devolver la sesión al rol propietario."""
    db = SessionLocal()
    try:
        apply_tenant_context(db, ASIENTO_A)
        assert db.scalar(select(func.count()).select_from(User)) == 3

        db.commit()

        assert db.scalar(select(func.count()).select_from(User)) == 3
        ajenos = db.scalar(
            select(func.count()).select_from(User).where(User.email == EMAIL_OPERADOR_B)
        )
        assert ajenos == 0
    finally:
        db.close()


def test_rls_mutacion_ajena_denegada_sql(escenario):
    with _rls_connection(ASIENTO_A) as cursor:
        cursor.execute(
            "UPDATE users SET full_name = 'HACKED' WHERE id = CAST(%s AS uuid)",
            (str(OPERADOR_B),),
        )
        assert cursor.rowcount == 0

        cursor.execute("DELETE FROM users WHERE id = CAST(%s AS uuid)", (str(OPERADOR_B),))
        assert cursor.rowcount == 0

        # La mutación propia sí funciona: la RLS no bloquea todo.
        cursor.execute(
            "UPDATE users SET full_name = 'PROPIO' WHERE id = CAST(%s AS uuid)",
            (str(OPERADOR_A),),
        )
        assert cursor.rowcount == 1

    with _role_connection("terralia_user") as cursor:
        cursor.execute(
            "SELECT full_name FROM users WHERE id = CAST(%s AS uuid)", (str(OPERADOR_A),)
        )
        assert cursor.fetchone()[0] == "PROPIO"

        cursor.execute(
            "SELECT full_name FROM users WHERE id = CAST(%s AS uuid)", (str(OPERADOR_B),)
        )
        assert cursor.fetchone()[0] == NOMBRE_OPERADOR_B


def test_rls_no_permite_insertar_ni_mover_filas_a_otro_asiento(escenario):
    nuevo = uuid.uuid4()
    sentencia = """
        INSERT INTO users (
            id, email, hashed_password, full_name, role, is_active,
            asiento_id, created_at, updated_at
        )
        VALUES (
            CAST(%s AS uuid), %s, 'x', 'Intruso', 'operator', true,
            CAST(%s AS uuid), now(), now()
        )
    """

    with pytest.raises(errors.InsufficientPrivilege):
        with _rls_connection(ASIENTO_A) as cursor:
            cursor.execute(sentencia, (str(nuevo), "intruso@terralia.es", str(ASIENTO_B)))

    with pytest.raises(errors.InsufficientPrivilege):
        with _rls_connection(ASIENTO_A) as cursor:
            cursor.execute(
                "UPDATE users SET asiento_id = CAST(%s AS uuid) WHERE id = CAST(%s AS uuid)",
                (str(ASIENTO_B), str(OPERADOR_A)),
            )

    # Control positivo: insertar en el asiento propio sí se permite.
    with _rls_connection(ASIENTO_A) as cursor:
        cursor.execute(sentencia, (str(nuevo), "nuevo-a@terralia.es", str(ASIENTO_A)))
        assert cursor.rowcount == 1

    with _role_connection("terralia_user") as cursor:
        cursor.execute("SELECT count(*) FROM users WHERE id = CAST(%s AS uuid)", (str(nuevo),))
        assert cursor.fetchone()[0] == 1


def test_revocacion_de_update_y_delete_directos_sobre_asientos(escenario):
    with pytest.raises(errors.InsufficientPrivilege):
        with _rls_connection(ASIENTO_A) as cursor:
            cursor.execute(
                "UPDATE asientos SET nombre = 'HACKED' WHERE id = CAST(%s AS uuid)",
                (str(ASIENTO_A),),
            )

    with pytest.raises(errors.InsufficientPrivilege):
        with _rls_connection(ASIENTO_A) as cursor:
            cursor.execute("DELETE FROM asientos WHERE id = CAST(%s AS uuid)", (str(ASIENTO_A),))

    with _rls_connection(ASIENTO_A) as cursor:
        cursor.execute("SELECT nombre FROM asientos WHERE id = CAST(%s AS uuid)", (str(ASIENTO_A),))
        assert cursor.fetchone()[0] == "Asiento A"


def test_catalogo_rls_y_privilegios_del_rol_de_ejecucion(escenario):
    with _role_connection("terralia_user") as cursor:
        cursor.execute(
            """
            SELECT relname, relrowsecurity
            FROM pg_class
            WHERE relname IN ('users', 'asientos')
            """
        )
        estado = dict(cursor.fetchall())
        assert estado == {"users": True, "asientos": True}

        cursor.execute(
            """
            SELECT tablename, policyname, cmd, qual, with_check
            FROM pg_policies
            WHERE tablename IN ('users', 'asientos')
            """
        )
        politicas = cursor.fetchall()
        nombres = {fila[1] for fila in politicas}
        assert {
            "users_tenant_select",
            "users_tenant_insert",
            "users_tenant_update",
            "users_tenant_delete",
            "asientos_tenant_select",
        } <= nombres
        assert all(
            "current_setting" in (fila[3] or "") or "current_setting" in (fila[4] or "")
            for fila in politicas
        )

        cursor.execute(
            "SELECT rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname = 'terralia_app'"
        )
        assert cursor.fetchone() == (False, False, False)

        cursor.execute("SELECT pg_has_role('terralia_user', 'terralia_app', 'member')")
        assert cursor.fetchone()[0] is True

        cursor.execute(
            """
            SELECT
                has_table_privilege('terralia_app', 'asientos', 'SELECT'),
                has_table_privilege('terralia_app', 'asientos', 'INSERT'),
                has_table_privilege('terralia_app', 'asientos', 'UPDATE'),
                has_table_privilege('terralia_app', 'asientos', 'DELETE'),
                has_table_privilege('terralia_app', 'users', 'SELECT'),
                has_table_privilege('terralia_app', 'users', 'UPDATE'),
                has_table_privilege('terralia_app', 'users', 'DELETE')
            """
        )
        assert cursor.fetchone() == (True, False, False, False, True, True, True)


# ---------------------------------------------------------------------------
# Nivel API: autenticación, aislamiento, ids maliciosos y HTML almacenado.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/asientos/me", None),
        ("GET", "/api/asientos/me/usuarios", None),
        ("GET", f"/api/asientos/{ASIENTO_A}", None),
        ("GET", "/api/asientos", None),
        ("POST", "/api/asientos", {"codigo": "AS-X", "nombre": "Asiento X"}),
        ("DELETE", f"/api/asientos/me/usuarios/{OPERADOR_A}", None),
    ],
)
def test_matriz_de_autenticacion(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401, f"{method} {path} sin sesión → {response.status_code}"

    response = client.request(method, path, json=body, headers={"Authorization": "Bearer nada"})
    assert response.status_code == 401, f"{method} {path} con token basura → {response.status_code}"


def test_dos_asientos_no_se_ven_api(client, escenario):
    headers_a = auth(escenario.a_gestor_token)
    headers_b = auth(escenario.b_gestor_token)

    response = client.get("/api/asientos/me", headers=headers_a)
    assert response.status_code == 200
    assert response.json()["id"] == str(ASIENTO_A)
    assert response.json()["codigo"] == "AS-A"

    assert client.get(f"/api/asientos/{ASIENTO_A}", headers=headers_a).status_code == 200
    assert client.get(f"/api/asientos/{ASIENTO_B}", headers=headers_a).status_code == 404

    response = client.get("/api/asientos/me", headers=headers_b)
    assert response.status_code == 200
    assert response.json()["id"] == str(ASIENTO_B)

    assert client.get(f"/api/asientos/{ASIENTO_B}", headers=headers_b).status_code == 200
    assert client.get(f"/api/asientos/{ASIENTO_A}", headers=headers_b).status_code == 404

    usuarios_a = client.get("/api/asientos/me/usuarios", headers=headers_a).json()
    emails_a = {usuario["email"] for usuario in usuarios_a}
    assert emails_a == {EMAIL_GESTOR_A, EMAIL_OPERADOR_A, EMAIL_HTML_A}
    assert EMAIL_OPERADOR_B not in emails_a
    assert EMAIL_PLATAFORMA not in emails_a

    usuarios_b = client.get("/api/asientos/me/usuarios", headers=headers_b).json()
    emails_b = {usuario["email"] for usuario in usuarios_b}
    assert emails_b == {EMAIL_GESTOR_B, EMAIL_OPERADOR_B}


def test_mutacion_con_asiento_ajeno_denegada_api(client, escenario):
    response = client.delete(
        f"/api/asientos/me/usuarios/{OPERADOR_B}", headers=auth(escenario.a_gestor_token)
    )
    assert response.status_code == 404

    with _role_connection("terralia_user") as cursor:
        cursor.execute(
            "SELECT is_active FROM users WHERE id = CAST(%s AS uuid)", (str(OPERADOR_B),)
        )
        assert cursor.fetchone()[0] is True

    response = client.delete(
        f"/api/asientos/me/usuarios/{OPERADOR_A}", headers=auth(escenario.a_gestor_token)
    )
    assert response.status_code == 204

    with _role_connection("terralia_user") as cursor:
        cursor.execute(
            "SELECT is_active FROM users WHERE id = CAST(%s AS uuid)", (str(OPERADOR_A),)
        )
        assert cursor.fetchone()[0] is False


def test_solo_plataforma_crea_asientos_y_muta_usuarios(client, escenario):
    response = client.delete(
        f"/api/asientos/me/usuarios/{OPERADOR_A}", headers=auth(escenario.a_operador_token)
    )
    assert response.status_code == 403

    response = client.delete(
        f"/api/asientos/me/usuarios/{OPERADOR_A}", headers=auth(escenario.plataforma_token)
    )
    assert response.status_code == 403

    response = client.post(
        "/api/asientos",
        json={"codigo": "AS-C", "nombre": "Asiento C"},
        headers=auth(escenario.a_gestor_token),
    )
    assert response.status_code == 403

    response = client.post(
        "/api/asientos",
        json={"codigo": "AS-C", "nombre": "Asiento C"},
        headers=auth(escenario.plataforma_token),
    )
    assert response.status_code == 201
    assert response.json()["codigo"] == "AS-C"

    response = client.get("/api/asientos", headers=auth(escenario.plataforma_token))
    assert response.status_code == 200
    assert {"AS-A", "AS-B", "AS-C"} <= {asiento["codigo"] for asiento in response.json()}

    response = client.get("/api/asientos", headers=auth(escenario.a_gestor_token))
    assert response.status_code == 403


def test_creacion_de_asiento_valida_codigo_y_duplicados(client, escenario):
    headers = auth(escenario.plataforma_token)

    for codigo in ["ab", "a" * 25, "con espacio", "<script>", " a "]:
        response = client.post(
            "/api/asientos",
            json={"codigo": codigo, "nombre": "Asiento inválido"},
            headers=headers,
        )
        assert response.status_code == 422, f"código «{codigo}» → {response.status_code}"

    response = client.post(
        "/api/asientos",
        json={"codigo": "AS-A", "nombre": "Duplicado"},
        headers=headers,
    )
    assert response.status_code == 409


def test_admin_de_plataforma_asigna_usuario_a_un_asiento(client, escenario):
    response = client.post(
        f"/api/asientos/{ASIENTO_B}/usuarios/{OPERADOR_A}",
        headers=auth(escenario.plataforma_token),
    )
    assert response.status_code == 200
    assert response.json()["asiento_id"] == str(ASIENTO_B)

    with _role_connection("terralia_user") as cursor:
        cursor.execute(
            "SELECT asiento_id FROM users WHERE id = CAST(%s AS uuid)", (str(OPERADOR_A),)
        )
        assert str(cursor.fetchone()[0]) == str(ASIENTO_B)

    # El gestor de un asiento no puede asignar: solo el de plataforma.
    response = client.post(
        f"/api/asientos/{ASIENTO_A}/usuarios/{OPERADOR_B}",
        headers=auth(escenario.a_gestor_token),
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "malicious",
    [
        "../../etc/passwd",
        "..%2F..%2Fserver.js",
        "<script>alert(1)</script>",
        "a" * 300,
        "no-es-un-uuid",
        str(uuid.uuid4()),
    ],
)
def test_ids_maliciosos_no_rompen_el_servidor(client, escenario, malicious):
    encoded = quote(malicious, safe="")

    response = client.get(f"/api/asientos/{encoded}", headers=auth(escenario.a_gestor_token))
    assert response.status_code in (400, 404), f"GET id «{malicious[:16]}» → {response.status_code}"

    response = client.delete(
        f"/api/asientos/me/usuarios/{encoded}", headers=auth(escenario.a_gestor_token)
    )
    assert response.status_code in (400, 404), (
        f"DELETE id «{malicious[:16]}» → {response.status_code}"
    )

    assert client.get("/api/health").status_code == 200


def test_html_almacenado_se_devuelve_como_dato_sin_alterar(client, escenario):
    response = client.get("/api/asientos/me/usuarios", headers=auth(escenario.a_gestor_token))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")

    guardado = next(usuario for usuario in response.json() if usuario["id"] == str(HTML_A))
    assert guardado["full_name"] == HTML_PAYLOAD
    assert "&lt;" not in guardado["full_name"]

    response = client.get("/api/auth/me", headers=auth(escenario.a_html_token))
    assert response.status_code == 200
    assert response.json()["full_name"] == HTML_PAYLOAD
    assert response.json()["asiento_id"] == str(ASIENTO_A)
