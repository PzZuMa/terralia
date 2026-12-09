"""Esquemas del dossier PDF (EX-15).

El cuerpo de ``POST /api/pdf`` es **tipado y cerrado**: no existe ``html`` del
cliente. ``dossier`` exige ``proyectoId``; ``boletin`` exige ``fecha`` y
``texto`` con ``motor`` opcional (payload sintético hasta que EX-20 tenga
organización real).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class DossierPdfEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documento: Literal["dossier"]
    proyectoId: str
    nombre: str | None = Field(default=None, max_length=120)


class MotorBoletin(BaseModel):
    model_config = ConfigDict(extra="ignore")

    modelo: str | None = Field(default=None, max_length=120)


class BoletinPdfEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documento: Literal["boletin"]
    fecha: str = Field(min_length=1, max_length=40)
    texto: str
    motor: MotorBoletin | None = None
    nombre: str | None = Field(default=None, max_length=120)


PdfEntrada = Annotated[
    DossierPdfEntrada | BoletinPdfEntrada, Field(discriminator="documento")
]
