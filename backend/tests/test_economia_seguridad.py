"""EX-13 · seguridad de Economía: sesión, roles, RLS, ledger y límites.

Decisiones fijadas aquí antes de implementar:

* sin sesión → 401; usuario de plataforma sin asiento → 403;
* **matriz de roles**: la economía contiene salarios y costes de personas. El
  legacy dejaba leer el plan a técnicos y operadores y solo bloqueaba al
  delineante; aquí se restringe a ``socio``, ``estudio`` y ``gestor`` (divergencia
  documentada). Delineante, técnico y operador reciben 403 ``ROL_SIN_ACCESO``.
* el asiento sale siempre de ``get_tenant_context``; la query ``asiento`` se
  ignora y las respuestas no exponen ``asientoId``;
* RLS probada a nivel SQL con ``terralia_app`` y dos asientos;
* ledger solo en mutaciones, con módulo ``economia`` (seed 0017) y sin cuerpos
  ni importes; el POST de cálculo de honorarios se clasifica como consulta y
  no deja eventos;
* límite del documento: 3 MB (413 ``ECONOMIA_DEMASIADO_GRANDE``).
"""

from __future__ import annotations

import json
import uuid

from ex05_soporte import auth
from oficina_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    conexion_rls,
    contar,
    filas_ledger,
)
from sqlalchemy import text

from app.database.base import engine

RUTAS_ECONOMIA = (
    ("GET", "/api/economia"),
    ("PUT", "/api/economia"),
    ("POST", "/api/economia/honorarios"),
    ("GET", "/api/economia/honorarios/propuestas"),
    ("POST", "/api/economia/honorarios/propuestas"),
    ("GET", "/api/politica-precio"),
    ("POST", "/api/politica-precio"),
    ("GET", "/api/panel-precio"),
)

DOCUMENTO = {"anyo": 2026, "equipo": [], "notas": "SECRETO-DE-NEGOCIO"}


CUERPOS = {
    ("PUT", "/api/economia"): {"economia": {}},
    ("POST", "/api/economia/honorarios"): {
        "porcentajes": {"ce": 30, "bb": 30},
        "fases": [],
    },
    ("POST", "/api/economia/honorarios/propuestas"): {"item": {"titulo": "x"}},
    ("POST", "/api/politica-precio"): {},
}


def _emitir(client, metodo: str, ruta: str, token: str | None, **kwargs):
    headers = auth(token) if token else {}
    headers.update(kwargs.pop("headers", {}))
    cuerpo = kwargs.pop("json", None)
    if cuerpo is None and (metodo, ruta) in CUERPOS:
        cuerpo = CUERPOS[(metodo, ruta)]
    return client.request(metodo, ruta, headers=headers, json=cuerpo, **kwargs)


def _propuesta(client, token: str) -> dict:
    respuesta = client.post(
        "/api/economia/honorarios/propuestas",
        json={"item": {"titulo": "Propuesta segura"}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["propuesta"]


# ---------------------------------------------------------------------------
# Sesión y roles
# ---------------------------------------------------------------------------


def test_economia_sin_sesion_401(client, escenario_ex05):
    for metodo, ruta in RUTAS_ECONOMIA:
        respuesta = _emitir(client, metodo, ruta, None)
        assert respuesta.status_code == 401, (metodo, ruta, respuesta.text)


def test_economia_usuario_de_plataforma_sin_asiento_403(client, escenario_ex05):
    for metodo, ruta in RUTAS_ECONOMIA:
        respuesta = _emitir(client, metodo, ruta, escenario_ex05.plataforma_token)
        assert respuesta.status_code == 403, (metodo, ruta, respuesta.text)


def test_matriz_de_roles_del_asiento(client, escenario_ex05):
    permitidos = {
        "gestor": escenario_ex05.a_gestor_token,
        "socio": escenario_ex05.a_socio_token,
        "estudio": escenario_ex05.a_estudio_token,
    }
    for rol, token in permitidos.items():
        respuesta = client.get("/api/economia", headers=auth(token))
        assert respuesta.status_code == 200, (rol, respuesta.text)
        assert client.get("/api/politica-precio", headers=auth(token)).status_code == 200, rol
        assert client.get("/api/panel-precio", headers=auth(token)).status_code == 200, rol

    # Divergencia deliberada: técnicos y operadores también quedan fuera.
    for rol, token in {
        "delineante": escenario_ex05.a_delineante_token,
        "operator": escenario_ex05.a_operador_token,
    }.items():
        for metodo, ruta in RUTAS_ECONOMIA:
            respuesta = _emitir(client, metodo, ruta, token)
            assert respuesta.status_code == 403, (rol, metodo, ruta, respuesta.text)
            assert respuesta.json() == {"ok": False, "error": "ROL_SIN_ACCESO"}


def test_el_asiento_de_la_query_se_ignora_y_no_se_expone(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    escrito = client.put(
        "/api/economia",
        json={"economia": {**DOCUMENTO, "propietario": "A"}},
        headers=auth(token),
        params={"asiento": str(ASIENTO_B)},
    )
    assert escrito.status_code == 200, escrito.text

    leido = client.get(
        "/api/economia",
        headers=auth(token),
        params={"asiento": str(ASIENTO_B)},
    )
    assert leido.status_code == 200
    cuerpo = leido.json()
    assert cuerpo["economia"]["propietario"] == "A"
    crudo = json.dumps(cuerpo)
    assert "asientoId" not in crudo
    assert "asiento_id" not in crudo
    assert str(ASIENTO_A) not in crudo

    # B no ve el documento de A aunque envíe su query.
    b = client.get(
        "/api/economia",
        headers=auth(escenario_ex05.b_gestor_token),
        params={"asiento": str(ASIENTO_A)},
    ).json()
    assert b["economia"].get("propietario") != "A"


# ---------------------------------------------------------------------------
# RLS a nivel SQL y privilegios
# ---------------------------------------------------------------------------


def test_rls_de_economia_por_asiento_en_sql(client, escenario_ex05):
    client.put(
        "/api/economia",
        json={"economia": {"propietario": "A"}},
        headers=auth(escenario_ex05.a_gestor_token),
    )
    client.put(
        "/api/economia",
        json={"economia": {"propietario": "B"}},
        headers=auth(escenario_ex05.b_gestor_token),
    )
    assert contar("economia") == 2

    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT documento FROM economia")
        filas = cursor.fetchall()
    assert [fila[0]["propietario"] for fila in filas] == ["A"]

    with conexion_rls(ASIENTO_B) as cursor:
        cursor.execute("SELECT documento FROM economia")
        filas = cursor.fetchall()
    assert [fila[0]["propietario"] for fila in filas] == ["B"]

    # Sin app.asiento no hay filas (current_setting nulo).
    with conexion_rls(None) as cursor:
        cursor.execute("SELECT count(*) FROM economia")
        assert cursor.fetchone()[0] == 0


def test_privilegios_de_terralia_app_en_las_tablas_de_economia():
    with engine.connect() as connection:
        for tabla, delete in (
            ("economia", False),
            ("honorarios", True),
            ("politica_precio", False),
            ("panel_precio", False),
        ):
            privilegios = connection.execute(
                text(
                    """
                    SELECT
                        has_table_privilege('terralia_app', :tabla, 'SELECT'),
                        has_table_privilege('terralia_app', :tabla, 'INSERT'),
                        has_table_privilege('terralia_app', :tabla, 'UPDATE'),
                        has_table_privilege('terralia_app', :tabla, 'DELETE'),
                        has_table_privilege('terralia_app', :tabla, 'TRUNCATE')
                    """
                ),
                {"tabla": tabla},
            ).one()
            assert privilegios[0] is True, tabla
            assert privilegios[1] is True, tabla
            assert privilegios[2] is True, tabla
            assert privilegios[3] is delete, tabla
            assert privilegios[4] is False, tabla


def test_dos_asientos_no_comparten_propuestas_ni_politica(client, escenario_ex05):
    propuesta_a = _propuesta(client, escenario_ex05.a_gestor_token)

    listado_b = client.get(
        "/api/economia/honorarios/propuestas",
        headers=auth(escenario_ex05.b_gestor_token),
    ).json()["propuestas"]
    assert listado_b == []

    ajeno = client.put(
        f"/api/economia/honorarios/propuestas/{propuesta_a['id']}",
        json={"item": {"titulo": "Robada"}},
        headers=auth(escenario_ex05.b_gestor_token),
    )
    assert ajeno.status_code == 404
    assert ajeno.json()["error"] == "PROPUESTA_NO_EXISTE"

    # B escribe su propia política; A conserva la suya intacta.
    client.post(
        "/api/politica-precio",
        json={"preset": "estándar"},
        headers=auth(escenario_ex05.a_gestor_token),
    )
    client.post(
        "/api/politica-precio",
        json={"preset": "SI2", "ce": 10, "bb": 5},
        headers=auth(escenario_ex05.b_gestor_token),
    )
    politica_a = client.get(
        "/api/politica-precio", headers=auth(escenario_ex05.a_gestor_token)
    ).json()["politicaPrecio"]
    politica_b = client.get(
        "/api/politica-precio", headers=auth(escenario_ex05.b_gestor_token)
    ).json()["politicaPrecio"]
    assert politica_a["metodoCosteHora"]["preset"] == "estándar"
    assert politica_b["metodoCosteHora"]["preset"] == "SI2"
    assert politica_a["metodoCosteHora"]["fraccionDGSocios"] != 0
    assert politica_b["metodoCosteHora"]["fraccionDGSocios"] == 0


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------


def _eventos(ruta: str) -> list[dict]:
    return [fila for fila in filas_ledger() if fila["ruta"] == ruta]


def test_get_y_calculo_no_escriben_en_el_ledger(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    client.get("/api/economia", headers=auth(token))
    client.get("/api/politica-precio", headers=auth(token))
    client.get("/api/panel-precio", headers=auth(token))
    client.get("/api/economia/honorarios/propuestas", headers=auth(token))
    calculo = client.post(
        "/api/economia/honorarios",
        json={"porcentajes": {"ce": 30, "bb": 30}, "fases": []},
        headers=auth(token),
    )
    assert calculo.status_code == 200
    assert filas_ledger() == []


def test_mutaciones_se_auditan_con_modulo_economia_y_sin_cuerpos(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    client.put("/api/economia", json={"economia": DOCUMENTO}, headers=auth(token))
    client.post(
        "/api/politica-precio",
        json={"preset": "estándar", "ce": 25, "bb": 10},
        headers=auth(token),
    )
    propuesta = _propuesta(client, token)
    borrado = client.delete(
        f"/api/economia/honorarios/propuestas/{propuesta['id']}",
        headers={**auth(token), "X-Confirmar": "SI"},
    )
    assert borrado.status_code == 200

    for ruta in (
        "/api/economia",
        "/api/politica-precio",
        "/api/economia/honorarios/propuestas",
        f"/api/economia/honorarios/propuestas/{propuesta['id']}",
    ):
        eventos = _eventos(ruta)
        assert eventos, ruta
        assert [fila["evento"] for fila in eventos][-2:] == ["intent", "result"]
        assert all(fila["modulo"] == "economia" for fila in eventos), ruta

    # El payload del ledger solo lleva la duración: ni documento ni importes.
    with engine.connect() as connection:
        payloads = [
            fila[0]
            for fila in connection.execute(
                text(
                    "SELECT payload::text FROM auditoria_eventos "
                    "WHERE ruta IN ('/api/economia', '/api/politica-precio')"
                )
            )
        ]
    crudo = " ".join(payloads)
    assert "SECRETO-DE-NEGOCIO" not in crudo
    assert "honorarios" not in crudo
    assert "duracion_ms" in crudo


def test_el_428_del_gate_tambien_queda_auditado(client, escenario_ex05):
    propuesta = _propuesta(client, escenario_ex05.a_gestor_token)
    gate = client.delete(
        f"/api/economia/honorarios/propuestas/{propuesta['id']}",
        headers=auth(escenario_ex05.a_gestor_token),
    )
    assert gate.status_code == 428
    eventos = _eventos(f"/api/economia/honorarios/propuestas/{propuesta['id']}")
    # El intent se escribe antes de conocer el estado; el result lleva el 428.
    assert [fila["estado"] for fila in eventos] == [None, 428]
    assert all(fila["modulo"] == "economia" for fila in eventos)

    # Con confirmación pero sin rol, el 403 también se audita.
    sin_rol = client.delete(
        f"/api/economia/honorarios/propuestas/{propuesta['id']}",
        headers={
            **auth(escenario_ex05.a_operador_token),
            "X-Confirmar": "SI",
        },
    )
    assert sin_rol.status_code == 403
    assert contar("honorarios") == 1


# ---------------------------------------------------------------------------
# Límites y validación
# ---------------------------------------------------------------------------


def test_documento_demasiado_grande_se_rechaza(client, escenario_ex05):
    grande = {"anyo": 2026, "relleno": "x" * (3 * 1024 * 1024)}
    respuesta = client.put(
        "/api/economia",
        json={"economia": grande},
        headers=auth(escenario_ex05.a_gestor_token),
    )
    assert respuesta.status_code == 413, respuesta.text
    assert respuesta.json()["error"] == "ECONOMIA_DEMASIADO_GRANDE"
    assert contar("economia") == 0


def test_politica_invalida_y_propuesta_de_otro_asiento(client, escenario_ex05):
    # Un preset desconocido y porcentajes absurdos no rompen la ruta: se
    # normalizan como en el contrato anterior.
    respuesta = client.post(
        "/api/politica-precio",
        json={"preset": "inventado", "ssPct": 9, "fraccionDGSocios": -3},
        headers=auth(escenario_ex05.a_gestor_token),
    )
    assert respuesta.status_code == 200, respuesta.text
    metodo = respuesta.json()["politicaPrecio"]["metodoCosteHora"]
    assert metodo["ssPct"] == 1.0
    assert metodo["fraccionDGSocios"] == 0.0
    # El preset se conserva como metadato, igual que en el contrato anterior;
    # un valor desconocido no cambia las reglas.
    assert metodo["preset"] == "inventado"

    # DELETE de una propuesta inexistente con gate: 404, no 500.
    inexistente = uuid.uuid4()
    respuesta = client.delete(
        f"/api/economia/honorarios/propuestas/{inexistente}",
        headers={
            **auth(escenario_ex05.a_gestor_token),
            "X-Confirmar": "SI",
        },
    )
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "PROPUESTA_NO_EXISTE"
