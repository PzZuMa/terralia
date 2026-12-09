"""Dossier PDF (EX-15).

Re-deriva ``dossier.js`` y ``POST /api/pdf`` del sistema anterior con las
adaptaciones del plan:

* **Sin HTML del cliente**: el cuerpo es tipado (``documento: dossier`` con
  ``proyectoId``, o ``documento: boletin`` con ``{fecha, texto, motor?}``). El
  HTML lo construye el servidor con Jinja2 (autoescape) y datos del asiento;
  nunca se acepta ``html`` del cliente (era un proxy/SSRF en el legacy).
* **Sin SSRF**: no se admiten URLs remotas, ``file://`` ni recursos del
  cliente. Las plantillas solo incrustan el plano raster de ``PLANOS_DIR`` como
  ``data:`` URI y el render usa un ``url_fetcher`` que rechaza cualquier
  recurso externo.
* **Plano anotado**: si el plano es raster (PNG/JPEG/WebP) se incrusta y se
  superpone un SVG con los puntos guardados (dimensiones reales del fichero).
  PDF y DXF se referencian sin convertir (no hay pdf2image/poppler ni
  servicio nuevo).
* **Efímero**: el PDF se genera en memoria y no se persiste; no hay tabla ni
  volumen. ``POST /api/pdf`` es una consulta y se excluye del ledger.
* **Degradación**: sin WeasyPrint responde 501 ``PDF_NO_CONFIGURADO``; si el
  render falla o supera el tiempo máximo, 503 ``PDF_NO_DISPONIBLE``. El
  dossier imprimible (mismo HTML, ``text/html``) sigue disponible para
  ``window.print()``.
* **Fuera de alcance**: la memoria técnica (depende del motor de comprobaciones
  normativas/predimensionado, no portado) y la UI del boletín (EX-20). El
  boletín se implementa solo como plantilla y contrato tipado reutilizable.

Los valores de las mediciones se calculan con ``geometria.valor_item``; el
dossier no duplica esa aritmética. Los importes se redondean a 2 decimales con
``ROUND_HALF_UP`` (nunca bancario).
"""

from __future__ import annotations

import base64
import math
import struct
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup, escape

from app.core.errores import ErrorApi
from app.services import mesa
from app.services.geometria import formatear_es, valor_item

# Límites explícitos del contrato.
MAX_CUERPO_BYTES = 8 * 1024 * 1024
MAX_ITEMS = 5000
MAX_PDF_BYTES = 25 * 1024 * 1024
MAX_PLANO_BYTES = 20 * 1024 * 1024
MAX_TEXTO_BOLETIN = 200_000
PDF_TIMEOUT_SEGUNDOS = 30.0
LONGITUD_NOMBRE = 60

RUTA_PLANTILLAS = Path(__file__).resolve().parents[1] / "templates" / "pdf"

NOTA_SIN_FICHERO = (
    "Plano no disponible en el servidor: se muestra solo la referencia."
)
NOTA_DEMASIADO_GRANDE = (
    "Plano demasiado grande para incrustar (límite 20 MB): "
    "se muestra solo la referencia."
)
NOTA_SIN_DIMENSIONES = (
    "No se pudo leer el tamaño del plano: se muestra la imagen sin "
    "superposición de mediciones."
)

TIPOS_RASTER = ("image/png", "image/jpeg", "image/webp")
ESCAPES_XML = {'"': "&quot;", "'": "&apos;"}


class PdfNoConfigurado(RuntimeError):
    """WeasyPrint no está instalado o le faltan librerías de sistema (501)."""


class PdfNoDisponible(RuntimeError):
    """El render falló o superó el tiempo máximo (503)."""


@dataclass(frozen=True)
class PlanoDocumento:
    """Plano listo para la plantilla: raster incrustado o referencia con nota."""

    tipo: str
    original: str | None = None
    imagen_data_uri: str | None = None
    ancho: int | None = None
    alto: int | None = None
    nota: str | None = None


@dataclass(frozen=True)
class BoletinDatos:
    """Payload sintético del boletín de dirección (la organización es EX-20)."""

    fecha: str
    texto: str
    motor: str | None = None


# ---------------------------------------------------------------------------
# Jinja2
# ---------------------------------------------------------------------------


_ENTORNO: Environment | None = None


def _texto(valor: Any) -> Markup:
    """Escapa texto (incluido ``|``) sin permitir HTML crudo."""
    limpio = escape("" if valor is None else str(valor))
    return Markup(str(limpio).replace("|", "&#124;"))


def _entorno() -> Environment:
    global _ENTORNO
    if _ENTORNO is None:
        entorno = Environment(
            loader=FileSystemLoader(str(RUTA_PLANTILLAS)),
            autoescape=True,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        entorno.filters["texto"] = _texto
        _ENTORNO = entorno
    return _ENTORNO


# ---------------------------------------------------------------------------
# Acceso a datos tolerante (dict del API u objetos del servicio)
# ---------------------------------------------------------------------------


def _campo(obj: Any, nombre: str, defecto: Any = None) -> Any:
    if obj is None:
        return defecto
    valor = obj.get(nombre, defecto) if isinstance(obj, Mapping) else getattr(
        obj, nombre, defecto
    )
    return defecto if valor is None else valor


def _numero(obj: Any, nombre: str, defecto: float = 0.0) -> float:
    valor = _campo(obj, nombre, None)
    if valor is None or isinstance(valor, bool):
        return defecto
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return defecto
    return numero if math.isfinite(numero) else defecto


def _coordenada(punto: Any, clave: str) -> float | None:
    if isinstance(punto, Mapping):
        valor = punto.get(clave)
    else:
        valor = getattr(punto, clave, None)
    if valor is None or isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def _puntos_de(item: Any) -> list[Any]:
    puntos = _campo(item, "puntos", [])
    if not isinstance(puntos, Sequence) or isinstance(puntos, (str, bytes)):
        return []
    return list(puntos)


# ---------------------------------------------------------------------------
# Dossier: filas, comprobaciones y pendientes
# ---------------------------------------------------------------------------


def _importe_de(item: Any, escala: float | None, sistema: str) -> Decimal | None:
    """Importe con desperdicio absorbido, half-up a 2; ``None`` sin precio."""
    precio = _numero(item, "precio")
    if precio <= 0:
        return None
    valor, _unidad = valor_item(item, escala, sistema)
    desperdicio = _numero(item, "desperdicio")
    base = Decimal(str(precio)) * Decimal(str(valor))
    factor = Decimal(1) + Decimal(str(desperdicio)) / Decimal(100)
    return (base * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _fila_medicion(item: Any, escala: float | None, sistema: str) -> dict[str, Any]:
    valor, unidad = valor_item(item, escala, sistema)
    precio = _numero(item, "precio")
    desperdicio = _numero(item, "desperdicio")
    importe = _importe_de(item, escala, sistema)
    return {
        "etiqueta": str(_campo(item, "etiqueta", "")),
        "tipo": str(_campo(item, "tipo", "")),
        "cantidad": formatear_es(valor, 2),
        "unidad": str(unidad),
        "precio": formatear_es(precio, 2) if precio > 0 else "—",
        "desperdicio": f"{formatear_es(desperdicio, 0)} %" if desperdicio else "—",
        "importe": (
            f"{formatear_es(float(importe), 2)} €" if importe is not None else "—"
        ),
        "importe_decimal": importe,
    }


def _total_texto(filas: list[dict[str, Any]]) -> str:
    importes = [
        fila["importe_decimal"] for fila in filas if fila["importe_decimal"] is not None
    ]
    if not importes:
        return "sin precios"
    total = sum(importes, Decimal("0.00"))
    return f"{formatear_es(float(total), 2)} €"


def _fila_comprobacion(comprobacion: Any) -> dict[str, Any]:
    evidencia = _campo(comprobacion, "evidencia", None)
    if not isinstance(evidencia, Mapping):
        evidencia = {}
    return {
        "elemento": str(
            _campo(comprobacion, "elementoNombre", None)
            or _campo(comprobacion, "elemento", "")
            or "—"
        ),
        "detalle": str(_campo(comprobacion, "detalle", "")),
        "resultado": str(_campo(comprobacion, "resultado", "") or "—"),
        "predimensionado": _campo(comprobacion, "tipo", "") == "predimensionado",
        "evidencia_id": str(evidencia.get("id") or "—"),
        "evidencia_ref": str(evidencia.get("ref") or ""),
        "evidencia_estado": str(evidencia.get("estado") or ""),
    }


def pendientes(proyecto: Any) -> list[str]:
    """Pendientes exactos del dossier (mismos que el legacy, sin ampliar)."""
    escala = _campo(proyecto, "escala", None)
    items = list(_campo(proyecto, "items", []) or [])
    comprobaciones = list(_campo(proyecto, "comprobaciones", []) or [])
    zona = str(_campo(proyecto, "zona", "") or "")

    salida: list[str] = []
    if not escala:
        salida.append("Escala sin calibrar: las cantidades no son reales (px).")
    sin_precio = [item for item in items if _numero(item, "precio") <= 0]
    if sin_precio:
        salida.append(f"{len(sin_precio)} medición(es) sin precio asignado.")
    if not zona and any(
        _campo(comprobacion, "tipo", "") != "predimensionado"
        for comprobacion in comprobaciones
    ):
        salida.append(
            "Zona climática sin definir (requerida por las comprobaciones "
            "de envolvente)."
        )
    no_cumple = [
        c for c in comprobaciones if _campo(c, "resultado", "") == "NO_CUMPLE"
    ]
    if no_cumple:
        salida.append(f"{len(no_cumple)} comprobación(es) que NO CUMPLEN.")
    faltan = [
        c for c in comprobaciones if _campo(c, "resultado", "") == "FALTAN_DATOS"
    ]
    if faltan:
        salida.append(f"{len(faltan)} comprobación(es) con datos pendientes.")
    sin_revisar = [
        c for c in comprobaciones if _campo(c, "revision", "") == "pendiente"
    ]
    if sin_revisar:
        salida.append(
            f"{len(sin_revisar)} resultado(s) pendientes de revisión humana."
        )
    return salida


# ---------------------------------------------------------------------------
# Plano
# ---------------------------------------------------------------------------


def _dimensiones_png(contenido: bytes) -> tuple[int, int] | None:
    if len(contenido) < 24 or contenido[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    if contenido[12:16] != b"IHDR":
        return None
    ancho, alto = struct.unpack(">II", contenido[16:24])
    return (ancho, alto) if ancho and alto else None


def _dimensiones_jpeg(contenido: bytes) -> tuple[int, int] | None:
    total = len(contenido)
    indice = 2
    while indice + 9 < total:
        if contenido[indice] != 0xFF:
            indice += 1
            continue
        marcador = contenido[indice + 1]
        if marcador in (0xD8, 0xD9) or 0xD0 <= marcador <= 0xD7:
            indice += 2
            continue
        longitud = struct.unpack(">H", contenido[indice + 2 : indice + 4])[0]
        if longitud < 2:
            return None
        if 0xC0 <= marcador <= 0xCF and marcador not in (0xC4, 0xC8, 0xCC):
            alto, ancho = struct.unpack(">HH", contenido[indice + 5 : indice + 9])
            return (ancho, alto) if ancho and alto else None
        indice += 2 + longitud
    return None


def _dimensiones_webp(contenido: bytes) -> tuple[int, int] | None:
    if len(contenido) < 30 or contenido[:4] != b"RIFF" or contenido[8:12] != b"WEBP":
        return None
    formato = contenido[12:16]
    if formato == b"VP8X":
        ancho = 1 + int.from_bytes(contenido[24:27], "little")
        alto = 1 + int.from_bytes(contenido[27:30], "little")
        return (ancho, alto) if ancho and alto else None
    if formato == b"VP8 ":
        if contenido[23:26] != b"\x9d\x01\x2a":
            return None
        ancho = struct.unpack("<H", contenido[26:28])[0] & 0x3FFF
        alto = struct.unpack("<H", contenido[28:30])[0] & 0x3FFF
        return (ancho, alto) if ancho and alto else None
    if formato == b"VP8L":
        bits = int.from_bytes(contenido[21:25], "little")
        return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
    return None


def dimensiones_imagen(contenido: bytes, tipo: str) -> tuple[int, int] | None:
    """Dimensiones reales del raster, sin depender de Pillow."""
    if tipo == "image/png":
        return _dimensiones_png(contenido)
    if tipo == "image/jpeg":
        return _dimensiones_jpeg(contenido)
    if tipo == "image/webp":
        return _dimensiones_webp(contenido)
    return None


def _nota_por_tipo(tipo: str, original: str | None) -> str:
    nombre = f' «{original}»' if original else ""
    if tipo == "application/pdf":
        return (
            f"Plano en PDF{nombre}: se adjunta solo la referencia, sin incrustar "
            "(el servidor no convierte PDF a imagen)."
        )
    if tipo == "application/dxf":
        return (
            f"Plano DXF{nombre}: se adjunta solo la referencia, sin incrustar "
            "(el servidor no convierte DXF a imagen)."
        )
    return (
        f"Plano {tipo}{nombre}: se adjunta solo la referencia, sin incrustar."
    )


def preparar_plano(
    archivo: str | None, tipo: str | None, original: str | None = None
) -> PlanoDocumento | None:
    """Lee el plano de ``PLANOS_DIR`` y lo deja listo para la plantilla.

    Un fichero ausente o ilegible no rompe el dossier: se degrada a una nota.
    """
    if not archivo or not tipo:
        return None
    if tipo not in TIPOS_RASTER:
        return PlanoDocumento(
            tipo=tipo, original=original, nota=_nota_por_tipo(tipo, original)
        )

    raiz = mesa.directorio_planos().resolve()
    destino = (raiz / archivo).resolve()
    if destino.parent != raiz or not destino.is_file():
        return PlanoDocumento(
            tipo=tipo, original=original, nota=NOTA_SIN_FICHERO
        )
    contenido = destino.read_bytes()
    if len(contenido) > MAX_PLANO_BYTES:
        return PlanoDocumento(
            tipo=tipo, original=original, nota=NOTA_DEMASIADO_GRANDE
        )
    dimensiones = dimensiones_imagen(contenido, tipo)
    data_uri = f"data:{tipo};base64," + base64.b64encode(contenido).decode("ascii")
    if dimensiones is None:
        return PlanoDocumento(
            tipo=tipo,
            original=original,
            imagen_data_uri=data_uri,
            nota=NOTA_SIN_DIMENSIONES,
        )
    return PlanoDocumento(
        tipo=tipo,
        original=original,
        imagen_data_uri=data_uri,
        ancho=dimensiones[0],
        alto=dimensiones[1],
    )


def _svg_overlay(
    items: list[Any], ancho: int, alto: int, escala: float | None, sistema: str
) -> str:
    trazo = max(1.0, min(ancho, alto) / 200.0)
    radio = max(2.0, trazo * 2)
    fuente = max(8.0, trazo * 6)
    partes = [
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}">'
    ]
    for item in items:
        tipo = _campo(item, "tipo", "")
        if tipo in ("ifc", "bc3"):
            continue
        puntos = _puntos_de(item)
        if not puntos:
            continue
        coordenadas: list[str] = []
        validos = True
        for punto in puntos:
            x = _coordenada(punto, "x")
            y = _coordenada(punto, "y")
            if x is None or y is None:
                validos = False
                break
            coordenadas.append(f"{x:g},{y:g}")
        if not validos:
            continue
        cadena = " ".join(coordenadas)
        if tipo == "area" and len(puntos) >= 3:
            partes.append(
                f'<polygon points="{cadena}" fill="#f59e0b" fill-opacity="0.15" '
                f'stroke="#b45309" stroke-width="{trazo:.2f}"/>'
            )
        elif tipo == "longitud" and len(puntos) >= 2:
            partes.append(
                f'<polyline points="{cadena}" fill="none" '
                f'stroke="#b45309" stroke-width="{trazo:.2f}"/>'
            )
        elif tipo == "recuento":
            x = _coordenada(puntos[0], "x")
            y = _coordenada(puntos[0], "y")
            partes.append(
                f'<circle cx="{x:g}" cy="{y:g}" r="{radio:.2f}" fill="#b45309"/>'
            )
        etiqueta = str(_campo(item, "etiqueta", "") or "")
        if etiqueta:
            x = _coordenada(puntos[0], "x")
            y = _coordenada(puntos[0], "y")
            partes.append(
                f'<text x="{x:g}" y="{y - radio * 2:.2f}" '
                f'font-size="{fuente:.2f}" fill="#7c2d12">'
                f"{xml_escape(etiqueta, ESCAPES_XML)}</text>"
            )
    partes.append("</svg>")
    return "".join(partes)


def _plano_contexto(
    plano: PlanoDocumento | None, items: list[Any], escala: float | None, sistema: str
) -> dict[str, Any] | None:
    if plano is None:
        return None
    overlay = None
    if plano.imagen_data_uri and plano.ancho and plano.alto:
        svg = _svg_overlay(items, plano.ancho, plano.alto, escala, sistema)
        overlay = "data:image/svg+xml;base64," + base64.b64encode(
            svg.encode("utf-8")
        ).decode("ascii")
    nota = plano.nota
    if not nota and not plano.imagen_data_uri:
        nota = _nota_por_tipo(plano.tipo, plano.original)
    return {
        "imagen": plano.imagen_data_uri,
        "overlay": overlay,
        "nota": nota,
        "original": plano.original,
    }


# ---------------------------------------------------------------------------
# Documentos
# ---------------------------------------------------------------------------


def construir_dossier_html(
    proyecto: Any,
    plano: PlanoDocumento | None = None,
    ahora: datetime | None = None,
    evidencias: list[dict[str, Any]] | None = None,
) -> str:
    """HTML completo del dossier; mismos datos para PDF e impresión.

    ``evidencias`` es aditivo (EX-19): solo las evidencias ``dossier=true`` del
    expediente enlazado a la obra, ya saneadas y con su revisión efectiva. Sin
    lista, la sección no aparece y el contrato anterior queda intacto.
    """
    items = list(_campo(proyecto, "items", []) or [])
    if len(items) > MAX_ITEMS:
        raise ErrorApi(
            413,
            "PDF_DEMASIADO_GRANDE",
            f"el proyecto trae más de {MAX_ITEMS} mediciones",
        )
    escala = _campo(proyecto, "escala", None)
    sistema = str(_campo(proyecto, "sistema", "m") or "m")
    filas = [_fila_medicion(item, escala, sistema) for item in items]
    comprobaciones = [
        _fila_comprobacion(c)
        for c in (_campo(proyecto, "comprobaciones", []) or [])
    ]
    momento = ahora or datetime.now(UTC).astimezone()
    nombre = str(_campo(proyecto, "nombre", "") or "")
    contexto = {
        "nombre": nombre,
        "fecha": momento.strftime("%d/%m/%Y"),
        "hora": momento.strftime("%H:%M"),
        "fecha_iso": momento.strftime("%Y-%m-%d"),
        "escala_texto": "calibrada" if escala else "SIN CALIBRAR",
        "zona_texto": str(_campo(proyecto, "zona", "") or "").strip() or "sin definir",
        "num_mediciones": len(items),
        "filas": filas,
        "total_texto": _total_texto(filas),
        "comprobaciones": comprobaciones,
        "evidencias": evidencias or [],
        "pendientes": pendientes(proyecto),
        "plano": _plano_contexto(plano, items, escala, sistema),
    }
    return _entorno().get_template("dossier.html.j2").render(**contexto)


def _fecha_boletin(valor: Any) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor.strip())
    except ValueError:
        return None


def construir_boletin_html(
    datos: BoletinDatos, ahora: datetime | None = None
) -> str:
    """Boletín de dirección (contrato reutilizable; la organización es EX-20)."""
    fecha = _fecha_boletin(datos.fecha)
    if fecha is None:
        raise ErrorApi(422, "PDF_INVALIDO", "fecha inválida (usa AAAA-MM-DD)")
    texto = datos.texto or ""
    if not texto.strip():
        raise ErrorApi(422, "PDF_INVALIDO", "el boletín necesita texto")
    if len(texto) > MAX_TEXTO_BOLETIN:
        raise ErrorApi(
            413,
            "PDF_DEMASIADO_GRANDE",
            f"el texto supera el límite de {MAX_TEXTO_BOLETIN} caracteres",
        )
    parrafos = [
        parrafo.strip()
        for parrafo in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if parrafo.strip()
    ]
    momento = ahora or datetime.now(UTC).astimezone()
    contexto = {
        "fecha": fecha.strftime("%d/%m/%Y"),
        "motor": datos.motor or None,
        "parrafos": parrafos,
        "generado": momento.strftime("%d/%m/%Y %H:%M"),
    }
    return _entorno().get_template("boletin.html.j2").render(**contexto)


def nombre_pdf(
    documento: str, titulo: str, nombre_cliente: str | None = None
) -> str:
    """Nombre de descarga generado y saneado en servidor (sin traversal)."""
    base = mesa._nombre_seguro(nombre_cliente, "") if nombre_cliente else ""
    if not base:
        base = mesa._nombre_seguro(titulo, "documento")
    prefijo = "Dossier" if documento == "dossier" else "Boletin"
    return f"{prefijo} {base}"[:LONGITUD_NOMBRE].strip(" .") + ".pdf"


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------


def _fetcher_sin_red(url: Any, *_args: Any, **_kwargs: Any) -> Any:
    """Rechaza cualquier recurso externo: el dossier no admite URLs."""
    raise ValueError(f"recurso remoto prohibido en el dossier: {url}")


def _importar_weasyprint() -> Any:
    try:
        import weasyprint
    except Exception as exc:  # ImportError u OSError por librerías de sistema
        raise PdfNoConfigurado(
            "weasyprint no está disponible en el servidor"
        ) from exc
    return weasyprint


def generar_pdf(html: str, url_fetcher: Any = None) -> bytes:
    """Render síncrono en hilo con tope de tiempo; vive en memoria."""
    weasyprint = _importar_weasyprint()
    fetcher = url_fetcher or _fetcher_sin_red
    resultado: dict[str, bytes] = {}
    fallos: list[BaseException] = []

    def _render() -> None:
        try:
            documento = weasyprint.HTML(string=html)
            resultado["pdf"] = documento.write_pdf(url_fetcher=fetcher)
        except BaseException as exc:  # noqa: BLE001 - se re-emite como 503
            fallos.append(exc)

    hilo = threading.Thread(target=_render, name="pdf-render", daemon=True)
    hilo.start()
    hilo.join(PDF_TIMEOUT_SEGUNDOS)
    if hilo.is_alive():
        raise PdfNoDisponible(
            f"el render superó el máximo de {PDF_TIMEOUT_SEGUNDOS:.0f} s"
        )
    if fallos:
        raise PdfNoDisponible(f"el render falló: {type(fallos[0]).__name__}")
    pdf = resultado.get("pdf") or b""
    if not pdf.startswith(b"%PDF-"):
        raise PdfNoDisponible("el render no devolvió un PDF")
    if len(pdf) > MAX_PDF_BYTES:
        raise ErrorApi(
            413,
            "PDF_DEMASIADO_GRANDE",
            f"el PDF supera el límite de {MAX_PDF_BYTES // (1024 * 1024)} MB",
        )
    return pdf
