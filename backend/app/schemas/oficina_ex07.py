"""Esquemas de entrada y salida de EX-07.

* ``/api/horas`` recibe un cuerpo **plano** (sin envoltorio ``item``), como el
  legacy. Los campos de identidad (``usuario``, ``usuarioId``, ``t``, ``id``)
  se aceptan pero se ignoran: el servidor los pone siempre.
* ``/api/oficina/diarioobra`` conserva el envoltorio ``item`` y la forma del
  CRUD genérico. ``usuario`` se acepta en el cuerpo y se ignora: la autoría es
  la de la sesión.
* Las fotos llegan en el formato del legacy ``{nombre, datos, kb?}``; ``datos``
  es un dataURL y ``kb`` es un dato de presentación que no se usa para decidir
  nada (el tamaño real se mide por el contenido y por el tope de 3 MB).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.auditoria_usuario import AuditoriaUsuarioRead
from app.schemas.oficina import _ItemBase, _NoMutables, _obligatorio


def _uuid_vacio_a_none(valor):
    # Un <select> sin expediente puede enviar cadena vacía.
    return None if valor == "" else valor


def _rechazar_booleano(valor):
    if isinstance(valor, bool):
        raise ValueError("debe ser un número entero")
    return valor


# ---------------------------------------------------------------------------
# Horas
# ---------------------------------------------------------------------------


class HoraAlta(_ItemBase):
    """Cuerpo plano de ``POST /api/horas``."""

    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    fase: str | None = None
    tipo: str | None = None
    minutos: int = 0
    nota: str | None = None
    # Aceptados y deliberadamente ignorados: la identidad y el instante son
    # del servidor.
    usuario: Any = None
    usuario_id: Any = Field(default=None, validation_alias="usuarioId")
    t: Any = None
    id: Any = None

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)

    @field_validator("minutos", mode="before")
    @classmethod
    def sin_booleanos(cls, valor):
        return _rechazar_booleano(valor)


class HoraRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    t: datetime
    usuario_id: uuid.UUID | None = Field(
        validation_alias="usuario_id", serialization_alias="usuarioId"
    )
    usuario: str | None
    expediente_id: uuid.UUID | None = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    fase: str
    tipo: str
    minutos: int
    nota: str
    puede_borrar: bool = Field(serialization_alias="puedeBorrar")


class RespuestaHora(BaseModel):
    ok: bool = True
    hora: HoraRead


class RespuestaHoras(BaseModel):
    ok: bool = True
    horas: list[HoraRead]
    por_expediente: dict[str, int] = Field(serialization_alias="porExpediente")
    total_minutos: int = Field(serialization_alias="totalMinutos")
    total_semana: int = Field(serialization_alias="totalSemana")


class RespuestaBorradoHora(BaseModel):
    ok: bool = True
    borrado: uuid.UUID


# ---------------------------------------------------------------------------
# Diario de obra
# ---------------------------------------------------------------------------


class FotoAlta(BaseModel):
    """Foto del legacy: dataURL + nombre de presentación (y ``kb`` ignorado)."""

    model_config = ConfigDict(extra="ignore")

    nombre: str | None = None
    datos: str
    kb: float | int | None = None


class DiarioAlta(_ItemBase):
    fecha: datetime | None = None
    tipo: str | None = None
    texto: str
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    origen: str | None = None
    fotos: list[FotoAlta] | None = None
    # Campos del CRUD genérico que se aceptan y se ignoran.
    usuario: Any = None
    id: Any = None
    creado_en: Any = Field(default=None, validation_alias="creadoEn")
    actualizado_en: Any = Field(default=None, validation_alias="actualizadoEn")

    @field_validator("texto")
    @classmethod
    def validar_texto(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class DiarioEdicion(_NoMutables, _ItemBase):
    fecha: datetime | None = None
    tipo: str | None = None
    texto: str | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    origen: str | None = None
    fotos: list[FotoAlta] | None = None
    usuario: Any = None

    @field_validator("fecha")
    @classmethod
    def fecha_no_nula(cls, valor):
        if valor is None:
            raise ValueError("la fecha no puede ser nula")
        return valor

    @field_validator("texto")
    @classmethod
    def validar_texto(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class AdjuntoLeido(BaseModel):
    """Metadatos de una foto: nunca viaja el base64."""

    id: uuid.UUID
    nombre: str | None
    kb: int
    url: str


class DiarioRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(populate_by_name=True)

    id: uuid.UUID
    fecha: datetime
    tipo: str | None
    texto: str
    expediente_id: uuid.UUID | None = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    usuario: str | None
    origen: str | None
    fotos: list[AdjuntoLeido]
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


class EnvoltorioDiario(BaseModel):
    item: DiarioAlta


class EnvoltorioDiarioEdicion(BaseModel):
    item: DiarioEdicion


class ListaDiario(BaseModel):
    ok: bool = True
    items: list[DiarioRead]


class ItemDiario(BaseModel):
    ok: bool = True
    item: DiarioRead
