"""Esquemas de la exportación global (EX-14)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RespuestaExportacion(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    ok: bool = True
    id: str
    tamano_kb: int = Field(alias="tamanoKB")
    bc3: int
