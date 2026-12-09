"""Esquemas de entrada de UrbaLex (EX-19).

Los cuerpos son cerrados (``extra="forbid"``): el cliente solo puede enviar lo
que el contrato permite. Las longitudes y límites se validan en la ruta para
devolver los códigos estables del legacy (``CONSULTA_INVALIDA``,
``LIMIT_INVALIDO``…), no un 422 genérico.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class HistorialEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    q: str = ""
    a: str = ""


class ConsultaEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str
    limit: int = 5
    historial: list[HistorialEntrada] = Field(default_factory=list)


class ResultadoRespuestaEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str
    evidencias: list[dict[str, Any]] = Field(default_factory=list)


class CertificadoEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    norm_id: str
    article: str | None = None
