"""EX-14 · códec FIEBDC-3 de entrada y salida.

Especificación ejecutable portada de los fixtures de la fuente. Fija el
contrato de exportación (capítulos, ~P, ~M, ~T, CRLF, W1252, redondeo half-up
y desperdicio absorbido), el de importación (coma decimal, ~D/~T tolerados,
~E rechazado, errores con línea y motivo, capítulos por ~M o por prefijo) y el
de ``a_items`` (solo añade, sin puntos, referencia estable ``bc3:<código>``).

Se ejecuta antes de existir el servicio: en rojo por ``ModuleNotFoundError``.
"""

from __future__ import annotations

import re

import pytest
from bc3_soporte import (
    BC3_AJENO_BYTES,
    CAPITULOS_SALIDA,
    PARTIDAS_PROPIO,
    PARTIDAS_SALIDA,
    importe_bc3,
    precio_bc3,
    r2,
    r3,
)

from app.services.bc3 import BC3Invalido, a_items, exportar_bc3, importar_bc3


def _lineas(contenido: bytes) -> list[str]:
    return contenido.decode("cp1252").split("\r\n")[:-1]


def _registros(contenido: bytes, prefijo: str) -> list[str]:
    return [linea for linea in _lineas(contenido) if linea.startswith(prefijo)]


def test_exportar_fixture_cinco_partidas_tres_capitulos():
    contenido, nombre = exportar_bc3(
        PARTIDAS_SALIDA,
        {"nombre": "Expediente fixture ñ", "fechaISO": "2026-10-09T01:00:00Z"},
    )

    assert nombre.endswith(".bc3")
    assert nombre == "Expediente_fixture_.bc3"

    texto = contenido.decode("cp1252")
    assert "\r\n" in texto
    assert texto.endswith("\r\n")

    lineas = _lineas(contenido)
    assert lineas[0].startswith("~V|FIEBDC-3|")
    assert all(linea.startswith("~") for linea in lineas)

    assert len(_registros(contenido, "~C|")) == 5 + 3
    assert len(_registros(contenido, "~P|")) == 5
    assert len(_registros(contenido, "~M|")) == 5
    assert all(linea.startswith("~") for linea in lineas)

    assert "|Muro|" not in texto
    assert "Muro fachada" in texto
    assert "TERRAL-IA-BC3" in texto
    # Los bytes no salen del repertorio W1252.
    assert max(contenido) <= 0xFF

    # Capítulos en orden de primera aparición, con código jerárquico.
    assert _registros(contenido, "~C|")[0] == "~C|1|LONGITUDES|#"
    assert _registros(contenido, "~C|")[1] == "~C|2|SUPERFICIES|#"
    assert _registros(contenido, "~C|")[2] == "~C|3|UNIDADES|#"

    # Precio con desperdicio absorbido y fecha DDMMAAAA.
    precios = _registros(contenido, "~P|")
    assert precios[0] == "~P|1.1|26.775|||09102026"
    assert precios[4] == "~P|3.2|105.105|||09102026"

    mediciones = _registros(contenido, "~M|")
    assert "desperdicio 5% incluido en el precio" in mediciones[0]
    assert mediciones[0].startswith("~M|1.1|1|1|1|")
    assert mediciones[0].endswith("|12.340|1.000|1.000|1.000||")
    assert "desperdicio 10% incluido en el precio" in mediciones[4]
    assert mediciones[4].endswith("|2.000|1.000|1.000|1.000||")


def test_exportar_ida_y_vuelta_exacta_con_w1252_y_m2():
    contenido, _ = exportar_bc3(
        PARTIDAS_SALIDA, {"nombre": "ida", "fechaISO": "2026-10-09T01:00:00Z"}
    )
    resultado = importar_bc3(contenido)

    assert len(resultado["partidas"]) == 5
    assert [c["texto"] for c in resultado["capitulos"]] == [
        capitulo.upper() for capitulo in CAPITULOS_SALIDA
    ]

    for partida_fixture, partida in zip(PARTIDAS_SALIDA, resultado["partidas"], strict=True):
        cantidad = r3(partida_fixture["cantidad"])
        precio = precio_bc3(
            partida_fixture["precio"], partida_fixture.get("desperdicio", 0)
        )
        importe = importe_bc3(
            partida_fixture["cantidad"],
            partida_fixture["precio"],
            partida_fixture.get("desperdicio", 0),
        )
        assert partida["cantidad"] == pytest.approx(cantidad, abs=1e-9)
        assert partida["precio"] == pytest.approx(precio, abs=1e-9)
        assert partida["importe"] == pytest.approx(importe, abs=1e-9)

        importe_app = (
            partida_fixture["precio"]
            * partida_fixture["cantidad"]
            * (1 + partida_fixture.get("desperdicio", 0) / 100)
        )
        cota = 0.0005 * precio + 0.005 + 1e-9
        assert abs(partida["importe"] - importe_app) <= cota

    textos = [partida["texto"] for partida in resultado["partidas"]]
    assert any("ñandú" in texto for texto in textos)
    assert any("ºª ¿? «raro»" in texto for texto in textos)
    assert any("Solera" in texto and partida["unidad"] == "m²"
               for partida, texto in zip(resultado["partidas"], textos, strict=True))


def test_exportar_texto_largo_usa_t_y_no_pierde_bytes():
    largo = "Partida con un texto muy largo para forzar el registro ~T: " + "ñ" * 70
    contenido, _ = exportar_bc3(
        [
            {
                "capitulo": "Mediciones",
                "texto": largo,
                "unidad": "m²",
                "cantidad": 1.2345,
                "precio": 0.005,
                "desperdicio": 0,
            }
        ],
        {"nombre": "largo"},
    )
    lineas = _lineas(contenido)
    cortos = [linea for linea in lineas if linea.startswith("~C|1.1|")]
    assert len(cortos) == 1
    assert len(cortos[0].split("|")[2]) == 60
    assert any(linea.startswith("~T|1.1|") for linea in lineas)
    assert "~T|1.1|" + largo[:400] in lineas

    resultado = importar_bc3(contenido)
    assert resultado["partidas"][0]["texto"] == largo
    assert resultado["partidas"][0]["cantidad"] == pytest.approx(1.235, abs=1e-9)
    assert resultado["partidas"][0]["precio"] == pytest.approx(0.005, abs=1e-9)
    assert resultado["partidas"][0]["importe"] == pytest.approx(0.01, abs=1e-9)


def test_exportar_sanea_pipes_y_salto_de_linea_y_caracteres_fuera_de_w1252():
    contenido, _ = exportar_bc3(
        [
            {
                "capitulo": "Ca|pítulo",
                "texto": "Texto|con\nsalto\ty viñeta Ω",
                "unidad": "ud",
                "cantidad": 1,
                "precio": 1,
                "comentario": "a|b",
            }
        ],
        {"nombre": "saneo"},
    )
    texto = contenido.decode("cp1252")
    assert "Texto/con salto y viñeta ?" in texto
    assert "CA/PÍTULO" in texto
    assert "a/b" in texto


def test_importar_fixture_ajeno_completo():
    resultado = importar_bc3(BC3_AJENO_BYTES)

    assert len(resultado["capitulos"]) == 2
    assert [c["codigo"] for c in resultado["capitulos"]] == ["1", "2"]
    assert len(resultado["partidas"]) == 3

    por_codigo = {p["codigo"]: p for p in resultado["partidas"]}

    p11 = por_codigo["1.1"]
    assert p11["cantidad"] == pytest.approx(5.0)
    assert p11["importe"] == pytest.approx(61.7)
    assert p11["capitulo"] == "1"
    assert p11["precio"] == pytest.approx(12.34)
    assert p11["lineas"] == 2
    assert "comentario que no suma" not in p11["comentario"]

    p12 = por_codigo["1.2"]
    assert p12["cantidad"] == pytest.approx(8.5)
    assert p12["precio"] == pytest.approx(8.5)
    assert p12["importe"] == pytest.approx(72.25)
    assert "procedente de préstamo autorizado" in p12["texto"]

    p21 = por_codigo["2.1"]
    assert p21["cantidad"] is None
    assert p21["importe"] is None
    assert p21["capitulo"] == "2"
    assert "ñ" in p21["texto"]
    assert p21["unidad"] == "m²"


def test_importar_t_es_texto_largo_pero_no_pisa_el_corto():
    # El registro ~C conserva el texto corto; ~T es el texto largo de la
    # partida. El contrato usa el largo cuando existe.
    resultado = importar_bc3(BC3_AJENO_BYTES)
    p12 = next(p for p in resultado["partidas"] if p["codigo"] == "1.2")
    assert p12["texto"].startswith("Relleno con material de préstamo procedente")


def test_importar_m_tipo_cero_no_suma_y_capitulo_explicito():
    resultado = importar_bc3(BC3_AJENO_BYTES)
    p11 = next(p for p in resultado["partidas"] if p["codigo"] == "1.1")
    # 2×1 + 1,5×2 = 5; la línea de tipo 0 no aporta.
    assert p11["cantidad"] == pytest.approx(5.0)
    assert p11["lineas"] == 2


@pytest.mark.parametrize(
    ("texto", "linea", "motivo"),
    [
        ("~C|1|algo|m\r\n", 1, "el primer registro debe ser ~V"),
        ("~V|PRESTO-XML|1|0|0|X|#\r\n", 1, "no es FIEBDC-3"),
        ("", 1, "archivo vacío"),
        (
            [
                "~V|FIEBDC-3|2|0|0|X|#",
                "~C|1.1|Partida|m2",
                "~P|1.1|abc|||09102026",
            ]
            + [""],
            3,
            "no es un número",
        ),
        (
            ["~V|FIEBDC-3|2|0|0|X|#", "~C|1.1|Partida|m2", "~M|1.1|1", "otra línea"],
            3,
            "se esperaban",
        ),
        (
            ["~V|FIEBDC-3|2|0|0|X|#", "~E|cifrado"],
            2,
            "cifrado",
        ),
        (
            ["~V|FIEBDC-3|2|0|0|X|#", "basura sin registro"],
            2,
            "sin registro ~",
        ),
        (
            ["~V|FIEBDC-3|2|0|0|X|#", "~V|FIEBDC-3|2|0|0|X|#"],
            2,
            "~V repetido",
        ),
        (
            ["~V|FIEBDC-3|2|0|0|X|#", "~C|1.1|Partida|m2", "~P|1.1|||09102026"],
            3,
            "campo numérico vacío",
        ),
    ],
)
def test_rechazos_con_linea_y_motivo(texto, linea, motivo):
    crudo = ("\r\n".join(texto) + "\r\n") if isinstance(texto, list) else texto
    with pytest.raises(BC3Invalido) as excinfo:
        importar_bc3(crudo.encode("cp1252"))

    assert excinfo.value.linea == linea
    assert motivo.lower() in excinfo.value.motivo.lower()


def test_a_items_solo_anade_con_ref_estable_y_sin_puntos():
    resultado = importar_bc3(BC3_AJENO_BYTES)
    item_geometrico = {
        "id": "m-1",
        "tipo": "longitud",
        "etiqueta": "Muro dibujado",
        "puntos": [{"x": 0, "y": 0}, {"x": 10, "y": 0}],
        "precio": 3,
    }
    antes = repr(item_geometrico)

    nuevos = a_items(resultado)

    assert len(nuevos) == 3
    assert {item["ref"] for item in nuevos} == {"bc3:1.1", "bc3:1.2", "bc3:2.1"}
    assert len({item["ref"] for item in nuevos}) == 3
    for item in nuevos:
        assert item["tipo"] == "bc3"
        assert item["origen"] == "bc3"
        assert item["puntos"] == []
        assert item["desperdicio"] == 0

    p21 = next(item for item in nuevos if item["ref"] == "bc3:2.1")
    assert p21["cantidad"] == 1
    assert p21["unidad"] == "m²"
    assert p21["precio"] == pytest.approx(45.2)

    assert repr(item_geometrico) == antes


def test_a_items_conserva_precio_y_cantidad_del_export_propio():
    contenido, _ = exportar_bc3(PARTIDAS_PROPIO, {"nombre": "propio"})
    resultado = importar_bc3(contenido)
    items = a_items(resultado)

    assert len(items) == 2
    assert items[0]["cantidad"] == pytest.approx(12.34)
    assert items[1]["precio"] == pytest.approx(189.9)
    assert items[0]["ref"] == "bc3:1.1"
    assert items[1]["ref"] == "bc3:2.1"


def test_exportar_sin_partidas_solo_cabecera():
    contenido, nombre = exportar_bc3([], {"nombre": "vacío"})
    lineas = _lineas(contenido)
    assert len(lineas) == 1
    assert lineas[0].startswith("~V|FIEBDC-3|")
    assert nombre.endswith(".bc3")


def test_nombre_seguro_sin_rutas():
    _, nombre = exportar_bc3(
        PARTIDAS_PROPIO, {"nombre": "../../evil/../presupuesto"}
    )
    assert re.fullmatch(r"[A-Za-z0-9_.-]+\.bc3", nombre)
    assert "/" not in nombre
    assert "\\" not in nombre


def test_rounding_half_up_documentado():
    assert r3(1.2345) == 1.235
    assert r2(0.005) == 0.01
    assert r2(330.4035) == 330.4
    assert precio_bc3(95.55, 10) == 105.105
