"""Saneado de propuestas del copiloto (EX-17).

Porta ``sanearPropuesta`` y ``extraerJSON`` con las mismas decisiones:

* lista blanca **exacta** por colección (``CAMPOS_PROPUESTA``);
* los tipos ``numero`` y ``cliente`` no se copian (el saneador del sistema
  anterior tampoco lo hacía), de modo que **ninguna propuesta lleva importes**;
* fechas ISO reales; ``expedienteId`` debe existir en el asiento;
* si la skill está anclada a un expediente, el ``refId`` foco manda sobre lo
  que diga el modelo;
* máximos de 12 propuestas de oficina y 80 capítulos de mesa;
* ``origen: 'ia-propuesta'`` en las propuestas de oficina.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.services.ia.catalogo import CAMPOS_PROPUESTA, OBLIGATORIOS

MAX_PROPUESTAS = 12
MAX_CAPITULOS = 80
MAX_TITULO = 140
MAX_TEXTO = 4000
MAX_CAPITULO = 60

RE_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def extraer_json(texto: Any) -> Any:
    """JSON del modelo tolerando vallas de código y texto alrededor."""
    limpio = re.sub(r"^```(?:json)?\s*", "", str(texto or ""), flags=re.IGNORECASE)
    limpio = re.sub(r"```\s*$", "", limpio)
    try:
        return json.loads(limpio)
    except (TypeError, ValueError):
        pass
    inicio = limpio.find("{")
    fin = limpio.rfind("}")
    if inicio >= 0 and fin > inicio:
        try:
            return json.loads(limpio[inicio : fin + 1])
        except (TypeError, ValueError):
            return None
    return None


def _recorta(valor: Any, maximo: int) -> str:
    texto = "" if valor is None else str(valor)
    return texto[:maximo] + "…" if len(texto) > maximo else texto


def _fecha_iso(valor: Any) -> str | None:
    if not isinstance(valor, str) or not RE_FECHA.fullmatch(valor):
        return None
    try:
        date.fromisoformat(valor)
    except ValueError:
        return None
    return valor


def _redondeo_js(valor: Decimal) -> int:
    return int((valor + Decimal("0.5")).to_integral_value(rounding=ROUND_HALF_UP))


def _siguiente_ref(expedientes: Sequence[Mapping[str, Any]], hoy: date) -> str:
    anyo = str(hoy.year)
    usados = sum(
        1
        for expediente in expedientes
        if str(expediente.get("ref") or "").startswith(anyo)
    )
    return f"{anyo}-{usados + 1:03d}"


def sanear_propuesta(
    col: str,
    items: Any,
    expedientes: Sequence[Mapping[str, Any]],
    ref_id: str | None,
    hoy: date,
) -> list[dict[str, Any]]:
    """Items válidos de la propuesta; los inválidos se descartan en silencio."""
    esquema = CAMPOS_PROPUESTA.get(col)
    if not esquema or not isinstance(items, list):
        return []

    ids_exp = {str(expediente.get("id")) for expediente in expedientes}
    obligatorios = OBLIGATORIOS.get(col, ())
    salida: list[dict[str, Any]] = []

    for bruto in items[:MAX_PROPUESTAS]:
        if not isinstance(bruto, Mapping):
            continue
        limpio: dict[str, Any] = {}
        for clave, tipo in esquema.items():
            valor = bruto.get(clave)
            if valor is None or valor == "":
                continue
            if tipo == "texto":
                texto = str(valor).strip()
                if texto:
                    limpio[clave] = _recorta(
                        texto, MAX_TITULO if clave == "titulo" else MAX_TEXTO
                    )
            elif tipo == "fecha":
                fecha = _fecha_iso(valor)
                if fecha:
                    limpio[clave] = fecha
            elif tipo == "expediente":
                if str(valor) in ids_exp:
                    limpio[clave] = str(valor)
            elif isinstance(tipo, list):
                if str(valor) in tipo:
                    limpio[clave] = str(valor)
            # ``numero`` y ``cliente`` no se copian: decisión del legacy.

        if "expedienteId" in esquema and ref_id and ref_id in ids_exp:
            limpio["expedienteId"] = ref_id
        if (
            "fecha" in esquema
            and "fecha" not in limpio
            and "fecha" in obligatorios
        ):
            limpio["fecha"] = hoy.isoformat()
        if "estado" in esquema and "estado" not in limpio and col == "tareas":
            limpio["estado"] = "pendiente"
        if col == "encargos":
            limpio["estado"] = "lead"
        if col == "expedientes" and "ref" not in limpio and limpio.get("titulo"):
            limpio["ref"] = _siguiente_ref(expedientes, hoy)

        if all(limpio.get(clave) for clave in obligatorios):
            limpio["origen"] = "ia-propuesta"
            salida.append(limpio)

    return salida


def sanear_capitulos(
    items: Any, ids_proyecto: Sequence[str], maximo: int = MAX_CAPITULOS
) -> list[dict[str, str]]:
    """Capítulos válidos del proyecto abierto (ids reales, texto ≤ 60)."""
    if not isinstance(items, list):
        return []
    ids = {str(identificador) for identificador in ids_proyecto}
    salida: list[dict[str, str]] = []
    for bruto in items:
        if not isinstance(bruto, Mapping):
            continue
        identificador = str(bruto.get("id"))
        capitulo = bruto.get("capitulo")
        if identificador not in ids or not isinstance(capitulo, str):
            continue
        limpio = capitulo.strip()
        if not limpio:
            continue
        salida.append(
            {"id": identificador, "capitulo": limpio[:MAX_CAPITULO]}
        )
    return salida[:maximo]


def descartados(items: Any, propuesta: Sequence[Any]) -> int:
    """Conteo del legacy: todo item bruto menos los que sobrevivieron."""
    if not isinstance(items, list):
        return 0
    return max(0, len(items) - len(propuesta))


def numero_finito(valor: Any) -> float | None:
    """Número JSON razonable (para tests/unidades); nunca se usa en propuestas."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    if not numero == numero or numero in (float("inf"), float("-inf")):
        return None
    return numero


def redondeo_cap(valor: Any, decimales: int = 0) -> float | None:
    """Redondeo mitad hacia arriba para los hechos (no para propuestas)."""
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None
    quantum = Decimal(1).scaleb(-decimales)
    return float(numero.quantize(quantum, rounding=ROUND_HALF_UP))


__all__ = [
    "extraer_json",
    "sanear_propuesta",
    "sanear_capitulos",
    "descartados",
    "MAX_PROPUESTAS",
    "MAX_CAPITULOS",
]
