"""Geometría y valores puros de la mesa (EX-10).

Porte limpio de ``geom.js``: el servidor calcula longitudes, áreas y valores
de las mediciones para que el cliente no duplique la aritmética. La escala es
**metros por píxel** del mundo del plano (``None`` = sin calibrar). Sin escala
los valores se devuelven en píxeles (``px``/``px²``); con sistema ``ft`` se
convierten a pies.

Las funciones no mutan sus argumentos y no dependen de la base de datos ni del
DOM. Los casos y valores exactos están fijados en ``tests/test_mesa.py``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

A_METROS = {"m": 1.0, "cm": 0.01, "mm": 0.001, "ft": 0.3048}
UNIDADES_VALIDAS = ("m", "cm", "mm", "ft")


def _coord(punto: Any, clave: str) -> float:
    if isinstance(punto, Mapping):
        return float(punto[clave])
    return float(getattr(punto, clave))


def _puntos_dict(puntos: Sequence[Any]) -> list[dict[str, float]]:
    return [{"x": _coord(punto, "x"), "y": _coord(punto, "y")} for punto in puntos]


def dist(a: Any, b: Any) -> float:
    return math.hypot(_coord(b, "x") - _coord(a, "x"), _coord(b, "y") - _coord(a, "y"))


def polilinea(puntos: Sequence[Any]) -> float:
    total = 0.0
    for indice in range(1, len(puntos)):
        total += dist(puntos[indice - 1], puntos[indice])
    return total


def area_poligono(puntos: Sequence[Any]) -> float:
    """Shoelace con valor absoluto: área del polígono en unidades² del mundo."""
    if len(puntos) < 3:
        return 0.0
    suma = 0.0
    for indice, punto in enumerate(puntos):
        siguiente = puntos[(indice + 1) % len(puntos)]
        suma += _coord(punto, "x") * _coord(siguiente, "y") - _coord(
            siguiente, "x"
        ) * _coord(punto, "y")
    return abs(suma) / 2


def centroide(puntos: Sequence[Any]) -> dict[str, float]:
    if not puntos:
        return {"x": 0.0, "y": 0.0}
    return {
        "x": sum(_coord(punto, "x") for punto in puntos) / len(puntos),
        "y": sum(_coord(punto, "y") for punto in puntos) / len(puntos),
    }


def punto_en_poligono(pt: Any, puntos: Sequence[Any]) -> bool:
    """Algoritmo de cruce de rayos, idéntico al de la fuente."""
    dentro = False
    px, py = _coord(pt, "x"), _coord(pt, "y")
    j = len(puntos) - 1
    for i, punto in enumerate(puntos):
        anterior = puntos[j]
        ax, ay = _coord(punto, "x"), _coord(punto, "y")
        bx, by = _coord(anterior, "x"), _coord(anterior, "y")
        if (ay > py) != (by > py) and px < ((bx - ax) * (py - ay)) / (by - ay) + ax:
            dentro = not dentro
        j = i
    return dentro


def cerca_de_segmento(p: Any, a: Any, b: Any, tol: float) -> bool:
    dx = _coord(b, "x") - _coord(a, "x")
    dy = _coord(b, "y") - _coord(a, "y")
    largo2 = dx * dx + dy * dy
    if largo2 == 0:
        return dist(p, a) <= tol
    t = (
        (_coord(p, "x") - _coord(a, "x")) * dx
        + (_coord(p, "y") - _coord(a, "y")) * dy
    ) / largo2
    t = max(0.0, min(1.0, t))
    proyectado = {
        "x": _coord(a, "x") + t * dx,
        "y": _coord(a, "y") + t * dy,
    }
    return dist(p, proyectado) <= tol


def a_metros(valor: float, unidad: str) -> float:
    """Conversión a metros; una unidad desconocida se trata como metros."""
    return float(valor) * A_METROS.get(unidad, 1.0)


def de_metros(valor: float, sistema: str) -> float:
    return float(valor) / 0.3048 if sistema == "ft" else float(valor)


def valor_item(
    item: Any, escala: float | None, sistema: str = "m"
) -> tuple[float, str]:
    """``(valor, unidad)`` de una medición, calculado en servidor.

    Una partida IFC trae ``cantidad`` y ``unidad`` explícitas y no tiene
    puntos. El recuento vale el número de puntos. Con escala, longitud y área
    se convierten de píxeles a metros (o pies); sin escala se devuelven en px.
    """
    if isinstance(item, Mapping):
        cantidad = item.get("cantidad")
        unidad_explicita = item.get("unidad")
        tipo = item.get("tipo")
        puntos = item.get("puntos") or []
    else:
        cantidad = getattr(item, "cantidad", None)
        unidad_explicita = getattr(item, "unidad", None)
        tipo = getattr(item, "tipo", None)
        puntos = getattr(item, "puntos", None) or []

    if cantidad is not None and unidad_explicita:
        return float(cantidad), str(unidad_explicita)
    if tipo == "recuento":
        return float(len(puntos)), "ud"
    if not escala:
        if tipo == "area":
            return area_poligono(puntos), "px²"
        return polilinea(puntos), "px"
    if tipo == "area":
        valor = area_poligono(puntos) * escala * escala
        return de_metros(valor, sistema), "ft²" if sistema == "ft" else "m²"
    valor = polilinea(puntos) * escala
    return de_metros(valor, sistema), "ft" if sistema == "ft" else "m"


def formatear_es(valor: float, decimales: int = 2) -> str:
    """Formato es-ES (``1.234,50``); ``—`` para valores no finitos."""
    if not isinstance(valor, (int, float)) or not math.isfinite(valor):
        return "—"
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def csv_escapar(valor: Any) -> str:
    texto = "" if valor is None else str(valor)
    if any(caracter in texto for caracter in ('"', ";", "\n")):
        return '"' + texto.replace('"', '""') + '"'
    return texto
