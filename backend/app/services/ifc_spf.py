"""Parser SPF (ISO-10303-21) propio para inspeccionar IFC de solo lectura.

Decisión EX-12: **no se usa ifcopenshell**. El wheel instala, pero su lectura
del fixture mutila los acentos (``Salón`` → ``Saln``) y no conserva el
contrato de cantidades/GUID; el parser de la fuente se porta a Python puro y no
añade dependencias.

Qué lista: ``IfcSpace``, ``IfcWall``, ``IfcWallStandardCase`` (como
``IfcWall``) e ``IfcSlab`` con GlobalId y Name. Las cantidades salen solo del
mecanismo genérico ``IfcElementQuantity`` + ``IfcQuantityArea/Length/Volume/
Count`` enlazado por ``IfcRelDefinesByProperties``. Si el modelo solo trae
``Qto_*BaseQuantities`` posicionales, la cantidad queda ``None``: no se
adivina.

Regla de elección (fija): muro → longitud si existe, si no área; espacio y
losa → área si existe, si no longitud. Preferencia de nombre: ``Net*`` → no
``Gross*`` → la primera. Área en m², longitud en m.

El texto se decodifica con reemplazo de bytes inválidos (el legacy hacía lo
mismo con ``Buffer.toString('utf8')``) y el orden final es determinista por
clase y nombre (puntos de código Unicode).
"""

from __future__ import annotations

import math
import re
from typing import Any

CODIGO_NO_LEGIBLE = "IFC_NO_LEGIBLE"
AVISO_UNIDADES = (
    "El modelo no declara el metro SI como unidad de longitud: "
    "verifica las cantidades antes de usarlas."
)

_CABECERA = re.compile(r"^\ufeff?\s*ISO-10303-21")
_DATA = re.compile(r"DATA\s*;")
_METRO_SI = re.compile(r"\.LENGTHUNIT\.[^;]*\.METRE\.")
_CLASES = {
    "IFCSPACE": "IfcSpace",
    "IFCWALL": "IfcWall",
    "IFCWALLSTANDARDCASE": "IfcWall",
    "IFCSLAB": "IfcSlab",
}
_QTIPOS = {
    "IFCQUANTITYAREA": "area",
    "IFCQUANTITYLENGTH": "length",
    "IFCQUANTITYVOLUME": "volume",
    "IFCQUANTITYCOUNT": "count",
}


class ErrorIfc(Exception):
    """IFC ilegible; el router lo traduce a 422 ``IFC_NO_LEGIBLE``."""

    def __init__(self, detalle: str, codigo: str = CODIGO_NO_LEGIBLE) -> None:
        super().__init__(detalle)
        self.codigo = codigo
        self.detalle = detalle


def _error(detalle: str) -> ErrorIfc:
    return ErrorIfc(detalle)


def _partir_attr(texto: str) -> list[str]:
    """Divide por comas de nivel 0 respetando cadenas (``''`` escapa) y paréntesis."""
    partes: list[str] = []
    profundidad = 0
    en_cadena = False
    desde = 0
    posicion = 0
    longitud = len(texto)
    while posicion < longitud:
        caracter = texto[posicion]
        if en_cadena:
            if caracter == "'":
                if posicion + 1 < longitud and texto[posicion + 1] == "'":
                    posicion += 1
                else:
                    en_cadena = False
        elif caracter == "'":
            en_cadena = True
        elif caracter in "([":
            profundidad += 1
        elif caracter in ")]":
            profundidad -= 1
        elif caracter == "," and profundidad == 0:
            partes.append(texto[desde:posicion])
            desde = posicion + 1
        posicion += 1
    partes.append(texto[desde:])
    return partes


def _entidades(cuerpo: str) -> dict[int, tuple[str, list[str]]]:
    """Escáner de ``#id = TIPO(attr,…);`` con paréntesis y comillas correctos."""
    entidades: dict[int, tuple[str, list[str]]] = {}
    posicion = 0
    longitud = len(cuerpo)

    def saltar() -> None:
        nonlocal posicion
        while posicion < longitud and cuerpo[posicion].isspace():
            posicion += 1

    while True:
        saltar()
        if posicion >= longitud or cuerpo[posicion] != "#":
            break
        inicio_id = posicion + 1
        posicion = inicio_id
        while posicion < longitud and cuerpo[posicion].isdigit():
            posicion += 1
        identificador = int(cuerpo[inicio_id:posicion])
        saltar()
        if posicion >= longitud or cuerpo[posicion] != "=":
            raise _error(f"instancia #{identificador} sin «=»")
        posicion += 1
        saltar()
        inicio_tipo = posicion
        while posicion < longitud and (
            cuerpo[posicion].isalnum() or cuerpo[posicion] == "_"
        ):
            posicion += 1
        tipo = cuerpo[inicio_tipo:posicion].upper()
        saltar()
        if posicion >= longitud or cuerpo[posicion] != "(":
            raise _error(
                f"instancia #{identificador} («{tipo}») sin paréntesis de atributos"
            )
        posicion += 1
        profundidad = 1
        en_cadena = False
        inicio_attrs = posicion
        while posicion < longitud and profundidad > 0:
            caracter = cuerpo[posicion]
            if en_cadena:
                if caracter == "'":
                    if (
                        posicion + 1 < longitud
                        and cuerpo[posicion + 1] == "'"
                    ):
                        posicion += 1
                    else:
                        en_cadena = False
            elif caracter == "'":
                en_cadena = True
            elif caracter == "(":
                profundidad += 1
            elif caracter == ")":
                profundidad -= 1
            posicion += 1
        if profundidad != 0:
            raise _error(
                f"instancia #{identificador} («{tipo}») sin cerrar"
            )
        entidades[identificador] = (
            tipo,
            _partir_attr(cuerpo[inicio_attrs : posicion - 1]),
        )
        saltar()
        if posicion < longitud and cuerpo[posicion] == ";":
            posicion += 1
        elif posicion < longitud and cuerpo[posicion] != "#":
            raise _error(f"registro #{identificador} no termina en «;»")
    return entidades


def _bruto(valor: Any) -> str:
    return "" if valor is None else str(valor).strip()


def _cadena(valor: Any) -> str | None:
    texto = _bruto(valor)
    if texto.startswith("'") and texto.endswith("'"):
        return texto[1:-1].replace("''", "'")
    return None


def _numero(valor: Any) -> float | None:
    texto = _bruto(valor)
    if not texto:
        return None
    try:
        numero = float(texto)
    except ValueError:
        return None
    return numero if math.isfinite(numero) else None


def _lista_refs(valor: Any) -> list[int]:
    texto = _bruto(valor)
    if texto.startswith("(") and texto.endswith(")"):
        texto = texto[1:-1]
    referencias: list[int] = []
    for parte in _partir_attr(texto):
        limpia = _bruto(parte)
        if limpia.startswith("#"):
            try:
                referencias.append(int(limpia[1:]))
            except ValueError:
                continue
    return referencias


def _referencia(valor: Any) -> int | None:
    texto = _bruto(valor)
    if not texto.startswith("#"):
        return None
    try:
        return int(texto[1:])
    except ValueError:
        return None


def _mejor(medidas: list[dict[str, Any]]) -> dict[str, Any] | None:
    for medida in medidas:
        if re.match(r"net", medida["nombre"], re.IGNORECASE):
            return medida
    for medida in medidas:
        if not re.match(r"gross", medida["nombre"], re.IGNORECASE):
            return medida
    return medidas[0] if medidas else None


def _elegir(clase: str, medidas: list[dict[str, Any]]) -> dict[str, Any]:
    areas = [medida for medida in medidas if medida["clase"] == "area"]
    longitudes = [medida for medida in medidas if medida["clase"] == "length"]
    area = _mejor(areas)
    longitud = _mejor(longitudes)
    if clase == "IfcWall" and longitud is not None:
        return {
            "cantidad": longitud["valor"],
            "unidad": "m",
            "medida": longitud["nombre"],
        }
    if area is not None:
        return {"cantidad": area["valor"], "unidad": "m²", "medida": area["nombre"]}
    if longitud is not None:
        return {
            "cantidad": longitud["valor"],
            "unidad": "m",
            "medida": longitud["nombre"],
        }
    return {"cantidad": None, "unidad": None, "medida": None}


def inspeccionar_ifc(buffer: bytes | bytearray | memoryview) -> dict[str, Any]:
    """Devuelve ``{elementos, resumen, aviso}`` o lanza ``ErrorIfc``."""
    if isinstance(buffer, memoryview):
        buffer = buffer.tobytes()
    texto = bytes(buffer).decode("utf-8", errors="replace")
    if not _CABECERA.match(texto):
        raise _error(
            "no parece un archivo IFC: falta la cabecera ISO-10303-21"
        )
    coincidencia_data = _DATA.search(texto)
    if coincidencia_data is None:
        raise _error("sección DATA; no encontrada")
    fin = texto.find("ENDSEC;", coincidencia_data.end())
    cuerpo = texto[
        coincidencia_data.end() : fin if fin != -1 else len(texto)
    ]
    entidades = _entidades(cuerpo)

    elementos: dict[int, dict[str, Any]] = {}
    for identificador, (tipo, attrs) in entidades.items():
        clase = _CLASES.get(tipo)
        if clase is None:
            continue
        guid = _cadena(attrs[0]) if len(attrs) > 0 else None
        nombre = _cadena(attrs[2]) if len(attrs) > 2 else None
        elementos[identificador] = {
            "guid": guid or "",
            "clase": clase,
            "nombre": nombre or "",
            "medidas": [],
        }

    cantidades: dict[int, list[dict[str, Any]]] = {}
    for identificador, (tipo, attrs) in entidades.items():
        if tipo != "IFCELEMENTQUANTITY":
            continue
        lista: list[dict[str, Any]] = []
        if len(attrs) > 5:
            for referencia in _lista_refs(attrs[5]):
                cantidad = entidades.get(referencia)
                if cantidad is None:
                    continue
                tipo_cantidad = _QTIPOS.get(cantidad[0])
                if tipo_cantidad is None or len(cantidad[1]) < 4:
                    continue
                valor = _numero(cantidad[1][3])
                if valor is None:
                    continue
                nombre = _cadena(cantidad[1][0]) or cantidad[0]
                lista.append(
                    {"nombre": nombre, "clase": tipo_cantidad, "valor": valor}
                )
        cantidades[identificador] = lista

    for _identificador, (tipo, attrs) in entidades.items():
        if tipo != "IFCRELDEFINESBYPROPERTIES" or len(attrs) < 6:
            continue
        definicion = _referencia(attrs[5])
        if definicion is None or definicion not in cantidades:
            continue
        for objeto in _lista_refs(attrs[4]):
            elemento = elementos.get(objeto)
            if elemento is not None:
                elemento["medidas"].extend(cantidades[definicion])

    salida = []
    for elemento in elementos.values():
        elegida = _elegir(elemento["clase"], elemento["medidas"])
        salida.append(
            {
                "clase": elemento["clase"],
                "nombre": elemento["nombre"],
                "guid": elemento["guid"],
                **elegida,
            }
        )
    salida.sort(key=lambda item: (item["clase"], item["nombre"]))

    return {
        "elementos": salida,
        "resumen": {
            "total": len(salida),
            "conCantidad": sum(
                1 for elemento in salida if elemento["cantidad"] is not None
            ),
        },
        "aviso": None if _METRO_SI.search(texto) else AVISO_UNIDADES,
    }
