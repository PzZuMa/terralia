"""EX-19 · evidencias normativas: CRUD, anclas, revisión derivada y paquete.

Las evidencias pertenecen al asiento y se anclan a expediente/obra/modelo/GUID.
La revisión por cambio de corpus **se deriva** comparando la generación guardada
con la actual: nunca se afirma ni se guarda ``pendiente_revision``. El payload
solo admite una lista blanca acotada y jamás la respuesta cruda del sidecar.

Se cubre además la integración estricta con EX-14 (paquete con dedupe) y EX-15
(sección aditiva de evidencias ``dossier=true``), el archivo opcional en
Paperless/Gotenberg (501 sin configuración, nunca simulado) y el gate humano de
borrado.
"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import text
from urbalex_soporte import (
    ARTICULO,
    CERTIFICADO_ID,
    EVIDENCIA_ID,
    EVIDENCIA_TEXTO,
    NORMA,
    SECRETO_PAPERLESS,
    auth,
    confirmar,
)

from app.database.base import engine


def _crear(client, token, **cuerpo):
    return client.post("/api/evidencias", json=cuerpo, headers=auth(token))


def _crear_ok(client, token, **cuerpo):
    respuesta = _crear(client, token, **cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["evidencia"]


def _listar(client, token, **params):
    respuesta = client.get("/api/evidencias", params=params, headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def _actualizar(client, token, evidencia_id, **cuerpo):
    return client.put(f"/api/evidencias/{evidencia_id}", json=cuerpo, headers=auth(token))


def _borrar(client, token, evidencia_id, confirmado=True):
    cabeceras = auth(token)
    if confirmado:
        cabeceras = confirmar(cabeceras)
    return client.delete(f"/api/evidencias/{evidencia_id}", headers=cabeceras)


def _limpiar_generacion() -> None:
    from app.services.urbalex import evidencias as servicio

    servicio.limpiar_cache()


# ---------------------------------------------------------------------------
# CRUD y contrato
# ---------------------------------------------------------------------------


def test_crear_consulta_y_listar(client, escenario_urbalex, urbalex_configurado):
    evidencia = _crear_ok(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="consulta",
        expedienteId=escenario_urbalex.expediente_id,
        obraId=escenario_urbalex.proyecto_id,
        norm_id=NORMA,
        article=ARTICULO,
        resumen="x" * 400,
        payload={
            "pregunta_original": "¿Qué actuaciones se permiten en suelo rústico?",
            "pregunta_usada": "¿Qué actuaciones se permiten en suelo rústico?",
            "abstencion": False,
            "result_type": "norma",
            "checked_at": "2026-10-21T09:30:00Z",
        },
    )
    assert evidencia["tipo"] == "consulta"
    assert evidencia["expedienteId"] == escenario_urbalex.expediente_id
    assert evidencia["obraId"] == escenario_urbalex.proyecto_id
    assert evidencia["norm_id"] == NORMA
    assert evidencia["article"] == ARTICULO
    assert len(evidencia["resumen"]) == 300
    assert evidencia["revision"] == "vigente"
    assert evidencia["revision_efectiva"] == "vigente"
    assert evidencia["generacion"] == "g1"
    assert evidencia["dossier"] is False
    assert evidencia["payload"]["pregunta_original"]
    assert "asiento_id" not in json.dumps(evidencia)

    datos = _listar(
        client,
        escenario_urbalex.tokens["gestor"],
        expedienteId=escenario_urbalex.expediente_id,
    )
    assert datos["ok"] is True
    assert datos["generacion_actual"] == "g1"
    assert [item["id"] for item in datos["evidencias"]] == [evidencia["id"]]


def test_revision_efectiva_se_deriva_de_la_generacion(
    client, escenario_urbalex, urbalex_configurado
):
    evidencia = _crear_ok(
        client, escenario_urbalex.tokens["gestor"], tipo="vigencia", norm_id=NORMA
    )
    assert evidencia["revision_efectiva"] == "vigente"

    urbalex_configurado.servidor.generacion = "g2"
    _limpiar_generacion()
    datos = _listar(client, escenario_urbalex.tokens["gestor"])
    assert datos["generacion_actual"] == "g2"
    assert datos["evidencias"][0]["revision_efectiva"] == "pendiente_revision"

    revisada = _actualizar(
        client,
        escenario_urbalex.tokens["gestor"],
        evidencia["id"],
        revision="revisada",
    )
    assert revisada.status_code == 200, revisada.text
    assert revisada.json()["evidencia"]["revision"] == "revisada"

    urbalex_configurado.servidor.generacion = "g3"
    _limpiar_generacion()
    datos = _listar(client, escenario_urbalex.tokens["gestor"])
    assert datos["evidencias"][0]["revision_efectiva"] == "revisada"


def test_sin_sidecar_la_revision_no_se_inventa(client, escenario_urbalex, sin_urbalex):
    evidencia = _crear_ok(
        client, escenario_urbalex.tokens["gestor"], tipo="vigencia", norm_id=NORMA
    )
    assert evidencia["generacion"] is None
    datos = _listar(client, escenario_urbalex.tokens["gestor"])
    assert datos["generacion_actual"] is None
    assert datos["evidencias"][0]["revision_efectiva"] == "vigente"


def test_payload_solo_lista_blanca(client, escenario_urbalex, urbalex_configurado):
    evidencia = _crear_ok(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="consulta",
        resumen="Consulta",
        payload={
            "pregunta_original": "¿Pregunta original?",
            "pregunta_usada": "¿Pregunta usada?",
            "q": "atajo",
            "abstencion": False,
            "result_type": "norma",
            "confidence": 0.9,
            "verification": "official_norm",
            "derogada": False,
            "afectaciones": ["Disposición derogatoria"],
            "checked_at": "2026-10-21T09:30:00Z",
            "avisos": ["aviso uno"],
            "fuentes": [
                {
                    "id": EVIDENCIA_ID,
                    "titulo": "Ley 7/2021",
                    "localizador": "art. 72",
                    "extracto": EVIDENCIA_TEXTO,
                    "url": "https://www.boe.es/buscar/act.php?id=BOE-A-2021-20916",
                },
                {
                    "id": "E2",
                    "titulo": "Fuente con URL no segura",
                    "url": "http://interno.example/privado",
                },
            ],
            # Todo esto se descarta:
            "respuesta_cruda": "texto completo del sidecar",
            "resultado": {"primary_evidence": ["crudo"]},
            "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
            "url": "https://interno.example/SECRETO",
        },
    )
    payload = evidencia["payload"]
    assert set(payload) <= {
        "pregunta_original",
        "pregunta_usada",
        "q",
        "abstencion",
        "result_type",
        "confidence",
        "verification",
        "derogada",
        "afectaciones",
        "checked_at",
        "avisos",
        "fuentes",
    }
    assert "respuesta_cruda" not in payload
    assert "resultado" not in payload
    assert "internal" not in payload
    assert "url" not in payload
    assert payload["fuentes"][0]["url"].startswith("https://")
    assert len(payload["fuentes"]) == 1
    serializado = json.dumps(evidencia)
    assert "SECRETO-INTERNO" not in serializado
    assert "texto completo del sidecar" not in serializado


def test_payload_acotado_en_extractos_y_afectaciones(
    client, escenario_urbalex, urbalex_configurado
):
    evidencia = _crear_ok(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="consulta",
        payload={
            "fuentes": [{"id": f"E{i}", "extracto": "x" * 5000} for i in range(15)],
            "afectaciones": ["y" * 1000 for _ in range(30)],
        },
    )
    assert len(evidencia["payload"]["fuentes"]) == 10
    for fuente in evidencia["payload"]["fuentes"]:
        assert len(fuente["extracto"]) <= 3500
    assert len(evidencia["payload"]["afectaciones"]) == 10
    for afectacion in evidencia["payload"]["afectaciones"]:
        assert len(afectacion) <= 400


@pytest.mark.parametrize(
    ("cuerpo", "codigo"),
    [
        ({"tipo": "otro"}, "EVIDENCIA_INVALIDA"),
        ({"tipo": ""}, "EVIDENCIA_INVALIDA"),
        ({"tipo": "vigencia"}, "EVIDENCIA_INVALIDA"),
        ({"tipo": "vigencia", "norm_id": "BOJA-1"}, "EVIDENCIA_INVALIDA"),
        ({"tipo": "certificado", "norm_id": NORMA}, "EVIDENCIA_INVALIDA"),
        (
            {"tipo": "certificado", "norm_id": NORMA, "certificado_id": "abc"},
            "EVIDENCIA_INVALIDA",
        ),
        (
            {"tipo": "consulta", "ifc_guid": "x" * 80},
            "EVIDENCIA_INVALIDA",
        ),
        (
            {"tipo": "consulta", "ifc_model_id": "no-es-uuid"},
            "EVIDENCIA_INVALIDA",
        ),
    ],
)
def test_validaciones_de_creacion(client, escenario_urbalex, urbalex_configurado, cuerpo, codigo):
    respuesta = _crear(client, escenario_urbalex.tokens["gestor"], **cuerpo)
    assert respuesta.status_code == 422, respuesta.text
    assert respuesta.json()["error"] == codigo


def test_cuerpo_cerrado_y_campos_libres_422(client, escenario_urbalex, urbalex_configurado):
    respuesta = _crear(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="consulta",
        asiento_id=str(uuid.uuid4()),
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "EVIDENCIA_INVALIDA"


def test_anclas_ajenas_o_inexistentes_404(client, escenario_urbalex, urbalex_configurado):
    ajeno = _crear(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="consulta",
        expedienteId=escenario_urbalex.expediente_ajeno_id,
    )
    assert ajeno.status_code == 404
    assert ajeno.json()["error"] == "EXPEDIENTE_NO_EXISTE"

    obra_ajena = _crear(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="consulta",
        obraId=escenario_urbalex.proyecto_ajeno_id,
    )
    assert obra_ajena.status_code == 404
    assert obra_ajena.json()["error"] == "OBRA_NO_EXISTE"

    inexistente = _crear(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="consulta",
        expedienteId=str(uuid.uuid4()),
    )
    assert inexistente.status_code == 404
    assert inexistente.json()["error"] == "EXPEDIENTE_NO_EXISTE"


def test_filtro_por_expediente(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    _crear_ok(
        client,
        token,
        tipo="consulta",
        expedienteId=escenario_urbalex.expediente_id,
        resumen="Dentro",
    )
    _crear_ok(client, token, tipo="consulta", resumen="Suelta")

    con_filtro = _listar(client, token, expedienteId=escenario_urbalex.expediente_id)
    assert len(con_filtro["evidencias"]) == 1
    assert con_filtro["evidencias"][0]["resumen"] == "Dentro"

    sin_coincidencias = _listar(client, token, expedienteId=escenario_urbalex.expediente_ajeno_id)
    assert sin_coincidencias["evidencias"] == []


def test_actualizar_dossier_resumen_y_revision(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(client, token, tipo="consulta", resumen="Antes")
    respuesta = _actualizar(
        client,
        token,
        evidencia["id"],
        dossier=True,
        resumen="Después",
        payload={"pregunta_original": "Pregunta"},
    )
    assert respuesta.status_code == 200, respuesta.text
    actualizada = respuesta.json()["evidencia"]
    assert actualizada["dossier"] is True
    assert actualizada["resumen"] == "Después"
    assert actualizada["payload"] == {"pregunta_original": "Pregunta"}
    assert actualizada["revision"] == "vigente"


@pytest.mark.parametrize("revision", ["pendiente_revision", "otra", ""])
def test_revision_no_se_afirma(client, escenario_urbalex, urbalex_configurado, revision):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(client, token, tipo="consulta")
    respuesta = _actualizar(client, token, evidencia["id"], revision=revision)
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "EVIDENCIA_INVALIDA"


def test_put_ajeno_404(client, escenario_urbalex, urbalex_configurado):
    evidencia = _crear_ok(client, escenario_urbalex.tokens["gestor"], tipo="consulta")
    respuesta = _actualizar(
        client,
        escenario_urbalex.b_gestor_token,
        evidencia["id"],
        dossier=True,
    )
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "EVIDENCIA_NO_EXISTE"


def test_borrado_con_gate_humano(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(client, token, tipo="consulta")

    sin_confirmar = _borrar(client, token, evidencia["id"], confirmado=False)
    assert sin_confirmar.status_code == 428
    assert sin_confirmar.json()["error"] == "HUMAN_GATE_CONFIRMACION"
    assert sin_confirmar.json()["modulo"] == "urbaLex"
    assert len(_listar(client, token)["evidencias"]) == 1

    confirmado = _borrar(client, token, evidencia["id"], confirmado=True)
    assert confirmado.status_code == 200
    assert confirmado.json() == {"ok": True}
    assert _listar(client, token)["evidencias"] == []


def test_borrado_ajeno_404(client, escenario_urbalex, urbalex_configurado):
    evidencia = _crear_ok(client, escenario_urbalex.tokens["gestor"], tipo="consulta")
    respuesta = _borrar(client, escenario_urbalex.b_gestor_token, evidencia["id"])
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "EVIDENCIA_NO_EXISTE"


def test_rls_y_privilegios_de_evidencias(client, escenario_urbalex, urbalex_configurado):
    with engine.connect() as connection:
        privilegios = {
            privilegio: connection.execute(
                text("SELECT has_table_privilege('terralia_app', 'evidencias', :p)"),
                {"p": privilegio},
            ).scalar()
            for privilegio in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
        }
    assert privilegios["SELECT"] is True
    assert privilegios["INSERT"] is True
    assert privilegios["UPDATE"] is True
    assert privilegios["DELETE"] is True
    assert privilegios["TRUNCATE"] is False


# ---------------------------------------------------------------------------
# Archivo histórico (Paperless + Gotenberg opcionales)
# ---------------------------------------------------------------------------


def test_archivo_sin_certificado_400(client, escenario_urbalex, urbalex_configurado):
    evidencia = _crear_ok(client, escenario_urbalex.tokens["gestor"], tipo="consulta")
    respuesta = client.post(
        f"/api/evidencias/{evidencia['id']}/archivo",
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "SIN_CERTIFICADO"


def test_archivo_sin_configurar_501(client, escenario_urbalex, urbalex_configurado, sin_urbalex):
    evidencia = _crear_ok(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="certificado",
        norm_id=NORMA,
        certificado_id=CERTIFICADO_ID,
    )
    respuesta = client.post(
        f"/api/evidencias/{evidencia['id']}/archivo",
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 501
    assert respuesta.json()["error"] == "ARCHIVO_NO_CONFIGURADO"


def test_archivo_con_paperless_y_gotenberg(
    client, escenario_urbalex, urbalex_configurado, archivo_falso
):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(
        client,
        token,
        tipo="certificado",
        norm_id=NORMA,
        article=ARTICULO,
        certificado_id=CERTIFICADO_ID,
    )
    respuesta = client.post(f"/api/evidencias/{evidencia['id']}/archivo", headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    archivo = respuesta.json()["archivo"]
    assert len(archivo) == 1
    assert archivo[0]["papel"] == "42"
    assert archivo[0]["certificado_id"] == CERTIFICADO_ID
    assert archivo[0]["pdf_kb"] >= 1
    assert archivo_falso.documentos() == 1
    serializado = json.dumps(respuesta.json())
    assert SECRETO_PAPERLESS not in serializado
    # El certificado del sidecar se leyó por la allowlist.
    assert any(
        "/official/certificates/" in peticion.ruta
        for peticion in urbalex_configurado.servidor.peticiones
    )


# ---------------------------------------------------------------------------
# Paquete (EX-14) y dossier (EX-15)
# ---------------------------------------------------------------------------


def _exportar(client, token, expediente_id):
    respuesta = client.post(
        "/api/paquete/export",
        json={"expedienteId": expediente_id},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["paquete"]


def _importar(client, token, paquete):
    return client.post(
        "/api/paquete/import",
        json={"paquete": paquete},
        headers=auth(token),
    )


def test_paquete_exporta_evidencias_del_expediente(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(
        client,
        token,
        tipo="consulta",
        expedienteId=escenario_urbalex.expediente_id,
        obraId=escenario_urbalex.proyecto_id,
        norm_id=NORMA,
        resumen="Consulta exportable",
        payload={"pregunta_original": "¿Pregunta?", "fuentes": [{"id": "E1"}]},
    )
    _crear_ok(
        client,
        token,
        tipo="consulta",
        resumen="Evidencia sin expediente: no viaja",
    )

    paquete = _exportar(client, token, escenario_urbalex.expediente_id)
    assert paquete["manifiesto"]["conteos"]["evidencias"] == 1
    assert len(paquete["evidencias"]) == 1
    exportada = paquete["evidencias"][0]
    assert exportada["id"] == evidencia["id"]
    assert exportada["tipo"] == "consulta"
    assert exportada["norm_id"] == NORMA
    assert exportada["payload"]["pregunta_original"] == "¿Pregunta?"
    assert "asiento_id" not in json.dumps(paquete["evidencias"])
    assert "respuesta_cruda" not in json.dumps(paquete)


def test_paquete_importa_evidencias_y_deduplica(client, escenario_urbalex, urbalex_configurado):
    origen = escenario_urbalex.tokens["gestor"]
    _crear_ok(
        client,
        origen,
        tipo="consulta",
        expedienteId=escenario_urbalex.expediente_id,
        obraId=escenario_urbalex.proyecto_id,
        norm_id=NORMA,
        resumen="Evidencia importable",
    )
    paquete = _exportar(client, origen, escenario_urbalex.expediente_id)

    destino = escenario_urbalex.b_gestor_token
    primera = _importar(client, destino, paquete)
    assert primera.status_code == 200, primera.text
    resultado = primera.json()
    assert resultado["importado"]["evidencias"] == 1
    assert resultado["omitidos"]["evidencias"] == 0

    segunda = _importar(client, destino, paquete)
    assert segunda.status_code == 200, segunda.text
    assert segunda.json()["importado"]["evidencias"] == 0
    assert segunda.json()["omitidos"]["evidencias"] == 1

    importados = _listar(client, destino)["evidencias"]
    assert len(importados) == 1
    assert importados[0]["resumen"] == "Evidencia importable"
    assert importados[0]["norm_id"] == NORMA

    expedientes = client.get("/api/oficina/expedientes", headers=auth(destino)).json()["items"]
    nuevo = next(item for item in expedientes if item["ref"] == "EXP-19-1")
    assert importados[0]["expedienteId"] == nuevo["id"]
    assert importados[0]["obraId"] == nuevo["obraId"]


def test_paquete_con_evidencias_no_lista_400(client, escenario_urbalex, urbalex_configurado):
    paquete = _exportar(client, escenario_urbalex.tokens["gestor"], escenario_urbalex.expediente_id)
    paquete["evidencias"] = {"no": "es lista"}
    respuesta = _importar(client, escenario_urbalex.b_gestor_token, paquete)
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "PAQUETE_INVALIDO"


def test_dossier_incluye_solo_evidencias_dossier(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    con_dossier = _crear_ok(
        client,
        token,
        tipo="vigencia",
        expedienteId=escenario_urbalex.expediente_id,
        norm_id=NORMA,
        resumen="Vigencia incluida en dossier",
        dossier=True,
    )
    _crear_ok(
        client,
        token,
        tipo="consulta",
        expedienteId=escenario_urbalex.expediente_id,
        resumen="Consulta fuera del dossier",
        dossier=False,
    )

    respuesta = client.get(
        f"/api/proyectos/{escenario_urbalex.proyecto_id}/dossier",
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    html = respuesta.text
    assert "Normativa y jurisprudencia (evidencias UrbaLex)" in html
    assert "Vigencia incluida en dossier" in html
    assert con_dossier["norm_id"] in html
    assert "Consulta fuera del dossier" not in html
    assert "no constituyen certificación administrativa" in html


def test_dossier_escapa_el_resumen(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    _crear_ok(
        client,
        token,
        tipo="consulta",
        expedienteId=escenario_urbalex.expediente_id,
        resumen="<script>alert('x')</script>",
        dossier=True,
    )
    html = client.get(
        f"/api/proyectos/{escenario_urbalex.proyecto_id}/dossier",
        headers=auth(token),
    ).text
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html
