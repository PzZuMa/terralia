"""EX-15 · dossier PDF: contenido, plantilla y generación con WeasyPrint.

Especificación ejecutable derivada de ``dossier.js`` y ``server.js`` (PDF):

* el dossier conserva el plano (si es raster), las mediciones con su valor
  calculado en servidor, las comprobaciones con evidencia, los pendientes
  exactos y el pie de no-visado;
* todo texto se escapa con Jinja2/``markupsafe`` (incluido ``|``) y el cliente
  no puede inyectar HTML;
* el PDF es sincrónico, vive en memoria y responde con cabeceras saneadas;
* un plano PDF/DXF no se convierte: se deja constancia sin incrustarlo;
* el boletín sintético se implementa como plantilla/contrato reutilizable, sin
  UI (EX-20), y la memoria técnica queda fuera de este paquete.
"""

from __future__ import annotations

import base64
import re

from pdf_soporte import (
    AREA,
    ETIQUETA_AREA,
    ETIQUETA_BC3,
    ETIQUETA_MURO,
    ETIQUETA_RECUENTO,
    GEOMETRICO,
    NOMBRE_PROYECTO,
    PNG_ALTO,
    PNG_ANCHO,
    TOTAL_DOSSIER,
    ZONA,
    crear_proyecto_pdf,
)

from app.services import pdf


def _dossier(client, token, proyecto_id, query: str = ""):
    return client.get(
        f"/api/proyectos/{proyecto_id}/dossier{query}",
        headers={"Authorization": f"Bearer {token}"},
    )


def test_dossier_incluye_evidencias_dossier(client, proyecto_pdf, escenario_ex10):
    """EX-19: sección aditiva con las evidencias ``dossier=true`` del expediente."""
    token = escenario_ex10.tokens["gestor"]
    alta = client.post(
        "/api/oficina/expedientes",
        json={"item": {"ref": "PDF-EV-1", "titulo": "Expediente del dossier"}},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert alta.status_code == 200, alta.text
    expediente_id = alta.json()["item"]["id"]
    enlace = client.put(
        f"/api/oficina/expedientes/{expediente_id}",
        json={"item": {"obraId": proyecto_pdf["id"]}},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert enlace.status_code == 200, enlace.text

    for resumen, dossier in (
        ("Evidencia dentro del dossier", True),
        ("Evidencia fuera del dossier", False),
    ):
        creada = client.post(
            "/api/evidencias",
            json={
                "tipo": "vigencia",
                "expedienteId": expediente_id,
                "norm_id": "BOE-A-2021-20916",
                "resumen": resumen,
                "dossier": dossier,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert creada.status_code == 200, creada.text

    html = _dossier(client, token, proyecto_pdf["id"]).text
    assert "Normativa y jurisprudencia (evidencias UrbaLex)" in html
    assert "Evidencia dentro del dossier" in html
    assert "Evidencia fuera del dossier" not in html
    assert "no constituyen certificación administrativa" in html


def _pdf(client, token, proyecto_id, **extra):
    cuerpo = {"documento": "dossier", "proyectoId": proyecto_id, **extra}
    return client.post("/api/pdf", json=cuerpo, headers={"Authorization": f"Bearer {token}"})


# ---------------------------------------------------------------------------
# Contenido del dossier
# ---------------------------------------------------------------------------


def test_dossier_campos_mediciones_y_total(client, proyecto_pdf, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    respuesta = _dossier(client, token, proyecto_pdf["id"])
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["content-type"].startswith("text/html")
    assert respuesta.headers["cache-control"] == "no-store"
    html = respuesta.text

    assert NOMBRE_PROYECTO in html
    assert "calibrada" in html
    assert "SIN CALIBRAR" not in html
    assert ZONA in html
    assert "4 mediciones" in html
    assert re.search(r"\d{2}/\d{2}/\d{4}", html)
    assert re.search(r"\d{2}:\d{2}", html)

    # Filas de mediciones: etiqueta, tipo, cantidad, unidad, €/ud, desp. e importe.
    for etiqueta in (
        ETIQUETA_MURO,
        ETIQUETA_AREA,
        ETIQUETA_RECUENTO,
        ETIQUETA_BC3,
    ):
        assert etiqueta in html
    assert ">longitud<" in html and ">area<" in html and ">recuento<" in html
    assert ">bc3<" in html
    assert ">5,00<" in html and ">m<" in html
    assert ">12,50<" in html and ">m²<" in html
    assert ">3,00<" in html and ">ud<" in html
    assert ">2,50<" in html and ">m3<" in html
    assert ">10,00<" in html
    assert ">10 %<" in html
    assert ">55,00 €<" in html
    assert ">50,00 €<" in html
    assert ">300,00 €<" in html
    assert ">52,50 €<" in html
    assert TOTAL_DOSSIER in html
    assert "Total (antes de impuestos)" in html

    # Comprobaciones con resultado, evidencia y marca de predimensionado.
    assert "Muro exterior" in html
    assert "CUMPLE" in html
    assert "NO_CUMPLE" in html
    assert "FALTAN_DATOS" in html
    assert "EV-1" in html and "DB-HE1" in html
    assert "VERIFICADO_OFICIAL" in html
    assert "predim." in html

    # Pendientes exactos y pie de no-visado.
    assert "Pendientes" in html
    assert "1 comprobación(es) que NO CUMPLEN." in html
    assert "1 comprobación(es) con datos pendientes." in html
    assert "1 resultado(s) pendientes de revisión humana." in html
    assert "Sin pendientes detectados" not in html
    assert "No sustituye el proyecto visado" in html


def test_pendientes_exactos(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = crear_proyecto_pdf(
        client,
        token,
        nombre="Obra pendiente",
        escala=None,
        zona="",
        items=[
            {
                **GEOMETRICO,
                "etiqueta": "Muro sin precio",
                "precio": 0,
            },
            {**AREA, "precio": 5},
        ],
        comprobaciones=[
            {
                "elemento": "cubierta",
                "resultado": "NO_CUMPLE",
                "tipo": "norma",
                "revision": "revisado",
            },
            {
                "elemento": "huecos",
                "resultado": "FALTAN_DATOS",
                "tipo": "norma",
                "revision": "pendiente",
            },
        ],
    )
    html = _dossier(client, token, proyecto["id"]).text
    assert "SIN CALIBRAR" in html
    for pendiente in (
        "Escala sin calibrar: las cantidades no son reales (px).",
        "1 medición(es) sin precio asignado.",
        "Zona climática sin definir (requerida por las comprobaciones de envolvente).",
        "1 comprobación(es) que NO CUMPLEN.",
        "1 comprobación(es) con datos pendientes.",
        "1 resultado(s) pendientes de revisión humana.",
    ):
        assert pendiente in html


def test_sin_pendientes(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = crear_proyecto_pdf(
        client,
        token,
        nombre="Obra perfecta",
        escala=0.05,
        zona="B3",
        items=[{**GEOMETRICO, "precio": 10}],
        comprobaciones=[
            {
                "elemento": "muro",
                "resultado": "CUMPLE",
                "tipo": "norma",
                "revision": "revisado",
            }
        ],
    )
    html = _dossier(client, token, proyecto["id"]).text
    assert "Sin pendientes detectados." in html
    assert "Escala sin calibrar" not in html


def test_escape_de_texto_y_sin_html_crudo(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    etiqueta = '<script>alert("x")</script> & "comillas" | tubería'
    detalle = '<img src="http://127.0.0.1:9/pixel.png">'
    proyecto = crear_proyecto_pdf(
        client,
        token,
        nombre="Obra <script>",
        items=[
            {
                **GEOMETRICO,
                "etiqueta": etiqueta,
            }
        ],
        comprobaciones=[
            {
                "elemento": "muro",
                "elementoNombre": "<b>Muro</b>",
                "detalle": detalle,
                "resultado": "CUMPLE",
                "tipo": "norma",
                "revision": "revisado",
                "evidencia": {"id": "<i>EV</i>", "ref": "DB-HE1", "estado": "OK"},
            }
        ],
    )
    html = _dossier(client, token, proyecto["id"]).text

    assert "&lt;script&gt;" in html
    assert "&amp;" in html
    assert "&#34;comillas&#34;" in html
    assert "&#124;" in html
    assert "&lt;img src=&#34;http://127.0.0.1:9/pixel.png&#34;&gt;" in html
    assert "<script>" not in html
    assert 'src="http://' not in html
    assert "<b>Muro</b>" not in html
    assert "&lt;i&gt;EV&lt;/i&gt;" in html


def test_etiqueta_img_no_provoca_peticion_de_red(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = crear_proyecto_pdf(
        client,
        token,
        nombre="Obra sin red",
        items=[
            {
                **GEOMETRICO,
                "etiqueta": '<img src="http://127.0.0.1:9/pixel.png">',
            }
        ],
        comprobaciones=[],
    )
    detalle = client.get(
        f"/api/proyectos/{proyecto['id']}",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["proyecto"]
    html = pdf.construir_dossier_html(detalle)

    llamadas: list[str] = []

    def fetcher(url, *args, **kwargs):
        llamadas.append(str(url))
        raise AssertionError(f"no debe haber petición de red: {url}")

    datos = pdf.generar_pdf(html, url_fetcher=fetcher)
    assert datos.startswith(b"%PDF-")
    assert [url for url in llamadas if not url.startswith("data:")] == []


# ---------------------------------------------------------------------------
# PDF y cabeceras
# ---------------------------------------------------------------------------


def test_pdf_binario_y_cabeceras(client, proyecto_pdf, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    respuesta = _pdf(client, token, proyecto_pdf["id"])
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["content-type"] == "application/pdf"
    assert respuesta.headers["cache-control"] == "no-store"
    disposicion = respuesta.headers["content-disposition"]
    assert disposicion.startswith('attachment; filename="Dossier ')
    assert disposicion.endswith('.pdf"')
    assert respuesta.content.startswith(b"%PDF-")
    assert len(respuesta.content) > 1024


def test_proyecto_vacio_no_rompe(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = crear_proyecto_pdf(
        client,
        token,
        nombre="Obra vacía",
        con_plano=False,
        escala=None,
        zona="",
        items=[],
        comprobaciones=[],
    )
    html = _dossier(client, token, proyecto["id"]).text
    assert "Sin mediciones." in html
    assert "SIN CALIBRAR" in html
    assert "sin definir" in html
    assert "Escala sin calibrar" in html

    respuesta = _pdf(client, token, proyecto["id"])
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.content.startswith(b"%PDF-")


def test_total_sin_precios(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = crear_proyecto_pdf(
        client,
        token,
        nombre="Obra sin precios",
        items=[{**GEOMETRICO, "precio": 0}],
        comprobaciones=[],
    )
    html = _dossier(client, token, proyecto["id"]).text
    assert "sin precios" in html
    assert "1 medición(es) sin precio asignado." in html


# ---------------------------------------------------------------------------
# Plano
# ---------------------------------------------------------------------------


def test_plano_raster_incrustado_con_overlay(client, proyecto_pdf, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    html = _dossier(client, token, proyecto_pdf["id"]).text

    assert "data:image/png;base64," in html
    coincidencia = re.search(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)", html)
    assert coincidencia, "el overlay SVG debe ir incrustado"
    svg = base64.b64decode(coincidencia.group(1)).decode("utf-8")
    assert f'viewBox="0 0 {PNG_ANCHO} {PNG_ALTO}"' in svg
    assert "<polyline" in svg
    assert "<polygon" in svg
    assert "<circle" in svg
    assert ETIQUETA_MURO in svg
    assert "sin incrustar" not in html

    respuesta = _pdf(client, token, proyecto_pdf["id"])
    assert respuesta.status_code == 200, respuesta.text
    assert len(respuesta.content) > 1024


def test_plano_pdf_y_dxf_se_referencian_sin_convertir(proyecto_pdf):
    html_pdf = pdf.construir_dossier_html(
        proyecto_pdf,
        pdf.PlanoDocumento(tipo="application/pdf", original="plano.pdf"),
    )
    assert "Plano en PDF" in html_pdf
    assert "sin incrustar" in html_pdf
    assert "data:image/svg+xml" not in html_pdf

    html_dxf = pdf.construir_dossier_html(
        proyecto_pdf,
        pdf.PlanoDocumento(tipo="application/dxf", original="plano.dxf"),
    )
    assert "Plano DXF" in html_dxf
    assert "sin incrustar" in html_dxf


def test_plano_inexistente_no_rompe(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = crear_proyecto_pdf(client, token, con_plano=False)
    plano = pdf.preparar_plano(
        "00000000-0000-4000-8000-000000000000.png",
        "image/png",
        "perdido.png",
    )
    html = pdf.construir_dossier_html(proyecto, plano)
    assert "no disponible en el servidor" in html
    assert "data:image/png;base64," not in html


# ---------------------------------------------------------------------------
# Boletín (plantilla y contrato; la UI real es EX-20)
# ---------------------------------------------------------------------------


def test_boletin_escapado_con_fecha_y_motor():
    datos = pdf.BoletinDatos(
        fecha="2026-10-22",
        texto='<script>alert("x")</script> & " | fin',
        motor="modelo-7",
    )
    html = pdf.construir_boletin_html(datos)
    assert "Boletín de dirección" in html
    assert "22/10/2026" in html
    assert "modelo-7" in html
    assert "&lt;script&gt;" in html
    assert "&#124;" in html
    assert "<script>" not in html


def test_boletin_pdf_api(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    respuesta = client.post(
        "/api/pdf",
        json={
            "documento": "boletin",
            "fecha": "2026-10-22",
            "texto": "Hola <b>dirección</b> & cierre.",
            "motor": {"modelo": "modelo-e2e"},
            "nombre": "boletin-prueba",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.content.startswith(b"%PDF-")
    assert "Boletin boletin-prueba.pdf" in respuesta.headers["content-disposition"]


# ---------------------------------------------------------------------------
# Degradación y límites
# ---------------------------------------------------------------------------


def test_pdf_no_configurado_501(client, proyecto_pdf, escenario_ex10, monkeypatch):
    token = escenario_ex10.tokens["gestor"]

    def falla(*_args, **_kwargs):
        raise pdf.PdfNoConfigurado("weasyprint no disponible")

    monkeypatch.setattr(pdf, "generar_pdf", falla)
    respuesta = _pdf(client, token, proyecto_pdf["id"])
    assert respuesta.status_code == 501
    assert respuesta.json()["error"] == "PDF_NO_CONFIGURADO"

    # El fallback imprimible sigue disponible.
    assert _dossier(client, token, proyecto_pdf["id"]).status_code == 200


def test_pdf_no_disponible_503(client, proyecto_pdf, escenario_ex10, monkeypatch):
    token = escenario_ex10.tokens["gestor"]

    def falla(*_args, **_kwargs):
        raise pdf.PdfNoDisponible("el render falló")

    monkeypatch.setattr(pdf, "generar_pdf", falla)
    respuesta = _pdf(client, token, proyecto_pdf["id"])
    assert respuesta.status_code == 503
    assert respuesta.json()["error"] == "PDF_NO_DISPONIBLE"


def test_limite_de_items_413(client, proyecto_pdf, escenario_ex10, monkeypatch):
    token = escenario_ex10.tokens["gestor"]
    monkeypatch.setattr(pdf, "MAX_ITEMS", 3)
    respuesta = _pdf(client, token, proyecto_pdf["id"])
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PDF_DEMASIADO_GRANDE"


def test_limite_de_pdf_413(client, proyecto_pdf, escenario_ex10, monkeypatch):
    token = escenario_ex10.tokens["gestor"]
    monkeypatch.setattr(pdf, "MAX_PDF_BYTES", 1000)
    respuesta = _pdf(client, token, proyecto_pdf["id"])
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PDF_DEMASIADO_GRANDE"


def test_pdf_no_persiste_ni_deja_ficheros(client, proyecto_pdf, escenario_ex10, planos_dir):
    token = escenario_ex10.tokens["gestor"]
    antes = {ruta.name for ruta in planos_dir.iterdir()}
    respuesta = _pdf(client, token, proyecto_pdf["id"])
    assert respuesta.status_code == 200
    assert {ruta.name for ruta in planos_dir.iterdir()} == antes
