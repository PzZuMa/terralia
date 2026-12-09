"""EX-12 · proxy BCF contra un sidecar HTTP falso.

No hay ``obra-bcf-core`` en este host: el sidecar de estos tests es un servidor
HTTP local que habla el contrato de rutas del proxy. **No es una validación de
un sidecar real**; prueba el reenvío, la autenticación de la clave, la
propiedad de proyectos/modelos, los códigos 503 y la normalización QTO.

El proxy nunca expone la clave del sidecar ni guarda cuerpos, geometrías o
claves en el ledger (la clave ni siquiera se registra en logs).
"""

from __future__ import annotations

import socket
from pathlib import Path

import pytest
from ex12_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    MODELO_AJENO,
    MODELO_PROPIO,
    PROYECTO_A,
    PROYECTO_B,
    auth,
    crear_proyecto,
    registrar_modelo,
)
from sqlalchemy import text

from app.database.base import engine

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "ifc_ex12" / "puente.ifc"
CONTENIDO = FIXTURE.read_bytes()


@pytest.fixture
def bcf_base(escenario_ex12, sidecar_falso):
    crear_proyecto(ASIENTO_A, "Obra A", PROYECTO_A)
    crear_proyecto(ASIENTO_B, "Obra B", PROYECTO_B)
    registrar_modelo(MODELO_PROPIO, ASIENTO_A, nombre="Puente")
    registrar_modelo(MODELO_AJENO, ASIENTO_B, nombre="Ajeno")
    token = escenario_ex12.tokens["gestor"]
    return escenario_ex12, sidecar_falso, auth(token)


def _contar_modelos() -> int:
    with engine.connect() as connection:
        return connection.execute(text("SELECT count(*) FROM bcf_modelos")).scalar_one()


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_estado_reenvia_y_no_expone_la_clave(client, bcf_base):
    _, sidecar, cabeceras = bcf_base
    respuesta = client.get("/api/bcf/estado", headers=cabeceras)
    assert respuesta.status_code == 200
    assert respuesta.json() == {"status": "ok", "app": "obra-bcf-core", "topics": 2}
    assert respuesta.headers["cache-control"] == "no-store"
    assert sidecar.clave not in respuesta.text
    peticion = sidecar.peticiones[-1]
    assert peticion.metodo == "GET"
    assert peticion.ruta == "/api/health"
    assert peticion.cabeceras["x-api-key"] == sidecar.clave


def test_sin_configuracion_503(client, escenario_ex12, sin_sidecar):
    cabeceras = auth(escenario_ex12.tokens["gestor"])
    for ruta in ("/api/bcf/estado", "/api/bcf/ifc/models"):
        respuesta = client.get(ruta, headers=cabeceras)
        assert respuesta.status_code == 503
        assert respuesta.json()["error"] == "BCF_NO_CONFIGURADO"


def test_sidecar_no_disponible_503(client, escenario_ex12, monkeypatch):
    monkeypatch.setenv("BCF_CORE_URL", f"http://127.0.0.1:{_puerto_libre()}")
    monkeypatch.setenv("BCF_CORE_KEY", "clave")
    respuesta = client.get("/api/bcf/estado", headers=auth(escenario_ex12.tokens["gestor"]))
    assert respuesta.status_code == 503
    assert respuesta.json()["error"] == "BCF_NO_DISPONIBLE"


def test_timeout_503(client, bcf_base, monkeypatch):
    _, sidecar, cabeceras = bcf_base
    from app.services import bcf

    sidecar.demora = 0.5
    monkeypatch.setattr(bcf, "TIMEOUT_SEGUNDOS", 0.15)
    respuesta = client.get("/api/bcf/estado", headers=cabeceras)
    assert respuesta.status_code == 503
    assert respuesta.json()["error"] == "BCF_NO_DISPONIBLE"


def test_modelos_solo_del_asiento(client, bcf_base):
    _, sidecar, cabeceras = bcf_base
    respuesta = client.get("/api/bcf/ifc/models", headers=cabeceras)
    assert respuesta.status_code == 200
    modelos = respuesta.json()
    assert [modelo["model_id"] for modelo in modelos] == [MODELO_PROPIO]
    assert sidecar.clave not in respuesta.text


def test_subir_modelo_multipart_registra_propiedad(client, bcf_base):
    escenario, sidecar, cabeceras = bcf_base
    respuesta = client.post(
        "/api/bcf/ifc/models",
        files={"file": ("puente.ifc", CONTENIDO, "application/octet-stream")},
        headers=cabeceras,
    )
    assert respuesta.status_code == 201, respuesta.text
    assert respuesta.json()["model_id"] == MODELO_PROPIO
    assert sidecar.clave not in respuesta.text

    peticion = sidecar.peticiones[-1]
    assert peticion.metodo == "POST"
    assert peticion.ruta == "/ifc/models"
    assert peticion.cabeceras["x-api-key"] == sidecar.clave
    assert peticion.cabeceras["content-type"].startswith("multipart/form-data; boundary=")
    assert b"puente.ifc" in peticion.cuerpo
    assert b"ISO-10303-21" in peticion.cuerpo

    with engine.connect() as connection:
        fila = (
            connection.execute(
                text(
                    "SELECT asiento_id, nombre, schema, element_count "
                    "FROM bcf_modelos WHERE model_id = :model_id"
                ),
                {"model_id": MODELO_PROPIO},
            )
            .mappings()
            .one()
        )
    assert fila["asiento_id"] == ASIENTO_A
    assert fila["schema"] == "IFC4"
    assert fila["element_count"] == 5


def test_qto_psets_geometry_y_diff(client, bcf_base):
    _, sidecar, cabeceras = bcf_base
    qto = client.get(f"/api/bcf/ifc/models/{MODELO_PROPIO}/qto", headers=cabeceras)
    assert qto.status_code == 200
    assert qto.json()["rows"][0]["quantities"]["NetLength"] == 6.2

    psets = client.get(f"/api/bcf/ifc/models/{MODELO_PROPIO}/psets", headers=cabeceras)
    assert psets.status_code == 200
    assert psets.json()["psets"][0]["psets"]["BaseQuantities"]["NetLength"] == 6.2

    geometria = client.get(f"/api/bcf/ifc/models/{MODELO_PROPIO}/geometry", headers=cabeceras)
    assert geometria.status_code == 200
    assert geometria.json()["triangulos"] == 2
    assert geometria.headers["cache-control"] == "no-store"

    diff = client.get(
        f"/api/bcf/ifc/models/{MODELO_PROPIO}/qto/diff",
        params={"contra": MODELO_PROPIO},
        headers=cabeceras,
    )
    assert diff.status_code == 200
    assert diff.json()["filas"][0]["delta"] == 0.4
    assert any(
        peticion.ruta.endswith(f"/qto/diff?contra={MODELO_PROPIO}")
        for peticion in sidecar.peticiones
    )


def test_mediciones_normaliza_qto_en_servidor(client, bcf_base):
    _, _, cabeceras = bcf_base
    respuesta = client.get(f"/api/bcf/ifc/models/{MODELO_PROPIO}/mediciones", headers=cabeceras)
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["saltadas"] == 1
    assert len(cuerpo["items"]) == 2

    muro, losa = cuerpo["items"]
    assert muro["etiqueta"] == "IfcWall · Muro fachada"
    assert muro["cantidad"] == pytest.approx(6.2)
    assert muro["unidad"] == "m"
    assert muro["guid"] == "1kTVXnbbzCWw8lcMd1dR4o"
    assert muro["origen"] == "ifc"
    assert muro["precio"] == 0
    assert muro["ref"] == f"ifc:{MODELO_PROPIO}:1kTVXnbbzCWw8lcMd1dR4o"

    assert losa["cantidad"] == pytest.approx(20.0)
    assert losa["unidad"] == "m²"


def test_mediciones_aplica_escala_del_servidor(client, bcf_base):
    _, sidecar, cabeceras = bcf_base
    sidecar.respuestas[("GET", f"/ifc/models/{MODELO_PROPIO}/qto")] = (
        200,
        "application/json",
        b'{"model_id":"model-123","unit_scale":0.001,"rows":['
        b'{"ifc_class":"IfcWall","name":"Muro","guid":"g1",'
        b'"quantities":{"NetLength":6200},"source":"pset"}]}',
    )
    respuesta = client.get(f"/api/bcf/ifc/models/{MODELO_PROPIO}/mediciones", headers=cabeceras)
    assert respuesta.status_code == 200
    assert respuesta.json()["items"][0]["cantidad"] == pytest.approx(6.2)


def test_clash_valida_proyecto_y_modelo(client, bcf_base):
    _, sidecar, cabeceras = bcf_base
    cuerpo = {
        "name": "choques",
        "a": {"model": MODELO_PROPIO, "selector": "IfcWall"},
        "project_id": str(PROYECTO_A),
    }
    respuesta = client.post("/api/bcf/ifc/clash", json=cuerpo, headers=cabeceras)
    assert respuesta.status_code == 200
    assert respuesta.json()["count"] == 1
    peticion = sidecar.peticiones[-1]
    assert peticion.metodo == "POST"
    assert peticion.ruta == "/ifc/clash"
    assert b'"project_id"' in peticion.cuerpo


def test_topics_comentarios_y_viewpoints(client, bcf_base):
    _, sidecar, cabeceras = bcf_base
    topics = client.get(f"/api/bcf/3.0/projects/{PROYECTO_A}/topics", headers=cabeceras)
    assert topics.status_code == 200
    assert topics.json()[0]["guid"] == "topic-1"

    nuevo = client.post(
        f"/api/bcf/3.0/projects/{PROYECTO_A}/topics",
        json={"title": "Revisión", "ifc_model_id": MODELO_PROPIO},
        headers=cabeceras,
    )
    assert nuevo.status_code == 201
    assert nuevo.json()["guid"] == "topic-nuevo"

    comentario = client.post(
        f"/api/bcf/3.0/projects/{PROYECTO_A}/topics/topic-1/comments",
        json={"author": "e2e", "comment": "hola"},
        headers=cabeceras,
    )
    assert comentario.status_code == 201
    assert comentario.json()["comment"] == "hola"

    viewpoint = client.post(
        f"/api/bcf/3.0/projects/{PROYECTO_A}/topics/topic-1/viewpoints",
        json={"viewpoint_name": "visor3d"},
        headers=cabeceras,
    )
    assert viewpoint.status_code == 201
    assert viewpoint.json()["guid"] == "vp2"

    assert any(
        peticion.ruta.endswith(f"/bcf/3.0/projects/{PROYECTO_A}/topics/topic-1/comments")
        for peticion in sidecar.peticiones
    )


def test_crear_proyecto_bcf_valida_que_exista(client, bcf_base):
    _, sidecar, cabeceras = bcf_base
    respuesta = client.post(
        "/api/bcf/3.0/projects",
        json={"project_id": str(PROYECTO_A), "name": "Obra A"},
        headers=cabeceras,
    )
    assert respuesta.status_code == 201
    assert respuesta.json()["project_id"] == str(PROYECTO_A)
    assert sidecar.peticiones[-1].ruta == "/bcf/3.0/projects"


def test_ruta_bcf_no_anidada_404(client, bcf_base):
    _, sidecar, cabeceras = bcf_base
    antes = len(sidecar.peticiones)
    assert client.get("/api/bcf/3.0/topics", headers=cabeceras).status_code == 404
    assert client.get("/api/bcf/otra-cosa", headers=cabeceras).status_code == 404
    assert len(sidecar.peticiones) == antes
