"""Esquemas del paquete de obra (EX-14)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExportarPaqueteEntrada(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    expediente_id: str = Field(validation_alias="expedienteId")


class ImportarPaqueteEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    paquete: dict[str, Any]


class RespuestaPaqueteExportado(BaseModel):
    ok: bool = True
    paquete: dict[str, Any]
