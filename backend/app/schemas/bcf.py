"""Esquemas del proxy BCF (EX-12).

El proxy devuelve el cuerpo del sidecar tal cual (es un contrato externo), así
que los modelos Pydantic se reservan para la normalización propia QTO →
Mediciones. ``precio`` es siempre 0: la economía no pertenece a este paquete.
"""

from __future__ import annotations

from pydantic import BaseModel


class ItemMedicionIfc(BaseModel):
    etiqueta: str
    cantidad: float
    unidad: str
    guid: str | None
    origen: str = "ifc"
    ref: str
    precio: float = 0


class RespuestaMedicionesIfc(BaseModel):
    ok: bool = True
    model_id: str
    unit_scale: float
    items: list[ItemMedicionIfc]
    saltadas: int
