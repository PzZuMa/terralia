"""EX-14 · paquete de obra ``obra-paquete/1`` (export e import).

Fija el contrato del paquete JSON: origen con el código humano del asiento,
expediente con su ``obraId``, proyecto con items, evidencias del expediente
(EX-19; vacías si no hay), topics BCF opcionales, manifiesto con
fuentes/conteos/límites y sin ``asiento_id`` ni secretos. La importación
deduplica por id, crea un proyecto nuevo en el asiento destino, normaliza los
items con la mesa y no sobrescribe nada. Sin sidecar BCF el paquete sale con
``topics: []``; con el sidecar falso de EX-12 se comprueban creación y
deduplicación por ``clash_ref``.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime

from ex14_soporte import ASIENTO_A, auth
from sqlalchemy import text

from app.database.base import engine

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


def _crear_expediente(client, token, ref="PAQ-1", titulo="Expediente paquete"):
    respuesta = client.post(
        "/api/oficina/expedientes",
        json={"item": {"ref": ref, "titulo": titulo}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]


def _crear_proyecto(client, token, nombre="Obra paquete"):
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


def _enlazar_obra(client, token, expediente_id, proyecto_id):
    respuesta = client.put(
        f"/api/oficina/expedientes/{expediente_id}",
        json={"item": {"obraId": proyecto_id}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]


def _escenario(client, token):
    proyecto = _crear_proyecto(client, token)
    _guardar_items(client, token, proyecto["id"], [GEOMETRICO, PARTIDA_BC3])
    expediente = _crear_expediente(client, token)
    _enlazar_obra(client, token, expediente["id"], proyecto["id"])
    return expediente, proyecto


def _exportar(client, token, expediente_id):
    respuesta = client.post(
        "/api/paquete/export",
        json={"expedienteId": expediente_id},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["paquete"]


def _importar(client, token, paquete):
    return client.post("/api/paquete/import", json={"paquete": paquete}, headers=auth(token))


def _sin_asiento(valor):
    if isinstance(valor, dict):
        for clave, contenido in valor.items():
            assert clave not in {"asiento_id", "asientoId"}, clave
            _sin_asiento(contenido)
    elif isinstance(valor, list):
        for contenido in valor:
            _sin_asiento(contenido)


def _contar(tabla: str, asiento_id: uuid.UUID | None = None) -> int:
    with engine.connect() as connection:
        if asiento_id is None:
            return connection.execute(text(f"SELECT count(*) FROM {tabla}")).scalar_one()
        return connection.execute(
            text(f"SELECT count(*) FROM {tabla} WHERE asiento_id = :asiento"),
            {"asiento": str(asiento_id)},
        ).scalar_one()


def _ledger_de(ruta: str) -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT evento, metodo, ruta, estado, modulo "
                    "FROM auditoria_eventos WHERE ruta = :ruta ORDER BY seq"
                ),
                {"ruta": ruta},
            ).mappings()
        ]


def test_exportar_paquete_contrato(client, escenario_ex14, sin_sidecar):
    token = escenario_ex14.tokens["gestor"]
    expediente, proyecto = _escenario(client, token)

    paquete = _exportar(client, token, expediente["id"])

    assert paquete["formato"] == "obra-paquete/1"
    datetime.fromisoformat(paquete["generado"].replace("Z", "+00:00"))
    assert paquete["origen"] == {
        "asiento": "PAQ-A",
        "etiqueta": "Asiento paquete A",
        "expedienteId": expediente["id"],
    }
    assert paquete["expediente"]["id"] == expediente["id"]
    assert paquete["expediente"]["ref"] == "PAQ-1"
    assert paquete["expediente"]["titulo"] == "Expediente paquete"
    assert paquete["expediente"]["obraId"] == proyecto["id"]

    assert paquete["proyecto"]["id"] == proyecto["id"]
    assert len(paquete["proyecto"]["items"]) == 2
    assert paquete["proyecto"]["items"][0]["puntos"] == GEOMETRICO["puntos"]
    assert paquete["proyecto"]["items"][1]["ref"] == "bc3:1.1"
    assert paquete["proyecto"]["items"][1]["tipo"] == "bc3"

    assert paquete["evidencias"] == []
    assert paquete["bcf"] == {"obraIdOriginal": proyecto["id"], "topics": []}
    assert paquete["manifiesto"]["conteos"] == {
        "evidencias": 0,
        "topics": 0,
        "proyecto": 1,
    }
    assert "oficina/expedientes" in paquete["manifiesto"]["fuentes"]
    assert f"proyectos/{proyecto['id']}" in paquete["manifiesto"]["fuentes"]
    assert "oficina/evidencias" in paquete["manifiesto"]["fuentes"]
    assert "viewpoints" in paquete["manifiesto"]["limitaciones"]

    _sin_asiento(paquete)
    serializado = json.dumps(paquete)
    assert "SECRET_KEY" not in serializado
    assert "DATABASE_URL" not in serializado
    assert "auditoria_eventos" not in serializado
    assert "password" not in serializado.lower()

    # POST /api/paquete/export es consulta: no deja ledger.
    assert _ledger_de("/api/paquete/export") == []


def test_exportar_paquete_expediente_ajeno_404(client, escenario_ex14, sin_sidecar):
    token = escenario_ex14.tokens["gestor"]
    expediente, _ = _escenario(client, token)

    ajena = client.post(
        "/api/paquete/export",
        json={"expedienteId": expediente["id"]},
        headers=auth(escenario_ex14.b_gestor_token),
    )
    assert ajena.status_code == 404
    assert ajena.json()["error"] == "EXPEDIENTE_NO_EXISTE"

    inexistente = client.post(
        "/api/paquete/export",
        json={"expedienteId": str(uuid.uuid4())},
        headers=auth(token),
    )
    assert inexistente.status_code == 404
    assert inexistente.json()["error"] == "EXPEDIENTE_NO_EXISTE"


def test_importar_paquete_mismo_asiento_dedupe(client, escenario_ex14, sin_sidecar):
    token = escenario_ex14.tokens["gestor"]
    expediente, proyecto = _escenario(client, token)
    paquete = _exportar(client, token, expediente["id"])

    respuesta = _importar(client, token, paquete)
    assert respuesta.status_code == 200, respuesta.text
    resultado = respuesta.json()
    assert resultado["ok"] is True
    assert resultado["omitidos"]["expediente"] is True
    assert resultado["importado"].get("expediente") is not True
    assert resultado["importado"]["proyectoId"] is None
    assert resultado["importado"]["topics"] == 0

    assert _contar("expedientes", ASIENTO_A) == 1
    assert _contar("proyectos", ASIENTO_A) == 1

    # Reimportar tampoco duplica ni sobrescribe.
    otra = _importar(client, token, paquete)
    assert otra.status_code == 200
    assert _contar("expedientes", ASIENTO_A) == 1
    assert _contar("proyectos", ASIENTO_A) == 1


def test_importar_paquete_en_otro_asiento_crea_proyecto_nuevo(client, escenario_ex14, sin_sidecar):
    token = escenario_ex14.tokens["gestor"]
    expediente, proyecto = _escenario(client, token)
    paquete = _exportar(client, token, expediente["id"])

    destino = escenario_ex14.b_gestor_token
    respuesta = _importar(client, destino, paquete)
    assert respuesta.status_code == 200, respuesta.text
    resultado = respuesta.json()
    assert resultado["importado"]["expediente"] is True
    assert resultado["importado"]["proyectoId"] not in (None, proyecto["id"])

    lista = client.get("/api/oficina/expedientes", headers=auth(destino))
    expedientes_b = lista.json()["items"]
    assert len(expedientes_b) == 1
    # El UUID del paquete ya existe en el asiento origen y RLS lo oculta: el
    # destino recibe un UUID nuevo para no chocar con la PK global.
    assert expedientes_b[0]["id"] != expediente["id"]
    assert expedientes_b[0]["obraId"] == resultado["importado"]["proyectoId"]

    detalle = client.get(
        f"/api/proyectos/{resultado['importado']['proyectoId']}",
        headers=auth(destino),
    )
    assert detalle.status_code == 200
    items = detalle.json()["proyecto"]["items"]
    assert len(items) == 2
    assert items[0]["tipo"] == "longitud"
    assert items[0]["puntos"] == GEOMETRICO["puntos"]
    assert items[1]["tipo"] == "bc3"
    assert items[1]["ref"] == "bc3:1.1"
    assert items[1]["cantidad"] == 2
    assert items[1]["unidad"] == "ud"

    assert _contar("expedientes", ASIENTO_A) == 1
    assert _contar("proyectos", ASIENTO_A) == 1


def test_importar_paquete_invalido(client, escenario_ex14, sin_sidecar):
    token = escenario_ex14.tokens["gestor"]
    expediente, _ = _escenario(client, token)

    for cuerpo in ({}, {"paquete": {}}, {"paquete": {"formato": "otro"}}):
        respuesta = client.post("/api/paquete/import", json=cuerpo, headers=auth(token))
        assert respuesta.status_code == 400
        assert respuesta.json()["error"] == "PAQUETE_INVALIDO"

    paquete = _exportar(client, token, expediente["id"])
    sin_id = json.loads(json.dumps(paquete))
    sin_id["expediente"].pop("id")
    respuesta = _importar(client, token, sin_id)
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "PAQUETE_INVALIDO"

    roto = json.loads(json.dumps(paquete))
    roto["proyecto"]["items"][0] = {"tipo": "longitud", "puntos": []}
    respuesta = _importar(client, escenario_ex14.b_gestor_token, roto)
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "MEDICION_INVALIDA"


def test_importar_paquete_demasiado_grande(client, escenario_ex14, sin_sidecar):
    respuesta = client.post(
        "/api/paquete/import",
        content=b"x" * (10 * 1024 * 1024 + 1),
        headers={**auth(escenario_ex14.tokens["gestor"]), "Content-Type": "application/json"},
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PAQUETE_DEMASIADO_GRANDE"


def test_importar_paquete_integra_evidencias(client, escenario_ex14, sin_sidecar):
    """EX-19: las evidencias del paquete se importan con dedupe por id."""
    token = escenario_ex14.tokens["gestor"]
    expediente, _ = _escenario(client, token)
    paquete = _exportar(client, token, expediente["id"])
    evidencia_id = str(uuid.uuid4())
    paquete["evidencias"] = [
        {
            "id": evidencia_id,
            "tipo": "consulta",
            "norm_id": "BOE-A-2021-20916",
            "article": "72",
            "resumen": "Evidencia del paquete",
            "payload": {"pregunta_original": "¿Pregunta?"},
            "revision": "vigente",
            "generacion": "g1",
            "dossier": True,
            "certificado_id": None,
            "ifc_model_id": None,
            "ifc_guid": None,
        }
    ]

    primera = _importar(client, escenario_ex14.b_gestor_token, paquete)
    assert primera.status_code == 200, primera.text
    resultado = primera.json()
    assert resultado["importado"]["evidencias"] == 1
    assert resultado["omitidos"]["evidencias"] == 0

    segunda = _importar(client, escenario_ex14.b_gestor_token, paquete)
    assert segunda.status_code == 200, segunda.text
    assert segunda.json()["importado"]["evidencias"] == 0
    assert segunda.json()["omitidos"]["evidencias"] == 1

    with engine.connect() as connection:
        filas = (
            connection.execute(text("SELECT id, tipo, resumen, dossier FROM evidencias"))
            .mappings()
            .all()
        )
    assert [dict(fila) for fila in filas] == [
        {
            "id": uuid.UUID(evidencia_id),
            "tipo": "consulta",
            "resumen": "Evidencia del paquete",
            "dossier": True,
        }
    ]


def test_paquete_con_sidecar_exporta_e_importa_topics(client, escenario_ex14, sidecar_falso):
    token = escenario_ex14.tokens["gestor"]
    expediente, proyecto = _escenario(client, token)
    sidecar_falso.respuestas[("GET", f"/bcf/3.0/projects/{proyecto['id']}/topics")] = (
        200,
        "application/json; charset=utf-8",
        json.dumps(
            [
                {
                    "guid": "t-1",
                    "title": "Revisión BCF",
                    "topic_type": "Issue",
                    "topic_status": "Open",
                    "labels": ["estructura"],
                    "description": "desc",
                    "clash_ref": "clash-existente",
                }
            ]
        ).encode("utf-8"),
    )

    paquete = _exportar(client, token, expediente["id"])
    assert len(paquete["bcf"]["topics"]) == 1
    assert paquete["bcf"]["topics"][0]["title"] == "Revisión BCF"
    assert paquete["manifiesto"]["conteos"]["topics"] == 1

    # Deduplicación dentro del propio paquete: mismo clash_ref dos veces.
    paquete["bcf"]["topics"] = [
        {"title": "Choque 1", "clash_ref": "choque-1", "topic_type": "Issue"},
        {"title": "Choque 2", "clash_ref": "choque-1", "topic_type": "Issue"},
    ]
    sidecar_falso.guardar_topics = True

    respuesta = _importar(client, escenario_ex14.b_gestor_token, paquete)
    assert respuesta.status_code == 200, respuesta.text
    resultado = respuesta.json()
    assert resultado["importado"]["topics"] == 1
    assert resultado["omitidos"]["topics"] == 1

    creados = [
        p for p in sidecar_falso.peticiones if p.metodo == "POST" and p.ruta.endswith("/topics")
    ]
    assert len(creados) == 1
    assert creados[0].cabeceras["x-api-key"] == sidecar_falso.clave
    assert "clave-sidecar" not in json.dumps(resultado)

    proyectos_sidecar = [
        p for p in sidecar_falso.peticiones if p.metodo == "POST" and p.ruta == "/bcf/3.0/projects"
    ]
    assert len(proyectos_sidecar) == 1


def test_paquete_sin_sidecar_no_falla_y_topics_vacios(client, escenario_ex14, sin_sidecar):
    token = escenario_ex14.tokens["gestor"]
    expediente, _ = _escenario(client, token)
    paquete = _exportar(client, token, expediente["id"])
    assert paquete["bcf"]["topics"] == []

    paquete["bcf"]["topics"] = [{"title": "Ignorado sin sidecar", "clash_ref": "c"}]
    respuesta = _importar(client, escenario_ex14.b_gestor_token, paquete)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["importado"]["topics"] == 0
