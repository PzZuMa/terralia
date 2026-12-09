"""Esquemas del informe IFC de solo lectura (EX-12).

La forma es la del contrato de la fuente: ``{ok, elementos, resumen, aviso}``.
Cada elemento lleva ``clase``, ``nombre``, ``guid``, ``cantidad``, ``unidad`` y
``medida`` (el nombre de la cantidad elegida). El asiento nunca viaja en la
respuesta.
"""

from __future__ import annotations

from pydantic import BaseModel


class ElementoIfc(BaseModel):
    clase: str
    nombre: str
    guid: str
    cantidad: float | None
    unidad: str | None
    medida: str | None


class ResumenIfc(BaseModel):
    total: int
    conCantidad: int


class RespuestaInformeIfc(BaseModel):
    ok: bool = True
    elementos: list[ElementoIfc]
    resumen: ResumenIfc
    aviso: str | None
