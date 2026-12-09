"""Esquemas de entrada y salida de oficina (EX-04).

Los campos y obligatorios vienen de los formularios del sistema anterior
(clientes: nombre; expedientes: ref y titulo; encargos: titulo). No se añaden
validaciones que el legacy no tuviera (formato de email, unicidad, listas
cerradas de tipo/estado); sí se fija en servidor lo que la especificación
exige: obligatorios no vacíos y probabilidad entera 0-100.

La API conserva los nombres del legacy en JSON (``creadoEn``, ``actualizadoEn``,
``clienteId``) y usa ``snake_case`` en la base y en Python.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.auditoria_usuario import AuditoriaUsuarioRead


def _obligatorio(valor: str) -> str:
    if not isinstance(valor, str):
        raise ValueError("debe ser texto")
    limpio = valor.strip()
    if not limpio:
        raise ValueError("no puede estar vacío")
    return limpio


class _ItemBase(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class _NoMutables(BaseModel):
    """Campos que el legacy preservaba aunque el cliente los enviara en PUT."""

    id: uuid.UUID | None = None
    creado_en: datetime | None = Field(default=None, validation_alias="creadoEn")
    actualizado_en: datetime | None = Field(
        default=None, validation_alias="actualizadoEn"
    )


# ---------------------------------------------------------------------------
# Clientes
# ---------------------------------------------------------------------------


class ClienteAlta(_ItemBase):
    nombre: str = Field(max_length=200)
    nif: str | None = Field(default=None, max_length=40)
    contacto: str | None = Field(default=None, max_length=200)
    telefono: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=254)
    direccion: str | None = None
    notas: str | None = None

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, valor: str) -> str:
        return _obligatorio(valor)


class ClienteEdicion(_NoMutables, _ItemBase):
    nombre: str | None = Field(default=None, max_length=200)
    nif: str | None = Field(default=None, max_length=40)
    contacto: str | None = Field(default=None, max_length=200)
    telefono: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=254)
    direccion: str | None = None
    notas: str | None = None

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, valor: str | None) -> str:
        # El validador no corre si el campo no se envía; un null explícito no
        # puede vaciar una columna NOT NULL.
        return _obligatorio(valor)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Expedientes
# ---------------------------------------------------------------------------


class ExpedienteAlta(_ItemBase):
    ref: str = Field(max_length=100)
    titulo: str = Field(max_length=300)
    cliente_id: uuid.UUID | None = Field(default=None, validation_alias="clienteId")
    obra_id: uuid.UUID | None = Field(default=None, validation_alias="obraId")
    direccion: str | None = None
    municipio: str | None = Field(default=None, max_length=150)
    tipo: str | None = Field(default=None, max_length=50)
    estado: str | None = Field(default=None, max_length=50)
    honorarios: Decimal | None = None
    horas_previstas: Decimal | None = Field(
        default=None, validation_alias="horasPrevistas", ge=0
    )
    notas: str | None = None

    @field_validator("ref", "titulo")
    @classmethod
    def validar_obligatorios(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("cliente_id", "obra_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        # Un <select> sin cliente/obra puede enviar cadena vacía.
        return None if valor == "" else valor


class ExpedienteEdicion(_NoMutables, _ItemBase):
    ref: str | None = Field(default=None, max_length=100)
    titulo: str | None = Field(default=None, max_length=300)
    cliente_id: uuid.UUID | None = Field(default=None, validation_alias="clienteId")
    obra_id: uuid.UUID | None = Field(default=None, validation_alias="obraId")
    direccion: str | None = None
    municipio: str | None = Field(default=None, max_length=150)
    tipo: str | None = Field(default=None, max_length=50)
    estado: str | None = Field(default=None, max_length=50)
    honorarios: Decimal | None = None
    horas_previstas: Decimal | None = Field(
        default=None, validation_alias="horasPrevistas", ge=0
    )
    notas: str | None = None

    @field_validator("ref", "titulo")
    @classmethod
    def validar_obligatorios(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("cliente_id", "obra_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return None if valor == "" else valor


# ---------------------------------------------------------------------------
# Encargos
# ---------------------------------------------------------------------------


class EncargoAlta(_ItemBase):
    titulo: str = Field(max_length=300)
    cliente: str | None = Field(default=None, max_length=200)
    tipo: str | None = Field(default=None, max_length=50)
    importe: Decimal | None = None
    probabilidad: int | None = Field(default=None, ge=0, le=100)
    fecha: date | None = None
    estado: str | None = Field(default=None, max_length=50)
    horas_estimadas: Decimal | None = Field(
        default=None, validation_alias="horasEstimadas", ge=0
    )
    notas: str | None = None

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("probabilidad", mode="before")
    @classmethod
    def rechazar_booleanos(cls, valor):
        if isinstance(valor, bool):
            raise ValueError("debe ser un entero entre 0 y 100")
        return valor


class EncargoEdicion(_NoMutables, _ItemBase):
    titulo: str | None = Field(default=None, max_length=300)
    cliente: str | None = Field(default=None, max_length=200)
    tipo: str | None = Field(default=None, max_length=50)
    importe: Decimal | None = None
    probabilidad: int | None = Field(default=None, ge=0, le=100)
    fecha: date | None = None
    estado: str | None = Field(default=None, max_length=50)
    horas_estimadas: Decimal | None = Field(
        default=None, validation_alias="horasEstimadas", ge=0
    )
    notas: str | None = None

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("probabilidad", mode="before")
    @classmethod
    def rechazar_booleanos(cls, valor):
        if isinstance(valor, bool):
            raise ValueError("debe ser un entero entre 0 y 100")
        return valor


# ---------------------------------------------------------------------------
# Salida: nombres del legacy y forma de respuesta del legacy
# ---------------------------------------------------------------------------


class ClienteRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    nif: str | None
    contacto: str | None
    telefono: str | None
    email: str | None
    direccion: str | None
    notas: str | None
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


class ExpedienteRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    titulo: str
    cliente_id: uuid.UUID | None = Field(
        validation_alias="cliente_id", serialization_alias="clienteId"
    )
    obra_id: uuid.UUID | None = Field(
        default=None,
        validation_alias="obra_id",
        serialization_alias="obraId",
    )
    direccion: str | None
    municipio: str | None
    tipo: str | None
    estado: str | None
    honorarios: float | None
    horas_previstas: float | None = Field(
        default=None, validation_alias="horas_previstas", serialization_alias="horasPrevistas"
    )
    notas: str | None
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


class EncargoRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    titulo: str
    cliente: str | None
    tipo: str | None
    importe: float | None
    probabilidad: int | None
    fecha: date | None
    estado: str | None
    horas_estimadas: float | None = Field(
        default=None, validation_alias="horas_estimadas", serialization_alias="horasEstimadas"
    )
    notas: str | None
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


class EnvoltorioCliente(BaseModel):
    item: ClienteAlta


class EnvoltorioClienteEdicion(BaseModel):
    item: ClienteEdicion


class EnvoltorioExpediente(BaseModel):
    item: ExpedienteAlta


class EnvoltorioExpedienteEdicion(BaseModel):
    item: ExpedienteEdicion


class EnvoltorioEncargo(BaseModel):
    item: EncargoAlta


class EnvoltorioEncargoEdicion(BaseModel):
    item: EncargoEdicion


class ListaClientes(BaseModel):
    ok: bool = True
    items: list[ClienteRead]


class ListaExpedientes(BaseModel):
    ok: bool = True
    items: list[ExpedienteRead]


class ListaEncargos(BaseModel):
    ok: bool = True
    items: list[EncargoRead]


class ItemCliente(BaseModel):
    ok: bool = True
    item: ClienteRead


class ItemExpediente(BaseModel):
    ok: bool = True
    item: ExpedienteRead


class ItemEncargo(BaseModel):
    ok: bool = True
    item: EncargoRead


class RespuestaOk(BaseModel):
    ok: bool = True


class ResultadoBusqueda(BaseModel):
    vista: str
    col: str
    id: str
    titulo: str
    detalle: str


class RespuestaBusqueda(BaseModel):
    ok: bool = True
    resultados: list[ResultadoBusqueda]
