"""Campos comunes de autoría por fila en las respuestas de la API."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class AuditoriaUsuarioRead(BaseModel):
    """Autoría de alta y última edición, en camelCase para el frontend.

    Todos los campos son opcionales: las filas importadas del legacy no
    tienen usuario nuevo y se muestran como «—».
    """

    creado_por_id: uuid.UUID | None = Field(
        default=None, serialization_alias="creadoPorId"
    )
    creado_por: str | None = Field(default=None, serialization_alias="creadoPor")
    actualizado_por_id: uuid.UUID | None = Field(
        default=None, serialization_alias="actualizadoPorId"
    )
    actualizado_por: str | None = Field(
        default=None, serialization_alias="actualizadoPor"
    )
