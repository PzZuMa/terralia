"""Esquemas de las evidencias normativas (EX-19).

La creación y la actualización usan cuerpos cerrados. Los nombres de la API
conservan los del legacy (``expedienteId``, ``obraId``) y las columnas internas
son ``snake_case``. ``revision`` solo admite los valores que se afirman
(``vigente``/``revisada``); ``pendiente_revision`` se deriva al leer.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class EvidenciaEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    tipo: str
    expediente_id: str | None = Field(default=None, alias="expedienteId")
    obra_id: str | None = Field(default=None, alias="obraId")
    ifc_model_id: str | None = None
    ifc_guid: str | None = None
    norm_id: str | None = None
    article: str | None = None
    certificado_id: str | None = None
    resumen: str | None = None
    payload: dict[str, Any] | None = None
    dossier: bool = False


class EvidenciaActualizacion(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expediente_id: str | None = Field(default=None, alias="expedienteId")
    obra_id: str | None = Field(default=None, alias="obraId")
    ifc_model_id: str | None = None
    ifc_guid: str | None = None
    norm_id: str | None = None
    article: str | None = None
    certificado_id: str | None = None
    resumen: str | None = None
    payload: dict[str, Any] | None = None
    dossier: bool | None = None
    revision: Literal["vigente", "revisada"] | None = None
