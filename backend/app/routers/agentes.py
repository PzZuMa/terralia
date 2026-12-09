"""Rutas de los agentes externos (EX-21).

El token ``Authorization: Bearer obra_ag_…`` es la única credencial: no hay
sesión de usuario ni ``?asiento=``. Todas las rutas aplican la cuota por token
(30/min) y la RLS del asiento del agente.

Contrato de códigos:

* ``401 TOKEN_INVALIDO`` (con ``WWW-Authenticate: Bearer``).
* ``429 CUOTA_AGENTE`` / ``429 CUOTA_FREECAD_AGENTE``.
* ``403 FUERA_DE_AMBITO``; ``403 SOLO_ESTUDIO_TITULAR``/``ROL_SIN_ACCESO`` si
  el ámbito explícito intenta ampliar el rol efectivo.
* ``404 VISTA_INVALIDA``, ``SKILL_INVALIDA``, ``PROYECTO_NO_EXISTE``,
  ``MODELO_NO_ENCONTRADO``, ``EXPEDIENTE_NO_EXISTE`` y
  ``RUTA_AGENTE_INVALIDA`` para el resto de rutas.
* ``400 PROYECTO_REQUERIDO``, ``ENTRADA_REQUERIDA``, ``REGISTRO_REQUERIDO``,
  ``CONSULTA_INVALIDA``, ``PARAMETROS_INVALIDOS``, ``ESCALA_NO_CALIBRADA``,
  ``SIN_PARTIDAS``.
* ``413 AGENTE_DEMASIADO_GRANDE`` y ``422 AGENTE_INVALIDO`` para cuerpos.
* ``501 FREECAD_NO_DISPONIBLE`` (divergencia: el legacy usaba 503) y
  ``503 URBALEX_NO_CONFIGURADO``/``IA_SOLO_EEE``.

No hay rutas de alta ni revocación: el CLI ``scripts/agentes_cli.py`` es el
camino sancionado. Las propuestas van a la bandeja con ``origen=agente:<id>``
y nunca se devuelven como accionables.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ValidationError

from app.api.deps_agentes import AgenteContext, get_agente_context
from app.core.cuerpo import leer_cuerpo_limitado
from app.core.errores import ErrorApi
from app.schemas.agentes import (
    AgenteFreecadEntrada,
    AgenteNormativaEntrada,
    AgenteSkillEntrada,
    AgenteSkillMesaEntrada,
    RespuestaCad,
    RespuestaFreecad,
    RespuestaNormativa,
    RespuestaOrganizacion,
    RespuestaProyectos,
    RespuestaSkill,
    RespuestaSkills,
    RespuestaYo,
)
from app.services.agentes import servicio

router = APIRouter(prefix="/api/agentes", tags=["agentes"])

MAX_CUERPO_BYTES = 16 * 1024


def _validar(modelo: type[BaseModel], crudo: bytes) -> BaseModel:
    try:
        return modelo.model_validate_json(crudo)
    except ValidationError:
        raise ErrorApi(
            422, "AGENTE_INVALIDO", "El cuerpo no cumple el esquema cerrado."
        ) from None


async def _cuerpo(request: Request) -> bytes:
    return await leer_cuerpo_limitado(
        request,
        MAX_CUERPO_BYTES,
        "AGENTE_DEMASIADO_GRANDE",
        "límite 16 KB",
    )


def _marcar(request: Request, **datos) -> None:
    request.state.agente_uso = datos


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------


@router.get("/yo", response_model=RespuestaYo)
def get_yo(
    response: Response, context: AgenteContext = Depends(get_agente_context)
):
    response.headers["Cache-Control"] = "no-store"
    return servicio.yo(context.agente)


@router.get("/skills", response_model=RespuestaSkills)
def get_skills(
    response: Response, context: AgenteContext = Depends(get_agente_context)
):
    response.headers["Cache-Control"] = "no-store"
    return servicio.skills(context.agente)


@router.get("/organizacion", response_model=RespuestaOrganizacion)
def get_organizacion(
    response: Response, context: AgenteContext = Depends(get_agente_context)
):
    response.headers["Cache-Control"] = "no-store"
    return servicio.organizacion(context.agente, context.db)


@router.get("/cad", response_model=RespuestaCad)
def get_cad(
    response: Response, context: AgenteContext = Depends(get_agente_context)
):
    response.headers["Cache-Control"] = "no-store"
    return servicio.cad(context.agente, context.db)


@router.get("/proyectos", response_model=RespuestaProyectos)
def get_proyectos(
    response: Response, context: AgenteContext = Depends(get_agente_context)
):
    response.headers["Cache-Control"] = "no-store"
    return servicio.proyectos(context.agente, context.db)


@router.get("/freecad/{modelo_id}", response_model=RespuestaFreecad)
def get_freecad(
    modelo_id: str,
    response: Response,
    context: AgenteContext = Depends(get_agente_context),
):
    response.headers["Cache-Control"] = "no-store"
    return servicio.obtener_freecad(context.agente, context.db, modelo_id)


# ---------------------------------------------------------------------------
# Ejecución
# ---------------------------------------------------------------------------


@router.post("/skill", response_model=RespuestaSkill)
async def post_skill(
    request: Request, context: AgenteContext = Depends(get_agente_context)
):
    datos = _validar(AgenteSkillEntrada, await _cuerpo(request))
    assert isinstance(datos, AgenteSkillEntrada)
    resultado = await servicio.ejecutar(
        context.agente,
        context.db,
        vista=datos.vista,
        skill=datos.skill,
        entrada=datos.entrada,
        ref_id=datos.ref_id,
    )
    _marcar(
        request,
        vista=datos.vista,
        skill=datos.skill,
        llm=resultado["llm"],
        propuestas=resultado["aBandeja"],
        descartados=resultado.get("descartados", 0),
    )
    return resultado


@router.post("/skill-mesa", response_model=RespuestaSkill)
async def post_skill_mesa(
    request: Request, context: AgenteContext = Depends(get_agente_context)
):
    datos = _validar(AgenteSkillMesaEntrada, await _cuerpo(request))
    assert isinstance(datos, AgenteSkillMesaEntrada)
    resultado = await servicio.ejecutar_mesa(
        context.agente,
        context.db,
        vista=datos.vista,
        skill=datos.skill,
        proyecto_id=datos.proyecto_id,
        entrada=datos.entrada,
    )
    _marcar(
        request,
        vista=datos.vista,
        skill=datos.skill,
        llm=resultado["llm"],
        propuestas=resultado["aBandeja"],
        descartados=resultado.get("descartados", 0),
    )
    return resultado


@router.post("/freecad", response_model=RespuestaFreecad)
async def post_freecad(
    request: Request, context: AgenteContext = Depends(get_agente_context)
):
    datos = _validar(AgenteFreecadEntrada, await _cuerpo(request))
    assert isinstance(datos, AgenteFreecadEntrada)
    resultado = servicio.generar_freecad(
        context.agente,
        context.db,
        proyecto_id=datos.proyecto_id,
        parametros=datos.parametros,
    )
    _marcar(request, vista="FreeCAD", skill="modelo")
    return resultado


@router.post("/normativa", response_model=RespuestaNormativa)
async def post_normativa(
    request: Request, context: AgenteContext = Depends(get_agente_context)
):
    datos = _validar(AgenteNormativaEntrada, await _cuerpo(request))
    assert isinstance(datos, AgenteNormativaEntrada)
    resultado = await servicio.normativa(
        context.agente,
        context.db,
        consulta=datos.consulta,
        expediente_id=datos.expediente_id,
    )
    _marcar(
        request,
        vista="Normativa",
        skill="consulta",
        llm=resultado["llm"],
    )
    return resultado


# ---------------------------------------------------------------------------
# Cualquier otra ruta bajo /api/agentes
# ---------------------------------------------------------------------------


@router.api_route(
    "",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def ruta_agente_raiz(
    _context: AgenteContext = Depends(get_agente_context),
):
    raise ErrorApi(404, "RUTA_AGENTE_INVALIDA")


@router.api_route(
    "/{resto:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def ruta_agente_desconocida(
    resto: str, _context: AgenteContext = Depends(get_agente_context)
):
    del resto
    raise ErrorApi(404, "RUTA_AGENTE_INVALIDA")
