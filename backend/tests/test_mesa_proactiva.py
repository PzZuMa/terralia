"""EX-10 · sugerencias proactivas de la mesa como servicio puro.

Porta los siete casos de ``tests/mesa-proactiva.test.js`` con sus valores
exactos. El cálculo vive en ``app/services/mesa_proactiva.py`` (sin DOM, sin
timers, sin estado global): recibe la escala, el sistema y los ítems y devuelve
la sugerencia de mayor prioridad o ``None``.

Prioridad de la fuente: aviso (losa sin acceso) > escala > habitación >
paralelo. La acción de paralelismo devuelve el polígono envolvente ya calculado
en servidor; el cliente solo lo pinta y lo aplica.
"""

from __future__ import annotations

import pytest

from app.services.geometria import area_poligono
from app.services.mesa_proactiva import (
    PRIORIDAD,
    envolvente_convexa,
    habitacion_tipica,
    sugerir,
)


def _area(puntos, etiqueta="Área 1", id_="a1"):
    return {"id": id_, "tipo": "area", "etiqueta": etiqueta, "puntos": puntos}


def _longitud(puntos, etiqueta="M1", id_="l1"):
    return {"id": id_, "tipo": "longitud", "etiqueta": etiqueta, "puntos": puntos}


def _recuento(puntos, etiqueta="Puerta", id_="p1"):
    return {"id": id_, "tipo": "recuento", "etiqueta": etiqueta, "puntos": puntos}


def test_detector_habitacion_rectangular_4x3_sugiere_dormitorio():
    items = [
        _area(
            [
                {"x": 0, "y": 0},
                {"x": 400, "y": 0},
                {"x": 400, "y": 300},
                {"x": 0, "y": 300},
            ]
        )
    ]
    sugerencia = sugerir(0.01, "m", items)
    assert sugerencia is not None
    assert sugerencia["tipo"] == "habitacion"
    assert "12.00 m²" in sugerencia["texto"]
    assert "dormitorio" in sugerencia["texto"]
    assert sugerencia["accion"] == {"etiqueta": "un dormitorio"}


def test_detector_paralelismo_tres_metros_si_perpendicular_no():
    paralelos = [
        _longitud([{"x": 0, "y": 0}, {"x": 500, "y": 0}], id_="l1"),
        _longitud([{"x": 0, "y": 300}, {"x": 500, "y": 300}], id_="l2"),
    ]
    sugerencia = sugerir(0.01, "m", paralelos)
    assert sugerencia is not None
    assert sugerencia["tipo"] == "paralelo"
    assert "3.00 m" in sugerencia["texto"]

    perpendiculares = [
        _longitud([{"x": 0, "y": 0}, {"x": 500, "y": 0}], id_="l1"),
        _longitud([{"x": 0, "y": 0}, {"x": 0, "y": 500}], id_="l2"),
    ]
    assert sugerir(0.01, "m", perpendiculares) is None


def test_detector_escala_sin_calibrar_200_px_propone_un_metro():
    items = [_longitud([{"x": 0, "y": 0}, {"x": 200, "y": 0}])]
    sugerencia = sugerir(None, "m", items)
    assert sugerencia is not None
    assert sugerencia["tipo"] == "escala"
    assert sugerencia["accion"]["calibrar"] == pytest.approx(1 / 200, abs=1e-12)


def test_detector_losa_sin_puerta_avisa_y_con_puerta_calla():
    losa = _area(
        [
            {"x": 0, "y": 0},
            {"x": 500, "y": 0},
            {"x": 500, "y": 400},
            {"x": 0, "y": 400},
        ],
        etiqueta="Losa",
    )
    aviso = sugerir(0.01, "m", [losa])
    assert aviso is not None
    assert aviso["tipo"] == "aviso"
    assert "20.0 m²" in aviso["texto"]

    con_puerta = sugerir(
        0.01, "m", [losa, _recuento([{"x": 250, "y": 400}])]
    )
    assert con_puerta is None


def test_prioridad_aviso_por_encima_de_habitacion():
    # 5 x 4 m = 20 m²: encaja como habitación y además es una losa grande.
    losa = _area(
        [
            {"x": 0, "y": 0},
            {"x": 500, "y": 0},
            {"x": 500, "y": 400},
            {"x": 0, "y": 400},
        ],
        etiqueta="Losa",
    )
    sugerencia = sugerir(0.01, "m", [losa])
    assert sugerencia is not None
    assert sugerencia["tipo"] == "aviso"
    assert PRIORIDAD["aviso"] < PRIORIDAD["habitacion"]


def test_accion_calibrar_y_etiqueta():
    escala = sugerir(None, "m", [_longitud([{"x": 0, "y": 0}, {"x": 200, "y": 0}])])
    assert escala["accion"]["calibrar"] == pytest.approx(0.005)

    habitacion = sugerir(
        0.01,
        "m",
        [
            _area(
                [
                    {"x": 0, "y": 0},
                    {"x": 400, "y": 0},
                    {"x": 400, "y": 300},
                    {"x": 0, "y": 300},
                ]
            )
        ],
    )
    assert habitacion["accion"]["etiqueta"] == "un dormitorio"


def test_ruido_no_sugiere():
    assert sugerir(0.01, "m", [_recuento([{"x": 10, "y": 10}])]) is None
    assert sugerir(0.01, "m", []) is None
    assert sugerir(0.01, "m", [{"id": "x", "tipo": "area", "puntos": []}]) is None


def test_aplicar_paralelo_cierra_habitacion_con_envolvente():
    items = [
        _longitud([{"x": 0, "y": 0}, {"x": 500, "y": 0}], id_="l1"),
        _longitud([{"x": 0, "y": 300}, {"x": 500, "y": 300}], id_="l2"),
    ]
    sugerencia = sugerir(0.01, "m", items)
    assert sugerencia["tipo"] == "paralelo"
    accion = sugerencia["accion"]
    assert accion["etiqueta"] == "Hab. 3.0×5.0"
    poligono = accion["completar"]
    assert len(poligono) == 4
    xs = [punto["x"] for punto in poligono]
    ys = [punto["y"] for punto in poligono]
    assert max(xs) - min(xs) == 500
    assert max(ys) - min(ys) == 300
    # 5 x 3 m exactos a escala 0,01
    assert area_poligono(poligono) * 0.01 * 0.01 == pytest.approx(15)


def test_envolvente_convexa_descarta_puntos_interiores():
    puntos = [
        {"x": 0, "y": 0},
        {"x": 10, "y": 0},
        {"x": 10, "y": 10},
        {"x": 0, "y": 10},
        {"x": 5, "y": 5},
    ]
    envolvente = envolvente_convexa(puntos)
    assert len(envolvente) == 4
    assert all(punto in envolvente for punto in puntos[:4])


def test_habitacion_tipica_clasifica_por_menor_y_mayor():
    assert habitacion_tipica(4, 3) == "un dormitorio"
    assert habitacion_tipica(2, 2) == "un baño"
    assert habitacion_tipica(5, 6) == "un salón"
    assert habitacion_tipica(100, 100) is None
