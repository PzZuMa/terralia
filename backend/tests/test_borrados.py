"""Especificación ejecutable de EX-03 · contratos por módulo y gate humano.

El comportamiento se re-deriva de la fuente anterior (sus tests de borrado y su
tabla de contratos), no se copia código:

* **Resolución por contrato**: se recorre la tabla ``modulos_contrato`` en el
  orden de declaración; gana el primer módulo cuyos prefijos coinciden de forma
  exacta o como prefijo seguido de ``/``. ``/api/horasx`` **no** es
  ``/api/horas`` y cae en ``plataforma``. ``/api/ia/skill/...`` resuelve
  ``copiloto_ia`` (declarado antes) y no ``ia_automedicion`` (``/api/ia``).
* **Seed permanente**: 15 módulos (los 14 originales + ``agentes`` de EX-21),
  orden estable y flags de gate humano. La tabla es dato global de plataforma:
  sin RLS y ``terralia_app`` solo puede leerla.
* **Gate humano**: solo ``DELETE /api/*`` de un módulo con
  ``gate_humano_borrado=true`` exige ``X-Confirmar: SI`` (normalizado con
  ``strip().upper()``). POST/PUT/PATCH no se gatean. El 428 queda en el ledger
  con el módulo resuelto.
* **Fallo cerrado**: si el contrato no se puede cargar (sin SELECT sobre la
  tabla), un DELETE responde 503 ``CONTRATO_NO_DISPONIBLE`` y no se ejecuta.
  El fallo de carga no queda cacheado.

Formas de error fijadas aquí antes de implementar:

* 428 → ``{"ok": false, "error": "HUMAN_GATE_CONFIRMACION", "modulo": "<id>"}``
* 503 → ``{"ok": false, "error": "CONTRATO_NO_DISPONIBLE"}``

La cabecera se adapta a ``X-Confirmar`` (el sistema anterior usaba un nombre
con prefijo de aplicación); la semántica es la misma.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg2
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from psycopg2 import errors
from sqlalchemy import text

from app.config import settings
from app.core.audit_middleware import AuditoriaMiddleware
from app.core.contratos import (
    ContratoNoDisponible,
    recargar_contratos,
    resolver_modulo,
)
from app.core.gate_borrados import (
    CABECERA_CONFIRMACION,
    ErrorGateHumano,
    exigir_confirmacion_borrado,
    manejar_error_gate,
)
from app.core.security import create_access_token, hash_password
from app.database.base import engine
from app.main import app as app_real

TABLA = "modulos_contrato"
TENANT = "terralia_app"

ASIENTO_A = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddddd1")
GESTOR_A = uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddda1")
OPERADOR_A = uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddda2")
CLAVE = "clave-de-prueba-123"
EMAIL_GESTOR_A = "gestor-borrados@terralia.es"
EMAIL_OPERADOR_A = "operador-borrados@terralia.es"

# Orden y datos de contrato del documento de referencia. ``plataforma`` es el
# comodín final con prefijo ``/api``. EX-05 añadió ``/api/acta-evaluacion`` al
# módulo ``oficina`` mediante la migración de seed 0007 (no se editó 0004);
# EX-06 añade ``/api/backlog`` con la 0009; EX-13 añade las rutas del panel y
# de la política de precio con la 0017.
SEED_ESPERADO = (
    (
        "oficina",
        "1.3.0",
        ("/api/oficina", "/api/horas", "/api/acta-evaluacion", "/api/backlog"),
        2,
        True,
    ),
    ("mesa_obra", "1.1.0", ("/api/proyectos", "/api/planos"), 2, True),
    (
        "economia",
        "1.2.0",
        ("/api/economia", "/api/politica-precio", "/api/panel-precio"),
        2,
        True,
    ),
    ("urbaLex", "1.1.0", ("/api/urbalex", "/api/evidencias"), 1, True),
    ("asistente", "1.1.0", ("/api/chat",), 1, False),
    ("organizacion", "1.0.0", ("/api/organizacion",), 1, False),
    ("copiloto_ia", "1.0.0", ("/api/ia/skill", "/api/ia/skills"), 1, False),
    ("cad", "1.1.0", ("/api/cad", "/api/freecad"), 2, False),
    ("ia_automedicion", "1.1.0", ("/api/ia", "/api/ia-uso"), 1, False),
    ("diagnostico", "1.1.0", ("/api/diagnostico",), 2, True),
    ("formulario2", "1.1.0", ("/api/formulario2",), 2, True),
    ("bcf", "1.1.0", ("/api/bcf",), 2, False),
    ("pdf", "1.1.0", ("/api/pdf",), 2, False),
    # EX-21: agentes externos, antes del comodín de plataforma.
    ("agentes", "1.0.0", ("/api/agentes",), 1, False),
    ("plataforma", "1.1.0", ("/api",), 1, False),
)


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


def _filas_modulos() -> list[dict]:
    with engine.connect() as connection:
        filas = connection.execute(
            text(
                f"""
                SELECT id, version, orden, prefijos_ruta, autonomia, permite,
                       gate_humano_borrado
                FROM {TABLA}
                ORDER BY orden
                """
            )
        ).mappings()
        return [dict(fila) for fila in filas]


def _eventos() -> list[dict]:
    with engine.connect() as connection:
        filas = connection.execute(
            text(
                """
                SELECT seq, request_id, evento, metodo, ruta, estado, modulo
                FROM auditoria_eventos
                ORDER BY seq
                """
            )
        ).mappings()
        return [dict(fila) for fila in filas]


def _revocar_select() -> None:
    with engine.begin() as connection:
        connection.execute(text(f"REVOKE SELECT ON {TABLA} FROM {TENANT}"))


def _conceder_select() -> None:
    with engine.begin() as connection:
        connection.execute(text(f"GRANT SELECT ON {TABLA} TO {TENANT}"))


@pytest.fixture(autouse=True)
def _cache_de_contratos():
    """Cada test arranca con la caché vacía y la deja limpia al terminar."""
    recargar_contratos()
    yield
    recargar_contratos()


@dataclass(frozen=True)
class Escenario:
    gestor_token: str


@pytest.fixture
def escenario() -> Escenario:
    hashed = hash_password(CLAVE)
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
                VALUES (CAST(:id AS uuid), 'AS-BOR', 'Asiento borrados', true, now(), now())
                """
            ),
            {"id": str(ASIENTO_A)},
        )
        for user_id, email, role in (
            (GESTOR_A, EMAIL_GESTOR_A, "gestor"),
            (OPERADOR_A, EMAIL_OPERADOR_A, "operator"),
        ):
            connection.execute(
                text(
                    """
                    INSERT INTO users (
                        id, email, hashed_password, full_name, role, is_active,
                        asiento_id, created_at, updated_at
                    )
                    VALUES (
                        CAST(:id AS uuid), :email, :hashed_password, :full_name,
                        :role, true, CAST(:asiento_id AS uuid), now(), now()
                    )
                    """
                ),
                {
                    "id": str(user_id),
                    "email": email,
                    "hashed_password": hashed,
                    "full_name": email,
                    "role": role,
                    "asiento_id": str(ASIENTO_A),
                },
            )
    return Escenario(gestor_token=create_access_token(str(GESTOR_A)))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Seed: los 15 contratos, en orden, con sus flags.
# ---------------------------------------------------------------------------


def test_seed_tiene_los_15_modulos_en_orden_de_declaracion():
    filas = _filas_modulos()
    assert len(filas) == 15
    assert [fila["id"] for fila in filas] == [modulo[0] for modulo in SEED_ESPERADO]
    assert [fila["orden"] for fila in filas] == list(range(1, 16))

    for fila, (modulo_id, version, prefijos, autonomia, gate) in zip(
        filas, SEED_ESPERADO, strict=True
    ):
        assert fila["id"] == modulo_id
        assert fila["version"] == version
        assert tuple(fila["prefijos_ruta"]) == prefijos
        assert fila["autonomia"] == autonomia
        assert fila["gate_humano_borrado"] is gate
        assert isinstance(fila["permite"], list) and fila["permite"], (
            f"{modulo_id} debe declarar sus permisos"
        )
        assert all(isinstance(permiso, str) for permiso in fila["permite"])


def test_flags_de_gate_humano_solo_en_los_modulos_declarados():
    con_gate = {fila["id"] for fila in _filas_modulos() if fila["gate_humano_borrado"]}
    assert con_gate == {
        "oficina",
        "mesa_obra",
        "economia",
        "urbaLex",
        "diagnostico",
        "formulario2",
    }
    assert "plataforma" not in con_gate


def test_plataforma_es_el_ultimo_y_actua_de_comodin():
    filas = _filas_modulos()
    ultimo = filas[-1]
    assert ultimo["id"] == "plataforma"
    assert ultimo["prefijos_ruta"] == ["/api"]
    assert ultimo["gate_humano_borrado"] is False


# ---------------------------------------------------------------------------
# Resolución por ruta: primer módulo, exacto o prefijo + "/".
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ruta", "esperado"),
    [
        # Oficina y horas.
        ("/api/oficina", "oficina"),
        ("/api/oficina/", "oficina"),
        ("/api/oficina/clientes", "oficina"),
        ("/api/acta-evaluacion", "oficina"),
        ("/api/acta-evaluacion/consulta", "oficina"),
        ("/api/acta-evaluacion/pronunciamiento", "oficina"),
        ("/api/acta-evaluacionx", "plataforma"),
        ("/api/backlog", "oficina"),
        ("/api/backlog/1", "oficina"),
        ("/api/backlogx", "plataforma"),
        ("/api/calendario.ics", "plataforma"),
        ("/api/horas", "oficina"),
        ("/api/horas/123", "oficina"),
        # Nunca por startswith simple: el segmento debe cerrar.
        ("/api/horasx", "plataforma"),
        ("/api/horasx/123", "plataforma"),
        ("/api/oficinax", "plataforma"),
        # Mesa de obra.
        ("/api/proyectos", "mesa_obra"),
        ("/api/proyectos/abc", "mesa_obra"),
        ("/api/planos/p-1", "mesa_obra"),
        # Precedencia de prefijos: copiloto_ia se declara antes que /api/ia.
        ("/api/ia/skill", "copiloto_ia"),
        ("/api/ia/skill/medir", "copiloto_ia"),
        ("/api/ia/skills", "copiloto_ia"),
        ("/api/ia/skills/medir", "copiloto_ia"),
        ("/api/ia/automedir", "ia_automedicion"),
        ("/api/ia", "ia_automedicion"),
        ("/api/ia-uso", "ia_automedicion"),
        ("/api/iax", "plataforma"),
        # Resto de módulos.
        ("/api/economia/honorarios", "economia"),
        ("/api/urbalex/consulta", "urbaLex"),
        ("/api/evidencias/e-1", "urbaLex"),
        ("/api/chat", "asistente"),
        ("/api/organizacion/ciclo", "organizacion"),
        ("/api/cad/dxf", "cad"),
        ("/api/diagnostico/datos", "diagnostico"),
        ("/api/formulario2/declaracion", "formulario2"),
        ("/api/bcf/topics", "bcf"),
        ("/api/pdf/dossier", "pdf"),
        # Agentes externos (EX-21).
        ("/api/agentes/yo", "agentes"),
        ("/api/agentes/skill", "agentes"),
        ("/api/agentesx", "plataforma"),
        # Plataforma: prefijo /api como último recurso.
        ("/api/asientos", "plataforma"),
        ("/api/asientos/me/usuarios/1", "plataforma"),
        ("/api/auth/login", "plataforma"),
        ("/api/audit", "plataforma"),
        ("/api", "plataforma"),
        ("/otra-ruta", "plataforma"),
    ],
)
def test_resolucion_de_modulo_por_ruta(ruta: str, esperado: str):
    assert resolver_modulo(ruta).id == esperado


def test_el_primer_modulo_que_matchea_gana():
    # /api/ia/skill/x también encajaría en /api/ia, pero copiloto_ia va antes.
    assert resolver_modulo("/api/ia/skill/x").id == "copiloto_ia"
    assert resolver_modulo("/api/ia/skillx").id == "ia_automedicion"
    # /api/oficina/clientes también encajaría en /api, pero oficina va antes.
    assert resolver_modulo("/api/oficina/clientes").id == "oficina"


# ---------------------------------------------------------------------------
# Privilegios de la tabla: dato global, solo lectura para terralia_app.
# ---------------------------------------------------------------------------


def test_terralia_app_solo_puede_leer_el_contrato():
    with _conexion("terralia_user") as cursor:
        cursor.execute(
            f"""
            SELECT
                has_table_privilege('{TENANT}', '{TABLA}', 'SELECT'),
                has_table_privilege('{TENANT}', '{TABLA}', 'INSERT'),
                has_table_privilege('{TENANT}', '{TABLA}', 'UPDATE'),
                has_table_privilege('{TENANT}', '{TABLA}', 'DELETE'),
                has_table_privilege('{TENANT}', '{TABLA}', 'TRUNCATE')
            """
        )
        assert cursor.fetchone() == (True, False, False, False, False)

        cursor.execute("SELECT relrowsecurity FROM pg_class WHERE relname = %s", (TABLA,))
        assert cursor.fetchone()[0] is False, "el contrato es global: sin RLS"

        cursor.execute("SELECT count(*) FROM pg_policies WHERE tablename = %s", (TABLA,))
        assert cursor.fetchone()[0] == 0


def test_terralia_app_no_puede_mutar_el_contrato():
    sentencias = (
        f"""
        INSERT INTO {TABLA} (
            id, version, orden, prefijos_ruta, autonomia, permite,
            gate_humano_borrado
        )
        VALUES ('intruso', '1.0.0', 99, '[]'::jsonb, 1, '[]'::jsonb, false)
        """,
        f"UPDATE {TABLA} SET gate_humano_borrado = false",
        f"DELETE FROM {TABLA}",
        f"TRUNCATE {TABLA}",
    )
    for sentencia in sentencias:
        with pytest.raises(errors.InsufficientPrivilege):
            with _conexion(TENANT) as cursor:
                cursor.execute(sentencia)

    assert len(_filas_modulos()) == 15


# ---------------------------------------------------------------------------
# Caché: no se consulta la BD en cada petición; el fallo no se cachea.
# ---------------------------------------------------------------------------


def test_la_resolucion_usa_cache_y_no_consulta_la_bd_en_cada_peticion():
    assert resolver_modulo("/api/horas").id == "oficina"

    _revocar_select()
    try:
        # Sin recargar la caché, seguir resolviendo no necesita la BD.
        assert resolver_modulo("/api/horas").id == "oficina"
        assert resolver_modulo("/api/ia/skill/x").id == "copiloto_ia"
    finally:
        _conceder_select()


def test_un_fallo_de_carga_no_queda_cacheado():
    recargar_contratos()
    _revocar_select()
    try:
        with pytest.raises(ContratoNoDisponible):
            resolver_modulo("/api/horas")
    finally:
        _conceder_select()

    # El fallo no se cacheó: al restaurar el privilegio vuelve a leer la BD.
    assert resolver_modulo("/api/horas").id == "oficina"


# ---------------------------------------------------------------------------
# Gate humano end-to-end con una app mínima, dependencia real y tabla real.
# ---------------------------------------------------------------------------


@pytest.fixture
def app_gate() -> FastAPI:
    api = FastAPI(dependencies=[Depends(exigir_confirmacion_borrado)])
    api.add_exception_handler(ErrorGateHumano, manejar_error_gate)
    api.state.borrados = []

    @api.delete("/api/horas/{item_id}")
    def borrar_hora(item_id: str):
        api.state.borrados.append(("oficina", item_id))
        return {"ok": True, "borrado": item_id}

    @api.delete("/api/cad/{item_id}")
    def borrar_cad(item_id: str):
        api.state.borrados.append(("cad", item_id))
        return {"ok": True, "borrado": item_id}

    @api.post("/api/oficina/items")
    def crear_item():
        return {"ok": True}

    @api.put("/api/oficina/items/{item_id}")
    def editar_item(item_id: str):
        return {"ok": True, "editado": item_id}

    @api.patch("/api/oficina/items/{item_id}")
    def parchear_item(item_id: str):
        return {"ok": True, "parcheado": item_id}

    api.add_middleware(AuditoriaMiddleware)
    return api


def test_delete_gateado_sin_cabecera_responde_428_y_no_borra(app_gate):
    with TestClient(app_gate) as client:
        response = client.delete("/api/horas/h-1")

    assert response.status_code == 428
    assert response.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert app_gate.state.borrados == []


@pytest.mark.parametrize("valor", ["SI", "si", "Si", "  Si  ", "sI"])
def test_cabecera_si_se_normaliza_y_permite_el_borrado(app_gate, valor):
    with TestClient(app_gate) as client:
        response = client.delete("/api/horas/h-2", headers={CABECERA_CONFIRMACION: valor})

    assert response.status_code == 200
    assert response.json() == {"ok": True, "borrado": "h-2"}
    assert app_gate.state.borrados == [("oficina", "h-2")]


@pytest.mark.parametrize("valor", ["NO", "", "SÍ", "SÍ ", "1", "true", "yes"])
def test_cabecera_distinta_de_si_bloquea_el_borrado(app_gate, valor):
    # httpx no acepta str no-ASCII en cabeceras: en el cable viajan como
    # latin-1, que es como Starlette las vuelve a decodificar.
    valor_cabecera = valor if valor.isascii() else valor.encode("latin-1")
    with TestClient(app_gate) as client:
        response = client.delete("/api/horas/h-3", headers={CABECERA_CONFIRMACION: valor_cabecera})

    assert response.status_code == 428
    assert response.json()["error"] == "HUMAN_GATE_CONFIRMACION"
    assert app_gate.state.borrados == []


def test_delete_en_modulo_sin_gate_no_exige_cabecera(app_gate):
    with TestClient(app_gate) as client:
        response = client.delete("/api/cad/c-1")

    assert response.status_code == 200
    assert app_gate.state.borrados == [("cad", "c-1")]


@pytest.mark.parametrize(
    ("metodo", "ruta"),
    [
        ("POST", "/api/oficina/items"),
        ("PUT", "/api/oficina/items/1"),
        ("PATCH", "/api/oficina/items/1"),
    ],
)
def test_solo_delete_se_gatea(app_gate, metodo, ruta):
    with TestClient(app_gate) as client:
        response = client.request(metodo, ruta)

    assert response.status_code == 200


def test_el_428_queda_auditado_con_intent_result_y_modulo(app_gate):
    with TestClient(app_gate) as client:
        response = client.delete("/api/horas/h-4")

    assert response.status_code == 428
    request_id = response.headers["x-request-id"]
    filas = _eventos()
    assert [fila["evento"] for fila in filas] == ["intent", "result"]
    assert {str(fila["request_id"]) for fila in filas} == {request_id}
    assert filas[0]["estado"] is None
    assert filas[1]["estado"] == 428
    assert {fila["modulo"] for fila in filas} == {"oficina"}


def test_delete_gateado_sin_sesion_es_401_o_428(app_gate, client, escenario):
    # La app mínima no tiene autenticación: el gate responde 428 antes de la
    # ruta. La matriz antigua aceptaba 401 o 428; aquí se cubren ambos lados.
    with TestClient(app_gate) as anonimo:
        response = anonimo.delete("/api/horas/h-5")
    assert response.status_code in (401, 428)
    assert app_gate.state.borrados == []

    # En la app real, un DELETE de plataforma sin sesión sigue siendo 401.
    response = client.delete(f"/api/asientos/me/usuarios/{OPERADOR_A}")
    assert response.status_code == 401


def test_contrato_no_disponible_responde_503_y_no_ejecuta_el_borrado(app_gate):
    _revocar_select()
    recargar_contratos()
    try:
        with TestClient(app_gate) as client:
            response = client.delete("/api/horas/h-6")

        assert response.status_code == 503
        assert response.json() == {
            "ok": False,
            "error": "CONTRATO_NO_DISPONIBLE",
        }
        assert app_gate.state.borrados == []

        request_id = response.headers["x-request-id"]
        filas = _eventos()
        assert [fila["evento"] for fila in filas] == ["intent", "result"]
        assert {str(fila["request_id"]) for fila in filas} == {request_id}
        assert filas[0]["estado"] is None
        assert filas[1]["estado"] == 503
        assert filas[0]["modulo"] is None
        assert filas[1]["modulo"] is None
    finally:
        _conceder_select()
        recargar_contratos()


# ---------------------------------------------------------------------------
# La app real: dependencia global y plataforma sin gate.
# ---------------------------------------------------------------------------


def test_la_app_real_registra_el_gate_como_dependencia_global():
    nombres = [
        getattr(dependencia.dependency, "__name__", "")
        for dependencia in app_real.router.dependencies
    ]
    assert "exigir_confirmacion_borrado" in nombres


def test_el_endpoint_existente_de_plataforma_no_se_gatea(client, escenario):
    # /api/asientos resuelve plataforma (gate=false): el DELETE de EX-01 sigue
    # funcionando sin la cabecera de confirmación.
    response = client.delete(
        f"/api/asientos/me/usuarios/{OPERADOR_A}",
        headers=_auth(escenario.gestor_token),
    )
    assert response.status_code == 204

    filas = _eventos()
    assert [fila["evento"] for fila in filas] == ["intent", "result"]
    assert {fila["modulo"] for fila in filas} == {"plataforma"}
