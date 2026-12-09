"""EX-14 · exportación global en ZIP con descarga única.

Fija el contrato de ``POST /api/exportar`` y ``GET /api/exportar/{id}``: CSV
de las colecciones de negocio, BC3 por proyecto, DOCX por expediente,
``datos-completos.json``, roles socio/estudio/gestor, exclusión de los datos del
estudio para el socio, descarga única, caducidad y límites. El ZIP vive en
memoria (un trabajador) y nunca toca PostgreSQL ni un volumen.
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile

import pytest
from ex14_soporte import (
    ASIENTO_A,
    ROLES_EXPORTACION,
    ROLES_SIN_EXPORTACION,
    auth,
    crear_estudio_datos,
)

from app.services import exportacion

NOMBRE_ESTUDIO = "Estudio Secreto Ñandú"

GEOMETRICO = {
    "tipo": "longitud",
    "etiqueta": "Muro dibujado",
    "puntos": [{"x": 0, "y": 0}, {"x": 100, "y": 0}],
    "precio": 10,
    "desperdicio": 0,
    "origen": "manual",
    "pagina": 1,
}

PARTIDA_BC3 = {
    "tipo": "bc3",
    "etiqueta": "Partida BC3 importada",
    "puntos": [],
    "precio": 5,
    "desperdicio": 0,
    "origen": "bc3",
    "ref": "bc3:1.1",
    "cantidad": 2,
    "unidad": "ud",
    "pagina": 1,
}


def _crear_cliente(client, token, nombre="Cliente export"):
    respuesta = client.post(
        "/api/oficina/clientes",
        json={"item": {"nombre": nombre}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]


def _crear_expediente(client, token, ref, titulo, **extra):
    respuesta = client.post(
        "/api/oficina/expedientes",
        json={"item": {"ref": ref, "titulo": titulo, **extra}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]


def _crear_proyecto(client, token, nombre="Obra export"):
    respuesta = client.post("/api/proyectos", json={"nombre": nombre}, headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["proyecto"]


def _guardar_items(client, token, proyecto_id, items):
    respuesta = client.put(
        f"/api/proyectos/{proyecto_id}",
        json={"proyecto": {"items": items}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def _escenario_completo(client, token):
    cliente = _crear_cliente(client, token)
    proyecto = _crear_proyecto(client, token)
    _guardar_items(client, token, proyecto["id"], [GEOMETRICO, PARTIDA_BC3])
    expediente = _crear_expediente(
        client,
        token,
        "EXP-14-1",
        "Expediente de exportación",
        clienteId=cliente["id"],
    )
    return cliente, proyecto, expediente


def _descargar(client, token, export_id):
    return client.get(f"/api/exportar/{export_id}", headers=auth(token))


def _zip(contenido: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(contenido))


def _json_del_zip(paquete: zipfile.ZipFile) -> dict:
    return json.loads(paquete.read("datos-completos.json").decode("utf-8"))


def _sin_asiento(valor):
    if isinstance(valor, dict):
        for clave, contenido in valor.items():
            assert clave not in {"asiento_id", "asientoId"}, clave
            _sin_asiento(contenido)
    elif isinstance(valor, list):
        for contenido in valor:
            _sin_asiento(contenido)


def _todos_los_bytes(paquete: zipfile.ZipFile) -> bytes:
    return b"".join(paquete.read(nombre) for nombre in paquete.namelist())


def test_exportar_zip_completo_y_descarga_unica(client, escenario_ex14):
    token = escenario_ex14.tokens["socio"]
    _escenario_completo(client, token)
    crear_estudio_datos(ASIENTO_A, NOMBRE_ESTUDIO)

    alta = client.post("/api/exportar", headers=auth(token))
    assert alta.status_code == 200, alta.text
    cuerpo = alta.json()
    assert cuerpo["ok"] is True
    export_id = cuerpo["id"]
    uuid.UUID(export_id)
    assert cuerpo["tamanoKB"] > 0
    assert cuerpo["bc3"] == 1

    descarga = _descargar(client, token, export_id)
    assert descarga.status_code == 200
    assert descarga.headers["content-type"] == "application/zip"
    assert "attachment" in descarga.headers["content-disposition"]
    assert descarga.headers["cache-control"] == "no-store"

    paquete = _zip(descarga.content)
    nombres = paquete.namelist()
    assert "datos-completos.json" in nombres
    assert "clientes.csv" in nombres
    assert "expedientes.csv" in nombres
    assert "proyectos.csv" in nombres
    assert "mediciones.csv" in nombres
    assert any(nombre.endswith(".bc3") for nombre in nombres)
    assert any(nombre.endswith(".docx") for nombre in nombres)

    # Sin path traversal: los nombres los genera el servidor.
    for nombre in nombres:
        assert not nombre.startswith("/")
        assert ".." not in nombre.split("/")
        assert "\\" not in nombre

    datos = _json_del_zip(paquete)
    assert set(datos) == set(exportacion.EXPORTABLES)
    assert len(datos["expedientes"]) == 1
    assert len(datos["proyectos"]) == 1
    assert len(datos["mediciones"]) == 2
    _sin_asiento(datos)

    csv_expedientes = paquete.read("expedientes.csv").decode("utf-8-sig")
    cabecera = csv_expedientes.splitlines()[0]
    assert cabecera.startswith("id;")
    assert "ref" in cabecera
    assert "asiento_id" not in cabecera
    assert '"EXP-14-1"' in csv_expedientes
    assert '"Expediente de exportación"' in csv_expedientes

    bc3_nombre = next(nombre for nombre in nombres if nombre.endswith(".bc3"))
    bc3 = paquete.read(bc3_nombre).decode("cp1252")
    assert bc3.startswith("~V|FIEBDC-3|")
    assert "Muro dibujado" in bc3
    assert "Partida BC3 importada" in bc3
    assert len([linea for linea in bc3.split("\r\n") if linea.startswith("~P|")]) == 2

    docx_nombre = next(nombre for nombre in nombres if nombre.endswith(".docx"))
    docx = _zip(paquete.read(docx_nombre))
    assert "[Content_Types].xml" in docx.namelist()
    documento = docx.read("word/document.xml").decode("utf-8")
    assert "EXP-14-1" in documento
    assert "Expediente de exportación" in documento

    # Descarga única: otro asiento no la consume y la segunda del propio no existe.
    ajena = _descargar(client, escenario_ex14.b_gestor_token, export_id)
    assert ajena.status_code == 404
    assert ajena.json()["error"] == "EXPORTACION_NO_EXISTE"

    segunda = _descargar(client, token, export_id)
    assert segunda.status_code == 404
    assert segunda.json()["error"] == "EXPORTACION_NO_EXISTE"


def test_exportar_socio_no_contiene_datos_del_estudio(client, escenario_ex14):
    _escenario_completo(client, escenario_ex14.tokens["socio"])
    crear_estudio_datos(ASIENTO_A, NOMBRE_ESTUDIO)

    alta_socio = client.post("/api/exportar", headers=auth(escenario_ex14.tokens["socio"]))
    descarga_socio = _descargar(client, escenario_ex14.tokens["socio"], alta_socio.json()["id"])
    paquete_socio = _zip(descarga_socio.content)
    datos_socio = _json_del_zip(paquete_socio)
    assert "estudio_datos" not in datos_socio
    assert NOMBRE_ESTUDIO.encode("utf-8") not in _todos_los_bytes(paquete_socio)

    alta_estudio = client.post("/api/exportar", headers=auth(escenario_ex14.tokens["estudio"]))
    descarga_estudio = _descargar(
        client, escenario_ex14.tokens["estudio"], alta_estudio.json()["id"]
    )
    paquete_estudio = _zip(descarga_estudio.content)
    datos_estudio = _json_del_zip(paquete_estudio)
    assert "estudio_datos" in datos_estudio
    assert datos_estudio["estudio_datos"][0]["nombre"] == NOMBRE_ESTUDIO
    assert NOMBRE_ESTUDIO.encode("utf-8") in _todos_los_bytes(paquete_estudio)


@pytest.mark.parametrize("rol", ROLES_EXPORTACION)
def test_exportar_permite_socio_estudio_gestor(client, escenario_ex14, rol):
    _escenario_completo(client, escenario_ex14.tokens["gestor"])
    respuesta = client.post("/api/exportar", headers=auth(escenario_ex14.tokens[rol]))
    assert respuesta.status_code == 200, respuesta.text


@pytest.mark.parametrize("rol", ROLES_SIN_EXPORTACION)
def test_exportar_rechaza_roles_sin_permiso(client, escenario_ex14, rol):
    respuesta = client.post("/api/exportar", headers=auth(escenario_ex14.tokens[rol]))
    assert respuesta.status_code == 403
    assert respuesta.json()["error"] == "ROL_SIN_ACCESO"


def test_exportar_caducidad_ttl(client, escenario_ex14, monkeypatch):
    token = escenario_ex14.tokens["gestor"]
    _escenario_completo(client, token)
    monkeypatch.setattr(exportacion, "TTL_SEGUNDOS", 0.0)

    alta = client.post("/api/exportar", headers=auth(token))
    assert alta.status_code == 200
    descarga = _descargar(client, token, alta.json()["id"])
    assert descarga.status_code == 404
    assert descarga.json()["error"] == "EXPORTACION_CADUCADA"


def test_exportar_limite_docx(client, escenario_ex14, monkeypatch):
    token = escenario_ex14.tokens["gestor"]
    for indice in range(3):
        _crear_expediente(client, token, f"DOCX-{indice}", f"Expediente {indice}")
    monkeypatch.setattr(exportacion, "MAX_DOCX", 2)

    alta = client.post("/api/exportar", headers=auth(token))
    descarga = _descargar(client, token, alta.json()["id"])
    paquete = _zip(descarga.content)
    assert len([n for n in paquete.namelist() if n.endswith(".docx")]) == 2


def test_exportar_limite_zip(client, escenario_ex14, monkeypatch):
    token = escenario_ex14.tokens["gestor"]
    _escenario_completo(client, token)
    monkeypatch.setattr(exportacion, "MAX_ZIP_BYTES", 1)

    respuesta = client.post("/api/exportar", headers=auth(token))
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "EXPORTACION_DEMASIADO_GRANDE"


def test_exportar_lista_fija_y_sin_tablas_sensibles(client, escenario_ex14):
    token = escenario_ex14.tokens["gestor"]
    _escenario_completo(client, token)
    crear_estudio_datos(ASIENTO_A, NOMBRE_ESTUDIO)

    alta = client.post("/api/exportar", headers=auth(token))
    paquete = _zip(_descargar(client, token, alta.json()["id"]).content)
    nombres = set(paquete.namelist())

    assert set(exportacion.EXPORTABLES) == {
        "clientes",
        "expedientes",
        "encargos",
        "tareas",
        "actas",
        "ordenes",
        "certificaciones",
        "licencias",
        "honorarios",
        "peritaciones",
        "lecciones",
        "apuntes",
        "backlog",
        "horas",
        "diario_obra",
        "economia",
        "politica_precio",
        "proyectos",
        "mediciones",
        "planos",
    }
    assert exportacion.EXPORTABLES_ESTUDIO == ("estudio_datos",)

    prohibidas = {
        "users.csv",
        "auditoria_eventos.csv",
        "asientos.csv",
        "modulos_contrato.csv",
        "calendario.csv",
        "diagnostico_codigos.csv",
        "diagnostico_respuestas.csv",
        "formulario2_codigos.csv",
        "formulario2_respuestas.csv",
        "formulario_accesos.csv",
        "diario_adjuntos.csv",
        "bcf_modelos.csv",
        "cad_dxf.csv",
        "freecad_modelos.csv",
        "panel_precio.csv",
    }
    assert nombres.isdisjoint(prohibidas)
    assert not any(nombre.endswith((".png", ".jpg", ".webp", ".pdf", ".ifc")) for nombre in nombres)
