"""Especificación ejecutable de EX-02 · ledger de auditoría (GD5 fail-closed).

El comportamiento se re-deriva del sistema anterior y se prueba contra
PostgreSQL real, sin mocks:

* forma canónica: ``event_hash = sha256(prev_hash || JSON canónico)``, con
  ``GENESIS`` como cabeza de una cadena vacía. El test recalcula el hash con su
  propia implementación para fijar el contrato, no confía en el helper del
  servicio;
* append-only: ``terralia_app`` puede INSERTAR y no puede UPDATE/DELETE; un
  trigger frena también al propietario. La cadena no impide una manipulación
  con privilegios de DDL: la hace visible (``roto_en``);
* intent ANTES / result DESPUÉS para toda mutación ``/api/*`` no-GET, con
  ``request_id`` común y sin intent huérfano en el flujo normal;
* 401, 403, 404 y 500 también se registran;
* fail-closed real: sin INSERT en el ledger, la mutación responde 500
  ``AUDITORIA_NO_ESCRIBIBLE`` y no ocurre;
* concurrencia: 20 escrituras simultáneas no pierden eventos ni bifurcan la
  cadena.

Límite de confianza documentado: el propietario de la tabla puede volver a
concederse UPDATE/DELETE y desactivar el trigger (este test lo hace para
simular una manipulación). Un superusuario siempre puede reescribir el
almacenamiento; la cadena convierte esa reescritura en evidencia detectable.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC

import psycopg2
import pytest
from fastapi.testclient import TestClient
from identidad_soporte import insertar_platform_admin, token_platform_admin
from psycopg2 import errors
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.config import settings
from app.core import auditoria
from app.core.audit_middleware import AuditoriaMiddleware
from app.core.security import create_access_token, hash_password
from app.database.base import engine

GENESIS = "GENESIS"
TABLA = "auditoria_eventos"
TRIGGER = "trg_auditoria_append_only"

ASIENTO_A = uuid.UUID("11111111-1111-4111-8111-111111111111")
ASIENTO_B = uuid.UUID("22222222-2222-4222-8222-222222222222")
GESTOR_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
OPERADOR_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2")
PLATAFORMA = uuid.UUID("cccccccc-cccc-4ccc-8ccc-ccccccccccc1")

EMAIL_GESTOR_A = "gestor-a@terralia.es"
EMAIL_OPERADOR_A = "operador-a@terralia.es"
EMAIL_PLATAFORMA = "plataforma@terralia.es"
CLAVE = "clave-de-prueba-123"


@dataclass(frozen=True)
class Escenario:
    a_gestor_token: str
    a_operador_token: str
    plataforma_token: str


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@contextmanager
def _conexion(rol: str | None = None):
    connection = psycopg2.connect(settings.effective_database_url)
    try:
        with connection:
            with connection.cursor() as cursor:
                if rol:
                    cursor.execute(f"SET LOCAL ROLE {rol}")
                yield cursor
    finally:
        connection.close()


def _hex() -> str:
    return hashlib.sha256(uuid.uuid4().bytes).hexdigest()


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
    hashed = hash_password(CLAVE)
    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "AS-A", "Asiento A")
        _insertar_asiento(connection, ASIENTO_B, "AS-B", "Asiento B")
        _insertar_usuario(
            connection, GESTOR_A, EMAIL_GESTOR_A, "Gestor A", "gestor", ASIENTO_A, hashed
        )
        _insertar_usuario(
            connection, OPERADOR_A, EMAIL_OPERADOR_A, "Operador A", "operator", ASIENTO_A, hashed
        )
        insertar_platform_admin(connection, PLATAFORMA, EMAIL_PLATAFORMA, "Plataforma", hashed)

    return Escenario(
        a_gestor_token=create_access_token(str(GESTOR_A)),
        a_operador_token=create_access_token(str(OPERADOR_A)),
        plataforma_token=token_platform_admin(PLATAFORMA),
    )


# ---------------------------------------------------------------------------
# Contrato de la cadena: el test implementa la forma canónica por su cuenta.
# ---------------------------------------------------------------------------


def _ts_canonico(ts) -> str:
    """ISO-8601 UTC con milisegundos y sufijo Z (contrato del ledger)."""
    return ts.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _campos_canonicos(fila: dict) -> dict:
    """Campos que entran en el hash, en su forma canónica documentada.

    ``seq`` queda fuera a propósito: es orden de almacenamiento, no contenido
    del evento. ``prev_hash`` y ``event_hash`` también quedan fuera porque son
    la entrada y la salida del cálculo.
    """
    return {
        "ts": _ts_canonico(fila["ts"]),
        "request_id": str(fila["request_id"]),
        "evento": fila["evento"],
        "metodo": fila["metodo"],
        "ruta": fila["ruta"],
        "estado": fila["estado"],
        "asiento_id": str(fila["asiento_id"]) if fila["asiento_id"] else None,
        "actor_id": str(fila["actor_id"]) if fila["actor_id"] else None,
        "modulo": fila["modulo"],
        "payload": fila["payload"],
    }


def _json_canonico(campos: dict) -> str:
    return json.dumps(
        campos,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _hash_esperado(prev_hash: str, campos: dict) -> str:
    return hashlib.sha256((prev_hash + _json_canonico(campos)).encode("utf-8")).hexdigest()


def _eventos() -> list[dict]:
    with engine.connect() as connection:
        filas = connection.execute(
            text(
                f"""
                SELECT seq, ts, request_id, evento, metodo, ruta, estado,
                       asiento_id, actor_id, modulo, payload, prev_hash, event_hash
                FROM {TABLA}
                ORDER BY seq
                """
            )
        ).mappings()
        return [dict(fila) for fila in filas]


def _insertar_evento_crudo(prev_hash: str, event_hash: str) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                f"""
                INSERT INTO {TABLA} (
                    request_id, evento, metodo, ruta, prev_hash, event_hash
                )
                VALUES (
                    CAST(:request_id AS uuid), 'intent', 'POST', '/api/crudo',
                    :prev_hash, :event_hash
                )
                """
            ),
            {
                "request_id": str(uuid.uuid4()),
                "prev_hash": prev_hash,
                "event_hash": event_hash,
            },
        )


# ---------------------------------------------------------------------------
# Cadena y verificación.
# ---------------------------------------------------------------------------


def test_cadena_vacia_es_valida():
    assert auditoria.verificar_cadena() == {"ok": True, "eventos": 0}
    assert auditoria.total_eventos() == 0


def test_primer_evento_usa_genesis_y_hash_canonico():
    request_id = uuid.uuid4()
    event_hash = auditoria.append_evento(
        evento="intent",
        request_id=request_id,
        metodo="POST",
        ruta="/api/prueba",
        asiento_id=ASIENTO_A,
        actor_id=GESTOR_A,
        modulo="prueba",
    )

    filas = _eventos()
    assert len(filas) == 1
    fila = filas[0]
    assert fila["prev_hash"] == GENESIS
    assert fila["event_hash"] == event_hash
    assert len(fila["event_hash"]) == 64
    assert fila["event_hash"] == _hash_esperado(GENESIS, _campos_canonicos(fila))


def test_cadena_de_varios_eventos_verifica_todos():
    for indice in range(5):
        auditoria.append_evento(
            evento="intent",
            request_id=uuid.uuid4(),
            metodo="POST",
            ruta=f"/api/prueba/{indice}",
            estado=None,
            modulo="prueba",
            payload={"indice": indice},
        )

    filas = _eventos()
    prev = GENESIS
    for fila in filas:
        assert fila["prev_hash"] == prev
        assert fila["event_hash"] == _hash_esperado(prev, _campos_canonicos(fila))
        prev = fila["event_hash"]

    assert auditoria.verificar_cadena() == {"ok": True, "eventos": 5}
    assert auditoria.total_eventos() == 5


def test_alteracion_de_un_evento_rompe_la_cadena_en_su_posicion():
    for indice in range(4):
        auditoria.append_evento(
            evento="intent",
            request_id=uuid.uuid4(),
            metodo="POST",
            ruta=f"/api/prueba/{indice}",
        )

    # Simulación de una manipulación con privilegios de propietario: se vuelve
    # a conceder UPDATE y se desactiva el trigger, que es exactamente el límite
    # de confianza documentado. La cadena debe delatarlo.
    with engine.begin() as connection:
        connection.execute(text(f"GRANT UPDATE ON {TABLA} TO terralia_user"))
        connection.execute(text(f"ALTER TABLE {TABLA} DISABLE TRIGGER {TRIGGER}"))
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    f"UPDATE {TABLA} SET payload = payload || '{{\"alterado\": true}}'::jsonb "
                    "WHERE seq = 2"
                )
            )
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {TABLA} ENABLE TRIGGER {TRIGGER}"))
            connection.execute(text(f"REVOKE UPDATE ON {TABLA} FROM terralia_user"))

    assert auditoria.verificar_cadena() == {"ok": False, "roto_en": 2}


def test_restricciones_unicas_impiden_bifurcar_la_cadena():
    _insertar_evento_crudo(GENESIS, _hex())

    with pytest.raises(IntegrityError) as genesis_duplicado:
        _insertar_evento_crudo(GENESIS, _hex())
    assert genesis_duplicado.value.orig.pgcode == "23505"

    evento_repetido = _hex()
    _insertar_evento_crudo(_hex(), evento_repetido)
    with pytest.raises(IntegrityError) as hash_duplicado:
        _insertar_evento_crudo(_hex(), evento_repetido)
    assert hash_duplicado.value.orig.pgcode == "23505"


# ---------------------------------------------------------------------------
# Append-only: privilegios y trigger.
# ---------------------------------------------------------------------------


def test_rol_de_ejecucion_solo_puede_insertar(escenario):
    auditoria.append_evento(
        evento="intent",
        request_id=uuid.uuid4(),
        metodo="POST",
        ruta="/api/prueba",
    )

    with pytest.raises(errors.InsufficientPrivilege):
        with _conexion("terralia_app") as cursor:
            cursor.execute(f"UPDATE {TABLA} SET ruta = '/hackeado'")

    with pytest.raises(errors.InsufficientPrivilege):
        with _conexion("terralia_app") as cursor:
            cursor.execute(f"DELETE FROM {TABLA}")

    with pytest.raises(errors.InsufficientPrivilege):
        with _conexion("terralia_app") as cursor:
            cursor.execute(f"TRUNCATE {TABLA}")

    assert len(_eventos()) == 1


def test_catalogo_append_only_y_ledger_global(escenario):
    with _conexion("terralia_user") as cursor:
        cursor.execute(
            """
            SELECT
                has_table_privilege('terralia_app', 'auditoria_eventos', 'SELECT'),
                has_table_privilege('terralia_app', 'auditoria_eventos', 'INSERT'),
                has_table_privilege('terralia_app', 'auditoria_eventos', 'UPDATE'),
                has_table_privilege('terralia_app', 'auditoria_eventos', 'DELETE'),
                has_table_privilege('terralia_app', 'auditoria_eventos', 'TRUNCATE')
            """
        )
        assert cursor.fetchone() == (True, True, False, False, False)

        # En producción el propietario tampoco conserva UPDATE/DELETE. Si es
        # superusuario (CI levanta así el usuario de la base), PostgreSQL le
        # concede todo siempre: el trigger sigue frenándolo y está probado
        # aparte. Este es el límite de confianza documentado.
        cursor.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
        if not cursor.fetchone()[0]:
            cursor.execute(
                """
                SELECT
                    has_table_privilege('terralia_user', 'auditoria_eventos', 'UPDATE'),
                    has_table_privilege('terralia_user', 'auditoria_eventos', 'DELETE')
                """
            )
            assert cursor.fetchone() == (False, False)

        cursor.execute("SELECT relrowsecurity FROM pg_class WHERE relname = 'auditoria_eventos'")
        assert cursor.fetchone()[0] is False  # ledger global: sin RLS por asiento

        cursor.execute("SELECT count(*) FROM pg_policies WHERE tablename = 'auditoria_eventos'")
        assert cursor.fetchone()[0] == 0

        cursor.execute(
            """
            SELECT indexdef FROM pg_indexes
            WHERE tablename = 'auditoria_eventos'
            """
        )
        indices = " ".join(fila[0] for fila in cursor.fetchall())
        assert "UNIQUE" in indices.upper()
        assert "prev_hash" in indices
        assert "event_hash" in indices


def test_trigger_append_only_frena_tambien_al_propietario(escenario):
    auditoria.append_evento(
        evento="intent",
        request_id=uuid.uuid4(),
        metodo="POST",
        ruta="/api/prueba",
    )

    with engine.begin() as connection:
        connection.execute(text(f"GRANT UPDATE, DELETE ON {TABLA} TO terralia_user"))
    try:
        for sentencia in (
            f"UPDATE {TABLA} SET ruta = '/hackeado'",
            f"DELETE FROM {TABLA}",
            f"TRUNCATE {TABLA}",
        ):
            with pytest.raises(DBAPIError) as bloqueado:
                with engine.begin() as connection:
                    connection.execute(text(sentencia))
            assert "append-only" in str(bloqueado.value)
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"REVOKE UPDATE, DELETE ON {TABLA} FROM terralia_user"))

    assert len(_eventos()) == 1


# ---------------------------------------------------------------------------
# Middleware: intent ANTES / result DESPUÉS.
# ---------------------------------------------------------------------------


def test_mutacion_genera_intent_y_result_emparejados(client, escenario):
    response = client.post(
        "/api/asientos",
        json={"codigo": "AS-N", "nombre": "Asiento nuevo"},
        headers=auth(escenario.plataforma_token),
    )
    assert response.status_code == 201

    request_id = response.headers["x-request-id"]
    filas = _eventos()
    assert [fila["evento"] for fila in filas] == ["intent", "result"]

    intent, result = filas
    assert str(intent["request_id"]) == str(result["request_id"]) == request_id
    assert intent["estado"] is None
    assert result["estado"] == 201
    assert intent["metodo"] == result["metodo"] == "POST"
    assert intent["ruta"] == result["ruta"] == "/api/asientos"
    assert intent["modulo"] == "plataforma"
    assert intent["actor_id"] == result["actor_id"] == PLATAFORMA
    assert intent["asiento_id"] is None  # admin de plataforma: sin asiento
    assert auditoria.verificar_cadena() == {"ok": True, "eventos": 2}

    intents = {str(fila["request_id"]) for fila in filas if fila["evento"] == "intent"}
    results = {str(fila["request_id"]) for fila in filas if fila["evento"] == "result"}
    assert intents == results, "hay un intent sin su result"


def test_login_incorrecto_tambien_se_registra(client, escenario):
    response = client.post(
        "/api/auth/login",
        json={"email": EMAIL_GESTOR_A, "password": "incorrecta"},
    )
    assert response.status_code == 401

    filas = _eventos()
    assert [fila["evento"] for fila in filas] == ["intent", "result"]
    assert str(filas[0]["request_id"]) == response.headers["x-request-id"]
    assert filas[0]["ruta"] == filas[1]["ruta"] == "/api/auth/login"
    assert filas[0]["modulo"] == "plataforma"
    assert filas[0]["estado"] is None
    assert filas[1]["estado"] == 401
    assert filas[0]["actor_id"] is None
    assert filas[0]["asiento_id"] is None


def test_404_y_403_tambien_se_registran(client, escenario):
    inexistente = uuid.uuid4()
    response = client.delete(
        f"/api/asientos/me/usuarios/{inexistente}",
        headers=auth(escenario.a_gestor_token),
    )
    assert response.status_code == 404

    response = client.delete(
        f"/api/asientos/me/usuarios/{OPERADOR_A}",
        headers=auth(escenario.a_operador_token),
    )
    assert response.status_code == 403

    filas = _eventos()
    assert len(filas) == 4
    resultados = [fila for fila in filas if fila["evento"] == "result"]
    assert [fila["estado"] for fila in resultados] == [404, 403]
    assert all(fila["actor_id"] == GESTOR_A for fila in filas[:2])
    assert all(fila["asiento_id"] == ASIENTO_A for fila in filas[:2])
    assert all(fila["actor_id"] == OPERADOR_A for fila in filas[2:])
    assert all(fila["asiento_id"] == ASIENTO_A for fila in filas[2:])

    # El 404 no desactivó a nadie: la ruta denegó sin efectos.
    with _conexion("terralia_user") as cursor:
        cursor.execute(
            "SELECT is_active FROM users WHERE id = CAST(%s AS uuid)", (str(OPERADOR_A),)
        )
        assert cursor.fetchone()[0] is True


def test_asiento_sale_del_token_verificado_no_de_la_query(client, escenario):
    response = client.delete(
        f"/api/asientos/me/usuarios/{OPERADOR_A}?asiento={ASIENTO_B}",
        headers=auth(escenario.a_gestor_token),
    )
    assert response.status_code == 204

    filas = _eventos()
    assert {fila["asiento_id"] for fila in filas} == {ASIENTO_A}
    assert {fila["actor_id"] for fila in filas} == {GESTOR_A}

    # Sin sesión válida el asiento es nulo aunque la query intente imponerlo.
    response = client.post(
        f"/api/auth/login?asiento={ASIENTO_B}",
        json={"email": EMAIL_GESTOR_A, "password": "incorrecta"},
    )
    assert response.status_code == 401
    ultimo = _eventos()[-1]
    assert ultimo["asiento_id"] is None


def test_get_no_se_audita(client, escenario):
    headers = auth(escenario.a_gestor_token)
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/asientos/me", headers=headers).status_code == 200
    assert client.get("/api/asientos/me/usuarios", headers=headers).status_code == 200

    assert _eventos() == []
    assert auditoria.total_eventos() == 0


def test_no_se_registran_cuerpos_ni_cabeceras_sensibles(client, escenario):
    secreto = "SUPER-SECRETO-123"
    token_falso = "TOKEN-SECRETO-999"

    response = client.post(
        f"/api/auth/login?password={secreto}",
        json={"email": EMAIL_GESTOR_A, "password": secreto},
        headers={"Authorization": f"Bearer {token_falso}"},
    )
    assert response.status_code == 401

    filas = _eventos()
    assert len(filas) == 2
    serializado = str(filas)
    assert secreto not in serializado
    assert token_falso not in serializado
    assert all("?" not in fila["ruta"] for fila in filas)


# ---------------------------------------------------------------------------
# Fail-closed y errores del ledger.
# ---------------------------------------------------------------------------


def test_sin_insert_la_mutacion_no_ocurre_y_responde_500(client, escenario):
    with engine.begin() as connection:
        connection.execute(text(f"REVOKE INSERT ON {TABLA} FROM terralia_app"))
    try:
        response = client.delete(
            f"/api/asientos/me/usuarios/{OPERADOR_A}",
            headers=auth(escenario.a_gestor_token),
        )
        assert response.status_code == 500
        assert response.json()["error"] == "AUDITORIA_NO_ESCRIBIBLE"
        assert response.headers["x-request-id"]

        # Fail-closed de verdad: el borrado lógico no llegó a ejecutarse.
        with _conexion("terralia_user") as cursor:
            cursor.execute(
                "SELECT is_active FROM users WHERE id = CAST(%s AS uuid)",
                (str(OPERADOR_A),),
            )
            assert cursor.fetchone()[0] is True
        assert _eventos() == []
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"GRANT INSERT ON {TABLA} TO terralia_app"))

    # El ledger vuelve a admitir escrituras tras restaurar el privilegio.
    auditoria.append_evento(
        evento="intent",
        request_id=uuid.uuid4(),
        metodo="POST",
        ruta="/api/prueba",
    )
    assert auditoria.total_eventos() == 1


def test_fallo_al_escribir_el_result_no_cambia_la_respuesta(escenario, caplog):
    async def mutar(_request):
        with engine.begin() as connection:
            connection.execute(text(f"REVOKE INSERT ON {TABLA} FROM terralia_app"))
        return JSONResponse({"ok": True})

    app = Starlette(routes=[Route("/api/prueba", mutar, methods=["POST"])])
    app.add_middleware(AuditoriaMiddleware)

    try:
        with TestClient(app) as app_client:
            response = app_client.post("/api/prueba")
        assert response.status_code == 200
        assert response.json() == {"ok": True}
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"GRANT INSERT ON {TABLA} TO terralia_app"))

    filas = _eventos()
    assert [fila["evento"] for fila in filas] == ["intent"]
    assert str(filas[0]["request_id"]) == response.headers["x-request-id"]
    assert "result" in caplog.text.lower()


def test_un_500_de_la_ruta_se_registra_como_result():
    async def fallar(_request):
        raise RuntimeError("fallo deliberado")

    app = Starlette(routes=[Route("/api/prueba", fallar, methods=["POST"])])
    app.add_middleware(AuditoriaMiddleware)

    with TestClient(app, raise_server_exceptions=False) as app_client:
        response = app_client.post("/api/prueba")
    assert response.status_code == 500

    filas = _eventos()
    assert [fila["evento"] for fila in filas] == ["intent", "result"]
    assert filas[0]["estado"] is None
    assert filas[1]["estado"] == 500
    assert str(filas[0]["request_id"]) == str(filas[1]["request_id"])


# ---------------------------------------------------------------------------
# Resumen /api/audit: número de eventos y estado de la cadena, nunca filas.
# ---------------------------------------------------------------------------


def test_resumen_de_auditoria_solo_para_sesion_valida(client, escenario):
    assert client.get("/api/audit").status_code == 401
    assert _eventos() == [], "un GET no debe auditarse"

    for indice in range(3):
        auditoria.append_evento(
            evento="intent",
            request_id=uuid.uuid4(),
            metodo="POST",
            ruta=f"/api/prueba/{indice}",
            asiento_id=ASIENTO_A,
            actor_id=GESTOR_A,
        )

    response = client.get("/api/audit", headers=auth(escenario.a_gestor_token))
    assert response.status_code == 200
    cuerpo = response.json()
    assert set(cuerpo) == {"ok", "auditoria"}
    assert set(cuerpo["auditoria"]) == {"eventos", "cadena"}
    assert cuerpo["auditoria"]["eventos"] == 3
    assert cuerpo["auditoria"]["cadena"] == {"ok": True, "eventos": 3}

    texto = response.text
    for crudo in ("event_hash", "prev_hash", "payload", "ruta", str(ASIENTO_A), EMAIL_GESTOR_A):
        assert crudo not in texto


def test_resumen_refleja_una_cadena_rota(client, escenario):
    for indice in range(2):
        auditoria.append_evento(
            evento="intent",
            request_id=uuid.uuid4(),
            metodo="POST",
            ruta=f"/api/prueba/{indice}",
        )

    with engine.begin() as connection:
        connection.execute(text(f"GRANT UPDATE ON {TABLA} TO terralia_user"))
        connection.execute(text(f"ALTER TABLE {TABLA} DISABLE TRIGGER {TRIGGER}"))
    try:
        with engine.begin() as connection:
            connection.execute(text(f"UPDATE {TABLA} SET ruta = '/alterada' WHERE seq = 1"))
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {TABLA} ENABLE TRIGGER {TRIGGER}"))
            connection.execute(text(f"REVOKE UPDATE ON {TABLA} FROM terralia_user"))

    response = client.get("/api/audit", headers=auth(escenario.a_gestor_token))
    assert response.status_code == 200
    assert response.json()["auditoria"]["cadena"] == {"ok": False, "roto_en": 1}


# ---------------------------------------------------------------------------
# Concurrencia real: 20 escrituras simultáneas.
# ---------------------------------------------------------------------------


def test_appends_concurrentes_serializan_la_cabeza():
    def escribir(indice: int) -> str:
        return auditoria.append_evento(
            evento="intent",
            request_id=uuid.uuid4(),
            metodo="POST",
            ruta=f"/api/concurrente/{indice}",
        )

    with ThreadPoolExecutor(max_workers=20) as pool:
        hashes = list(pool.map(escribir, range(20)))

    assert len(set(hashes)) == 20
    filas = _eventos()
    assert len(filas) == 20
    assert [fila["seq"] for fila in filas] == list(range(1, 21))
    assert len({fila["prev_hash"] for fila in filas}) == 20
    assert len({fila["event_hash"] for fila in filas}) == 20

    prev = GENESIS
    for fila in filas:
        assert fila["prev_hash"] == prev
        assert fila["event_hash"] == _hash_esperado(prev, _campos_canonicos(fila))
        prev = fila["event_hash"]

    assert auditoria.verificar_cadena() == {"ok": True, "eventos": 20}


def test_veinte_mutaciones_api_simultaneas_no_pierden_eventos(client, escenario):
    headers = auth(escenario.plataforma_token)

    def crear(indice: int):
        return client.post(
            "/api/asientos",
            json={"codigo": f"CONC-{indice:02d}", "nombre": f"Concurrente {indice}"},
            headers=headers,
        )

    with ThreadPoolExecutor(max_workers=20) as pool:
        respuestas = list(pool.map(crear, range(20)))

    assert [r.status_code for r in respuestas] == [201] * 20

    with engine.connect() as connection:
        creados = connection.execute(
            text("SELECT count(*) FROM asientos WHERE codigo LIKE 'CONC-%'")
        ).scalar()
    assert creados == 20, "se perdieron mutaciones concurrentes"

    filas = _eventos()
    assert len(filas) == 40, "se perdieron eventos del ledger"
    assert [fila["seq"] for fila in filas] == list(range(1, 41))

    intents = [fila for fila in filas if fila["evento"] == "intent"]
    results = [fila for fila in filas if fila["evento"] == "result"]
    assert len(intents) == len(results) == 20
    assert {fila["request_id"] for fila in intents} == {fila["request_id"] for fila in results}
    assert len({fila["request_id"] for fila in intents}) == 20
    assert len({fila["prev_hash"] for fila in filas}) == 40
    assert len({fila["event_hash"] for fila in filas}) == 40
    assert filas[0]["prev_hash"] == GENESIS

    prev = GENESIS
    for fila in filas:
        assert fila["prev_hash"] == prev
        assert fila["event_hash"] == _hash_esperado(prev, _campos_canonicos(fila))
        prev = fila["event_hash"]

    assert auditoria.verificar_cadena() == {"ok": True, "eventos": 40}
