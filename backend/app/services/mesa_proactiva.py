"""Sugerencias proactivas de la mesa como funciones puras (EX-10).

Re-deriva los cuatro detectores de ``mesa-proactiva.js`` sin DOM, timers ni
estado global:

* habitación típica: área de 4 vértices aproximadamente rectangular;
* muro paralelo: longitud reciente paralela a otra a 2-8 m (≈3,5°);
* escala propuesta: cota sin calibrar que encaja con una medida típica;
* aviso: losa de más de 12 m² sin ningún recuento de puerta.

La prioridad es la de la fuente: aviso > escala > habitación > paralelo. La
acción de paralelismo lleva la envolvente convexa ya calculada en servidor; el
cliente solo la aplica.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from app.services.geometria import area_poligono

PRIORIDAD = {"aviso": 0, "escala": 1, "habitacion": 2, "paralelo": 3}
ESCALA_MINIMA = 0.0001
ESCALA_MAXIMA = 0.05
ANGULO_PARALELO = 0.06  # radianes ≈ 3,5°
DISTANCIA_MINIMA = 2.0
DISTANCIA_MAXIMA = 8.0
LONGITUD_MINIMA = 2.0
AREA_LOSA = 12.0
COTAS_TIPICAS = (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10)

HABITACIONES_TIPICAS = (
    {"nombre": "un dormitorio", "min": (2.5, 3), "max": (3.5, 4.5)},
    {"nombre": "un baño", "min": (1.5, 1.8), "max": (2.5, 3)},
    {"nombre": "un salón", "min": (3.5, 4), "max": (6, 8)},
    {"nombre": "una cocina", "min": (2, 2.5), "max": (3.5, 4)},
    {"nombre": "un pasillo", "min": (1, 2), "max": (2, 8)},
    {"nombre": "un garaje", "min": (2.5, 5), "max": (4, 6.5)},
)


def _campo(item: Any, clave: str, defecto=None):
    if isinstance(item, Mapping):
        return item.get(clave, defecto)
    return getattr(item, clave, defecto)


def _puntos(item: Any) -> list[dict[str, float]]:
    crudos = _campo(item, "puntos") or []
    puntos: list[dict[str, float]] = []
    for punto in crudos:
        if isinstance(punto, Mapping):
            puntos.append({"x": float(punto["x"]), "y": float(punto["y"])})
        else:
            puntos.append({"x": float(punto.x), "y": float(punto.y)})
    return puntos


def habitacion_tipica(ancho: float, alto: float) -> str | None:
    menor, mayor = min(ancho, alto), max(ancho, alto)
    for tipica in HABITACIONES_TIPICAS:
        if (
            tipica["min"][0] <= menor <= tipica["max"][0]
            and tipica["min"][1] <= mayor <= tipica["max"][1]
        ):
            return tipica["nombre"]
    return None


def envolvente_convexa(puntos: Sequence[Any]) -> list[dict[str, float]]:
    """Monotone chain: descarta los puntos interiores y devuelve el contorno."""
    normalizados = sorted(_puntos({"puntos": puntos}), key=lambda p: (p["x"], p["y"]))
    if len(normalizados) <= 2:
        return normalizados

    def cruz(o, a, b) -> float:
        return (a["x"] - o["x"]) * (b["y"] - o["y"]) - (
            a["y"] - o["y"]
        ) * (b["x"] - o["x"])

    abajo: list[dict[str, float]] = []
    for punto in normalizados:
        while len(abajo) >= 2 and cruz(abajo[-2], abajo[-1], punto) <= 0:
            abajo.pop()
        abajo.append(punto)
    arriba: list[dict[str, float]] = []
    for punto in reversed(normalizados):
        while len(arriba) >= 2 and cruz(arriba[-2], arriba[-1], punto) <= 0:
            arriba.pop()
        arriba.append(punto)
    abajo.pop()
    arriba.pop()
    return abajo + arriba


def _detectar_habitacion(ultimo, escala: float) -> dict | None:
    if _campo(ultimo, "tipo") != "area" or len(_puntos(ultimo)) != 4:
        return None
    metros = [
        {"x": punto["x"] * escala, "y": punto["y"] * escala}
        for punto in _puntos(ultimo)
    ]
    lados = []
    for indice in range(4):
        a, b = metros[indice], metros[(indice + 1) % 4]
        lados.append(math.hypot(b["x"] - a["x"], b["y"] - a["y"]))
    rectangular = (
        abs(lados[0] - lados[2]) < lados[0] * 0.08
        and abs(lados[1] - lados[3]) < lados[1] * 0.08
    )
    ancho, alto = min(lados[0], lados[2]), min(lados[1], lados[3])
    area = ancho * alto
    if not (rectangular and 1 < area < 100):
        return None
    tipica = habitacion_tipica(ancho, alto)
    texto = (
        f"Área de {ancho:.2f} × {alto:.2f} m = {area:.2f} m²"
        + (f" — ¿es {tipica}?" if tipica else "")
    )
    return {
        "tipo": "habitacion",
        "texto": texto,
        "accion": {"etiqueta": tipica} if tipica else None,
    }


def _detectar_paralelo(items: Sequence[Any], ultimo, escala: float) -> dict | None:
    if _campo(ultimo, "tipo") != "longitud" or len(_puntos(ultimo)) < 2:
        return None
    puntos_ultimo = _puntos(ultimo)
    a, b = puntos_ultimo[0], puntos_ultimo[-1]
    angulo = math.atan2(b["y"] - a["y"], b["x"] - a["x"])
    longitud_m = math.hypot(b["x"] - a["x"], b["y"] - a["y"]) * escala
    if longitud_m <= LONGITUD_MINIMA:
        return None

    for otro in items:
        if otro is ultimo or _campo(otro, "id") == _campo(ultimo, "id"):
            continue
        if _campo(otro, "tipo") != "longitud":
            continue
        puntos_otro = _puntos(otro)
        if not puntos_otro:
            continue
        c, d = puntos_otro[0], puntos_otro[-1]
        otro_angulo = math.atan2(d["y"] - c["y"], d["x"] - c["x"])
        diferencia = abs(angulo - otro_angulo) % math.pi
        if diferencia > math.pi / 2:
            diferencia = math.pi - diferencia
        if diferencia >= ANGULO_PARALELO:
            continue
        distancia_m = (
            abs(
                (a["x"] - c["x"]) * math.sin(angulo)
                - (a["y"] - c["y"]) * math.cos(angulo)
            )
            * escala
        )
        if DISTANCIA_MINIMA < distancia_m < DISTANCIA_MAXIMA:
            poligono = envolvente_convexa([a, b, c, d])
            return {
                "tipo": "paralelo",
                "texto": (
                    f"Muro paralelo a {distancia_m:.2f} m y {longitud_m:.2f} m "
                    f"de longitud — ¿cerrar la habitación de "
                    f"{distancia_m:.2f} × {longitud_m:.2f} m?"
                ),
                "accion": {
                    "etiqueta": f"Hab. {distancia_m:.1f}×{longitud_m:.1f}",
                    "completar": poligono,
                },
            }
    return None


def _detectar_escala(ultimo, escala: float | None) -> dict | None:
    if escala:
        return None
    if _campo(ultimo, "tipo") != "longitud" or len(_puntos(ultimo)) != 2:
        return None
    a, b = _puntos(ultimo)
    longitud_px = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
    if longitud_px <= 0:
        return None
    for metros in COTAS_TIPICAS:
        propuesta = metros / longitud_px
        if ESCALA_MINIMA < propuesta < ESCALA_MAXIMA:
            return {
                "tipo": "escala",
                "texto": (
                    f"Esta medida podría ser {metros:g} m — "
                    "¿calibrar la escala automáticamente?"
                ),
                "accion": {"calibrar": propuesta},
            }
    return None


def _detectar_losa(items: Sequence[Any], ultimo, escala: float) -> dict | None:
    if _campo(ultimo, "tipo") != "area":
        return None
    area_m2 = area_poligono(_puntos(ultimo)) * escala * escala
    if area_m2 <= AREA_LOSA:
        return None
    tiene_puerta = any(
        _campo(item, "tipo") == "recuento"
        and _parece_puerta(_campo(item, "etiqueta"))
        for item in items
    )
    if tiene_puerta:
        return None
    return {
        "tipo": "aviso",
        "texto": (
            f"⚠ Área de {area_m2:.1f} m² sin ninguna puerta marcada — "
            "¿seguro que es accesible?"
        ),
        "accion": None,
    }


def _parece_puerta(etiqueta: Any) -> bool:
    texto = str(etiqueta or "")
    minusculas = texto.lower()
    if "puerta" in minusculas or "door" in minusculas:
        return True
    # Equivalente a /p\d/i: una "p" seguida inmediatamente de un dígito.
    return any(
        minusculas[indice] == "p" and minusculas[indice + 1].isdigit()
        for indice in range(len(minusculas) - 1)
    )


def sugerir(
    escala: float | None, sistema: str, items: Sequence[Any] | None
) -> dict | None:
    """Devuelve la sugerencia de mayor prioridad o ``None``.

    ``sistema`` se acepta por contrato con la ruta (m/''ft''); los detectores
    trabajan siempre en metros, como la fuente.
    """
    lista = list(items or [])
    if not lista:
        return None
    ultimo = lista[-1]
    if not _puntos(ultimo):
        return None

    sugerencias: list[dict] = []
    if escala:
        habitacion = _detectar_habitacion(ultimo, escala)
        if habitacion:
            sugerencias.append(habitacion)
        paralelo = _detectar_paralelo(lista, ultimo, escala)
        if paralelo:
            sugerencias.append(paralelo)
        losa = _detectar_losa(lista, ultimo, escala)
        if losa:
            sugerencias.append(losa)
    else:
        propuesta = _detectar_escala(ultimo, escala)
        if propuesta:
            sugerencias.append(propuesta)

    if not sugerencias:
        return None
    sugerencias.sort(key=lambda sugerencia: PRIORIDAD.get(sugerencia["tipo"], 9))
    return sugerencias[0]
