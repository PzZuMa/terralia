"""Utilidades puras de los hechos del copiloto (sin ORM y sin LLM).

Se re-derivan del comportamiento del sistema anterior: formato de euros
``es-ES`` sin decimales, ``Math.round`` (mitad hacia arriba), diferencias de
días en UTC y normalización de nombres sin acentos para detectar duplicados.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True)
class Opciones:
    """Contexto de una ejecución de hechos."""

    ref_id: str | None = None
    interno: bool = False
    hoy: date = date.today()


RE_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_NORM = re.compile(r"[^a-z0-9]")


def fecha(valor: Any) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor)[:10]
    if not RE_FECHA.fullmatch(texto):
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


def dias(desde: Any, hoy: date | None = None) -> int | None:
    """Días transcurridos desde ``desde`` (negativo si está en el futuro)."""
    base = fecha(desde)
    if base is None:
        return None
    return ((hoy or date.today()) - base).days


def num(valor: Any) -> float:
    if valor is None or valor == "":
        return 0.0
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return 0.0
    return numero if numero == numero and numero not in (float("inf"), float("-inf")) else 0.0


def euro(valor: Any) -> str:
    """``Intl.NumberFormat('es-ES', {currency:'EUR', maximumFractionDigits:0})``."""
    try:
        entero = int(
            Decimal(str(valor or 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )
    except (InvalidOperation, ValueError):
        entero = 0
    signo = "-" if entero < 0 else ""
    miles = f"{abs(entero):,}".replace(",", ".")
    return f"{signo}{miles} €"


def redondeo_js(valor: Any) -> int:
    """``Math.round`` de JavaScript: ``floor(x + 0,5)``."""
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return 0
    return int((numero + Decimal("0.5")).to_integral_value(rounding="ROUND_FLOOR"))


def un_decimal(valor: Any) -> float:
    """Redondeo a un decimal (``Math.round(x*10)/10``)."""
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return 0.0
    return float(numero.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def recorta(valor: Any, maximo: int) -> str:
    texto = "" if valor is None else str(valor)
    return texto[:maximo] + "…" if len(texto) > maximo else texto


def norm(valor: Any) -> str:
    """Minúsculas sin acentos y sin caracteres no alfanuméricos."""
    texto = unicodedata.normalize("NFD", str(valor or "").lower())
    sin_acentos = "".join(
        caracter for caracter in texto if unicodedata.category(caracter) != "Mn"
    )
    return RE_NORM.sub("", sin_acentos)


def id_texto(valor: Any) -> str | None:
    return None if valor is None else str(valor)


def ref_expediente(expedientes: Sequence[Mapping[str, Any]], identificador: Any) -> str | None:
    buscado = str(identificador) if identificador is not None else None
    for expediente in expedientes:
        if str(expediente.get("id")) == buscado:
            return f"{expediente.get('ref') or '—'} · {expediente.get('titulo') or ''}".strip()
    return None
