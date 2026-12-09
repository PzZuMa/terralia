"""Esquemas de Economía (EX-13).

* El plan se transporta como documento abierto (JSONB); el cálculo derivado va
  aparte, ya hecho por el servidor, para que el navegador solo formatee.
* Los nombres de salida conservan el estilo del legacy (``costeDirecto``,
  ``costeEstructural``, ``previstasVsConsumidas``) porque el contrato y EX-17
  los consumen.
* Las propuestas aceptan el envoltorio ``{item: ...}`` del CRUD genérico del
  sistema anterior y exponen ``camelCase``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auditoria_usuario import AuditoriaUsuarioRead


class RespuestaEconomia(BaseModel):
    ok: bool = True
    economia: dict[str, Any]
    sembrado: bool
    calculado: dict[str, Any]
    meta: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Cálculo de honorarios
# ---------------------------------------------------------------------------


class PorcentajesHonorarios(BaseModel):
    model_config = ConfigDict(extra="ignore")

    cd: float = 40
    ce: float = 30
    bb: float = 30


class LineaHonorariosEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rol: str = ""
    semanas: float | None = None
    diasSemana: float = 0
    horasDia: float = 0
    costeHora: float = 0


class FaseHonorariosEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    nombre: str = "fase"
    semanas: float = 0
    lineas: list[LineaHonorariosEntrada] = Field(default_factory=list)


class CalculoHonorariosEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    porcentajes: PorcentajesHonorarios = Field(
        default_factory=PorcentajesHonorarios
    )
    fases: list[FaseHonorariosEntrada] = Field(default_factory=list)


class ResumenHonorarios(BaseModel):
    horasTotales: float
    costeDirecto: float
    honorarios: float
    costeEstructural: float
    beneficioBruto: float
    costeHoraMedio: float
    sueloNegociacion: float
    horasColchon: float


class RespuestaHonorarios(BaseModel):
    ok: bool = True
    fases: list[dict[str, Any]]
    resumen: ResumenHonorarios
    avisos: list[str]


# ---------------------------------------------------------------------------
# Propuestas
# ---------------------------------------------------------------------------


class PropuestaAlta(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    titulo: str
    horas: Decimal | None = None
    coste_directo: Decimal | None = Field(
        default=None, validation_alias="costeDirecto"
    )
    honorarios: Decimal | None = None
    coste_estructural: Decimal | None = Field(
        default=None, validation_alias="costeEstructural"
    )
    beneficio_bruto: Decimal | None = Field(
        default=None, validation_alias="beneficioBruto"
    )
    suelo_negociacion: Decimal | None = Field(
        default=None, validation_alias="sueloNegociacion"
    )
    estado: str = "borrador"


class PropuestaEdicion(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    titulo: str | None = None
    horas: Decimal | None = None
    coste_directo: Decimal | None = Field(
        default=None, validation_alias="costeDirecto"
    )
    honorarios: Decimal | None = None
    coste_estructural: Decimal | None = Field(
        default=None, validation_alias="costeEstructural"
    )
    beneficio_bruto: Decimal | None = Field(
        default=None, validation_alias="beneficioBruto"
    )
    suelo_negociacion: Decimal | None = Field(
        default=None, validation_alias="sueloNegociacion"
    )
    estado: str | None = None


class PropuestaRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    titulo: str
    horas: float
    coste_directo: float = Field(serialization_alias="costeDirecto")
    honorarios: float
    coste_estructural: float = Field(serialization_alias="costeEstructural")
    beneficio_bruto: float = Field(serialization_alias="beneficioBruto")
    suelo_negociacion: float = Field(serialization_alias="sueloNegociacion")
    estado: str
    creado_en: datetime = Field(serialization_alias="creadoEn")
    actualizado_en: datetime = Field(serialization_alias="actualizadoEn")


class EnvoltorioPropuesta(BaseModel):
    item: PropuestaAlta


class EnvoltorioPropuestaEdicion(BaseModel):
    item: PropuestaEdicion


class ListaPropuestas(BaseModel):
    ok: bool = True
    propuestas: list[PropuestaRead]


class RespuestaPropuesta(BaseModel):
    ok: bool = True
    propuesta: PropuestaRead


class RespuestaBorradoPropuesta(BaseModel):
    ok: bool = True
    borrado: uuid.UUID


# ---------------------------------------------------------------------------
# Política de precio
# ---------------------------------------------------------------------------


class PoliticaPrecioEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    preset: str | None = None
    ssPct: float | None = None
    fraccionDGSocios: float | None = None
    ce: float | None = None
    bb: float | None = None


class RespuestaPoliticaPrecio(BaseModel):
    ok: bool = True
    politicaPrecio: dict[str, Any] | None
    aviso: str | None = None


# ---------------------------------------------------------------------------
# Panel de precio
# ---------------------------------------------------------------------------


class PanelPrecioRespuesta(BaseModel):
    ok: bool = True
    horaCobrada: float | None
    sueloHora: float | None
    minimoHora: float | None
    semaforo: str | None
    cargasSocio: dict[str, dict[str, int]]
    costeAdministracion: int | None
    horasMedicion: int
    concentracion: list[dict[str, Any]]
    alertaConcentracion: list[dict[str, Any]]
    dso: int | None
    provisionImpagos: float
    costeLicitacion: list[dict[str, Any]]
    planVsReal: list[dict[str, Any]]
    previstasVsConsumidas: dict[str, dict[str, Any]]
    calculadoEn: datetime
