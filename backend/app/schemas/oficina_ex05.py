"""Esquemas de entrada y salida de EX-05.

Los campos y obligatorios vienen de los formularios del sistema anterior
(órdenes: fecha/expediente/descripción; certificaciones: número/fecha/
expediente; actas: fecha/expediente/resumen; licencias: expediente/trámite).
No se añaden validaciones que el legacy no tuviera: los tipos y estados son
texto libre, no hay unicidad de número de certificación y ``participantes`` es
una sola línea.

``fechaEmision`` y ``fechaCobro`` no estaban en el formulario de
certificaciones, pero sí en los datos históricos y son la base del DSO; se
aceptan y devuelven con el nombre del legacy.

La API conserva los nombres del legacy en JSON y usa ``snake_case`` en la base.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.auditoria_usuario import AuditoriaUsuarioRead
from app.schemas.oficina import _ItemBase, _NoMutables, _obligatorio

# ---------------------------------------------------------------------------
# Helpers de campos obligatorios en edición
# ---------------------------------------------------------------------------


def _no_nulo(valor):
    if valor is None:
        raise ValueError("no puede ser nulo")
    return valor


# ---------------------------------------------------------------------------
# Órdenes
# ---------------------------------------------------------------------------


class OrdenAlta(_ItemBase):
    fecha: date
    expediente_id: uuid.UUID = Field(validation_alias="expedienteId")
    tipo: str | None = Field(default=None, max_length=50)
    descripcion: str

    @field_validator("descripcion")
    @classmethod
    def validar_descripcion(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return None if valor == "" else valor


class OrdenEdicion(_NoMutables, _ItemBase):
    fecha: date | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    tipo: str | None = Field(default=None, max_length=50)
    descripcion: str | None = None

    @field_validator("fecha", "expediente_id")
    @classmethod
    def validar_obligatorios(cls, valor):
        return _no_nulo(valor)

    @field_validator("descripcion")
    @classmethod
    def validar_descripcion(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Certificaciones
# ---------------------------------------------------------------------------


class CertificacionAlta(_ItemBase):
    numero: str = Field(max_length=100)
    fecha: date
    expediente_id: uuid.UUID = Field(validation_alias="expedienteId")
    importe: Decimal | None = None
    estado: str | None = Field(default=None, max_length=50)
    concepto: str | None = None
    fecha_emision: date | None = Field(default=None, validation_alias="fechaEmision")
    fecha_cobro: date | None = Field(default=None, validation_alias="fechaCobro")

    @field_validator("numero")
    @classmethod
    def validar_numero(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return None if valor == "" else valor

    @field_validator("importe", mode="before")
    @classmethod
    def rechazar_booleanos(cls, valor):
        if isinstance(valor, bool):
            raise ValueError("debe ser un importe numérico")
        return valor


class CertificacionEdicion(_NoMutables, _ItemBase):
    numero: str | None = Field(default=None, max_length=100)
    fecha: date | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    importe: Decimal | None = None
    estado: str | None = Field(default=None, max_length=50)
    concepto: str | None = None
    fecha_emision: date | None = Field(default=None, validation_alias="fechaEmision")
    fecha_cobro: date | None = Field(default=None, validation_alias="fechaCobro")

    @field_validator("numero")
    @classmethod
    def validar_numero(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("fecha", "expediente_id")
    @classmethod
    def validar_obligatorios(cls, valor):
        return _no_nulo(valor)

    @field_validator("importe", mode="before")
    @classmethod
    def rechazar_booleanos(cls, valor):
        if isinstance(valor, bool):
            raise ValueError("debe ser un importe numérico")
        return valor


# ---------------------------------------------------------------------------
# Actas
# ---------------------------------------------------------------------------


class ActaAlta(_ItemBase):
    fecha: date
    expediente_id: uuid.UUID = Field(validation_alias="expedienteId")
    tipo: str | None = Field(default=None, max_length=50)
    participantes: str | None = Field(default=None, max_length=300)
    resumen: str

    @field_validator("resumen")
    @classmethod
    def validar_resumen(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return None if valor == "" else valor


class ActaEdicion(_NoMutables, _ItemBase):
    fecha: date | None = None
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    tipo: str | None = Field(default=None, max_length=50)
    participantes: str | None = Field(default=None, max_length=300)
    resumen: str | None = None

    @field_validator("resumen")
    @classmethod
    def validar_resumen(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("fecha", "expediente_id")
    @classmethod
    def validar_obligatorios(cls, valor):
        return _no_nulo(valor)


# ---------------------------------------------------------------------------
# Licencias
# ---------------------------------------------------------------------------


class LicenciaAlta(_ItemBase):
    expediente_id: uuid.UUID = Field(validation_alias="expedienteId")
    tramite: str = Field(max_length=200)
    organismo: str | None = Field(default=None, max_length=200)
    fecha_solicitud: date | None = Field(
        default=None, validation_alias="fechaSolicitud"
    )
    ref_expediente: str | None = Field(
        default=None, max_length=200, validation_alias="refExpediente"
    )
    estado: str | None = Field(default=None, max_length=50)
    notas: str | None = None

    @field_validator("tramite")
    @classmethod
    def validar_tramite(cls, valor: str) -> str:
        return _obligatorio(valor)

    @field_validator("expediente_id", mode="before")
    @classmethod
    def vacio_a_none(cls, valor):
        return None if valor == "" else valor


class LicenciaEdicion(_NoMutables, _ItemBase):
    expediente_id: uuid.UUID | None = Field(
        default=None, validation_alias="expedienteId"
    )
    tramite: str | None = Field(default=None, max_length=200)
    organismo: str | None = Field(default=None, max_length=200)
    fecha_solicitud: date | None = Field(
        default=None, validation_alias="fechaSolicitud"
    )
    ref_expediente: str | None = Field(
        default=None, max_length=200, validation_alias="refExpediente"
    )
    estado: str | None = Field(default=None, max_length=50)
    notas: str | None = None

    @field_validator("tramite")
    @classmethod
    def validar_tramite(cls, valor: str | None) -> str:
        return _obligatorio(valor)  # type: ignore[arg-type]

    @field_validator("expediente_id")
    @classmethod
    def validar_expediente(cls, valor):
        return _no_nulo(valor)


# ---------------------------------------------------------------------------
# Salida: nombres del legacy
# ---------------------------------------------------------------------------


class OrdenRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fecha: date
    expediente_id: uuid.UUID = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    tipo: str | None
    descripcion: str
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


class CertificacionRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    numero: str
    fecha: date
    expediente_id: uuid.UUID = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    importe: float | None
    estado: str | None
    concepto: str | None
    fecha_emision: date | None = Field(
        validation_alias="fecha_emision", serialization_alias="fechaEmision"
    )
    fecha_cobro: date | None = Field(
        validation_alias="fecha_cobro", serialization_alias="fechaCobro"
    )
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


class ActaRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fecha: date
    expediente_id: uuid.UUID = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    tipo: str | None
    participantes: str | None
    resumen: str
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


class LicenciaRead(AuditoriaUsuarioRead):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    expediente_id: uuid.UUID = Field(
        validation_alias="expediente_id", serialization_alias="expedienteId"
    )
    tramite: str
    organismo: str | None
    fecha_solicitud: date | None = Field(
        validation_alias="fecha_solicitud", serialization_alias="fechaSolicitud"
    )
    ref_expediente: str | None = Field(
        validation_alias="ref_expediente", serialization_alias="refExpediente"
    )
    estado: str | None
    notas: str | None
    creado_en: datetime = Field(
        validation_alias="creado_en", serialization_alias="creadoEn"
    )
    actualizado_en: datetime = Field(
        validation_alias="actualizado_en", serialization_alias="actualizadoEn"
    )


class EnvoltorioOrden(BaseModel):
    item: OrdenAlta


class EnvoltorioOrdenEdicion(BaseModel):
    item: OrdenEdicion


class EnvoltorioCertificacion(BaseModel):
    item: CertificacionAlta


class EnvoltorioCertificacionEdicion(BaseModel):
    item: CertificacionEdicion


class EnvoltorioActa(BaseModel):
    item: ActaAlta


class EnvoltorioActaEdicion(BaseModel):
    item: ActaEdicion


class EnvoltorioLicencia(BaseModel):
    item: LicenciaAlta


class EnvoltorioLicenciaEdicion(BaseModel):
    item: LicenciaEdicion


class ListaOrdenes(BaseModel):
    ok: bool = True
    items: list[OrdenRead]


class ListaCertificaciones(BaseModel):
    ok: bool = True
    items: list[CertificacionRead]


class ListaActas(BaseModel):
    ok: bool = True
    items: list[ActaRead]


class ListaLicencias(BaseModel):
    ok: bool = True
    items: list[LicenciaRead]


class ItemOrden(BaseModel):
    ok: bool = True
    item: OrdenRead


class ItemCertificacion(BaseModel):
    ok: bool = True
    item: CertificacionRead


class ItemActa(BaseModel):
    ok: bool = True
    item: ActaRead


class ItemLicencia(BaseModel):
    ok: bool = True
    item: LicenciaRead


class RespuestaHechos(BaseModel):
    ok: bool = True
    licencias: dict[str, Any]
    certificaciones: dict[str, Any]


# ---------------------------------------------------------------------------
# Acta de evaluación
# ---------------------------------------------------------------------------


class ConsultaAlta(_ItemBase):
    pregunta: str = ""
    respuesta: str = ""
    fuentes: list[Any] = Field(default_factory=list)
    valoracion: Decimal | None = None
    minutos_ahorrados: Decimal | None = Field(
        default=None, validation_alias="minutosAhorrados"
    )


class ConsultaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    t: datetime
    usuario: str
    usuario_id: uuid.UUID | None = Field(
        default=None,
        validation_alias="usuario_id",
        serialization_alias="usuarioId",
    )
    pregunta: str
    respuesta: str
    fuentes: list[Any]
    valoracion: float | None
    minutos_ahorrados: float | None = Field(
        validation_alias="minutos_ahorrados",
        serialization_alias="minutosAhorrados",
    )


class PronunciamientoAlta(_ItemBase):
    # La validación de la decisión vive en el servicio para devolver el mismo
    # cuerpo ``{ok: false, error: DECISION_INVALIDA}`` que el resto de errores.
    pronunciamiento: str | None = None


class PronunciamientoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    decision: str
    fecha: datetime
    por: str
    por_id: uuid.UUID | None = Field(
        default=None, serialization_alias="porId"
    )


class ActaEvaluacionRead(BaseModel):
    consultas: list[ConsultaRead]
    pronunciamiento: PronunciamientoRead | None


class RespuestaActa(BaseModel):
    ok: bool = True
    acta: ActaEvaluacionRead


class RespuestaConsultas(BaseModel):
    ok: bool = True
    total: int


class RespuestaPronunciamiento(BaseModel):
    ok: bool = True
    pronunciamiento: PronunciamientoRead
