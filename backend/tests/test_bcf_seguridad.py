"""EX-12 · aislamiento, roles, RLS y ledger del proxy BCF.

El asiento sale siempre de la sesión. Un proyecto o modelo de otro asiento
responde 404 sin revelar que existe y sin llamar al sidecar. Cualquier rol del
asiento puede coordinarse (como en la mesa). Los GET no se auditan; las
mutaciones BCF dejan intent/result con el estado real y módulo ``bcf``. La
clave del sidecar no viaja al cliente ni al ledger.
"""

from __future__ import annotations

import uuid

import psycopg2
import pytest
from ex12_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    MODELO_AJENO,
    MODELO_PROPIO,
    PROYECTO_A,
    PROYECTO_B,
    ROLES_ASIENTO,
    auth,
    crear_proyecto,
    registrar_modelo,
)
from oficina_soporte import conexion_rls, filas_ledger
from sqlalchemy import text

from app.database.base import engine

RUTAS_GET = (
    "/api/bcf/estado",
    "/api/bcf/ifc/models",
    f"/api/bcf/ifc/models/{MODELO_PROPIO}/qto",
    f"/api/bcf/ifc/models/{MODELO_PROPIO}/psets",
    f"/api/bcf/ifc/models/{MODELO_PROPIO}/geometry",
    f"/api/bcf/ifc/models/{MODELO_PROPIO}/mediciones",
    f"/api/bcf/ifc/models/{MODELO_PROPIO}/qto/diff?contra={MODELO_PROPIO}",
    f"/api/bcf/3.0/projects/{PROYECTO_A}/topics",
    f"/api/bcf/3.0/projects/{PROYECTO_A}/topics/topic-1/comments",
    f"/api/bcf/3.0/projects/{PROYECTO_A}/topics/topic-1/viewpoints",
)

RUTAS_POST = (
    ("/api/bcf/ifc/models", None),
    ("/api/bcf/ifc/clash", {"a": {"model": MODELO_PROPIO}}),
    ("/api/bcf/3.0/projects", {"project_id": str(PROYECTO_A)}),
    (f"/api/bcf/3.0/projects/{PROYECTO_A}/topics", {"title": "x"}),
    (
        f"/api/bcf/3.0/projects/{PROYECTO_A}/topics/topic-1/comments",
        {"author": "x", "comment": "y"},
    ),
    (
        f"/api/bcf/3.0/projects/{PROYECTO_A}/topics/topic-1/viewpoints",
        {"viewpoint_name": "v"},
    ),
)


@pytest.fixture
def bcf_base(escenario_ex12, sidecar_falso):
    crear_proyecto(ASIENTO_A, "Obra A", PROYECTO_A)
    crear_proyecto(ASIENTO_B, "Obra B", PROYECTO_B)
    registrar_modelo(MODELO_PROPIO, ASIENTO_A)
    registrar_modelo(MODELO_AJENO, ASIENTO_B)
    return escenario_ex12, sidecar_falso


@pytest.mark.parametrize("ruta", RUTAS_GET)
def test_get_sin_sesion_401(client, ruta):
    assert client.get(ruta).status_code == 401


@pytest.mark.parametrize(("ruta", "cuerpo"), RUTAS_POST)
def test_post_sin_sesion_401(client, ruta, cuerpo):
    if ruta == "/api/bcf/ifc/models":
        respuesta = client.post(ruta, content=b"x")
    else:
        respuesta = client.post(ruta, json=cuerpo or {})
    assert respuesta.status_code == 401


@pytest.mark.parametrize("ruta", RUTAS_GET)
def test_plataforma_sin_asiento_403(client, escenario_ex12, ruta):
    assert client.get(ruta, headers=auth(escenario_ex12.plataforma_token)).status_code == 403


@pytest.mark.parametrize("rol", ROLES_ASIENTO)
def test_cualquier_rol_del_asiento_consulta_bcf(client, bcf_base, rol):
    escenario, _ = bcf_base
    respuesta = client.get("/api/bcf/estado", headers=auth(escenario.tokens[rol]))
    assert respuesta.status_code == 200


def test_proyecto_ajeno_o_inexistente_404(client, bcf_base):
    escenario, sidecar = bcf_base
    cabeceras = auth(escenario.tokens["gestor"])
    antes = len(sidecar.peticiones)
    for proyecto in (PROYECTO_B, uuid.uuid4()):
        respuesta = client.get(f"/api/bcf/3.0/projects/{proyecto}/topics", headers=cabeceras)
        assert respuesta.status_code == 404
        assert respuesta.json()["error"] == "PROYECTO_NO_EXISTE"
    assert len(sidecar.peticiones) == antes


def test_crear_proyecto_ajeno_404(client, bcf_base):
    escenario, sidecar = bcf_base
    antes = len(sidecar.peticiones)
    respuesta = client.post(
        "/api/bcf/3.0/projects",
        json={"project_id": str(PROYECTO_B)},
        headers=auth(escenario.tokens["gestor"]),
    )
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "PROYECTO_NO_EXISTE"
    assert len(sidecar.peticiones) == antes


def test_modelo_ajeno_o_inexistente_404(client, bcf_base):
    escenario, sidecar = bcf_base
    cabeceras = auth(escenario.tokens["gestor"])
    antes = len(sidecar.peticiones)
    for modelo in (MODELO_AJENO, "model-inexistente"):
        respuesta = client.get(f"/api/bcf/ifc/models/{modelo}/geometry", headers=cabeceras)
        assert respuesta.status_code == 404
        assert respuesta.json()["error"] == "MODELO_NO_ENCONTRADO"
    assert len(sidecar.peticiones) == antes


def test_diff_contra_modelo_ajeno_404(client, bcf_base):
    escenario, sidecar = bcf_base
    antes = len(sidecar.peticiones)
    respuesta = client.get(
        f"/api/bcf/ifc/models/{MODELO_PROPIO}/qto/diff",
        params={"contra": MODELO_AJENO},
        headers=auth(escenario.tokens["gestor"]),
    )
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "MODELO_NO_ENCONTRADO"
    assert len(sidecar.peticiones) == antes


def test_clash_con_proyecto_o_modelo_ajeno_404(client, bcf_base):
    escenario, sidecar = bcf_base
    cabeceras = auth(escenario.tokens["gestor"])
    antes = len(sidecar.peticiones)

    por_proyecto = client.post(
        "/api/bcf/ifc/clash",
        json={"a": {"model": MODELO_PROPIO}, "project_id": str(PROYECTO_B)},
        headers=cabeceras,
    )
    assert por_proyecto.status_code == 404
    assert por_proyecto.json()["error"] == "PROYECTO_NO_EXISTE"

    por_modelo = client.post(
        "/api/bcf/ifc/clash",
        json={"a": {"model": MODELO_AJENO}, "project_id": str(PROYECTO_A)},
        headers=cabeceras,
    )
    assert por_modelo.status_code == 404
    assert por_modelo.json()["error"] == "MODELO_NO_ENCONTRADO"
    assert len(sidecar.peticiones) == antes


def test_query_asiento_se_ignora_y_no_se_expone(client, bcf_base):
    escenario, _ = bcf_base
    cabeceras = auth(escenario.b_gestor_token)
    respuesta = client.get(f"/api/bcf/ifc/models?asiento={ASIENTO_A}", headers=cabeceras)
    assert respuesta.status_code == 200
    assert [modelo["model_id"] for modelo in respuesta.json()] == [MODELO_AJENO]
    assert "asiento" not in respuesta.text

    topics = client.get(
        f"/api/bcf/3.0/projects/{PROYECTO_B}/topics?asiento={ASIENTO_A}",
        headers=cabeceras,
    )
    assert topics.status_code == 200
    assert "asiento" not in topics.text


def test_rls_sql_bcf_modelos(client, bcf_base):
    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT model_id FROM bcf_modelos ORDER BY model_id")
        assert [fila[0] for fila in cursor.fetchall()] == [MODELO_PROPIO]

    with conexion_rls(ASIENTO_B) as cursor:
        cursor.execute("SELECT model_id FROM bcf_modelos ORDER BY model_id")
        assert [fila[0] for fila in cursor.fetchall()] == [MODELO_AJENO]

    with conexion_rls(None) as cursor:
        cursor.execute("SELECT count(*) FROM bcf_modelos")
        assert cursor.fetchone()[0] == 0

    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        with conexion_rls(ASIENTO_A) as cursor:
            cursor.execute(
                "INSERT INTO bcf_modelos "
                "(model_id, asiento_id, nombre, schema, element_count) "
                "VALUES ('intruso', %s, 'Intruso', 'IFC4', 1)",
                (str(ASIENTO_B),),
            )


def test_privilegios_de_terralia_app_en_bcf_modelos(client, bcf_base):
    with engine.connect() as connection:
        privilegios = connection.execute(
            text(
                """
                SELECT
                  has_table_privilege('terralia_app', 'bcf_modelos', 'SELECT'),
                  has_table_privilege('terralia_app', 'bcf_modelos', 'INSERT'),
                  has_table_privilege('terralia_app', 'bcf_modelos', 'UPDATE'),
                  has_table_privilege('terralia_app', 'bcf_modelos', 'DELETE'),
                  has_table_privilege('terralia_app', 'bcf_modelos', 'TRUNCATE')
                """
            )
        ).one()
    assert privilegios == (True, True, False, False, False)

    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        with conexion_rls(ASIENTO_A) as cursor:
            cursor.execute("UPDATE bcf_modelos SET nombre = 'otro'")
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        with conexion_rls(ASIENTO_A) as cursor:
            cursor.execute("DELETE FROM bcf_modelos")


def test_get_no_auditado_y_mutaciones_con_modulo_bcf(client, bcf_base):
    escenario, _ = bcf_base
    cabeceras = auth(escenario.tokens["gestor"])

    assert client.get("/api/bcf/estado", headers=cabeceras).status_code == 200
    assert client.get("/api/bcf/ifc/models", headers=cabeceras).status_code == 200
    assert (
        client.get(f"/api/bcf/ifc/models/{MODELO_PROPIO}/mediciones", headers=cabeceras).status_code
        == 200
    )
    assert filas_ledger() == []

    creacion = client.post(
        f"/api/bcf/3.0/projects/{PROYECTO_A}/topics",
        json={"title": "Incidencia", "ifc_model_id": MODELO_PROPIO},
        headers=cabeceras,
    )
    assert creacion.status_code == 201

    eventos = filas_ledger()
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert [evento["estado"] for evento in eventos] == [None, 201]
    assert {evento["modulo"] for evento in eventos} == {"bcf"}
    assert {evento["ruta"] for evento in eventos} == {f"/api/bcf/3.0/projects/{PROYECTO_A}/topics"}


def test_todas_las_mutaciones_bcf_auditan_su_estado_real(client, bcf_base):
    escenario, sidecar = bcf_base
    cabeceras = auth(escenario.tokens["gestor"])
    proyecto = f"/api/bcf/3.0/projects/{PROYECTO_A}"
    mutaciones = (
        (
            "POST",
            "/api/bcf/ifc/models",
            None,
            {"files": {"file": ("modelo.ifc", b"ISO-10303-21;", "application/octet-stream")}},
            201,
        ),
        (
            "POST",
            "/api/bcf/ifc/clash",
            {"a": {"model": MODELO_PROPIO}, "project_id": str(PROYECTO_A)},
            {},
            200,
        ),
        ("POST", f"{proyecto}/topics", {"title": "Incidencia"}, {}, 201),
        (
            "POST",
            f"{proyecto}/topics/topic-1/comments",
            {"author": "e2e", "comment": "hola"},
            {},
            201,
        ),
        (
            "POST",
            f"{proyecto}/topics/topic-1/viewpoints",
            {"viewpoint_name": "visor3d"},
            {},
            201,
        ),
    )

    for metodo, ruta, cuerpo, extra, estado in mutaciones:
        respuesta = client.request(
            metodo,
            ruta,
            json=cuerpo,
            headers=cabeceras,
            **extra,
        )
        assert respuesta.status_code == estado, (ruta, respuesta.text)

    eventos = filas_ledger()
    assert len(eventos) == 10
    for indice, (_, ruta, _, _, estado) in enumerate(mutaciones):
        intent, result = eventos[2 * indice : 2 * indice + 2]
        assert intent["evento"] == "intent"
        assert intent["ruta"] == ruta
        assert intent["estado"] is None
        assert result["evento"] == "result"
        assert result["ruta"] == ruta
        assert result["estado"] == estado
        assert intent["modulo"] == result["modulo"] == "bcf"
        assert intent["asiento_id"] == result["asiento_id"] == ASIENTO_A

    assert sidecar.clave not in str(eventos)


def test_la_clave_no_aparece_en_cliente_ni_ledger(client, bcf_base):
    escenario, sidecar = bcf_base
    cabeceras = auth(escenario.tokens["gestor"])
    respuestas = [
        client.get("/api/bcf/estado", headers=cabeceras),
        client.get("/api/bcf/ifc/models", headers=cabeceras),
        client.post(
            "/api/bcf/ifc/clash",
            json={"a": {"model": MODELO_PROPIO}, "project_id": str(PROYECTO_A)},
            headers=cabeceras,
        ),
        client.post(
            "/api/bcf/3.0/projects",
            json={"project_id": str(PROYECTO_A), "name": "Obra A"},
            headers=cabeceras,
        ),
    ]
    for respuesta in respuestas:
        assert sidecar.clave not in respuesta.text

    with engine.connect() as connection:
        registros = connection.execute(
            text("SELECT row_to_json(auditoria_eventos)::text FROM auditoria_eventos")
        ).scalars()
        for registro in registros:
            assert sidecar.clave not in registro
