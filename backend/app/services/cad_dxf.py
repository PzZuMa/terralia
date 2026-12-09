"""Parser puro de DXF con ezdxf y persistencia de la geometría (EX-11).

El comportamiento se re-deriva de la utilidad CAD de la fuente: geometría por
capa (líneas, polilíneas, arcos/círculos/elipses/splines aplanados), textos,
recintos (polilíneas cerradas con área y perímetro), longitudes abiertas por
capa, bloques INSERT por capa y nombre con su punto de inserción, cotas
explotadas y unidades ``$INSUNITS``.

Límites de contrato: ``MAX_SEGMENTOS=400_000`` y
``MAX_PROFUNDIDAD_BLOQUE=4``. Los bloques de sistema (``*``) y los anónimos
(``_``) no cuentan como bloques; lo que dentro de un bloque está en la capa
«0» hereda la capa del INSERT o de la cota que lo contiene.

El resultado se guarda en ``cad_dxf`` y el GET no vuelve a parsear el DXF: el
binario es inmutable y su sha256 no cambia al corregir unidades.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf import bbox, recover
from ezdxf import path as ezpath
from ezdxf.colors import aci2rgb
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.cad_ex11 import CadDxf
from app.models.mesa_ex10 import Plano

MAX_SEGMENTOS = 400_000
MAX_PROFUNDIDAD_BLOQUE = 4
MAX_TEXTOS = 20_000
MAX_AVISOS = 20
MAX_PUNTOS_BLOQUE = 2_000
LONGITUD_TEXTO = 200

UNIDADES = ("mm", "cm", "m", "in", "ft")
FACTORES = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254, "ft": 0.3048}

# $INSUNITS → (nombre, metros por unidad). 0 = sin unidades.
INSUNITS = {
    1: ("in", 0.0254),
    2: ("ft", 0.3048),
    4: ("mm", 0.001),
    5: ("cm", 0.01),
    6: ("m", 1.0),
    8: ("µin", 2.54e-8),
    9: ("mil", 2.54e-5),
    10: ("yd", 0.9144),
    14: ("dm", 0.1),
}

ACI_BASICOS = {
    1: "#d62828",
    2: "#c9a227",
    3: "#2a9d3c",
    4: "#1b98a8",
    5: "#2448c2",
    6: "#a12aa8",
    7: "#222222",
    8: "#6b6b6b",
    9: "#9a9a9a",
}

ARCHIVO_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.dxf$",
    re.IGNORECASE,
)
AVISO_SIN_UNIDADES = (
    "El DXF no declara unidades ($INSUNITS): indica mm/cm/m al importar o "
    "calibra la escala con una cota."
)


class ErrorDxf(ValueError):
    """Error de contrato del parser; el router lo traduce a ``ErrorApi``."""

    def __init__(self, codigo: str, detalle: str | None = None, estado: int = 422):
        super().__init__(codigo)
        self.codigo = codigo
        self.detalle = detalle
        self.estado = estado


# ---------------------------------------------------------------------------
# Detección de firma
# ---------------------------------------------------------------------------


def es_dxf(contenido: bytes) -> bool:
    cabecera = contenido[:64].decode("latin-1")
    return bool(
        re.match(r"^AutoCAD Binary DXF", cabecera)
        or re.match(r"^\s*0\s*\r?\n\s*SECTION", cabecera)
        or re.match(r"^\s*999\s*\r?\n", cabecera)
    )


def es_dwg(contenido: bytes) -> bool:
    return bool(re.match(r"^AC10\d\d", contenido[:6].decode("latin-1")))


def _r4(valor: Any) -> float:
    return round(float(valor), 4)


def _area_shoelace(puntos: list[tuple[float, float]]) -> float:
    total = 0.0
    for indice, (x0, y0) in enumerate(puntos):
        x1, y1 = puntos[(indice + 1) % len(puntos)]
        total += x0 * y1 - x1 * y0
    return abs(total) / 2.0


def _longitud(puntos: list[tuple[float, float]], cerrada: bool = False) -> float:
    total = sum(
        math.dist(puntos[indice], puntos[indice + 1])
        for indice in range(len(puntos) - 1)
    )
    if cerrada and len(puntos) > 2:
        total += math.dist(puntos[-1], puntos[0])
    return total


def _dentro(punto: tuple[float, float], poligono: list[list[float]]) -> bool:
    x, y = punto
    dentro = False
    j = len(poligono) - 1
    for i, (xi, yi) in enumerate(poligono):
        xj, yj = poligono[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-300) + xi:
            dentro = not dentro
        j = i
    return dentro


def _color_hex(aci: Any, rgb: tuple[int, int, int] | None = None) -> str:
    if rgb:
        r, g, b = rgb
        if r + g + b > 690:
            return "#222222"
        return f"#{r:02x}{g:02x}{b:02x}"
    try:
        aci = int(aci)
    except (TypeError, ValueError):
        return "#222222"
    if aci in ACI_BASICOS:
        return ACI_BASICOS[aci]
    try:
        r, g, b = aci2rgb(aci)
        if r + g + b > 690:
            return "#222222"
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:  # noqa: BLE001
        return "#222222"


class _Lector:
    def __init__(self, doc: Any, distancia: float) -> None:
        self.doc = doc
        self.distancia = distancia
        self.capas: dict[str, int] = {}
        self.info_capas: list[dict[str, Any]] = []
        self.geometria: list[dict[str, Any]] = []
        self.textos: list[dict[str, Any]] = []
        self.recintos: list[dict[str, Any]] = []
        self.bloques: dict[tuple[int, str], list[list[float]]] = {}
        self.segmentos = 0
        self.avisos: list[str] = []
        self.cotas = 0

    def capa(self, entidad: Any) -> int:
        nombre = entidad.dxf.get("layer", "0") or "0"
        if nombre not in self.capas:
            self.capas[nombre] = len(self.info_capas)
            color = "#222222"
            try:
                capa = self.doc.layers.get(nombre)
                rgb = capa.rgb if capa.has_dxf_attrib("true_color") else None
                color = _color_hex(abs(capa.color), rgb)
            except Exception:  # noqa: BLE001
                pass
            self.info_capas.append({"nombre": nombre, "color": color})
        return self.capas[nombre]

    def anadir(
        self,
        capa: int,
        puntos: list[tuple[float, float]],
        cerrada: bool,
        origen: str | None = None,
    ) -> None:
        if len(puntos) < 2:
            return
        self.segmentos += len(puntos)
        if self.segmentos > MAX_SEGMENTOS:
            raise OverflowError("DEMASIADA_GEOMETRIA")
        plano: list[float] = []
        for x, y in puntos:
            plano += [_r4(x), _r4(y)]
        self.geometria.append({"c": capa, "p": plano, "z": 1 if cerrada else 0})
        if cerrada and len(puntos) >= 3 and origen == "polilinea":
            area = _area_shoelace(puntos)
            if area > 0:
                self.recintos.append(
                    {
                        "capa": capa,
                        "puntos": [[_r4(x), _r4(y)] for x, y in puntos],
                        "area": area,
                        "perimetro": _longitud(puntos, True),
                    }
                )

    def ruta(self, entidad: Any, capa: int, origen: str | None = None) -> None:
        try:
            camino = ezpath.make_path(entidad)
        except Exception:  # noqa: BLE001
            return
        for sub in camino.sub_paths():
            puntos = [(v.x, v.y) for v in sub.flattening(self.distancia)]
            if len(puntos) < 2:
                continue
            cerrada = sub.is_closed or (
                len(puntos) > 2 and math.dist(puntos[0], puntos[-1]) < 1e-9
            )
            if cerrada and math.dist(puntos[0], puntos[-1]) < 1e-9:
                puntos = puntos[:-1]
            self.anadir(capa, puntos, cerrada, origen)

    def entidad(self, entidad: Any, profundidad: int = 0, en_cota: bool = False) -> None:
        tipo = entidad.dxftype()
        capa = self.capa(entidad)
        if tipo == "LINE":
            inicio, fin = entidad.dxf.start, entidad.dxf.end
            self.anadir(capa, [(inicio.x, inicio.y), (fin.x, fin.y)], False)
        elif tipo in ("LWPOLYLINE", "POLYLINE"):
            if tipo == "POLYLINE" and (
                entidad.is_poly_face_mesh or entidad.is_polygon_mesh
            ):
                return
            cerrada = bool(
                entidad.closed if tipo == "LWPOLYLINE" else entidad.is_closed
            )
            if tipo == "LWPOLYLINE" and not any(
                b for *_, b in entidad.get_points("xyb")
            ):
                puntos = [(x, y) for x, y, *_ in entidad.get_points("xy")]
                if cerrada and len(puntos) > 2 and math.dist(puntos[0], puntos[-1]) < 1e-9:
                    puntos = puntos[:-1]
                if (
                    not cerrada
                    and len(puntos) > 3
                    and math.dist(puntos[0], puntos[-1]) < 1e-9
                ):
                    puntos, cerrada = puntos[:-1], True
                self.anadir(capa, puntos, cerrada, "polilinea")
            else:
                self.ruta(entidad, capa, "polilinea")
        elif tipo in ("ARC", "CIRCLE", "ELLIPSE", "SPLINE"):
            self.ruta(
                entidad,
                capa,
                "polilinea" if tipo in ("CIRCLE", "ELLIPSE") else None,
            )
        elif tipo in ("TEXT", "MTEXT", "ATTRIB"):
            try:
                texto = (
                    entidad.plain_text() if tipo == "MTEXT" else entidad.dxf.text
                )
                ins = entidad.dxf.insert
                alto = (
                    entidad.dxf.get(
                        "char_height" if tipo == "MTEXT" else "height", 1.0
                    )
                    or 1.0
                )
                rotacion = entidad.dxf.get("rotation", 0.0) or 0.0
                if texto and texto.strip():
                    self.textos.append(
                        {
                            "c": capa,
                            "x": _r4(ins.x),
                            "y": _r4(ins.y),
                            "h": _r4(alto),
                            "r": _r4(rotacion),
                            "s": texto.strip()[:LONGITUD_TEXTO],
                        }
                    )
            except Exception:  # noqa: BLE001
                pass
        elif tipo == "DIMENSION":
            self.cotas += 1
            self.explotar(entidad, profundidad, en_cota=True)
        elif tipo == "INSERT":
            nombre = entidad.dxf.name
            ins = entidad.dxf.insert
            if not en_cota and not nombre.startswith(("*", "_")):
                self.bloques.setdefault((capa, nombre), []).append(
                    [_r4(ins.x), _r4(ins.y)]
                )
            for atributo in getattr(entidad, "attribs", []):
                self.entidad(atributo, profundidad, en_cota)
            if profundidad < MAX_PROFUNDIDAD_BLOQUE:
                self.explotar(entidad, profundidad, en_cota)

    def explotar(self, entidad: Any, profundidad: int, en_cota: bool = False) -> None:
        capa_padre = entidad.dxf.get("layer", "0") or "0"
        try:
            for virtual in entidad.virtual_entities():
                if (virtual.dxf.get("layer", "0") or "0") == "0":
                    virtual.dxf.layer = capa_padre
                self.entidad(virtual, profundidad + 1, en_cota)
        except Exception as exc:  # noqa: BLE001
            self.avisos.append(
                f"no se pudo explotar {entidad.dxftype()}: {exc}"
            )


def parsear_dxf(contenido: bytes, unidades: str | None = None) -> dict[str, Any]:
    """Convierte un DXF en el documento JSON del contrato.

    ``unidades`` fuerza mm/cm/m/in/ft y manda sobre ``$INSUNITS``. Lanza
    ``ErrorDxf`` con el código que el router traduce (415/422).
    """
    if not contenido:
        raise ErrorDxf("FICHERO_VACIO", estado=400)
    if es_dwg(contenido):
        raise ErrorDxf(
            "DWG_NO_SOPORTADO",
            "Este servidor no tiene conversor DWG. Exporta a DXF desde tu CAD "
            "(Guardar como → DXF).",
            estado=415,
        )
    if not es_dxf(contenido):
        raise ErrorDxf("NO_ES_DXF", "El fichero no parece DXF ni DWG.", estado=415)

    forzada = unidades if unidades in FACTORES else None
    try:
        with tempfile.NamedTemporaryFile(suffix=".dxf", delete=False) as temporal:
            temporal.write(contenido)
            ruta = temporal.name
        try:
            doc, auditor = recover.readfile(ruta)
        finally:
            Path(ruta).unlink(missing_ok=True)
    except (OSError, ezdxf.DXFStructureError) as exc:
        raise ErrorDxf("DXF_ILEGIBLE", str(exc)[:300]) from None
    except Exception as exc:  # noqa: BLE001
        raise ErrorDxf("DXF_ILEGIBLE", str(exc)[:300]) from None

    msp = doc.modelspace()
    try:
        caja = bbox.extents(msp, fast=True)
        diagonal = (
            math.dist(
                (caja.extmin.x, caja.extmin.y), (caja.extmax.x, caja.extmax.y)
            )
            if caja.has_data
            else 1000.0
        )
    except Exception:  # noqa: BLE001
        diagonal = 1000.0

    lector = _Lector(doc, max(diagonal / 4000.0, 1e-6))
    try:
        for entidad in msp:
            lector.entidad(entidad)
    except OverflowError:
        raise ErrorDxf(
            "DXF_DEMASIADO_GRANDE",
            f"más de {MAX_SEGMENTOS} vértices",
        ) from None
    except ErrorDxf:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ErrorDxf("DXF_ILEGIBLE", str(exc)[:300]) from None

    xs: list[float] = []
    ys: list[float] = []
    for trazo in lector.geometria:
        xs += trazo["p"][0::2]
        ys += trazo["p"][1::2]
    for texto in lector.textos:
        xs.append(texto["x"])
        ys.append(texto["y"])
    if not xs:
        raise ErrorDxf(
            "DXF_VACIO", "el espacio modelo no tiene geometría 2D"
        )

    insunits = int(doc.header.get("$INSUNITS", 0) or 0)
    if forzada:
        nombre_u, metros_por_unidad, origen_u = (
            forzada,
            FACTORES[forzada],
            "indicada",
        )
    elif insunits in INSUNITS:
        nombre_u, metros_por_unidad = INSUNITS[insunits]
        origen_u = "$INSUNITS"
    else:
        nombre_u, metros_por_unidad, origen_u = None, None, "desconocida"
        lector.avisos.append(AVISO_SIN_UNIDADES)

    for indice, recinto in enumerate(lector.recintos):
        dentro = [
            texto
            for texto in lector.textos
            if _dentro((texto["x"], texto["y"]), recinto["puntos"])
        ]
        dentro.sort(key=lambda texto: -texto["h"])
        recinto["id"] = f"r{indice}"
        recinto["etiqueta"] = dentro[0]["s"][:60] if dentro else None
        recinto["areaM2"] = (
            _r4(recinto["area"] * metros_por_unidad * metros_por_unidad)
            if metros_por_unidad
            else None
        )
        recinto["perimetroM"] = (
            _r4(recinto["perimetro"] * metros_por_unidad)
            if metros_por_unidad
            else None
        )
        recinto["area"] = _r4(recinto["area"])
        recinto["perimetro"] = _r4(recinto["perimetro"])

    capas: list[dict[str, Any]] = []
    for indice, info in enumerate(lector.info_capas):
        abiertas = [
            trazo
            for trazo in lector.geometria
            if trazo["c"] == indice and not trazo["z"]
        ]
        longitud = sum(
            _longitud(
                list(zip(trazo["p"][0::2], trazo["p"][1::2], strict=False))
            )
            for trazo in abiertas
        )
        recintos_capa = [
            recinto for recinto in lector.recintos if recinto["capa"] == indice
        ]
        capas.append(
            {
                **info,
                "entidades": sum(
                    1 for trazo in lector.geometria if trazo["c"] == indice
                ),
                "recintos": len(recintos_capa),
                "areaRecintos": _r4(
                    sum(recinto["area"] for recinto in recintos_capa)
                ),
                "longitudAbierta": _r4(longitud),
                "longitudAbiertaM": (
                    _r4(longitud * metros_por_unidad)
                    if metros_por_unidad
                    else None
                ),
                "textos": sum(
                    1 for texto in lector.textos if texto["c"] == indice
                ),
            }
        )

    bloques = [
        {
            "capa": capa,
            "nombre": nombre,
            "n": len(puntos),
            "puntos": puntos[:MAX_PUNTOS_BLOQUE],
        }
        for (capa, nombre), puntos in sorted(
            lector.bloques.items(), key=lambda elemento: -len(elemento[1])
        )
    ]

    return {
        "ok": True,
        "version": 1,
        "unidades": {
            "insunits": insunits,
            "nombre": nombre_u,
            "metrosPorUnidad": metros_por_unidad,
            "origen": origen_u,
        },
        "extents": {
            "minX": min(xs),
            "minY": min(ys),
            "maxX": max(xs),
            "maxY": max(ys),
        },
        "capas": capas,
        "geometria": lector.geometria,
        "textos": lector.textos[:MAX_TEXTOS],
        "recintos": lector.recintos,
        "bloques": bloques,
        "resumen": {
            "capas": len(capas),
            "trazos": len(lector.geometria),
            "vertices": lector.segmentos,
            "textos": len(lector.textos),
            "recintos": len(lector.recintos),
            "bloques": sum(bloque["n"] for bloque in bloques),
            "cotas": lector.cotas,
            "auditoria": len(auditor.errors) if auditor else 0,
        },
        "avisos": lector.avisos[:MAX_AVISOS],
        "motor": f"ezdxf {ezdxf.__version__}",
    }


# ---------------------------------------------------------------------------
# Persistencia
# ---------------------------------------------------------------------------


def directorio_planos() -> Path:
    return Path(os.environ.get("PLANOS_DIR") or settings.PLANOS_DIR)


def _documento(cad: CadDxf) -> dict[str, Any]:
    documento = dict(cad.geometria)
    documento.update(
        {
            "ok": True,
            "unidades": cad.unidades,
            "resumen": cad.resumen,
            "avisos": cad.avisos or [],
        }
    )
    return documento


def _recortar_original(original: Any) -> str | None:
    if original is None:
        return None
    texto = str(original).strip()
    return texto[:160] if texto else None


def guardar_dxf(
    db: Session,
    asiento_id: uuid.UUID,
    contenido: bytes,
    original: str | None,
    unidades: str | None,
) -> tuple[Plano, dict[str, Any]]:
    """Valida, parsea y registra el DXF; el binario va a ``PLANOS_DIR``."""
    documento = parsear_dxf(contenido, unidades)
    archivo = f"{uuid.uuid4()}.dxf"
    raiz = directorio_planos()
    raiz.mkdir(parents=True, exist_ok=True)
    destino = raiz / archivo
    try:
        destino.write_bytes(contenido)
        plano = Plano(
            id=uuid.uuid4(),
            asiento_id=asiento_id,
            archivo=archivo,
            tipo="application/dxf",
            original=_recortar_original(original),
            bytes=len(contenido),
            sha256=hashlib.sha256(contenido).hexdigest(),
        )
        db.add(plano)
        db.flush()
        cad = CadDxf(
            plano_id=plano.id,
            asiento_id=asiento_id,
            unidades=documento["unidades"],
            geometria={
                clave: documento[clave]
                for clave in (
                    "version",
                    "extents",
                    "capas",
                    "geometria",
                    "textos",
                    "recintos",
                    "bloques",
                    "motor",
                )
            },
            resumen=documento["resumen"],
            avisos=documento["avisos"],
            unidades_indicadas=unidades if unidades in FACTORES else None,
        )
        db.add(cad)
        db.commit()
        db.refresh(plano)
    except Exception:
        db.rollback()
        destino.unlink(missing_ok=True)
        raise
    return plano, documento


def obtener_dxf(db: Session, archivo: str) -> tuple[Plano, CadDxf, dict[str, Any]]:
    if not ARCHIVO_RE.fullmatch(str(archivo or "")):
        raise ErrorApi(404, "DXF_NO_EXISTE")
    plano = db.scalar(select(Plano).where(Plano.archivo == archivo))
    if plano is None or plano.tipo != "application/dxf":
        raise ErrorApi(404, "DXF_NO_EXISTE")
    cad = db.get(CadDxf, plano.id)
    if cad is None:
        raise ErrorApi(404, "DXF_NO_EXISTE")
    return plano, cad, _documento(cad)


def reprocesar_unidades(
    db: Session, archivo: str, unidades: str
) -> dict[str, Any]:
    if unidades not in FACTORES:
        raise ErrorApi(400, "UNIDADES_INVALIDAS")
    plano, cad, _ = obtener_dxf(db, archivo)
    ruta = directorio_planos() / plano.archivo
    if not ruta.is_file():
        raise ErrorApi(404, "DXF_NO_EXISTE")
    documento = parsear_dxf(ruta.read_bytes(), unidades)
    cad.unidades = documento["unidades"]
    cad.geometria = {
        clave: documento[clave]
        for clave in (
            "version",
            "extents",
            "capas",
            "geometria",
            "textos",
            "recintos",
            "bloques",
            "motor",
        )
    }
    cad.resumen = documento["resumen"]
    cad.avisos = documento["avisos"]
    cad.unidades_indicadas = unidades
    cad.actualizado_en = utcnow()
    db.commit()
    db.refresh(cad)
    return documento


def estado_dxf() -> dict[str, Any]:
    try:
        version = ezdxf.__version__
        return {
            "ok": True,
            "ezdxf": version,
            "error": None,
            "dwg": False,
        }
    except Exception:  # noqa: BLE001
        return {
            "ok": False,
            "ezdxf": None,
            "error": "EZDXF_NO_INSTALADO",
            "dwg": False,
        }


def documento_json(documento: dict[str, Any]) -> str:
    return json.dumps(documento, ensure_ascii=False, separators=(",", ":"))
