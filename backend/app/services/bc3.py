"""Códec FIEBDC-3 mínimo (BC3) de entrada y salida (EX-14).

Porte limpio del comportamiento verificado por los fixtures de la fuente. Sin
dependencias externas: solo la biblioteca estándar.

Contrato fijado (documentado en ``docs/HANDOFF_EX-01.md``):

* **Salida**: ``~V`` (FIEBDC-3), ``~C`` para capítulos y partidas, ``~P``
  (precio 1) y ``~M`` (una línea de medición por partida). Un texto de más de
  60 caracteres se corta en ``~C`` y se completa en ``~T``. CRLF y W1252; ``|``
  dentro de un texto se sustituye por ``/``. La fecha va en ``DDMMAAAA`` y las
  unidades normalizan ``m² → m2`` en el archivo (la vuelta devuelve ``m²``).
* **Redondeo**: cantidad y precio a 3 decimales con ``ROUND_HALF_UP``; el
  precio absorbe el desperdicio (``precio × (1 + desperdicio/100)``); el
  importe a 2 decimales con el mismo redondeo. Nunca redondeo bancario.
* **Entrada**: ``~V`` obligatorio en la primera línea con ``FIEBDC-3``; coma o
  punto decimal; ``~D``/``~T`` tolerados (``~T`` es el texto largo); ``~E``
  rechazado. Cada error lleva ``linea`` (1..n contando solo líneas no vacías)
  y ``motivo``.
* **``a_items``**: solo crea partidas nuevas, sin puntos, con referencia
  estable ``bc3:<código>`` para que reimportar sea idempotente. Una partida con
  precio pero sin ``~M`` entra con cantidad 1 y unidad ``ud``.
"""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.mesa_ex10 import Medicion, Proyecto
from app.services.mesa import MedicionInvalida, normalizar_medicion

MAX_BC3_BYTES = 5 * 1024 * 1024
MAX_ITEMS = 5000
MAX_TEXTO_CORTO = 60
MAX_TEXTO_LARGO = 400
MAX_COMENTARIO = 255
MAX_ETIQUETA = 120


class BC3Invalido(ValueError):
    """Registro BC3 ilegible; ``linea`` y ``motivo`` son contrato de API."""

    def __init__(self, linea: int, motivo: str) -> None:
        super().__init__(f"Línea {linea}: {motivo}")
        self.linea = linea
        self.motivo = motivo


# ---------------------------------------------------------------------------
# Redondeo y saneado
# ---------------------------------------------------------------------------


def _decimal(valor: Any) -> Decimal:
    if isinstance(valor, Decimal):
        return valor
    try:
        return Decimal(str(valor))
    except Exception:  # noqa: BLE001 - cualquier valor no numérico vale 0
        return Decimal("0")


def _redondear(valor: Any, decimales: int) -> Decimal:
    cuantia = Decimal(1).scaleb(-decimales)
    return _decimal(valor).quantize(cuantia, rounding=ROUND_HALF_UP)


def r2(valor: Any) -> float:
    return float(_redondear(valor, 2))


def r3(valor: Any) -> float:
    return float(_redondear(valor, 3))


def _fnum(valor: Any, decimales: int) -> str:
    return format(_redondear(valor, decimales), f".{decimales}f")


def _numero_seguro(valor: Any) -> float:
    if valor is None or isinstance(valor, bool):
        return 0.0
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return 0.0
    return numero if math.isfinite(numero) else 0.0


def _texto_numero(valor: Any) -> str:
    numero = _numero_seguro(valor)
    return str(int(numero)) if numero.is_integer() else str(numero)


def sanear(texto: Any) -> str:
    """Igual que el contrato: sin CR/LF/TAB y con ``|`` convertido en ``/``."""
    limpio = "" if texto is None else str(texto)
    limpio = re.sub(r"[\r\n\t]", " ", limpio)
    return limpio.replace("|", "/")


def _unidad(valor: Any) -> str:
    unidad = sanear(valor if valor not in (None, "") else "ud")
    # El contrato de la fuente usa reemplazo de primera ocurrencia para m².
    unidad = unidad.replace("m²", "m2", 1).replace("²", "2", 1)
    return unidad or "ud"


def _fecha_ddmmaaaa(iso: Any) -> str:
    if iso:
        try:
            fecha = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        except ValueError:
            fecha = datetime.now(UTC)
    else:
        fecha = datetime.now(UTC)
    if fecha.tzinfo is not None:
        fecha = fecha.astimezone(UTC)
    return f"{fecha.day:02d}{fecha.month:02d}{fecha.year:04d}"


def _nombre_archivo(nombre: Any) -> str:
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", sanear(nombre or "presupuesto"))
    base = base[:60] or "presupuesto"
    return base + ".bc3"


def _codificar(texto: str) -> bytes:
    # U+2212 no existe en cp1252; el contrato lo escribe como guion.
    return texto.replace("\u2212", "-").encode("cp1252", errors="replace")


# ---------------------------------------------------------------------------
# Exportación
# ---------------------------------------------------------------------------


def exportar_bc3(
    partidas: Sequence[Mapping[str, Any]], meta: Mapping[str, Any] | None = None
) -> tuple[bytes, str]:
    """Devuelve ``(bytes W1252, nombre .bc3)`` para las partidas dadas."""
    m = meta or {}
    lineas: list[str] = [
        f"~V|FIEBDC-3|3|0|0|{sanear(m.get('aplicacion') or 'TERRAL-IA-BC3')}|#"
    ]

    capitulos: list[str] = []
    indice: dict[str, str] = {}
    for partida in partidas:
        capitulo = sanear(partida.get("capitulo") or "Mediciones") or "Mediciones"
        if capitulo not in indice:
            indice[capitulo] = str(len(indice) + 1)
            capitulos.append(capitulo)

    for capitulo in capitulos:
        lineas.append(f"~C|{indice[capitulo]}|{capitulo.upper()[:60]}|#")

    contadores: dict[str, int] = {}
    for partida in partidas:
        capitulo = sanear(partida.get("capitulo") or "Mediciones") or "Mediciones"
        n_capitulo = indice[capitulo]
        contadores[n_capitulo] = contadores.get(n_capitulo, 0) + 1
        codigo = f"{n_capitulo}.{contadores[n_capitulo]}"

        texto = sanear(partida.get("texto") or "Partida")
        comentario = sanear(
            " · ".join(
                [
                    *(
                        [sanear(partida.get("comentario"))]
                        if partida.get("comentario")
                        else []
                    ),
                    *(
                        [
                            "desperdicio "
                            f"{_texto_numero(partida.get('desperdicio'))}% "
                            "incluido en el precio"
                        ]
                        if partida.get("desperdicio")
                        else []
                    ),
                    "takeoff TERRAL.IA",
                ]
            )
        ).strip()[:MAX_COMENTARIO]

        unidad = _unidad(partida.get("unidad"))
        cantidad = r3(_numero_seguro(partida.get("cantidad")))
        precio = r3(
            _numero_seguro(partida.get("precio"))
            * (1 + _numero_seguro(partida.get("desperdicio")) / 100)
        )

        if len(texto) > MAX_TEXTO_CORTO:
            lineas.append(f"~C|{codigo}|{texto[:MAX_TEXTO_CORTO]}|{unidad}")
            lineas.append(f"~T|{codigo}|{texto[:MAX_TEXTO_LARGO]}")
        else:
            lineas.append(f"~C|{codigo}|{texto}|{unidad}")

        lineas.append(f"~P|{codigo}|{_fnum(precio, 3)}|||{_fecha_ddmmaaaa(m.get('fechaISO'))}")
        lineas.append(
            f"~M|{codigo}|{n_capitulo}|1|1|{comentario}|"
            f"{_fnum(cantidad, 3)}|1.000|1.000|1.000||"
        )

    return _codificar("\r\n".join(lineas) + "\r\n"), _nombre_archivo(m.get("nombre"))


# ---------------------------------------------------------------------------
# Importación
# ---------------------------------------------------------------------------


def _decodificar(entrada: str | bytes | bytearray | memoryview) -> str:
    if isinstance(entrada, str):
        return entrada
    if isinstance(entrada, (bytes, bytearray, memoryview)):
        # cp1252 no cubre 0x81/0x8D/0x8F/0x90/0x9D: el contrato los deja en '?'.
        return (
            bytes(entrada)
            .decode("cp1252", errors="replace")
            .replace("\ufffd", "?")
        )
    raise TypeError("entrada BC3 no soportada")


def _numero(linea: int, campo: str, crudo: Any, opcional: bool = False) -> float:
    texto = ("" if crudo is None else str(crudo)).strip()
    if texto == "":
        if opcional:
            return 0.0
        raise BC3Invalido(linea, f"campo numérico vacío ({campo})")
    try:
        numero = float(texto.replace(",", "."))
    except ValueError:
        raise BC3Invalido(linea, f"«{texto}» no es un número ({campo})") from None
    if not math.isfinite(numero):
        raise BC3Invalido(linea, f"«{texto}» no es un número ({campo})")
    return numero


def importar_bc3(
    entrada: str | bytes | bytearray | memoryview,
) -> dict[str, Any]:
    """Devuelve ``{"capitulos": [...], "partidas": [...]}`` o lanza BC3Invalido."""
    texto = _decodificar(entrada)
    brutas = [
        linea
        for linea in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if linea.strip() != ""
    ]

    if not brutas:
        raise BC3Invalido(1, "archivo vacío")
    if not brutas[0].startswith("~V|"):
        raise BC3Invalido(1, "el primer registro debe ser ~V")

    campos_v = brutas[0].split("|")
    cabecera = campos_v[1] if len(campos_v) > 1 else ""
    if not re.search(r"FIEBDC-3", cabecera, re.IGNORECASE):
        raise BC3Invalido(
            1,
            "no es FIEBDC-3 (encabezado: "
            f"{(cabecera or 'vacío')[:20]})",
        )

    conceptos: dict[str, dict[str, Any]] = {}
    precios: dict[str, float] = {}
    mediciones: dict[str, list[dict[str, Any]]] = {}

    for indice, linea in enumerate(brutas):
        numero_linea = indice + 1
        if not linea.startswith("~"):
            raise BC3Invalido(numero_linea, "línea suelta sin registro ~")

        barra = linea.find("|")
        registro = (
            linea[:barra] if barra > 0 else linea
        ).upper()
        campos = linea.split("|")

        if registro == "~E":
            raise BC3Invalido(
                numero_linea, "archivo cifrado (~E): no se puede importar"
            )
        if registro == "~V":
            if indice > 0:
                raise BC3Invalido(numero_linea, "~V repetido")
        elif registro == "~C":
            if len(campos) < 3:
                raise BC3Invalido(
                    numero_linea,
                    f"~C con {len(campos) - 1} campos, se esperaban ≥2 "
                    "(código|texto)",
                )
            codigo = campos[1].strip()
            if not codigo:
                raise BC3Invalido(numero_linea, "~C sin código")
            conceptos[codigo] = {
                "texto": campos[2] or "",
                "unidad": (campos[3] if len(campos) > 3 else "").strip(),
                "textoLargo": "",
            }
        elif registro == "~P":
            if len(campos) < 3:
                raise BC3Invalido(
                    numero_linea,
                    f"~P con {len(campos) - 1} campos, se esperaban ≥2 "
                    "(código|precio1)",
                )
            codigo = campos[1].strip()
            if not codigo:
                raise BC3Invalido(numero_linea, "~P sin código")
            precios[codigo] = _numero(numero_linea, "precio1", campos[2])
        elif registro == "~M":
            if len(campos) < 10:
                raise BC3Invalido(
                    numero_linea,
                    f"~M con {len(campos) - 1} campos, se esperaban ≥9 "
                    "(código|capítulo|línea|tipo|comentario|unidades|largo|"
                    "ancho|alto)",
                )
            codigo = campos[1].strip()
            if not codigo:
                raise BC3Invalido(numero_linea, "~M sin código de partida")
            tipo = _numero(numero_linea, "tipo de línea", campos[4])
            if tipo == 0:
                continue
            mediciones.setdefault(codigo, []).append(
                {
                    "capitulo": campos[2].strip(),
                    "comentario": campos[5] or "",
                    "unidades": _numero(numero_linea, "unidades", campos[6]),
                    "largo": _numero(numero_linea, "largo", campos[7], True) or 1,
                    "ancho": _numero(numero_linea, "ancho", campos[8], True) or 1,
                    "alto": _numero(numero_linea, "alto", campos[9], True) or 1,
                }
            )
        elif registro == "~T":
            if len(campos) < 3:
                raise BC3Invalido(
                    numero_linea,
                    f"~T con {len(campos) - 1} campos, se esperaban 2 "
                    "(código|texto)",
                )
            concepto = conceptos.get(campos[1].strip())
            if concepto is not None:
                concepto["textoLargo"] = "|".join(campos[2:])
        # El resto de registros (~D, ~K, ~G, ~X…) se tolera y se ignora.

    capitulos: list[dict[str, str]] = []
    partidas: list[dict[str, Any]] = []
    for codigo, concepto in conceptos.items():
        med = mediciones.get(codigo, [])
        precio = precios.get(codigo)
        if precio is None and not med:
            capitulos.append({"codigo": codigo, "texto": concepto["texto"]})
            continue

        cantidad = None
        if med:
            cantidad = r3(
                sum(
                    linea["unidades"]
                    * linea["largo"]
                    * linea["ancho"]
                    * linea["alto"]
                    for linea in med
                )
            )

        capitulo = ""
        if med and med[0]["capitulo"]:
            candidato = med[0]["capitulo"]
            if candidato in conceptos and candidato not in precios:
                capitulo = candidato
        if not capitulo:
            punto = codigo.rfind(".")
            if punto > 0:
                candidato = codigo[:punto]
                if candidato in conceptos and candidato not in precios:
                    capitulo = candidato

        unidad = concepto["unidad"]
        if unidad in ("#", ""):
            unidad = "ud"
        else:
            unidad = re.sub(r"m2\b", "m²", unidad)
            unidad = re.sub(r"m3\b", "m³", unidad)

        importe = (
            r2(cantidad * precio)
            if cantidad is not None and precio is not None
            else None
        )

        partidas.append(
            {
                "codigo": codigo,
                "capitulo": capitulo,
                "texto": concepto["textoLargo"] or concepto["texto"],
                "unidad": unidad,
                "cantidad": cantidad,
                "precio": precio,
                "importe": importe,
                "comentario": " · ".join(
                    linea["comentario"] for linea in med if linea["comentario"]
                ),
                "lineas": len(med),
            }
        )

    return {"capitulos": capitulos, "partidas": partidas}


def a_items(resultado: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Partidas BC3 → mediciones nuevas con ``ref`` estable ``bc3:<código>``."""
    items: list[dict[str, Any]] = []
    for partida in resultado.get("partidas", []):
        items.append(
            {
                "tipo": "bc3",
                "etiqueta": (partida.get("texto") or "Partida BC3")[:MAX_ETIQUETA],
                "puntos": [],
                "precio": (
                    partida["precio"]
                    if partida.get("precio") is not None
                    else 0
                ),
                "desperdicio": 0,
                "origen": "bc3",
                "cantidad": (
                    partida["cantidad"]
                    if partida.get("cantidad") is not None
                    else 1
                ),
                "unidad": partida.get("unidad") or "ud",
                "ref": f"bc3:{partida['codigo']}",
            }
        )
    return items


# ---------------------------------------------------------------------------
# Inserción (solo añade; nunca reemplaza ni toca las mediciones existentes)
# ---------------------------------------------------------------------------


def insertar_items(
    db: Session, proyecto: Proyecto, items: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Inserta las partidas BC3 nuevas del proyecto; no borra ni modifica nada.

    * ``ref`` es único por proyecto: si ya existe, la partida se omite. Así
      reimportar el mismo archivo es idempotente.
    * Las mediciones geométricas (longitud/área/recuento) no se leen ni se
      tocan: el ``PUT`` de la mesa es el único que reemplaza el conjunto.
    """
    existentes = set(
        db.scalars(
            select(Medicion.ref).where(
                Medicion.proyecto_id == proyecto.id,
                Medicion.ref.is_not(None),
            )
        )
    )
    ultima = db.scalar(
        select(func.max(Medicion.orden)).where(
            Medicion.proyecto_id == proyecto.id
        )
    )
    orden = (ultima + 1) if ultima is not None else 0

    nuevos: list[dict[str, Any]] = []
    omitidos = 0
    refs: list[str] = []
    for datos in items:
        ref = datos.get("ref")
        if ref is not None and ref in existentes:
            omitidos += 1
            continue
        try:
            valores = normalizar_medicion(dict(datos), orden + len(nuevos))
        except MedicionInvalida as exc:
            raise ErrorApi(422, "MEDICION_INVALIDA", str(exc)) from None
        db.add(
            Medicion(
                id=uuid.uuid4(),
                asiento_id=proyecto.asiento_id,
                proyecto_id=proyecto.id,
                **valores,
            )
        )
        if ref is not None:
            existentes.add(ref)
            refs.append(ref)
        nuevos.append(datos)

    proyecto.actualizado_en = utcnow()
    db.commit()
    return {
        "n": len(nuevos),
        "capitulos": 0,
        "omitidos": omitidos,
        "refs": refs,
    }
