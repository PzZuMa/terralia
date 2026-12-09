"""Rutas del dossier PDF (EX-15).

* ``POST /api/pdf``: cuerpo tipado; el HTML lo construye el servidor con los
  datos del asiento. No acepta ``html`` del cliente (el legacy era un
  proxy/SSRF). No persiste y se excluye del ledger como consulta POST.
* ``GET /api/proyectos/{id}/dossier``: mismo HTML escapado, ``text/html``,
  para el fallback de ``window.print()`` cuando el PDF no está disponible.
* Errores estables: 422 ``PDF_INVALIDO``, 404 ``PROYECTO_NO_EXISTE``, 413
  ``PDF_DEMASIADO_GRANDE``, 501 ``PDF_NO_CONFIGURADO`` y 503
  ``PDF_NO_DISPONIBLE``.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request, Response
from pydantic import TypeAdapter, ValidationError

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.schemas.pdf import PdfEntrada
from app.services import mesa, pdf
from app.services.urbalex import evidencias as evidencias_service

router = APIRouter(prefix="/api", tags=["pdf"])

_VALIDADOR = TypeAdapter(PdfEntrada)


def _plano_de(proyecto) -> pdf.PlanoDocumento | None:
    if proyecto.plano is None:
        return None
    return pdf.preparar_plano(
        proyecto.plano.archivo, proyecto.plano.tipo, proyecto.plano.original
    )


def _cuerpo_tipado(crudo: object):
    if not isinstance(crudo, dict):
        raise ErrorApi(422, "PDF_INVALIDO", "el cuerpo debe ser un objeto.")
    try:
        return _VALIDADOR.validate_python(crudo)
    except ValidationError:
        raise ErrorApi(
            422, "PDF_INVALIDO", "documento o campos inválidos."
        ) from None


@router.post("/pdf")
async def post_pdf(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    contenido = await leer_cuerpo_limitado(
        request,
        pdf.MAX_CUERPO_BYTES,
        "PDF_DEMASIADO_GRANDE",
        "límite 8 MB",
    )
    try:
        crudo = json.loads(contenido)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorApi(422, "PDF_INVALIDO", "JSON ilegible.") from None
    datos = _cuerpo_tipado(crudo)

    if datos.documento == "dossier":
        proyecto = mesa.obtener(context.db, datos.proyectoId)
        generacion = await evidencias_service.generacion_actual()
        lista = evidencias_service.listar_para_dossier(
            context.db, proyecto.id, generacion
        )
        html = pdf.construir_dossier_html(
            proyecto, _plano_de(proyecto), evidencias=lista
        )
        nombre = pdf.nombre_pdf("dossier", proyecto.nombre, datos.nombre)
    else:
        motor = datos.motor.modelo if datos.motor else None
        html = pdf.construir_boletin_html(
            pdf.BoletinDatos(fecha=datos.fecha, texto=datos.texto, motor=motor)
        )
        nombre = pdf.nombre_pdf("boletin", "direccion", datos.nombre)

    try:
        binario = pdf.generar_pdf(html)
    except pdf.PdfNoConfigurado as exc:
        raise ErrorApi(501, "PDF_NO_CONFIGURADO", str(exc)) from exc
    except pdf.PdfNoDisponible as exc:
        raise ErrorApi(503, "PDF_NO_DISPONIBLE", str(exc)) from exc

    return Response(
        content=binario,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/proyectos/{proyecto_id}/dossier")
async def get_dossier(
    proyecto_id: str, context: TenantContext = Depends(get_tenant_context)
):
    proyecto = mesa.obtener(context.db, proyecto_id)
    generacion = await evidencias_service.generacion_actual()
    lista = evidencias_service.listar_para_dossier(
        context.db, proyecto.id, generacion
    )
    html = pdf.construir_dossier_html(
        proyecto, _plano_de(proyecto), evidencias=lista
    )
    nombre = pdf.nombre_pdf("dossier", proyecto.nombre, None)
    return Response(
        content=html,
        media_type="text/html",
        headers={
            "Content-Disposition": f'inline; filename="{nombre[:-4]}.html"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
