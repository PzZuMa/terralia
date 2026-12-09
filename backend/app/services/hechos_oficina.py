"""Hechos deterministas de EX-05, en Python puro (sin LLM y sin ORM).

El legacy calculaba estos hechos en JavaScript. Aquí se re-derivan de sus
fixtures y se mantienen fuera del cliente:

* ``>60 días`` desde ``fechaSolicitud`` para licencias vivas (``presentada`` o
  ``subsanación``). 60 exactos no está atascada; 61 sí.
* antigüedad de cobros de certificaciones ``emitida`` por tramos
  0-30 / 31-60 / 61-90 / >90.
* DSO medio de las ``cobrada`` desde ``fechaEmision`` (o ``fecha`` si falta)
  hasta ``fechaCobro``, redondeado como ``Math.round``.
* numeración repetida por ``(expedienteId, numero)`` como hecho, no como
  restricción.

Las funciones aceptan secuencias de diccionarios con los nombres de columna
del modelo. La capa HTTP convierte las filas con ``como_dict``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

TRAMOS = ("0-30", "31-60", "61-90", ">90")
ESTADOS_VIVOS = ("presentada", "subsanación")
DIAS_ATASCO = 60


def _fecha(valor: Any) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def _dias(valor: Any, hoy: date) -> int | None:
    fecha = _fecha(valor)
    if fecha is None:
        return None
    return (hoy - fecha).days


def _num(valor: Any) -> float:
    if valor is None:
        return 0.0
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor)


def como_dict(registro: Any) -> dict[str, Any]:
    """Convierte una fila ORM en el diccionario que consumen los hechos."""
    return {columna.name: getattr(registro, columna.name) for columna in registro.__table__.columns}


# ---------------------------------------------------------------------------
# Licencias / trámites
# ---------------------------------------------------------------------------


def _fila_licencia(licencia: Mapping[str, Any], hoy: date) -> dict[str, Any]:
    dias = _dias(licencia.get("fecha_solicitud"), hoy)
    estado = licencia.get("estado") or "pendiente de presentar"
    atascada = estado in ESTADOS_VIVOS and (dias or 0) > DIAS_ATASCO
    fecha_solicitud = _fecha(licencia.get("fecha_solicitud"))
    expediente_id = licencia.get("expediente_id")
    identificador = licencia.get("id")
    return {
        "id": str(identificador) if identificador is not None else None,
        "tramite": licencia.get("tramite"),
        "organismo": licencia.get("organismo"),
        "estado": estado,
        "fechaSolicitud": fecha_solicitud.isoformat() if fecha_solicitud else None,
        "diasDesdeSolicitud": dias,
        "refExpediente": licencia.get("ref_expediente"),
        "expedienteId": str(expediente_id) if expediente_id is not None else None,
        "atascada": atascada,
    }


def hechos_licencias(
    licencias: Sequence[Mapping[str, Any]], hoy: date | None = None
) -> dict[str, Any]:
    hoy = hoy or date.today()
    filas = [_fila_licencia(licencia, hoy) for licencia in licencias]
    vivas = [fila for fila in filas if fila["estado"] in ESTADOS_VIVOS]
    atascadas = [fila for fila in vivas if fila["atascada"]]
    return {
        "tramites": filas,
        "atascadas": atascadas,
        "resumen": {
            "total": len(filas),
            "enCurso": len(vivas),
            "subsanacion": sum(1 for fila in filas if fila["estado"] == "subsanación"),
            "atascadas": len(atascadas),
        },
    }


def tramites_atascados(
    licencias: Sequence[Mapping[str, Any]], hoy: date | None = None
) -> list[dict[str, Any]]:
    return hechos_licencias(licencias, hoy)["atascadas"]


# ---------------------------------------------------------------------------
# Certificaciones
# ---------------------------------------------------------------------------


def _tramo(dias: int | None) -> str:
    if dias is None or dias <= 30:
        return "0-30"
    if dias <= 60:
        return "31-60"
    if dias <= 90:
        return "61-90"
    return ">90"


def _fila_certificacion(
    certificacion: Mapping[str, Any], hoy: date
) -> dict[str, Any]:
    dias = _dias(certificacion.get("fecha"), hoy)
    fecha = _fecha(certificacion.get("fecha"))
    identificador = certificacion.get("id")
    expediente_id = certificacion.get("expediente_id")
    return {
        "id": str(identificador) if identificador is not None else None,
        "numero": certificacion.get("numero"),
        "fecha": fecha.isoformat() if fecha else None,
        "importe": _num(certificacion.get("importe")),
        "diasEmitida": dias,
        "tramo": _tramo(dias),
        "expedienteId": str(expediente_id) if expediente_id is not None else None,
    }


def antiguedad_cobros(
    certificaciones: Sequence[Mapping[str, Any]], hoy: date | None = None
) -> dict[str, float]:
    hoy = hoy or date.today()
    tramos = {tramo: 0.0 for tramo in TRAMOS}
    for certificacion in certificaciones:
        if certificacion.get("estado") != "emitida":
            continue
        tramos[_tramo(_dias(certificacion.get("fecha"), hoy))] += _num(
            certificacion.get("importe")
        )
    return tramos


def dso_certificaciones(
    certificaciones: Sequence[Mapping[str, Any]],
) -> int | None:
    dias: list[int] = []
    for certificacion in certificaciones:
        if certificacion.get("estado") != "cobrada":
            continue
        fecha = _fecha(certificacion.get("fecha"))
        if fecha is None:
            # El legacy exige ``c.fecha`` en el filtro, aunque el cálculo use
            # fechaEmision; una cobrada sin fecha no entra.
            continue
        emision = _fecha(certificacion.get("fecha_emision")) or fecha
        cobro = _fecha(certificacion.get("fecha_cobro"))
        if cobro is None:
            continue
        dias.append(max(0, (cobro - emision).days))
    if not dias:
        return None
    media = Decimal(sum(dias)) / Decimal(len(dias))
    return int(media.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _cobradas_con_dso(certificaciones: Sequence[Mapping[str, Any]]) -> int:
    total = 0
    for certificacion in certificaciones:
        if certificacion.get("estado") != "cobrada":
            continue
        if _fecha(certificacion.get("fecha")) is None:
            continue
        emision = _fecha(certificacion.get("fecha_emision")) or _fecha(
            certificacion.get("fecha")
        )
        if emision is not None and _fecha(certificacion.get("fecha_cobro")) is not None:
            total += 1
    return total


def _numeracion_duplicada(
    certificaciones: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    vistos: set[tuple[str, str]] = set()
    duplicadas: list[dict[str, Any]] = []
    for certificacion in certificaciones:
        expediente_id = certificacion.get("expediente_id")
        clave = (
            _texto(expediente_id),
            _texto(certificacion.get("numero")).strip(),
        )
        if clave in vistos:
            duplicadas.append(
                {
                    "numero": certificacion.get("numero"),
                    "expedienteId": (
                        str(expediente_id) if expediente_id is not None else None
                    ),
                }
            )
        else:
            vistos.add(clave)
    return duplicadas


def hechos_certificaciones(
    certificaciones: Sequence[Mapping[str, Any]], hoy: date | None = None
) -> dict[str, Any]:
    hoy = hoy or date.today()

    pendientes = [
        _fila_certificacion(certificacion, hoy)
        for certificacion in certificaciones
        if certificacion.get("estado") == "emitida"
    ]
    pendientes.sort(key=lambda fila: fila["diasEmitida"] or 0, reverse=True)

    importe_por_estado: dict[str, float] = {}
    for certificacion in certificaciones:
        estado = certificacion.get("estado") or "sin estado"
        importe_por_estado[estado] = importe_por_estado.get(estado, 0.0) + _num(
            certificacion.get("importe")
        )

    return {
        "pendientes": pendientes,
        "antiguedad": antiguedad_cobros(certificaciones, hoy),
        "importePorEstado": importe_por_estado,
        "numeracionDuplicada": _numeracion_duplicada(certificaciones),
        "dso": dso_certificaciones(certificaciones),
        "dsoCobradas": _cobradas_con_dso(certificaciones),
    }
