"""Esquemas de los agentes (EX-21).

Los cuerpos son cerrados (``extra="forbid"``): el agente no puede enviar
``asiento_id``, ``datos``, ``items``, ``contexto`` ni ningún campo libre. Los
límites de longitud se validan aquí; el router traduce el error a
``AGENTE_INVALIDO`` (422) para conservar el cuerpo estable ``{ok, error}``.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _CuerpoCerrado(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class AgenteSkillEntrada(_CuerpoCerrado):
    vista: str = Field(min_length=1, max_length=80)
    skill: str = Field(min_length=1, max_length=120)
    entrada: str | None = Field(default=None, max_length=6000)
    ref_id: str | None = Field(default=None, alias="refId", max_length=80)


class AgenteSkillMesaEntrada(_CuerpoCerrado):
    vista: str = Field(min_length=1, max_length=80)
    skill: str = Field(min_length=1, max_length=120)
    proyecto_id: str = Field(alias="proyectoId", min_length=1, max_length=80)
    entrada: str | None = Field(default=None, max_length=6000)


class AgenteFreecadEntrada(_CuerpoCerrado):
    proyecto_id: str = Field(alias="proyectoId", min_length=1, max_length=80)
    parametros: dict[str, Any] | None = None


class AgenteNormativaEntrada(_CuerpoCerrado):
    consulta: str = Field(max_length=2000)
    expediente_id: str | None = Field(
        default=None, alias="expedienteId", max_length=80
    )


class RespuestaYo(BaseModel):
    ok: bool = True
    agente: dict[str, Any]
    ambitos: list[str]
    rol: str


class RespuestaSkills(BaseModel):
    ok: bool = True
    llm: bool
    skills: dict[str, list[dict[str, Any]]]
    ambitos: list[str]
    rol: str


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
    propuesta: list[dict[str, Any]] = Field(default_factory=list)
    descartados: int = 0
    aviso: str | None = None
    aBandeja: int = 0
    detalleBandeja: str | None = None


class RespuestaOrganizacion(BaseModel):
    ok: bool = True
    ultimoCiclo: dict[str, Any] | None = None
    boletin: dict[str, Any] | None = None
    bandejaPendiente: int


class RespuestaCad(BaseModel):
    ok: bool = True
    dxf: dict[str, Any]
    freecad: dict[str, Any]
    modelos: list[dict[str, Any]]


class RespuestaProyectos(BaseModel):
    ok: bool = True
    proyectos: list[dict[str, Any]]


class RespuestaFreecad(BaseModel):
    ok: bool = True
    id: str
    informe: dict[str, Any]


class RespuestaNormativa(BaseModel):
    ok: bool = True
    abstencion: bool
    fuentes: list[dict[str, Any]]
    respuesta: dict[str, Any] | None = None
    aviso: str | None = None
    llm: bool = False
