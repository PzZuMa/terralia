"""EX-15 · seguridad, roles, RLS, ledger y límites del dossier PDF.

Fija: 401 sin sesión y 403 para el usuario de plataforma; cualquier rol del
asiento puede generar el dossier; RLS entre asientos (404 sin revelar); la
query ``?asiento=`` se ignora; el cliente no puede inyectar HTML ni provocar
peticiones de red; el nombre del PDF se sanea; los límites responden con
códigos estables; y ``POST /api/pdf`` es una consulta sin ledger.
"""

from __future__ import annotations

import json
import uuid

import pytest
from ex10_soporte import ASIENTO_B, ROLES_ASIENTO, auth
from oficina_soporte import filas_ledger
from pdf_soporte import GEOMETRICO, crear_proyecto_pdf

from app.services import pdf

RUTAS = ("post", "dossier")


def _proyecto(client, token, nombre="Obra seguridad PDF"):
    return crear_proyecto_pdf(
        client,
        token,
        nombre=nombre,
        items=[GEOMETRICO],
        comprobaciones=[],
    )


def _post_pdf(client, token, cuerpo, query: str = ""):
    return client.post(
        f"/api/pdf{query}",
        json=cuerpo,
        headers=auth(token),
    )


def _get_dossier(client, token, proyecto_id, query: str = ""):
    return client.get(f"/api/proyectos/{proyecto_id}/dossier{query}", headers=auth(token))


def _cuerpo(proyecto_id):
    return {"documento": "dossier", "proyectoId": proyecto_id}


def test_sin_sesion_401(client, escenario_ex10):
    proyecto = _proyecto(client, escenario_ex10.tokens["gestor"])
    assert client.post("/api/pdf", json=_cuerpo(proyecto["id"])).status_code == 401
    assert client.get(f"/api/proyectos/{proyecto['id']}/dossier").status_code == 401


def test_usuario_de_plataforma_sin_asiento_403(client, escenario_ex10):
    proyecto = _proyecto(client, escenario_ex10.tokens["gestor"])
    token = escenario_ex10.plataforma_token
    assert _post_pdf(client, token, _cuerpo(proyecto["id"])).status_code == 403
    assert _get_dossier(client, token, proyecto["id"]).status_code == 403


@pytest.mark.parametrize("rol", ROLES_ASIENTO)
def test_cualquier_rol_del_asiento_puede_generar(client, escenario_ex10, rol):
    token_creador = escenario_ex10.tokens["gestor"]
    proyecto = _proyecto(client, token_creador)
    token = escenario_ex10.tokens[rol]
    respuesta = _post_pdf(client, token, _cuerpo(proyecto["id"]))
    assert respuesta.status_code == 200, (rol, respuesta.text)
    assert respuesta.content.startswith(b"%PDF-")
    assert _get_dossier(client, token, proyecto["id"]).status_code == 200


def test_rls_entre_asientos_404(client, escenario_ex10):
    proyecto = _proyecto(client, escenario_ex10.tokens["gestor"])
    token_b = escenario_ex10.b_gestor_token
    for respuesta in (
        _post_pdf(client, token_b, _cuerpo(proyecto["id"])),
        _get_dossier(client, token_b, proyecto["id"]),
    ):
        assert respuesta.status_code == 404
        assert respuesta.json()["error"] == "PROYECTO_NO_EXISTE"


def test_query_asiento_ignorada(client, escenario_ex10):
    proyecto = _proyecto(client, escenario_ex10.tokens["gestor"])
    token = escenario_ex10.tokens["gestor"]
    ajeno = str(ASIENTO_B)

    propia = _get_dossier(client, token, proyecto["id"], f"?asiento={ajeno}")
    assert propia.status_code == 200
    assert _post_pdf(client, token, _cuerpo(proyecto["id"]), f"?asiento={ajeno}").status_code == 200

    # Un proyecto de otro asiento sigue oculto aunque se declare su asiento.
    proyecto_b = _proyecto(client, escenario_ex10.b_gestor_token, nombre="Obra del asiento B")
    oculto = _get_dossier(client, token, proyecto_b["id"], f"?asiento={ajeno}")
    assert oculto.status_code == 404
    assert oculto.json()["error"] == "PROYECTO_NO_EXISTE"


def test_proyecto_inexistente_y_uuid_invalido_404(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    for ajeno in (str(uuid.uuid4()), "no-es-uuid", "x" * 300):
        for respuesta in (
            _post_pdf(client, token, _cuerpo(ajeno)),
            _get_dossier(client, token, ajeno),
        ):
            assert respuesta.status_code == 404
            assert respuesta.json()["error"] == "PROYECTO_NO_EXISTE"


def test_limite_de_cuerpo_8mb(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _proyecto(client, token)
    cuerpo = {
        "documento": "boletin",
        "fecha": "2026-10-22",
        "texto": "x" * (8 * 1024 * 1024 + 1024),
        "proyectoId": proyecto["id"],
    }
    respuesta = client.post(
        "/api/pdf",
        content=json.dumps(cuerpo).encode("utf-8"),
        headers={**auth(token), "Content-Type": "application/json"},
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PDF_DEMASIADO_GRANDE"


def test_html_del_cliente_rechazado(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _proyecto(client, token)

    inyectado = {
        "documento": "dossier",
        "proyectoId": proyecto["id"],
        "html": "<h1>soy el cliente</h1><script>alert(1)</script>",
    }
    respuesta = _post_pdf(client, token, inyectado)
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "PDF_INVALIDO"
    assert "<h1>soy el cliente</h1>" not in respuesta.text

    solo_html = _post_pdf(client, token, {"html": "<h1>x</h1>"})
    assert solo_html.status_code == 422
    assert solo_html.json()["error"] == "PDF_INVALIDO"


def test_payload_invalido_422(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _proyecto(client, token)
    casos = (
        {},
        {"documento": "otro", "proyectoId": proyecto["id"]},
        {"documento": "dossier"},
        {"documento": "boletin", "fecha": "no-es-fecha", "texto": "x"},
        {"documento": "boletin", "fecha": "2026-10-22", "texto": ""},
        {"documento": "boletin", "fecha": "2026-10-22", "texto": 123},
        ["no", "es", "un", "objeto"],
    )
    for cuerpo in casos:
        respuesta = _post_pdf(client, token, cuerpo)
        assert respuesta.status_code == 422, cuerpo
        assert respuesta.json()["error"] == "PDF_INVALIDO"

    crudo = client.post(
        "/api/pdf",
        content=b"no es json",
        headers={**auth(token), "Content-Type": "application/json"},
    )
    assert crudo.status_code == 422
    assert crudo.json()["error"] == "PDF_INVALIDO"


def test_etiqueta_img_escapada_y_sin_red(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = crear_proyecto_pdf(
        client,
        token,
        nombre="Obra img",
        items=[
            {
                **GEOMETRICO,
                "etiqueta": '<img src="http://127.0.0.1:9/pixel.png">',
            }
        ],
        comprobaciones=[],
    )
    html = _get_dossier(client, token, proyecto["id"]).text
    assert "&lt;img" in html
    assert 'src="http://' not in html

    # El render no intenta descargar nada: si la etiqueta no estuviera
    # escapada, el fetcher por defecto rechazaría la URL y daría 503.
    respuesta = _post_pdf(client, token, _cuerpo(proyecto["id"]))
    assert respuesta.status_code == 200
    assert respuesta.content.startswith(b"%PDF-")


def test_filename_saneado_sin_traversal(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _proyecto(client, token)

    respuesta = _post_pdf(
        client,
        token,
        {**_cuerpo(proyecto["id"]), "nombre": "../../etc/passwd"},
    )
    assert respuesta.status_code == 200
    disposicion = respuesta.headers["content-disposition"]
    nombre = disposicion.split('filename="', 1)[1].rsplit('"', 1)[0]
    assert "/" not in nombre and "\\" not in nombre and ".." not in nombre
    assert nombre.endswith(".pdf")

    boletin = _post_pdf(
        client,
        token,
        {
            "documento": "boletin",
            "fecha": "2026-10-22",
            "texto": "cierre",
            "nombre": "..\\..\\x",
        },
    )
    assert boletin.status_code == 200
    disposicion = boletin.headers["content-disposition"]
    nombre = disposicion.split('filename="', 1)[1].rsplit('"', 1)[0]
    assert "/" not in nombre and "\\" not in nombre and ".." not in nombre


def test_pdf_es_consulta_sin_ledger(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _proyecto(client, token)
    antes = len(filas_ledger())

    assert _post_pdf(client, token, _cuerpo(proyecto["id"])).status_code == 200
    assert _get_dossier(client, token, proyecto["id"]).status_code == 200

    nuevas = filas_ledger()[antes:]
    assert nuevas == []


def test_respuestas_sin_asiento_ni_secretos(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _proyecto(client, token, nombre="Obra sin filtraciones")
    html = _get_dossier(client, token, proyecto["id"]).text
    assert "asiento" not in html.lower()
    assert "asiento_id" not in html
    assert "asientoId" not in html
    assert "SECRET_KEY" not in html
    assert "Bearer " not in html

    respuesta = _post_pdf(client, token, _cuerpo(proyecto["id"]))
    assert respuesta.status_code == 200
    cabeceras = {clave.lower(): valor for clave, valor in respuesta.headers.items()}
    assert not any("asiento" in clave for clave in cabeceras)
    assert "secret" not in respuesta.text.lower()


def test_limite_de_items_y_pdf(client, escenario_ex10, monkeypatch):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _proyecto(client, token)

    assert pdf.MAX_ITEMS == 5000
    monkeypatch.setattr(pdf, "MAX_ITEMS", 0)
    respuesta = _post_pdf(client, token, _cuerpo(proyecto["id"]))
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PDF_DEMASIADO_GRANDE"

    monkeypatch.setattr(pdf, "MAX_ITEMS", 5000)
    monkeypatch.setattr(pdf, "MAX_PDF_BYTES", 1000)
    respuesta = _post_pdf(client, token, _cuerpo(proyecto["id"]))
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PDF_DEMASIADO_GRANDE"
