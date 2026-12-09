"""Soporte de los tests de EX-15 (dossier PDF).

Contiene los fixtures sancionados del dossier: un PNG válido mínimo (8×6), un
proyecto con escala 0,05 m/px, zona B3, mediciones geométricas y BC3 con
precio/desperdicio, y comprobaciones con resultado, evidencia y revisión. No
importa el servicio que se está especificando: en la fase roja los tests deben
fallar por el módulo ausente o por la ruta 404, no por un fixture incapaz de
cargarse.
"""

from __future__ import annotations

import struct
import zlib

import pytest
from ex10_soporte import auth  # noqa: F401  (se reexporta para los tests)

NOMBRE_PROYECTO = "Obra PDF EX-15"
ZONA = "B3"
ESCALA = 0.05

PNG_ANCHO = 8
PNG_ALTO = 6


def png_minimo(ancho: int = PNG_ANCHO, alto: int = PNG_ALTO) -> bytes:
    """PNG RGB válido y diminuto, construido con la biblioteca estándar."""
    fila = b"\x00" + bytes((220, 220, 220)) * ancho
    crudo = fila * alto

    def _chunk(tipo: bytes, datos: bytes) -> bytes:
        return (
            struct.pack(">I", len(datos))
            + tipo
            + datos
            + struct.pack(">I", zlib.crc32(tipo + datos) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(crudo, 9))
        + _chunk(b"IEND", b"")
    )


PNG_VALIDO = png_minimo()

ETIQUETA_MURO = "Muro sur"
ETIQUETA_AREA = "Salón principal"
ETIQUETA_RECUENTO = "Puertas"
ETIQUETA_BC3 = "Partida BC3 ñ"

GEOMETRICO = {
    "tipo": "longitud",
    "etiqueta": ETIQUETA_MURO,
    "puntos": [{"x": 0, "y": 0}, {"x": 100, "y": 0}],
    "precio": 10,
    "desperdicio": 10,
    "origen": "manual",
    "pagina": 1,
}

AREA = {
    "tipo": "area",
    "etiqueta": ETIQUETA_AREA,
    "puntos": [
        {"x": 0, "y": 0},
        {"x": 100, "y": 0},
        {"x": 100, "y": 50},
        {"x": 0, "y": 50},
    ],
    "precio": 4,
    "desperdicio": 0,
    "origen": "manual",
    "pagina": 1,
}

RECUENTO = {
    "tipo": "recuento",
    "etiqueta": ETIQUETA_RECUENTO,
    "puntos": [{"x": 10, "y": 10}, {"x": 20, "y": 10}, {"x": 30, "y": 10}],
    "precio": 100,
    "desperdicio": 0,
    "origen": "manual",
    "pagina": 1,
}

PARTIDA_BC3 = {
    "tipo": "bc3",
    "etiqueta": ETIQUETA_BC3,
    "puntos": [],
    "precio": 20,
    "desperdicio": 5,
    "origen": "bc3",
    "ref": "bc3:1.1",
    "cantidad": 2.5,
    "unidad": "m3",
    "pagina": 1,
}

COMPROBACIONES = [
    {
        "elemento": "muro",
        "elementoNombre": "Muro exterior",
        "detalle": "U = 0,28 W/m²K",
        "resultado": "CUMPLE",
        "tipo": "norma",
        "revision": "revisado",
        "evidencia": {
            "id": "EV-1",
            "ref": "DB-HE1",
            "estado": "VERIFICADO_OFICIAL",
        },
    },
    {
        "elemento": "cubierta",
        "elementoNombre": "Cubierta",
        "detalle": "U = 0,55 W/m²K",
        "resultado": "NO_CUMPLE",
        "tipo": "norma",
        "revision": "revisado",
        "evidencia": {
            "id": "EV-2",
            "ref": "DB-HE1",
            "estado": "VERIFICADO_OFICIAL",
        },
    },
    {
        "elemento": "huecos",
        "elementoNombre": "Huecos",
        "detalle": "Falta transmitancia del vidrio",
        "resultado": "FALTAN_DATOS",
        "tipo": "norma",
        "revision": "pendiente",
        "evidencia": {
            "id": "EV-3",
            "ref": "DB-HE1",
            "estado": "DECLARADO",
        },
    },
    {
        "elemento": "viga",
        "elementoNombre": "Viga de cubierta",
        "detalle": "Predimensionado 25×50",
        "resultado": "CUMPLE",
        "tipo": "predimensionado",
        "revision": "revisado",
        "evidencia": {"id": "EV-4", "ref": "EHE-08", "estado": "DECLARADO"},
    },
]

# Valores exactos que fija el dossier (escala 0,05 m/px):
#   longitud 100 px → 5,00 m · 10 €/ud · 10 % → 55,00 €
#   área 5.000 px² → 12,50 m² · 4 €/ud → 50,00 €
#   recuento 3 ud · 100 €/ud → 300,00 €
#   BC3 2,5 m3 · 20 €/ud · 5 % → 52,50 €
#   total → 457,50 €
TOTAL_DOSSIER = "457,50 €"


def crear_proyecto_pdf(
    client,
    token: str,
    *,
    nombre: str = NOMBRE_PROYECTO,
    con_plano: bool = True,
    escala: float | None = ESCALA,
    zona: str = ZONA,
    items: list[dict] | None = None,
    comprobaciones: list[dict] | None = None,
):
    """Siembra por API autenticada; devuelve el proyecto ya guardado."""
    archivo = None
    if con_plano:
        subida = client.post(
            "/api/planos",
            content=PNG_VALIDO,
            headers={
                **auth(token),
                "X-Tipo": "image/png",
                "X-Nombre": "plano de obra.png",
            },
        )
        assert subida.status_code == 200, subida.text
        archivo = subida.json()["archivo"]

    alta = client.post(
        "/api/proyectos",
        json={"nombre": nombre, "plano": {"archivo": archivo} if archivo else None},
        headers=auth(token),
    )
    assert alta.status_code == 200, alta.text
    proyecto = alta.json()["proyecto"]

    guardado = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={
            "proyecto": {
                "escala": escala,
                "zona": zona,
                "items": items if items is not None else [GEOMETRICO, AREA, RECUENTO, PARTIDA_BC3],
                "comprobaciones": comprobaciones if comprobaciones is not None else COMPROBACIONES,
            }
        },
        headers=auth(token),
    )
    assert guardado.status_code == 200, guardado.text

    detalle = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token))
    assert detalle.status_code == 200, detalle.text
    return detalle.json()["proyecto"]


@pytest.fixture
def proyecto_pdf(client, escenario_ex10, planos_dir):
    """Proyecto canónico del dossier, con plano raster y comprobaciones."""
    return crear_proyecto_pdf(client, escenario_ex10.tokens["gestor"])
