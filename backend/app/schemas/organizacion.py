"""Esquemas cerrados de la organización (EX-20).

Los tres cuerpos POST son ``extra="forbid"``: un campo libre responde 422
``ORGANIZACION_INVALIDA``. La dirección y la acción se validan en el servicio
para devolver 400 ``DIRECCION_INVALIDA``/``ACCION_INVALIDA`` con el cuerpo
estable ``{ok, error}`` del resto de la aplicación.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _CuerpoCerrado(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CicloEntrada(_CuerpoCerrado):
    departamento: str | None = Field(default=None, max_length=80)
    forzar: bool = False


class CadenciaEntrada(_CuerpoCerrado):
    clave: str = Field(min_length=1, max_length=200)
    direccion: str = Field(min_length=1, max_length=20)


class BandejaEntrada(_CuerpoCerrado):
    accion: str = Field(min_length=1, max_length=20)


class RespuestaOk(BaseModel):
    ok: bool = True
