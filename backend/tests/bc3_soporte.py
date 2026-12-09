"""Datos de contrato de BC3, portados de los fixtures de la fuente.

El código original no se copia: se re-derivan los valores que demuestran el
comportamiento. Estos fixtures son datos de test sancionados:

* ``PARTIDAS_SALIDA``: las 5 partidas y 3 capítulos de ``test_bc3_salida.js``
  (escala calibrada, ñ/ü/º/ª/«/¿, desperdicio 5 % y 10 %, m²).
* ``PARTIDAS_PROPIO``: las 2 partidas del archivo propio de
  ``test_bc3_entrada.js``.
* ``BC3_AJENO``: archivo mínimo estilo Presto (2 capítulos, 3 partidas, ~D
  ignorados, coma decimal, ~T, partida sin ~M y capítulo por prefijo).

Los importes esperados se calculan con la política fijada: cantidad y precio a
3 decimales con ``ROUND_HALF_UP`` y el precio absorbe el desperdicio; importe a
2 decimales con el mismo redondeo.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

PARTIDAS_SALIDA = (
    {
        "capitulo": "Longitudes",
        "texto": "Muro fachada ladrillo cara vista",
        "unidad": "m",
        "cantidad": 12.34,
        "precio": 25.5,
        "desperdicio": 5,
    },
    {
        "capitulo": "Longitudes",
        "texto": "Rodapié roble ñandú enfachada ajustada",
        "unidad": "m",
        "cantidad": 7.9162,
        "precio": 9.05,
        "desperdicio": 0,
    },
    {
        "capitulo": "Superficies",
        "texto": "Solera hormigón pulido (área útil baño)",
        "unidad": "m²",
        "cantidad": 48.765,
        "precio": 32.1,
        "desperdicio": 0,
    },
    {
        "capitulo": "Unidades",
        "texto": "Puerta lacada Mengel · 3 unidades",
        "unidad": "ud",
        "cantidad": 3,
        "precio": 189.9,
        "desperdicio": 0,
    },
    {
        "capitulo": "Unidades",
        "texto": "Aparato sanitario ñ/ü — Apaño ºª ¿? «raro»",
        "unidad": "ud",
        "cantidad": 2,
        "precio": 95.55,
        "desperdicio": 10,
    },
)

PARTIDAS_PROPIO = (
    {
        "capitulo": "Longitudes",
        "texto": "Muro fachada",
        "unidad": "m",
        "cantidad": 12.34,
        "precio": 25.5,
        "desperdicio": 5,
    },
    {
        "capitulo": "Unidades",
        "texto": "Puerta lacada",
        "unidad": "ud",
        "cantidad": 3,
        "precio": 189.9,
        "desperdicio": 0,
    },
)

CAPITULOS_SALIDA = ("Longitudes", "Superficies", "Unidades")

BC3_AJENO = (
    "\r\n".join(
        [
            "~V|FIEBDC-3|2|0|0|APLICACION-AJENA|#",
            "~C|1|MOVIMIENTO DE TIERRAS|#",
            "~C|1.1|Excavación mecánica en zanja|m3",
            "~C|1.2|Relleno con material de préstamo|m3",
            "~C|2|ALBAÑILERÍA|#",
            "~C|2.1|Muro de ladrillo ñ cara vista|m2",
            "~D|1|1.1|1.00|1.000",
            "~D|1|1.2|1.00|1.000",
            "~D|2|2.1|1.00|1.000",
            "~P|1.1|12.340|||09102026",
            "~P|1.2|8,5|||09102026",
            "~P|2.1|45.200|||09102026",
            "~M|1.1|1|1|1|según plano C-01|2.000|1.000|1.000|1.000||",
            "~M|1.1|1|2|1|resto de zanja|1.500|2.000|1.000|1.000||",
            "~M|1.2|1|1|1|relleno compactado|8.500|1.000|1.000|1.000||",
            "~M|1.1|1|3|0|comentario que no suma|1.000|1.000|1.000|1.000||",
            "~T|1.2|Relleno con material de préstamo procedente de préstamo "
            "autorizado, compactado por capas de 20 cm",
        ]
    )
    + "\r\n"
)

BC3_AJENO_BYTES = BC3_AJENO.encode("cp1252")


def r2(valor: float) -> float:
    """Redondeo del importe: 2 decimales, half-up (no bancario)."""
    return float(Decimal(str(valor)).quantize(Decimal("0.01"), ROUND_HALF_UP))


def r3(valor: float) -> float:
    """Redondeo de cantidad y precio: 3 decimales, half-up."""
    return float(Decimal(str(valor)).quantize(Decimal("0.001"), ROUND_HALF_UP))


def precio_bc3(precio: float, desperdicio: float = 0) -> float:
    return r3(precio * (1 + desperdicio / 100))


def importe_bc3(cantidad: float, precio: float, desperdicio: float = 0) -> float:
    return r2(r3(cantidad) * precio_bc3(precio, desperdicio))
