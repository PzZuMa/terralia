"""Esquemas de CAD y FreeCAD (EX-11).

Las respuestas conservan las formas del contrato de la fuente: la subida y la
corrección de unidades devuelven ``{ok, archivo, unidades, resumen, avisos}``;
la geometría es el documento del parser tal cual; el modelo devuelve
``{ok, id, informe}``. El asiento nunca viaja en la respuesta.
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class UnidadesEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    unidades: str | None = None


class RespuestaDxf(BaseModel):
    ok: bool = True
    archivo: str
    unidades: dict[str, Any]
    resumen: dict[str, Any]
    avisos: list[str]


class EstadoDxf(BaseModel):
    ok: bool
    ezdxf: str | None
    error: str | None
    dwg: bool


class EstadoFreecad(BaseModel):
    disponible: bool
    motor: str


class RespuestaEstadoCad(BaseModel):
    ok: bool = True
    dxf: EstadoDxf
    freecad: EstadoFreecad


class FreecadEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    nombre: str | None = None
    # ``Any`` para responder 400 ESCALA_NO_CALIBRADA (no 422) cuando el valor
    # no es numérico, como fija el contrato.
    escala: Any = None
    items: list[dict[str, Any]] = Field(default_factory=list)
    parametros: dict[str, Any] | None = None


class RespuestaModeloFreecad(BaseModel):
    ok: bool = True
    id: uuid.UUID
    informe: dict[str, Any]


class RespuestaEstadoFreecad(BaseModel):
    ok: bool = True
    disponible: bool
    motor: str
