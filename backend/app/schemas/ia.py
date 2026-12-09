"""Esquemas del copiloto de skills (EX-17) y de la automedición (EX-18).

El cuerpo es cerrado (``extra="forbid"``): solo ``vista``, ``skill``,
``entrada``, ``refId`` y ``proyectoId``. El cliente no puede enviar
``contextoNavegador``, ``datos``, ``items``, ``asiento_id`` ni registros: los
datos los lee el servidor con RLS.

La automedición acepta todavía menos: ``{proyectoId, buscar?}``. La imagen la
lee el servidor del plano del asiento; el cliente nunca la envía.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class IaEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    vista: str
    skill: str
    entrada: str | None = None
    ref_id: str | None = Field(default=None, alias="refId")
    proyecto_id: str | None = Field(default=None, alias="proyectoId")


class SkillPublica(BaseModel):
    id: str
    nombre: str
    desc: str
    ref: str | None = None
    refObligatoria: bool = False
    entrada: dict[str, Any] | None = None
    salida: str = "texto"
    col: str | None = None


class RespuestaSkills(BaseModel):
    ok: bool = True
    llm: bool
    proveedor: str | None = None
    modelo: str | None = None
    vista: str | None = None
    skills: dict[str, list[SkillPublica]]


class RespuestaSkill(BaseModel):
    ok: bool = True
    vista: str
    skill: str
    nombre: str
    salida: str
    col: str | None = None
    hechos: list[str]
    fecha: str
    llm: bool
    modelo: str | None = None
    texto: str | None = None
    propuesta: list[dict[str, Any]]
    descartados: int = 0
    aviso: str | None = None


class FuncionUso(BaseModel):
    clave: str
    nombre: str
    datos: str
    claves: str
    eventos: int
    delAsiento: int
    llm: int = 0
    propuestas: int = 0
    errores: int = 0
    disponible: bool | None = None


class RespuestaUsoIA(BaseModel):
    ok: bool = True
    funciones: list[FuncionUso]
    subencargados: list[dict[str, Any]] = Field(default_factory=list)
    guardiaEEE: dict[str, Any] = Field(default_factory=dict)
    doctrina: str


class AutomedirEntrada(BaseModel):
    """Cuerpo cerrado de la automedición: solo proyecto y búsqueda acotada."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    proyecto_id: str | None = Field(default=None, alias="proyectoId")
    buscar: str | None = Field(default=None, max_length=200)


class ElementoAutomedir(BaseModel):
    tipo: Literal["area", "longitud", "recuento"]
    etiqueta: str
    poligono: list[list[int]]
    confianza: float | None


class RespuestaAutomedir(BaseModel):
    ok: bool = True
    elementos: list[ElementoAutomedir]
    descartados: int
    modelo: str
    proveedor: str
    aviso: str | None = None


class EstadoAutomedir(BaseModel):
    ok: bool = True
    configurada: bool
    proveedor: str | None = None
    modelo: str | None = None
    limiteBytes: int
    tipos: list[str]
