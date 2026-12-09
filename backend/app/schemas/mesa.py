"""Esquemas de la mesa de obra (EX-10).

El contrato conserva los nombres camelCase del legacy (``actualizadoEn``,
``numItems``, ``creadoEn``) y oculta el asiento: la API nunca lo recibe del
cliente ni lo devuelve. Los valores geométricos (``valor``/``unidad``) se
calculan en servidor y viajan ya resueltos.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Punto(BaseModel):
    model_config = ConfigDict(extra="ignore")

    x: float
    y: float


class PlanoRef(BaseModel):
    """Referencia del cliente a un plano ya registrado.

    ``tipo`` se acepta y se ignora: el servidor deriva el tipo del registro.
    ``original`` se acepta por compatibilidad con el contrato del legacy; el
    nombre original canónico es el que se guardó al subir el plano.
    """

    model_config = ConfigDict(extra="ignore")

    archivo: str
    original: str | None = None
    tipo: str | None = None


class ProyectoAlta(BaseModel):
    model_config = ConfigDict(extra="ignore")

    nombre: str | None = None
    plano: PlanoRef | None = None


class ProyectoEdicion(BaseModel):
    """Campos fusionables del PUT; los ausentes conservan su valor."""

    model_config = ConfigDict(extra="ignore")

    nombre: str | None = None
    escala: float | None = None
    sistema: str | None = None
    pagina: int | None = None
    zona: str | None = None
    comprobaciones: list[Any] | None = None
    conversacion: list[Any] | None = None
    coordinaciones: list[Any] | None = None
    items: list[dict[str, Any]] | None = None


class PlanoLeido(BaseModel):
    id: uuid.UUID
    archivo: str
    tipo: str
    original: str | None
    bytes: int


class MedicionLeida(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: uuid.UUID
    tipo: str
    etiqueta: str
    puntos: list[Punto]
    precio: float
    desperdicio: float
    origen: str
    ref: str | None = None
    confianza: float | None
    creado_en: datetime = Field(serialization_alias="creadoEn")
    pagina: int
    valor: float
    unidad: str
    cantidad: float | None = None
    capitulo: str | None = None


class ProyectoLeido(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: uuid.UUID
    nombre: str
    escala: float | None
    sistema: str
    pagina: int
    zona: str
    plano: PlanoLeido | None
    items: list[MedicionLeida]
    comprobaciones: list[Any]
    conversacion: list[Any]
    coordinaciones: list[Any]
    creado_en: datetime = Field(serialization_alias="creadoEn")
    actualizado_en: datetime = Field(serialization_alias="actualizadoEn")


class ProyectoResumen(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: uuid.UUID
    nombre: str
    actualizado_en: datetime = Field(serialization_alias="actualizadoEn")
    num_items: int = Field(serialization_alias="numItems")
    plano: PlanoLeido | None


class RespuestaProyectos(BaseModel):
    ok: bool = True
    proyectos: list[ProyectoResumen]


class RespuestaProyecto(BaseModel):
    ok: bool = True
    proyecto: ProyectoLeido


class RespuestaActualizacion(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    ok: bool = True
    actualizado_en: datetime = Field(serialization_alias="actualizadoEn")
    items: list[MedicionLeida]


class RespuestaPlanoSubido(BaseModel):
    ok: bool = True
    archivo: str
    bytes: int
    tipo: str


class CalibracionEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    px: float
    valor: float
    unidad: str


class RespuestaCalibracion(BaseModel):
    ok: bool = True
    escala: float


class ItemSugerencia(BaseModel):
    """Ítem de entrada de las sugerencias: forma libre del legacy."""

    model_config = ConfigDict(extra="allow")

    tipo: str | None = None
    etiqueta: str | None = None
    puntos: list[dict[str, Any]] | None = None
    cantidad: float | None = None
    unidad: str | None = None
    id: str | None = None


class SugerenciasEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    escala: float | None = None
    sistema: str = "m"
    items: list[ItemSugerencia] = Field(default_factory=list)


class AccionSugerida(BaseModel):
    model_config = ConfigDict(extra="ignore")

    calibrar: float | None = None
    etiqueta: str | None = None
    completar: list[Punto] | None = None


class Sugerencia(BaseModel):
    tipo: str
    texto: str
    accion: AccionSugerida | None = None


class RespuestaSugerencias(BaseModel):
    ok: bool = True
    sugerencia: Sugerencia | None
