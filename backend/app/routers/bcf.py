"""Proxy autorizado a ``obra-bcf-core`` (EX-12).

El sidecar es opcional y externo: sin ``BCF_CORE_URL``/``BCF_CORE_KEY`` todo
responde 503 ``BCF_NO_CONFIGURADO``. El asiento sale siempre de
``get_tenant_context``; la query ``asiento`` se ignora. Solo se exponen rutas
del contrato: ``/estado``, ``/ifc/*`` y ``/3.0/*`` anidadas por proyecto.

Las mutaciones (subida de modelos, clash, topics, comentarios y viewpoints)
pasan por el ledger global con el módulo ``bcf`` ya existente en la 0004. El
ledger no guarda cuerpos ni la clave del sidecar.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from app.api.deps import TenantContext, get_tenant_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.schemas.bcf import RespuestaMedicionesIfc
from app.services import bcf


def _exigir_configurado(
    _context: TenantContext = Depends(get_tenant_context),
) -> None:
    bcf.exigir_configurado()


router = APIRouter(
    prefix="/api/bcf",
    tags=["bcf"],
    # ``exigir_configurado`` depende de ``get_tenant_context``: sin sesión
    # manda el 401 y, con sesión, sin sidecar manda el 503 antes de mirar
    # proyectos o modelos (contrato BCF_NO_CONFIGURADO).
    dependencies=[Depends(_exigir_configurado)],
)

CABECERAS_JSON = {"Content-Type": "application/json"}


def _no_store(datos: Any) -> JSONResponse:
    return JSONResponse(datos, headers={"Cache-Control": "no-store"})


async def _cuerpo(request: Request) -> bytes:
    return await leer_cuerpo_limitado(
        request, bcf.MAX_CUERPO, "CUERPO_EXCEDE_LIMITE", "límite 25 MB"
    )


def _query(request: Request) -> str:
    """Reenvía la query salvo ``asiento``: el asiento nunca viene del cliente."""
    return urlencode(
        [
            (clave, valor)
            for clave, valor in request.query_params.multi_items()
            if clave != "asiento"
        ]
    )


def _tipo(request: Request) -> dict[str, str]:
    tipo = request.headers.get("content-type")
    return {"Content-Type": tipo} if tipo else CABECERAS_JSON


# ---------------------------------------------------------------------------
# Estado y modelos
# ---------------------------------------------------------------------------


@router.get("/estado")
async def get_estado(_context: TenantContext = Depends(get_tenant_context)):
    respuesta = await bcf.llamar("GET", "/api/health")
    return bcf.respuesta_proxy(respuesta)


@router.get("/ifc/models")
async def listar_modelos(context: TenantContext = Depends(get_tenant_context)):
    respuesta = await bcf.llamar("GET", "/ifc/models")
    if respuesta.status_code != 200:
        return bcf.respuesta_proxy(respuesta)
    datos = bcf.json_sidecar(respuesta)
    if not isinstance(datos, list):
        raise ErrorApi(502, "BCF_RESPUESTA_INVALIDA")
    propios = bcf.modelos_propios(context.db)
    filtrados = [
        modelo
        for modelo in datos
        if isinstance(modelo, dict)
        and str(modelo.get("model_id") or "") in propios
    ]
    return _no_store(filtrados)


@router.post("/ifc/models")
async def subir_modelo(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    tipo = request.headers.get("content-type", "")
    if not tipo.lower().startswith("multipart/form-data"):
        raise ErrorApi(
            422, "BCF_PETICION_INVALIDA", "La subida debe ser multipart/form-data."
        )
    contenido = await _cuerpo(request)
    if not contenido:
        raise ErrorApi(422, "BCF_PETICION_INVALIDA", "Falta el fichero IFC.")
    respuesta = await bcf.llamar(
        "POST",
        "/ifc/models",
        cabeceras={"Content-Type": tipo},
        cuerpo=contenido,
    )
    if 200 <= respuesta.status_code < 300:
        bcf.registrar_modelo(
            context.db, context.asiento_id, bcf.json_sidecar(respuesta)
        )
    return bcf.respuesta_proxy(respuesta)


# ---------------------------------------------------------------------------
# Modelo: QTO, psets, geometría y mediciones
# ---------------------------------------------------------------------------


@router.get("/ifc/models/{model_id}/qto")
async def get_qto(
    model_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.modelo_propio(context.db, model_id)
    respuesta = await bcf.llamar(
        "GET", f"/ifc/models/{model_id}/qto", query=_query(request)
    )
    return bcf.respuesta_proxy(respuesta)


@router.get("/ifc/models/{model_id}/psets")
async def get_psets(
    model_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.modelo_propio(context.db, model_id)
    respuesta = await bcf.llamar(
        "GET", f"/ifc/models/{model_id}/psets", query=_query(request)
    )
    return bcf.respuesta_proxy(respuesta)


@router.get("/ifc/models/{model_id}/geometry")
async def get_geometry(
    model_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.modelo_propio(context.db, model_id)
    respuesta = await bcf.llamar(
        "GET", f"/ifc/models/{model_id}/geometry", query=_query(request)
    )
    return bcf.respuesta_proxy(respuesta)


@router.get("/ifc/models/{model_id}/qto/diff")
async def get_qto_diff(
    model_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.modelo_propio(context.db, model_id)
    contra = request.query_params.get("contra")
    if contra:
        bcf.modelo_propio(context.db, contra)
    respuesta = await bcf.llamar(
        "GET", f"/ifc/models/{model_id}/qto/diff", query=_query(request)
    )
    return bcf.respuesta_proxy(respuesta)


@router.get(
    "/ifc/models/{model_id}/mediciones", response_model=RespuestaMedicionesIfc
)
async def get_mediciones(
    model_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    """QTO → ítems de Mediciones calculados en servidor (sin duplicados)."""
    bcf.modelo_propio(context.db, model_id)
    respuesta = await bcf.llamar(
        "GET", f"/ifc/models/{model_id}/qto", query=_query(request)
    )
    if respuesta.status_code != 200:
        return bcf.respuesta_proxy(respuesta)
    return {"ok": True, **bcf.qto_a_mediciones(model_id, bcf.json_sidecar(respuesta))}


@router.post("/ifc/clash")
async def post_clash(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    contenido = await _cuerpo(request)
    datos = bcf.cuerpo_json(contenido)
    if datos.get("project_id"):
        bcf.proyecto_propio(
            context.db, context.asiento_id, datos["project_id"]
        )
    bcf.validar_modelos_del_cuerpo(context.db, datos)
    respuesta = await bcf.llamar(
        "POST", "/ifc/clash", cabeceras=_tipo(request), cuerpo=contenido
    )
    return bcf.respuesta_proxy(respuesta)


# ---------------------------------------------------------------------------
# BCF 3.0: proyectos, topics, comentarios y viewpoints
# ---------------------------------------------------------------------------


@router.post("/3.0/projects")
async def post_proyecto(
    request: Request, context: TenantContext = Depends(get_tenant_context)
):
    contenido = await _cuerpo(request)
    datos = bcf.cuerpo_json(contenido)
    if not datos.get("project_id"):
        raise ErrorApi(
            422, "BCF_PETICION_INVALIDA", "Falta project_id."
        )
    bcf.proyecto_propio(context.db, context.asiento_id, datos["project_id"])
    respuesta = await bcf.llamar(
        "POST", "/bcf/3.0/projects", cabeceras=_tipo(request), cuerpo=contenido
    )
    return bcf.respuesta_proxy(respuesta)


@router.get("/3.0/projects/{proyecto_id}/topics")
async def get_topics(
    proyecto_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.proyecto_propio(context.db, context.asiento_id, proyecto_id)
    respuesta = await bcf.llamar(
        "GET",
        f"/bcf/3.0/projects/{proyecto_id}/topics",
        query=_query(request),
    )
    return bcf.respuesta_proxy(respuesta)


@router.post("/3.0/projects/{proyecto_id}/topics")
async def post_topic(
    proyecto_id: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.proyecto_propio(context.db, context.asiento_id, proyecto_id)
    contenido = await _cuerpo(request)
    if contenido:
        try:
            datos = bcf.cuerpo_json(contenido)
        except ErrorApi:
            datos = {}
        if datos.get("ifc_model_id"):
            bcf.modelo_propio(context.db, str(datos["ifc_model_id"]))
    await bcf.asegurar_proyecto_sidecar(proyecto_id)
    respuesta = await bcf.llamar(
        "POST",
        f"/bcf/3.0/projects/{proyecto_id}/topics",
        cabeceras=_tipo(request),
        cuerpo=contenido,
        query=_query(request),
    )
    return bcf.respuesta_proxy(respuesta)


@router.get("/3.0/projects/{proyecto_id}/topics/{guid}/comments")
async def get_comentarios(
    proyecto_id: str,
    guid: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.proyecto_propio(context.db, context.asiento_id, proyecto_id)
    respuesta = await bcf.llamar(
        "GET",
        f"/bcf/3.0/projects/{proyecto_id}/topics/{guid}/comments",
        query=_query(request),
    )
    return bcf.respuesta_proxy(respuesta)


@router.post("/3.0/projects/{proyecto_id}/topics/{guid}/comments")
async def post_comentario(
    proyecto_id: str,
    guid: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.proyecto_propio(context.db, context.asiento_id, proyecto_id)
    contenido = await _cuerpo(request)
    bcf.cuerpo_json(contenido)
    respuesta = await bcf.llamar(
        "POST",
        f"/bcf/3.0/projects/{proyecto_id}/topics/{guid}/comments",
        cabeceras=_tipo(request),
        cuerpo=contenido,
    )
    return bcf.respuesta_proxy(respuesta)


@router.get("/3.0/projects/{proyecto_id}/topics/{guid}/viewpoints")
async def get_viewpoints(
    proyecto_id: str,
    guid: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.proyecto_propio(context.db, context.asiento_id, proyecto_id)
    respuesta = await bcf.llamar(
        "GET",
        f"/bcf/3.0/projects/{proyecto_id}/topics/{guid}/viewpoints",
        query=_query(request),
    )
    return bcf.respuesta_proxy(respuesta)


@router.post("/3.0/projects/{proyecto_id}/topics/{guid}/viewpoints")
async def post_viewpoint(
    proyecto_id: str,
    guid: str,
    request: Request,
    context: TenantContext = Depends(get_tenant_context),
):
    bcf.proyecto_propio(context.db, context.asiento_id, proyecto_id)
    contenido = await _cuerpo(request)
    bcf.cuerpo_json(contenido)
    respuesta = await bcf.llamar(
        "POST",
        f"/bcf/3.0/projects/{proyecto_id}/topics/{guid}/viewpoints",
        cabeceras=_tipo(request),
        cuerpo=contenido,
    )
    return bcf.respuesta_proxy(respuesta)


@router.api_route(
    "/{resto:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"]
)
async def ruta_invalida(
    resto: str, _context: TenantContext = Depends(get_tenant_context)
) -> Response:
    """Solo se proxya el contrato; todo lo demás es 404 sin llamar al sidecar."""
    raise ErrorApi(404, "RUTA_BCF_INVALIDA", f"/{resto}")
