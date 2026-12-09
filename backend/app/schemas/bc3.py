"""Esquemas de BC3 (EX-14)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class RespuestaBc3Importado(BaseModel):
    ok: bool = True
    n: int
    capitulos: int
    omitidos: int = 0
    refs: list[str] = Field(default_factory=list)
