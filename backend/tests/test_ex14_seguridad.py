"""EX-14 · aislamiento, roles, ledger y límites de BC3/exportación/paquetes.

Fija: 401 sin sesión y 403 para el usuario de plataforma sin asiento; la mesa
(BC3) la usa cualquier rol del asiento y la exportación global solo
socio/estudio/gestor; RLS entre asientos también en las rutas nuevas (404 sin
revelar); la query ``asiento`` se ignora; las respuestas no devuelven
``asiento_id``/``asientoId``; GET no deja ledger y las mutaciones sí, con el
módulo de contrato correcto y sin cuerpos; y los límites/errores estables.
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile

import pytest
from ex14_soporte import (
    ASIENTO_A,
    ROLES_ASIENTO,
    ROLES_EXPORTACION,
    ROLES_SIN_EXPORTACION,
    auth,
)
from oficina_soporte import filas_ledger
from sqlalchemy import text

from app.database.base import engine
from app.services import exportacion

BC3_MINIMO = (
    "~V|FIEBDC-3|3|0|0|X|#\r\n"
    "~C|1|PARTIDAS|#\r\n"
    "~C|1.1|Partida de seguridad|ud\r\n"
    "~P|1.1|1.000|||09102026\r\n"
    "~M|1.1|1|1|1|comentario|1.000|1.000|1.000|1.000||\r\n"
).encode("cp1252")

GEOMETRICO = {
    "tipo": "longitud",
    "etiqueta": "Muro seguridad",
    "puntos": [{"x": 0, "y": 0}, {"x": 10, "y": 0}],
    "precio": 1,
    "desperdicio": 0,
    "origen": "manual",
    "pagina": 1,
}


def _crear_proyecto(client, token, nombre="Obra seguridad"):
    respuesta = client.post("/api/proyectos", json={"nombre": nombre}, headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["proyecto"]


def _crear_expediente(client, token, ref="SEG-1", titulo="Expediente seguridad"):
    respuesta = client.post(
        "/api/oficina/expedientes",
        json={"item": {"ref": ref, "titulo": titulo}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]


def _guardar_items(client, token, proyecto_id, items):
    respuesta = client.put(
        f"/api/proyectos/{proyecto_id}",
        json={"proyecto": {"items": items}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text


def _escenario(client, token):
    proyecto = _crear_proyecto(client, token)
    _guardar_items(client, token, proyecto["id"], [GEOMETRICO])
    expediente = _crear_expediente(client, token)
    enlace = client.put(
        f"/api/oficina/expedientes/{expediente['id']}",
        json={"item": {"obraId": proyecto["id"]}},
        headers=auth(token),
    )
    assert enlace.status_code == 200, enlace.text
    return proyecto, expediente


def _rutas(proyecto_id, expediente_id):
    return (
        ("GET", f"/api/proyectos/{proyecto_id}/bc3", None),
        ("POST", f"/api/proyectos/{proyecto_id}/bc3/import", BC3_MINIMO),
        ("POST", "/api/exportar", None),
        ("GET", f"/api/exportar/{uuid.uuid4()}", None),
        ("POST", "/api/paquete/export", {"expedienteId": expediente_id}),
        ("POST", "/api/paquete/import", {"paquete": {}}),
    )


def _peticion(client, metodo, ruta, headers, cuerpo):
    kwargs = {"headers": headers}
    if isinstance(cuerpo, dict):
        kwargs["json"] = cuerpo
    elif isinstance(cuerpo, bytes):
        kwargs["content"] = cuerpo
    return client.request(metodo, ruta, **kwargs)


def test_sin_sesion_401(client, escenario_ex14):
    proyecto = str(uuid.uuid4())
    expediente = str(uuid.uuid4())
    for metodo, ruta, cuerpo in _rutas(proyecto, expediente):
        respuesta = _peticion(client, metodo, ruta, {}, cuerpo)
        assert respuesta.status_code == 401, (metodo, ruta)


def test_usuario_de_plataforma_sin_asiento_403(client, escenario_ex14):
    proyecto = str(uuid.uuid4())
    expediente = str(uuid.uuid4())
    headers = auth(escenario_ex14.plataforma_token)
    for metodo, ruta, cuerpo in _rutas(proyecto, expediente):
        respuesta = _peticion(client, metodo, ruta, headers, cuerpo)
        assert respuesta.status_code == 403, (metodo, ruta)


@pytest.mark.parametrize("rol", ROLES_ASIENTO)
def test_mesa_bc3_y_paquete_para_todos_los_roles(client, escenario_ex14, rol):
    token = escenario_ex14.tokens[rol]
    proyecto, expediente = _escenario(client, escenario_ex14.tokens["gestor"])

    bc3 = client.get(f"/api/proyectos/{proyecto['id']}/bc3", headers=auth(token))
    assert bc3.status_code == 200
    assert bc3.content.startswith(b"~V|FIEBDC-3|")

    importado = client.post(
        f"/api/proyectos/{proyecto['id']}/bc3/import",
        content=BC3_MINIMO,
        headers=auth(token),
    )
    assert importado.status_code == 200, importado.text

    paquete = client.post(
        "/api/paquete/export",
        json={"expedienteId": expediente["id"]},
        headers=auth(token),
    )
    assert paquete.status_code == 200, paquete.text

    reimportado = client.post(
        "/api/paquete/import",
        json={"paquete": paquete.json()["paquete"]},
        headers=auth(token),
    )
    assert reimportado.status_code == 200, reimportado.text


@pytest.mark.parametrize("rol", ROLES_EXPORTACION)
def test_exportar_roles_permitidos(client, escenario_ex14, rol):
    _escenario(client, escenario_ex14.tokens["gestor"])
    respuesta = client.post("/api/exportar", headers=auth(escenario_ex14.tokens[rol]))
    assert respuesta.status_code == 200


@pytest.mark.parametrize("rol", ROLES_SIN_EXPORTACION)
def test_exportar_roles_rechazados(client, escenario_ex14, rol):
    respuesta = client.post("/api/exportar", headers=auth(escenario_ex14.tokens[rol]))
    assert respuesta.status_code == 403
    assert respuesta.json()["error"] == "ROL_SIN_ACCESO"


def test_rls_entre_asientos_y_query_ignorada(client, escenario_ex14):
    token_a = escenario_ex14.tokens["gestor"]
    token_b = escenario_ex14.b_gestor_token

    proyecto_b = _crear_proyecto(client, token_b, "Obra B")
    expediente_b = _crear_expediente(client, token_b, "SEG-B", "Expediente B")

    assert (
        client.get(
            f"/api/proyectos/{proyecto_b['id']}/bc3?asiento={ASIENTO_A}",
            headers=auth(token_a),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/proyectos/{proyecto_b['id']}/bc3/import?asiento={ASIENTO_A}",
            content=BC3_MINIMO,
            headers=auth(token_a),
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/paquete/export",
            json={"expedienteId": expediente_b["id"]},
            headers=auth(token_a),
        ).status_code
        == 404
    )

    # El ZIP del asiento A no contiene la referencia del asiento B.
    proyecto_a, _ = _escenario(client, token_a)
    alta = client.post("/api/exportar", headers=auth(token_a))
    descarga = client.get(f"/api/exportar/{alta.json()['id']}", headers=auth(token_a))
    paquete = zipfile.ZipFile(io.BytesIO(descarga.content))
    datos = json.loads(paquete.read("datos-completos.json"))
    refs = json.dumps(datos)
    assert "SEG-B" not in refs
    assert proyecto_a["id"] in refs


def test_respuestas_sin_asiento_id(client, escenario_ex14):
    token = escenario_ex14.tokens["gestor"]
    proyecto, expediente = _escenario(client, token)

    detalle = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token))
    assert "asiento" not in json.dumps(detalle.json()).lower()

    bc3 = client.get(f"/api/proyectos/{proyecto['id']}/bc3", headers=auth(token))
    assert b"asiento" not in bc3.content.lower()

    paquete = client.post(
        "/api/paquete/export",
        json={"expedienteId": expediente["id"]},
        headers=auth(token),
    ).json()["paquete"]
    assert "asiento_id" not in json.dumps(paquete)
    assert "asientoId" not in json.dumps(paquete)


def test_ledger_de_las_rutas_nuevas(client, escenario_ex14):
    token = escenario_ex14.tokens["gestor"]
    proyecto, expediente = _escenario(client, token)

    # GET BC3: sin eventos.
    client.get(f"/api/proyectos/{proyecto['id']}/bc3", headers=auth(token))
    assert [f for f in filas_ledger() if f["ruta"].endswith("/bc3")] == []

    # POST BC3 import: intent + result, módulo mesa_obra.
    client.post(
        f"/api/proyectos/{proyecto['id']}/bc3/import",
        content=BC3_MINIMO,
        headers=auth(token),
    )
    filas = [f for f in filas_ledger() if f["ruta"].endswith("/bc3/import")]
    assert [f["evento"] for f in filas] == ["intent", "result"]
    assert all(f["modulo"] == "mesa_obra" for f in filas)
    assert filas[-1]["estado"] == 200

    # POST exportar: intent + result, módulo plataforma.
    alta = client.post("/api/exportar", headers=auth(token))
    filas = [f for f in filas_ledger() if f["ruta"] == "/api/exportar"]
    assert [f["evento"] for f in filas] == ["intent", "result"]
    assert all(f["modulo"] == "plataforma" for f in filas)

    # GET descarga: sin eventos.
    client.get(f"/api/exportar/{alta.json()['id']}", headers=auth(token))
    assert [f for f in filas_ledger() if f["ruta"].startswith("/api/exportar/")] == []

    # POST paquete/export: consulta, sin eventos.
    client.post(
        "/api/paquete/export",
        json={"expedienteId": expediente["id"]},
        headers=auth(token),
    )
    assert [f for f in filas_ledger() if f["ruta"] == "/api/paquete/export"] == []

    # POST paquete/import: intent + result, módulo plataforma.
    paquete = client.post(
        "/api/paquete/export",
        json={"expedienteId": expediente["id"]},
        headers=auth(token),
    ).json()["paquete"]
    client.post("/api/paquete/import", json={"paquete": paquete}, headers=auth(token))
    filas = [f for f in filas_ledger() if f["ruta"] == "/api/paquete/import"]
    assert [f["evento"] for f in filas] == ["intent", "result"]
    assert all(f["modulo"] == "plataforma" for f in filas)

    with engine.connect() as connection:
        payloads = [
            fila["payload"]
            for fila in connection.execute(
                text(
                    "SELECT payload FROM auditoria_eventos "
                    "WHERE ruta IN ('/api/exportar', '/api/paquete/import') "
                    "ORDER BY seq"
                )
            ).mappings()
        ]
    for payload in payloads:
        assert set(payload or {}) <= {"duracion_ms"}


def test_bc3_invalido_con_linea_y_motivo(client, escenario_ex14):
    token = escenario_ex14.tokens["gestor"]
    proyecto, _ = _escenario(client, token)
    roto = b"~V|FIEBDC-3|3|0|0|X|#\r\n~C|1.1|Partida|ud\r\n~P|1.1|abc|||09102026\r\n"

    respuesta = client.post(
        f"/api/proyectos/{proyecto['id']}/bc3/import",
        content=roto,
        headers=auth(token),
    )
    assert respuesta.status_code == 400
    cuerpo = respuesta.json()
    assert cuerpo["error"] == "BC3_INVALIDO"
    assert cuerpo["linea"] == 3
    assert "no es un número" in cuerpo["motivo"]


def test_limites_estables(client, escenario_ex14, monkeypatch):
    token = escenario_ex14.tokens["gestor"]
    proyecto, _ = _escenario(client, token)

    respuesta = client.post(
        f"/api/proyectos/{proyecto['id']}/bc3/import",
        content=b"x" * (5 * 1024 * 1024 + 1),
        headers=auth(token),
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "BC3_DEMASIADO_GRANDE"

    respuesta = client.post(
        "/api/paquete/import",
        content=b"x" * (10 * 1024 * 1024 + 1),
        headers={**auth(token), "Content-Type": "application/json"},
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PAQUETE_DEMASIADO_GRANDE"

    monkeypatch.setattr(exportacion, "MAX_ZIP_BYTES", 1)
    respuesta = client.post("/api/exportar", headers=auth(token))
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "EXPORTACION_DEMASIADO_GRANDE"


def test_limite_de_items_en_bc3_y_paquete(client, escenario_ex14):
    token = escenario_ex14.tokens["gestor"]
    proyecto, _ = _escenario(client, token)

    lineas = ["~V|FIEBDC-3|3|0|0|X|#", "~C|1|CAPITULO|#"]
    for indice in range(5001):
        codigo = f"1.{indice + 1}"
        lineas.extend(
            [
                f"~C|{codigo}|Partida {indice}|ud",
                f"~P|{codigo}|1.000|||09102026",
                f"~M|{codigo}|1|1|1||1.000|1.000|1.000|1.000||",
            ]
        )
    contenido = ("\r\n".join(lineas) + "\r\n").encode("cp1252")
    respuesta = client.post(
        f"/api/proyectos/{proyecto['id']}/bc3/import",
        content=contenido,
        headers=auth(token),
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "BC3_DEMASIADO_GRANDE"

    paquete = {
        "formato": "obra-paquete/1",
        "expediente": {
            "id": str(uuid.uuid4()),
            "ref": "BULK",
            "titulo": "Paquete masivo",
        },
        "proyecto": {"items": [{} for _ in range(5001)]},
        "evidencias": [],
        "bcf": {"topics": []},
    }
    respuesta = client.post(
        "/api/paquete/import",
        json={"paquete": paquete},
        headers=auth(token),
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PAQUETE_DEMASIADO_GRANDE"


def test_nombres_del_zip_sin_path_traversal(client, escenario_ex14):
    token = escenario_ex14.tokens["gestor"]
    _escenario(client, token)
    alta = client.post("/api/exportar", headers=auth(token))
    descarga = client.get(f"/api/exportar/{alta.json()['id']}", headers=auth(token))
    paquete = zipfile.ZipFile(io.BytesIO(descarga.content))
    for nombre in paquete.namelist():
        assert nombre == nombre.replace("\\", "/")
        assert not nombre.startswith("/")
        assert ".." not in nombre.split("/")

    assert exportacion.nombre_seguro("../../etc/passwd", "respaldo") == "passwd"
