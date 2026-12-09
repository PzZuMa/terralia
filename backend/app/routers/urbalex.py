"""Rutas de UrbaLex, enlace y redactor (EX-19).

Todas las rutas exigen sesión de asiento (``get_tenant_context``) y hablan con
el sidecar solo por la allowlist de ``services.urbalex.cliente``. El navegador
nunca recibe la URL del túnel ni la clave. Las mutaciones (certificados,
consulta y respuesta) se auditan por el middleware con módulo ``urbaLex``; los
GET no. ``/api/geo/consulta`` vive en su propio router y se excluye del ledger
como consulta POST.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.core.rate_limit import limiter
from app.schemas.urbalex import (
    CertificadoEntrada,
    ConsultaEntrada,
    ResultadoRespuestaEntrada,
)
from app.services.urbalex import cliente, consulta, redactor, saneado

router = APIRouter(prefix="/api/urbalex", tags=["urbalex"])
enlaces_router = APIRouter(prefix="/api/enlaces", tags=["urbalex"])

MAX_CUERPO = 64 * 1024
MAX_CUERPO_CERTIFICADO = 16 * 1024
MAX_NORMA_LISTA = 100
CSP_CERTIFICADO = (
    "sandbox; default-src 'none'; style-src 'unsafe-inline'; "
    "img-src data:; font-src data:"
)
RE_CERTIFICADO_DESCARGA = re.compile(
    r"^(?P<id>[0-9a-f]{16,128})\.(?P<formato>html|json)$"
)
RE_REESCRITURA = re.compile(
    r"(?:/api/urbanal)?/official/certificates/"
)


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


def _json_sidecar(respuesta: Any) -> dict[str, Any]:
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorApi(
            502, "URBALEX_ERROR", "El sidecar devolvió JSON ilegible."
        ) from None
    if not isinstance(datos, dict):
        raise ErrorApi(
            502, "URBALEX_ERROR", "El sidecar devolvió una estructura inesperada."
        )
    return datos


def _validar(modelo: Any, crudo: Any) -> Any:
    try:
        return modelo.model_validate(crudo)
    except ValidationError as error:
        if any(
            detalle.get("type") == "extra_forbidden"
            for detalle in error.errors()
        ):
            raise ErrorApi(
                422, "URBALEX_INVALIDO", "El cuerpo tiene campos no permitidos."
            ) from None
        raise ErrorApi(
            422, "URBALEX_INVALIDO", "El cuerpo no cumple el esquema."
        ) from None


async def _cuerpo_json(
    request: Request, maximo: int, codigo_grande: str
) -> Any:
    crudo = await leer_cuerpo_limitado(
        request, maximo, codigo_grande, f"límite {maximo // 1024} KB"
    )
    try:
        return json.loads(crudo)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorApi(422, "URBALEX_INVALIDO", "JSON ilegible.") from None


def _lista_textos(valor: Any, maximo: int = 20) -> list[str]:
    if not isinstance(valor, list):
        return []
    return [
        recortado
        for recortado in (
            saneado.texto(elemento, 400) for elemento in valor[:maximo]
        )
        if recortado
    ]


def _catalogo(valor: Any) -> list[dict[str, Any]]:
    if not isinstance(valor, list):
        return []
    salida = []
    for elemento in valor[:MAX_NORMA_LISTA]:
        if not isinstance(elemento, dict):
            continue
        limpio = {
            "id": saneado.texto(elemento.get("id"), 80),
            "name": saneado.texto(elemento.get("name"), 300),
            "title": saneado.texto(elemento.get("title"), 300),
            "status": saneado.texto(elemento.get("status"), 40),
        }
        if limpio["id"]:
            salida.append(
                {clave: valor for clave, valor in limpio.items() if valor}
            )
    return salida


def _sentinel_catalogo(valor: Any) -> list[dict[str, Any]]:
    if not isinstance(valor, list):
        return []
    salida = []
    for elemento in valor[:MAX_NORMA_LISTA]:
        if not isinstance(elemento, dict):
            continue
        salida.append(
            {
                "id": saneado.texto(elemento.get("id"), 80),
                "status": saneado.texto(elemento.get("status"), 40),
                "checked_at": saneado.texto(elemento.get("checked_at"), 40),
                "draft_detected": bool(elemento.get("draft_detected")),
            }
        )
    return salida


# ---------------------------------------------------------------------------
# Lectura (passthrough saneado)
# ---------------------------------------------------------------------------


@router.get("/health")
async def get_health(context: TenantContext = Depends(get_tenant_context)):
    datos = _json_sidecar(
        await cliente.llamar("GET", "/health", timeout=cliente.TIMEOUT_SALUD)
    )
    return {
        "ok": True,
        "estado": "disponible",
        "version": saneado.texto(datos.get("version"), 40),
        "release": saneado.texto(datos.get("release"), 40),
    }


@router.get("/sentinel/status")
async def get_sentinel(context: TenantContext = Depends(get_tenant_context)):
    datos = _json_sidecar(
        await cliente.llamar(
            "GET", "/sentinel/status", timeout=cliente.TIMEOUT_SALUD
        )
    )
    nodos = datos.get("active_nodes")
    return {
        "ok": True,
        "generation": saneado.texto(datos.get("generation"), 80),
        "status": saneado.texto(datos.get("status"), 40),
        "updated_at": saneado.texto(datos.get("updated_at"), 40),
        "active_nodes": nodos if isinstance(nodos, int) else None,
        "catalogs": _sentinel_catalogo(datos.get("catalogs")),
        "changes": _lista_textos(datos.get("changes")),
        "errors": _lista_textos(datos.get("errors")),
    }


@router.get("/official/norms")
async def get_norms(context: TenantContext = Depends(get_tenant_context)):
    datos = _json_sidecar(
        await cliente.llamar(
            "GET", "/official/norms", timeout=cliente.TIMEOUT_SALUD
        )
    )
    return {"ok": True, "norms": _catalogo(datos.get("norms"))}


@router.get("/chat_decide")
async def get_chat_decide(
    q: str = Query(default=""),
    limit: str = Query(default="5"),
    context: TenantContext = Depends(get_tenant_context),
):
    if not (3 <= len(q) <= 1200):
        raise ErrorApi(
            400, "CONSULTA_INVALIDA", "La consulta admite entre 3 y 1200 caracteres."
        )
    try:
        limite = int(str(limit).strip())
    except (TypeError, ValueError):
        raise ErrorApi(400, "LIMIT_INVALIDO", "limit admite 1–10.") from None
    if not 1 <= limite <= 10:
        raise ErrorApi(400, "LIMIT_INVALIDO", "limit admite 1–10.")

    datos = _json_sidecar(
        await cliente.llamar(
            "GET",
            f"/chat_decide?q={quote(q, safe='')}&limit={limite}",
            timeout=cliente.TIMEOUT_CONSULTA,
        )
    )
    return {"ok": True, **saneado.sanear_resultado(datos)}


@router.get("/official/verify/{norma}")
async def get_verify(
    norma: str,
    article: str | None = Query(default=None),
    context: TenantContext = Depends(get_tenant_context),
):
    if not saneado.RE_NORMA.match(norma):
        raise ErrorApi(
            400, "NORMA_INVALIDA", "Identificador BOE-A-año-número esperado."
        )
    articulo = (article or "").strip() or None
    if articulo is not None and not saneado.RE_ARTICULO.match(articulo):
        raise ErrorApi(400, "ARTICULO_INVALIDO")
    ruta = f"/official/verify/{quote(norma, safe='')}"
    if articulo is not None:
        ruta += f"?article={quote(articulo, safe='')}"
    datos = _json_sidecar(
        await cliente.llamar("GET", ruta, timeout=cliente.TIMEOUT_VIGENCIA)
    )
    return saneado.sanear_vigencia(datos)


# ---------------------------------------------------------------------------
# Certificados
# ---------------------------------------------------------------------------


@router.post("/official/certificates")
@limiter.limit("10/minute")
async def post_certificado(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    crudo = await _cuerpo_json(
        request, MAX_CUERPO_CERTIFICADO, "URBALEX_DEMASIADO_GRANDE"
    )
    try:
        datos = CertificadoEntrada.model_validate(crudo)
    except ValidationError as error:
        if any(
            detalle.get("type") == "extra_forbidden"
            for detalle in error.errors()
        ):
            raise ErrorApi(
                422, "URBALEX_INVALIDO", "El cuerpo tiene campos no permitidos."
            ) from None
        raise ErrorApi(
            422, "URBALEX_INVALIDO", "El cuerpo no cumple el esquema."
        ) from None
    norm_id = datos.norm_id.strip()
    if not saneado.RE_NORMA.match(norm_id):
        raise ErrorApi(400, "NORMA_INVALIDA")
    article = (datos.article or "").strip() or None
    if article is not None and not saneado.RE_ARTICULO.match(article):
        raise ErrorApi(400, "ARTICULO_INVALIDO")

    cuerpo = {"norm_id": norm_id}
    if article is not None:
        cuerpo["article"] = article
    respuesta = await cliente.llamar(
        "POST",
        "/official/certificates",
        cuerpo=cuerpo,
        timeout=cliente.TIMEOUT_CERTIFICADO,
    )
    return saneado.sanear_certificado(_json_sidecar(respuesta))


@router.get("/certificates/{identificador}")
async def get_certificado(
    identificador: str,
    context: TenantContext = Depends(get_tenant_context),
):
    coincidencia = RE_CERTIFICADO_DESCARGA.match(identificador)
    if coincidencia is None:
        raise ErrorApi(404, "RUTA_URBALEX_INVALIDA")
    certificado = coincidencia.group("id")
    formato = coincidencia.group("formato")
    ruta = f"/official/certificates/{certificado}.{formato}"
    try:
        respuesta = await cliente.llamar(
            "GET", ruta, timeout=cliente.TIMEOUT_DESCARGA_CERTIFICADO
        )
    except ErrorApi as error:
        if error.codigo == "URBALEX_ERROR" and "respondió 404" in (
            error.detalle or ""
        ):
            raise ErrorApi(404, "CERTIFICADO_NO_EXISTE") from None
        raise

    if formato == "html":
        html = RE_REESCRITURA.sub("/api/urbalex/certificates/", respuesta.texto)
        return Response(
            content=html,
            media_type="text/html",
            headers={
                "content-security-policy": CSP_CERTIFICADO,
                "cache-control": "no-store",
                "x-content-type-options": "nosniff",
            },
        )
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorApi(
            502, "URBALEX_ERROR", "El certificado no es JSON legible."
        ) from None
    return JSONResponse(
        saneado.sanear_certificado_json(datos),
        headers={"cache-control": "no-store", "x-content-type-options": "nosniff"},
    )


# ---------------------------------------------------------------------------
# Redacción y consulta
# ---------------------------------------------------------------------------


@router.post("/respuesta")
@limiter.limit("20/minute")
async def post_respuesta(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    crudo = await _cuerpo_json(request, MAX_CUERPO, "URBALEX_DEMASIADO_GRANDE")
    datos = _validar(ResultadoRespuestaEntrada, crudo)
    q = datos.q.strip()
    if not (3 <= len(q) <= 1200):
        raise ErrorApi(400, "CONSULTA_INVALIDA")
    if not datos.evidencias:
        raise ErrorApi(
            400,
            "SIN_EVIDENCIAS",
            "Sin fragmentos recuperados no se redacta respuesta: eso es la abstención.",
        )
    evidencias = redactor.limpiar_evidencias(datos.evidencias)
    if not evidencias:
        raise ErrorApi(
            400,
            "EVIDENCIAS_INVALIDAS",
            "Ninguna evidencia tiene id y extracto utilizables.",
        )
    return await redactor.redactar(
        q,
        evidencias,
        db=context.db,
        asiento_id=context.asiento_id,
        usuario_id=context.user.id,
    )


@router.post("/consulta")
@limiter.limit("20/minute")
async def post_consulta(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    crudo = await _cuerpo_json(request, MAX_CUERPO, "URBALEX_DEMASIADO_GRANDE")
    datos = _validar(ConsultaEntrada, crudo)
    q_original = datos.q
    q = q_original.strip()
    if not (3 <= len(q) <= 1200):
        raise ErrorApi(
            400, "CONSULTA_INVALIDA", "La consulta admite entre 3 y 1200 caracteres."
        )
    if not 1 <= datos.limit <= 10:
        raise ErrorApi(400, "LIMIT_INVALIDO", "limit admite 1–10.")

    resultado = await consulta.consultar(
        context.db,
        context.asiento_id,
        context.user.id,
        q,
        limit=datos.limit,
        historial=[{"q": turno.q, "a": turno.a} for turno in datos.historial[-3:]],
    )
    redaccion = resultado["redaccion"]

    respuesta_api: dict[str, Any] | None = None
    if redaccion is not None:
        respuesta_api = {
            "citacion_valida": redaccion.get("citacion_valida", False),
            "texto": redaccion.get("respuesta"),
            "citas": redaccion.get("citas", []),
            "urls": redaccion.get("urls", {}),
        }
        if redaccion.get("detalle"):
            respuesta_api["detalle"] = redaccion["detalle"]

    return {
        "ok": True,
        "pregunta_original": q_original,
        "pregunta_usada": resultado["pregunta_usada"],
        "normalizada": resultado["normalizada"],
        "abstencion": resultado["abstencion"],
        "resultado": resultado["resultado"],
        "respuesta": respuesta_api,
        "aviso": resultado["aviso"],
    }


# ---------------------------------------------------------------------------
# Enlace al UrbaLex completo
# ---------------------------------------------------------------------------


@enlaces_router.get("/urbalex")
def get_enlace(context: TenantContext = Depends(get_tenant_context)):
    import os
    from urllib.parse import urlparse

    url = (os.environ.get("OBRA_URBALEX_COMPLETO_URL") or "").strip()
    partes = urlparse(url) if url else None
    if (
        partes is None
        or partes.scheme not in {"http", "https"}
        or not partes.netloc
        or partes.username
        or partes.password
    ):
        raise ErrorApi(
            501,
            "ENLACE_NO_CONFIGURADO",
            "Define OBRA_URBALEX_COMPLETO_URL en el .env del servidor.",
        )
    return {"ok": True, "url": url}


# ---------------------------------------------------------------------------
# Cualquier otra ruta bajo /api/urbalex
# ---------------------------------------------------------------------------


@router.api_route(
    "/{resto:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def ruta_urbalex_desconocida(resto: str):
    raise ErrorApi(404, "RUTA_URBALEX_INVALIDA")
