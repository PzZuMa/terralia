"""Esquemas de entrada y salida de EX-06.

Los campos y obligatorios vienen de los formularios del sistema anterior
(tareas: titulo; lecciones: fecha/titulo/detalle; peritaciones: fecha; apuntes:
fecha/tipo/concepto/importe). No se añaden validaciones que el legacy no
tuviera: no hay listas cerradas de tipo/estado/ámbito, ni unicidad, ni
longitudes máximas (el tope real es el de 3 MB por ítem).

Compatibilidad de tareas: ``estado`` es el campo canónico y ``hecha`` el
booleano antiguo. Al escribir se sincronizan (si llega ``estado`` manda él; si
solo llega ``hecha``, se ajusta ``estado`` para que la lectura coincida). Al
leer, la respuesta siempre trae ambos coherentes:
``estado = estado or ('hecha' si hecha si no 'pendiente')``.

``BacklogAlta`` es el cuerpo **plano** de ``/api/backlog`` (sin envoltorio
``item``), como en el legacy.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.auditoria_usuario import AuditoriaUsuarioRead
from app.schemas.oficina import _ItemBase, _NoMutables, _obligatorio


def _no_nulo(valor):
    if valor is None:
        raise ValueError("no puede ser nulo")
    return valor


def _uuid_vacio_a_none(valor):
    # Un <select> sin expediente puede enviar cadena vacía.
    return None if valor == "" else valor


# ---------------------------------------------------------------------------
# Tareas
# ---------------------------------------------------------------------------


class TareaAlta(_ItemBase):
    titulo: str
    vence: date | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    estado: str | None = None
    notas: str | None = None
    hecha: bool | None = None

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class TareaEdicion(_NoMutables, _ItemBase):
    titulo: str | None = None
    vence: date | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    estado: str | None = None
    notas: str | None = None
    hecha: bool | None = None

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class TareaRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    titulo: str
    vence: date | None
    expediente_id: uuid.UUID | None = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    estado: str
    notas: str | None
    hecha: bool
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )

    @classmethod
    def desde(cls, registro) -> TareaRead:
        """Normaliza el booleano antiguo: ``estado`` canónico y ``hecha`` coherente."""
        canonico = registro.estado or ("hecha" if registro.hecha else "pendiente")
        return cls(
            id=registro.id,
            titulo=registro.titulo,
            vence=registro.vence,
            expediente_id=registro.expediente_id,
            estado=canonico,
            notas=registro.notas,
            hecha=canonico == "hecha",
            creado_en=registro.creado_en,
            actualizado_en=registro.actualizado_en,
            creado_por_id=registro.creado_por_id,
            creado_por=registro.creado_por,
            actualizado_por_id=registro.actualizado_por_id,
            actualizado_por=registro.actualizado_por,
        )


# ---------------------------------------------------------------------------
# Lecciones
# ---------------------------------------------------------------------------


class LeccionAlta(_ItemBase):
    fecha: date
    ambito: str | None = None
    titulo: str
    detalle: str
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    aplicada: bool | None = None

    @field_validator("titulo", "detalle")
    @classmethod
    def validar_obligatorios(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class LeccionEdicion(_NoMutables, _ItemBase):
    fecha: date | None = None
    ambito: str | None = None
    titulo: str | None = None
    detalle: str | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    aplicada: bool | None = None

    @field_validator("fecha")
    @classmethod
    def validar_fecha(cls, valor):
        return _no_nulo(valor)

    @field_validator("titulo", "detalle")
    @classmethod
    def validar_obligatorios(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class LeccionRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fecha: date
    ambito: str | None
    titulo: str
    detalle: str
    expediente_id: uuid.UUID | None = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    aplicada: bool
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


# ---------------------------------------------------------------------------
# Peritaciones
# ---------------------------------------------------------------------------


class PeritacionAlta(_ItemBase):
    fecha: date
    tipo: str | None = None
    cliente: str | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    elemento: str | None = None
    hipotesis: str | None = None
    hallazgos: str | None = None
    causa: str | None = None
    estado: str | None = None

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class PeritacionEdicion(_NoMutables, _ItemBase):
    fecha: date | None = None
    tipo: str | None = None
    cliente: str | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    elemento: str | None = None
    hipotesis: str | None = None
    hallazgos: str | None = None
    causa: str | None = None
    estado: str | None = None

    @field_validator("fecha")
    @classmethod
    def validar_fecha(cls, valor):
        return _no_nulo(valor)

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class PeritacionRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fecha: date
    tipo: str | None
    cliente: str | None
    expediente_id: uuid.UUID | None = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    elemento: str | None
    hipotesis: str | None
    hallazgos: str | None
    causa: str | None
    estado: str | None
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


# ---------------------------------------------------------------------------
# Apuntes
# ---------------------------------------------------------------------------


class ApunteAlta(_ItemBase):
    fecha: date
    tipo: str
    categoria: str | None = None
    concepto: str
    importe: Decimal
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )

    @field_validator("tipo", "concepto")
    @classmethod
    def validar_obligatorios(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("importe", mode="before")
    @classmethod
    def rechazar_booleanos(cls, valor):
        if isinstance(valor, bool):
            raise ValueError("debe ser un importe numérico")
        return valor

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class ApunteEdicion(_NoMutables, _ItemBase):
    fecha: date | None = None
    tipo: str | None = None
    categoria: str | None = None
    concepto: str | None = None
    importe: Decimal | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )

    @field_validator("fecha", "importe")
    @classmethod
    def validar_no_nulos(cls, valor):
        return _no_nulo(valor)

    @field_validator("tipo", "concepto")
    @classmethod
    def validar_obligatorios(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("importe", mode="before")
    @classmethod
    def rechazar_booleanos(cls, valor):
        if isinstance(valor, bool):
            raise ValueError("debe ser un importe numérico")
        return valor

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return _uuid_vacio_a_none(valor)


class ApunteRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fecha: date
    tipo: str
    categoria: str | None
    concepto: str
    importe: float
    expediente_id: uuid.UUID | None = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


# ---------------------------------------------------------------------------
# Envoltorios y respuestas
# ---------------------------------------------------------------------------


class EnvoltorioTarea(BaseModel):
    item: TareaAlta


class EnvoltorioTareaEdicion(BaseModel):
    item: TareaEdicion


class EnvoltorioLeccion(BaseModel):
    item: LeccionAlta


class EnvoltorioLeccionEdicion(BaseModel):
    item: LeccionEdicion


class EnvoltorioPeritacion(BaseModel):
    item: PeritacionAlta


class EnvoltorioPeritacionEdicion(BaseModel):
    item: PeritacionEdicion


class EnvoltorioApunte(BaseModel):
    item: ApunteAlta


class EnvoltorioApunteEdicion(BaseModel):
    item: ApunteEdicion


class ListaTareas(BaseModel):
    ok: bool = True
    items: list[TareaRead]


class ListaLecciones(BaseModel):
    ok: bool = True
    items: list[LeccionRead]


class ListaPeritaciones(BaseModel):
    ok: bool = True
    items: list[PeritacionRead]


class ListaApuntes(BaseModel):
    ok: bool = True
    items: list[ApunteRead]


class ItemTarea(BaseModel):
    ok: bool = True
    item: TareaRead


class ItemLeccion(BaseModel):
    ok: bool = True
    item: LeccionRead


class ItemPeritacion(BaseModel):
    ok: bool = True
    item: PeritacionRead


class ItemApunte(BaseModel):
    ok: bool = True
    item: ApunteRead


class RespuestaLeccionATarea(BaseModel):
    """Acción «→ Tarea»: la tarea creada y la lección marcada como aplicada."""

    ok: bool = True
    tarea: TareaRead
    leccion: LeccionRead


# ---------------------------------------------------------------------------
# Backlog
# ---------------------------------------------------------------------------


class BacklogAlta(_ItemBase):
    """Cuerpo plano de ``POST /api/backlog`` (sin envoltorio ``item``)."""

    titulo: str = ""
    prioridad: str | None = None


class BacklogItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    t: datetime
    titulo: str
    prioridad: str
    estado: str
    pedido_por: str | None = Field(
        validation_alias="pedido_por", serialization_alias="pedidoPor"
    )


class BacklogRead(BaseModel):
    items: list[BacklogItemRead]


class RespuestaBacklog(BaseModel):
    ok: bool = True
    backlog: BacklogRead


class RespuestaBacklogAlta(BaseModel):
    ok: bool = True
    total: int
