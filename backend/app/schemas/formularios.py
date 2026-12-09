"""Esquemas de los formularios públicos y su vigilancia (EX-09).

* ``datos`` se tipa como ``Any`` en el PUT para poder responder 400
  ``DIAG_INVALIDO``/``F2_INVALIDO`` (y no el 422 de Pydantic) cuando no es un
  objeto; la validación de claves y tipos vive en el servicio.
* ``ultimaActividad`` es la cadena ``_meta.actualizadoEn`` del legacy (ISO con
  ``Z``), no un ``datetime``, para conservar el dato tal cual se guardó.
* Los códigos no se devuelven en el ledger ni en los listados de trazas; sí en
  la vigilancia, que es su vista de administración.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class LoginEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    codigo: str = ""


class LoginDiagRespuesta(BaseModel):
    ok: bool = True
    token: str
    empresa: str


class LoginF2Respuesta(BaseModel):
    ok: bool = True
    token: str
    empresa: str
    rol: str


class GuardarSeccionEntrada(BaseModel):
    model_config = ConfigDict(extra="ignore")

    seccion: str | None = None
    datos: Any = None


class RespuestaGuardado(BaseModel):
    ok: bool = True
    completadas: int


class RespuestaDatos(BaseModel):
    ok: bool = True
    datos: dict[str, Any]
    empresa: str


class RespuestaOk(BaseModel):
    ok: bool = True


class Acceso(BaseModel):
    t: datetime
    codigo: str
    ok: bool
    empresa: str | None
    origen: str


class DetalleDiagnostico(BaseModel):
    nombre: str | None
    personas: Any = None
    facturacion: Any = None
    gastoMensual: Any = None
    metodoHonorarios: Any = None
    actividadPrincipal: Any = None
    herramientas: Any = None
    queFalta: Any = None
    comentarioFinal: Any = None


class DiagnosticoVigilancia(BaseModel):
    codigo: str
    empresa: str
    seccionesCompletadas: int
    totalSecciones: int
    ultimaActividad: str | None
    detalle: DetalleDiagnostico
    camposPorSeccion: dict[str, int]
    datosCompletos: dict[str, Any]


class VigilanciaDiagnostico(BaseModel):
    ok: bool = True
    diagnosticos: list[DiagnosticoVigilancia]
    accesos: list[Acceso]


class FormularioVigilancia(BaseModel):
    codigo: str
    empresa: str
    seccionesCompletadas: int
    totalSecciones: int
    ultimaActividad: str | None
    retribucionObjetivo: Any = None
    pendienteCobro: Any = None
    valorHora: Any = None


class VigilanciaF2(BaseModel):
    ok: bool = True
    formularios: list[FormularioVigilancia]


class AdminDiagnostico(BaseModel):
    codigo: str
    empresa: str
    completadas: int
    actualizadoEn: str | None
    datos: dict[str, Any]


class AdminDiagnosticoRespuesta(BaseModel):
    ok: bool = True
    diagnosticos: list[AdminDiagnostico]
