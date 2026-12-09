"""Rutas de Economía y honorarios (EX-13).

Decisiones de contrato, documentadas en el handoff:

* el documento canónico vive en ``/api/economia`` (módulo ``economia``), no en
  un alias ``/api/oficina/economia``. Así lo audita el módulo correcto y el
  contrato de la 0004 ya declaraba ese prefijo.
* ``/api/politica-precio`` y ``/api/panel-precio`` conservan las rutas del
  sistema anterior; la seed 0017 las añade al módulo ``economia``.
* las propuestas de honorarios son ``/api/economia/honorarios/propuestas``.
  El ``DELETE`` lo gatea EX-03 (``X-Confirmar: SI``), sin duplicar la regla.
* ``POST /api/economia/honorarios`` solo calcula: se clasifica como consulta
  en ``RUTAS_CONSULTA_POST`` y no deja ledger.
* el asiento sale siempre de ``get_tenant_context``; la query se ignora.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import TenantContext, require_economia
from app.core.errores import ErrorApi
from app.schemas.economia import (
    CalculoHonorariosEntrada,
    EnvoltorioPropuesta,
    EnvoltorioPropuestaEdicion,
    ListaPropuestas,
    PanelPrecioRespuesta,
    PoliticaPrecioEntrada,
    RespuestaBorradoPropuesta,
    RespuestaEconomia,
    RespuestaHonorarios,
    RespuestaPoliticaPrecio,
    RespuestaPropuesta,
)
from app.services.economia import (
    actualizar_propuesta,
    borrar_propuesta,
    calculado_de,
    calcular_honorarios,
    calcular_y_guardar_panel,
    construir_politica,
    crear_propuesta,
    documento_vigente,
    guardar_documento,
    guardar_politica,
    leer_politica,
    listar_propuestas,
    metadatos_documento,
    validar_documento,
)

router = APIRouter(tags=["economia"])


def _id_o_404(valor: str) -> uuid.UUID:
    try:
        return uuid.UUID(valor)
    except (TypeError, ValueError):
        raise ErrorApi(404, "PROPUESTA_NO_EXISTE") from None


def _respuesta_plan(
    context: TenantContext, documento: dict[str, Any], sembrado: bool
) -> dict[str, Any]:
    return {
        "ok": True,
        "economia": documento,
        "sembrado": sembrado,
        "calculado": calculado_de(context.db, documento),
        "meta": metadatos_documento(context.db, context.asiento_id),
    }


# ---------------------------------------------------------------------------
# Plan económico
# ---------------------------------------------------------------------------


@router.get("/api/economia", response_model=RespuestaEconomia)
def get_economia(context: TenantContext = Depends(require_economia)):
    """Plan del asiento. Sin fila guardada devuelve la semilla sin persistir."""
    documento, sembrado = documento_vigente(context.db, context.asiento_id)
    return _respuesta_plan(context, documento, sembrado)


@router.put("/api/economia", response_model=RespuestaEconomia)
def put_economia(
    cuerpo: dict[str, Any],
    context: TenantContext = Depends(require_economia),
):
    """Guarda el documento entero y devuelve el cálculo hecho en servidor."""
    documento = cuerpo.get("economia")
    if not isinstance(documento, dict):
        raise ErrorApi(400, "ECONOMIA_INVALIDA")
    documento = validar_documento(documento)
    guardado = guardar_documento(
        context.db, context.asiento_id, documento, context.user
    )
    return _respuesta_plan(context, guardado, False)


# ---------------------------------------------------------------------------
# Cálculo de honorarios (consulta: sin ledger)
# ---------------------------------------------------------------------------


@router.post("/api/economia/honorarios", response_model=RespuestaHonorarios)
def post_honorarios(
    entrada: CalculoHonorariosEntrada,
    _context: TenantContext = Depends(require_economia),
):
    """Motor determinista ``H = CD / (1 − CE − BB)``; no persiste."""
    if entrada.porcentajes.ce + entrada.porcentajes.bb >= 95:
        raise ErrorApi(
            400,
            "PORCENTAJES_INVALIDOS",
            "CE+BB debe quedar por debajo de 95%.",
        )
    resultado = calcular_honorarios({"honorarios": entrada.model_dump()})
    return {
        "ok": True,
        "fases": resultado["fases"],
        "resumen": {
            "horasTotales": resultado["horasTotales"],
            "costeDirecto": resultado["cd"],
            "honorarios": resultado["h"],
            "costeEstructural": resultado["ceE"],
            "beneficioBruto": resultado["bbE"],
            "costeHoraMedio": resultado["costeHoraMedio"],
            "sueloNegociacion": resultado["suelo"],
            "horasColchon": resultado["colchon"],
        },
        "avisos": resultado["avisos"],
    }


# ---------------------------------------------------------------------------
# Propuestas de honorarios
# ---------------------------------------------------------------------------


@router.get(
    "/api/economia/honorarios/propuestas", response_model=ListaPropuestas
)
def get_propuestas(context: TenantContext = Depends(require_economia)):
    return {"ok": True, "propuestas": listar_propuestas(context.db)}


@router.post(
    "/api/economia/honorarios/propuestas", response_model=RespuestaPropuesta
)
def post_propuesta(
    payload: EnvoltorioPropuesta,
    context: TenantContext = Depends(require_economia),
):
    datos = payload.item.model_dump(exclude_unset=True, by_alias=False)
    propuesta = crear_propuesta(context.db, context.asiento_id, datos, context.user)
    return {"ok": True, "propuesta": propuesta}


@router.put(
    "/api/economia/honorarios/propuestas/{propuesta_id}",
    response_model=RespuestaPropuesta,
)
def put_propuesta(
    propuesta_id: str,
    payload: EnvoltorioPropuestaEdicion,
    context: TenantContext = Depends(require_economia),
):
    datos = payload.item.model_dump(exclude_unset=True, by_alias=False)
    propuesta = actualizar_propuesta(
        context.db, _id_o_404(propuesta_id), datos, context.user
    )
    return {"ok": True, "propuesta": propuesta}


@router.delete(
    "/api/economia/honorarios/propuestas/{propuesta_id}",
    response_model=RespuestaBorradoPropuesta,
)
def delete_propuesta(
    propuesta_id: str,
    context: TenantContext = Depends(require_economia),
):
    return {
        "ok": True,
        "borrado": borrar_propuesta(context.db, _id_o_404(propuesta_id)),
    }


# ---------------------------------------------------------------------------
# Política de precio
# ---------------------------------------------------------------------------


@router.get("/api/politica-precio", response_model=RespuestaPoliticaPrecio)
def get_politica(context: TenantContext = Depends(require_economia)):
    politica = leer_politica(context.db, context.asiento_id)
    respuesta: dict[str, Any] = {"ok": True, "politicaPrecio": politica}
    if politica is None:
        respuesta["aviso"] = "Sin política guardada todavía."
    return respuesta


@router.post("/api/politica-precio", response_model=RespuestaPoliticaPrecio)
def post_politica(
    entrada: PoliticaPrecioEntrada,
    context: TenantContext = Depends(require_economia),
):
    documento, _ = documento_vigente(context.db, context.asiento_id)
    aprobada_por = context.user.email or context.user.full_name or ""
    politica = construir_politica(
        documento, entrada.model_dump(), aprobada_por
    )
    guardada = guardar_politica(
        context.db, context.asiento_id, politica, aprobada_por, context.user
    )
    return {"ok": True, "politicaPrecio": guardada}


# ---------------------------------------------------------------------------
# Panel de precio
# ---------------------------------------------------------------------------


@router.get("/api/panel-precio", response_model=PanelPrecioRespuesta)
def get_panel_precio(context: TenantContext = Depends(require_economia)):
    """Panel calculado y su última foto guardada (una fila por asiento)."""
    panel, calculado_en = calcular_y_guardar_panel(
        context.db, context.asiento_id, datetime.now(UTC).date()
    )
    return {"ok": True, **panel, "calculadoEn": calculado_en}
