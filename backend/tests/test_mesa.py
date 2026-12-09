"""EX-10 · geometría pura de la mesa.

Porta a Python las funciones de ``geom.js`` que el servidor necesita para
calcular los valores de las mediciones y la calibración. Los casos y sus
valores exactos son los de las pruebas de la fuente; no se copia código, se
re-deriva el comportamiento.

La escala es **metros por píxel** del mundo del plano (``None`` = sin
calibrar). El sistema ``ft`` convierte longitudes/áreas a pies.
"""

from __future__ import annotations

import math

import pytest

from app.services.geometria import (
    a_metros,
    area_poligono,
    centroide,
    cerca_de_segmento,
    csv_escapar,
    dist,
    formatear_es,
    polilinea,
    punto_en_poligono,
    valor_item,
)


def test_dist_basica():
    assert dist({"x": 0, "y": 0}, {"x": 3, "y": 4}) == 5


def test_polilinea_suma_tramos():
    puntos = [{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 10, "y": 5}]
    assert polilinea(puntos) == pytest.approx(15)


def test_area_cuadrado_10x10():
    puntos = [
        {"x": 0, "y": 0},
        {"x": 10, "y": 0},
        {"x": 10, "y": 10},
        {"x": 0, "y": 10},
    ]
    assert area_poligono(puntos) == pytest.approx(100)


def test_area_no_firma_con_orden_inverso():
    puntos = [
        {"x": 0, "y": 0},
        {"x": 0, "y": 10},
        {"x": 10, "y": 10},
        {"x": 10, "y": 0},
    ]
    assert area_poligono(puntos) == pytest.approx(100)


def test_area_con_menos_de_tres_puntos_es_cero():
    assert area_poligono([{"x": 0, "y": 0}, {"x": 5, "y": 5}]) == 0


def test_centroide():
    centro = centroide(
        [
            {"x": 0, "y": 0},
            {"x": 4, "y": 0},
            {"x": 4, "y": 6},
            {"x": 0, "y": 6},
        ]
    )
    assert centro == {"x": 2, "y": 3}


def test_punto_dentro_y_fuera_de_poligono():
    cuadrado = [
        {"x": 0, "y": 0},
        {"x": 10, "y": 0},
        {"x": 10, "y": 10},
        {"x": 0, "y": 10},
    ]
    assert punto_en_poligono({"x": 5, "y": 5}, cuadrado) is True
    assert punto_en_poligono({"x": 15, "y": 5}, cuadrado) is False


def test_cercania_a_segmento():
    assert (
        cerca_de_segmento(
            {"x": 5, "y": 1}, {"x": 0, "y": 0}, {"x": 10, "y": 0}, 2
        )
        is True
    )
    assert (
        cerca_de_segmento(
            {"x": 5, "y": 5}, {"x": 0, "y": 0}, {"x": 10, "y": 0}, 2
        )
        is False
    )


def test_conversion_cm_a_m():
    assert a_metros(435, "cm") == pytest.approx(4.35)


def test_conversion_ft_a_m():
    assert a_metros(1, "ft") == pytest.approx(0.3048)


def test_conversion_mm_y_m():
    assert a_metros(2500, "mm") == pytest.approx(2.5)
    assert a_metros(3, "m") == pytest.approx(3)


def test_error_area_de_mancha():
    """Un área con agujero no cierra el polígono: shoelace da el contorno."""
    # Comportamiento documentado de la fuente: shoelace simple, sin agujeros.
    puntos = [
        {"x": 0, "y": 0},
        {"x": 10, "y": 0},
        {"x": 10, "y": 10},
        {"x": 0, "y": 10},
    ]
    assert area_poligono(puntos) == pytest.approx(100)


def test_valor_longitud_con_escala():
    valor, unidad = valor_item(
        {"tipo": "longitud", "puntos": [{"x": 0, "y": 0}, {"x": 800, "y": 0}]},
        0.005,
        "m",
    )
    assert valor == pytest.approx(4)
    assert unidad == "m"


def test_valor_area_con_escala():
    valor, unidad = valor_item(
        {
            "tipo": "area",
            "puntos": [
                {"x": 0, "y": 0},
                {"x": 200, "y": 0},
                {"x": 200, "y": 500},
                {"x": 0, "y": 500},
            ],
        },
        0.01,
        "m",
    )
    assert valor == pytest.approx(10)  # 2 m x 5 m
    assert unidad == "m²"


def test_valor_sin_escala_en_px():
    valor, unidad = valor_item(
        {
            "tipo": "area",
            "puntos": [
                {"x": 0, "y": 0},
                {"x": 100, "y": 0},
                {"x": 100, "y": 50},
                {"x": 0, "y": 50},
            ],
        },
        None,
        "m",
    )
    assert valor == pytest.approx(5000)
    assert unidad == "px²"


def test_valor_longitud_sin_escala_en_px():
    valor, unidad = valor_item(
        {"tipo": "longitud", "puntos": [{"x": 0, "y": 0}, {"x": 100, "y": 0}]},
        None,
        "m",
    )
    assert valor == pytest.approx(100)
    assert unidad == "px"


def test_recuento_por_puntos():
    valor, unidad = valor_item(
        {
            "tipo": "recuento",
            "puntos": [{"x": 1, "y": 1}, {"x": 2, "y": 2}, {"x": 3, "y": 3}],
        },
        None,
        "m",
    )
    assert valor == 3
    assert unidad == "ud"


def test_partida_ifc_usa_cantidad_explicita():
    valor, unidad = valor_item(
        {"tipo": "ifc", "puntos": [], "cantidad": 5.0, "unidad": "m³"},
        None,
        "m",
    )
    assert valor == pytest.approx(5)
    assert unidad == "m³"


def test_partida_dibujada_sin_cantidad_explicita_no_cambia():
    valor, unidad = valor_item(
        {"tipo": "longitud", "puntos": [{"x": 0, "y": 0}, {"x": 100, "y": 0}]},
        0.01,
        "m",
    )
    assert valor == pytest.approx(1)
    assert unidad == "m"


def test_sistema_imperial_longitud():
    valor, unidad = valor_item(
        {"tipo": "longitud", "puntos": [{"x": 0, "y": 0}, {"x": 1000, "y": 0}]},
        0.3048,
        "ft",
    )
    assert valor == pytest.approx(1000)
    assert unidad == "ft"


def test_sistema_imperial_area():
    valor, unidad = valor_item(
        {
            "tipo": "area",
            "puntos": [
                {"x": 0, "y": 0},
                {"x": 10, "y": 0},
                {"x": 10, "y": 10},
                {"x": 0, "y": 10},
            ],
        },
        0.3048,
        "ft",
    )
    # La fuente convierte con `m / 0,3048` también para áreas (una sola
    # división, no al cuadrado); se porta tal cual aunque no sea dimensional.
    assert valor == pytest.approx(30.48)
    assert unidad == "ft²"


def test_csv_escapa_punto_y_coma_comillas_y_saltos():
    escapado = csv_escapar('punto;y "A"')
    assert escapado.startswith('"')
    assert escapado.endswith('"')
    assert '""A""' in escapado
    assert csv_escapar("simple") == "simple"


def test_formato_es_es():
    assert formatear_es(1234.5, 2) == "1.234,50"
    assert formatear_es(float("nan"), 2) == "—"


def test_valor_item_con_escala_cero_se_trata_como_sin_calibrar():
    valor, unidad = valor_item(
        {"tipo": "longitud", "puntos": [{"x": 0, "y": 0}, {"x": 100, "y": 0}]},
        0,
        "m",
    )
    assert valor == pytest.approx(100)
    assert unidad == "px"


def test_polilinea_y_area_no_mutan_los_puntos():
    puntos = [{"x": 0, "y": 0}, {"x": 3, "y": 0}, {"x": 3, "y": 4}]
    copia = [dict(punto) for punto in puntos]
    polilinea(puntos)
    area_poligono(puntos)
    assert puntos == copia
    assert math.isfinite(polilinea(puntos))
