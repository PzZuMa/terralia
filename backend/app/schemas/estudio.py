"""Esquemas del estudio y de ``/api/estudio-datos`` (EX-09).

Los ocho campos son ``ESTUDIO_CAMPOS`` (dato de contrato del legacy). El
formulario marca ``nombre`` como obligatorio y el resto son textos opcionales;
el PUT reemplaza el documento entero. La respuesta usa ``polizaRc`` para
conservar el nombre del campo del formulario.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


class EstudioEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    cif: str = ""
    direccion: str = ""
    telefono: str = ""
    email: str = ""
    colegiado: str = ""
    polizaRc: str = ""
    iban: str = ""

    @field_validator("nombre")
    @classmethod
    def nombre_no_vacio(cls, valor: str) -> str:
        if not valor or not valor.strip():
            raise ValueError("el nombre del estudio es obligatorio")
        return valor


class EnvoltorioEstudio(BaseModel):
    estudio: EstudioEntrada


class EstudioDocumento(BaseModel):
    nombre: str
    cif: str
    direccion: str
    telefono: str
    email: str
    colegiado: str
    polizaRc: str
    iban: str


class RespuestaEstudio(BaseModel):
    ok: bool = True
    estudio: EstudioDocumento


class RespuestaOk(BaseModel):
    ok: bool = True


class ArchivoDiagnostico(BaseModel):
    ronda: int
    actualizadoEn: str
    datos: dict[str, Any]


class DiagnosticoEstudio(BaseModel):
    archivo: list[ArchivoDiagnostico]
    actual: dict[str, Any] | None


class RespuestaEstudioDatos(BaseModel):
    ok: bool = True
    diagnostico: DiagnosticoEstudio
    formulario2: dict[str, Any] | None
