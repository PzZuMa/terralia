"""Exportación global en ZIP con descarga única (EX-14).

Decisiones:

* **Contenido**: CSV de las colecciones de negocio y ``datos-completos.json``
  con la misma lista (``EXPORTABLES``), BC3 por proyecto con partidas, un DOCX
  OOXML mínimo por expediente (máximo 50) y ningún binario. ``estudio_datos``
  solo viaja para ``estudio``/``gestor``: el socio nunca recibe los datos del
  estudio (EX-09).
* **Descarga única**: caché en memoria con ``threading.Lock``, TTL y tope de
  entradas. Asume ``UVICORN_WORKERS=1`` (documentado en README-OPS); no se
  añade tabla ni volumen. La primera descarga consume la entrada; la segunda
  responde 404 ``EXPORTACION_NO_EXISTE`` y una entrada caducada,
  ``EXPORTACION_CADUCADA``.
* **Límites**: 50 MB de ZIP (413 ``EXPORTACION_DEMASIADO_GRANDE``) y 50 DOCX.
* **Nombres**: los genera el servidor (tabla, id de proyecto, referencia de
  expediente saneada); nunca se usa una ruta del cliente.
"""

from __future__ import annotations

import io
import json
import threading
import time
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.economia_ex13 import Economia, PoliticaPrecio, PropuestaHonorarios
from app.models.estudio_ex09 import EstudioDatos
from app.models.mesa_ex10 import Medicion, Plano, Proyecto
from app.models.oficina import Cliente, Encargo, Expediente
from app.models.oficina_ex05 import Acta, Certificacion, Licencia, Orden
from app.models.oficina_ex06 import Apunte, BacklogItem, Leccion, Peritacion, Tarea
from app.models.oficina_ex07 import DiarioObra, Hora
from app.services import bc3, mesa

MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_DOCX = 50
TTL_SEGUNDOS = 600.0
MAX_ENTRADAS = 32
ROLES_CON_ESTUDIO = frozenset({"estudio", "gestor"})

# Lista fija y cerrada de tablas de negocio exportables. Quedan fuera, por
# decisión documentada: users, auditoria_eventos, asientos, modulos_contrato,
# calendario, códigos/accesos de formularios, panel_precio (derivado),
# diario_adjuntos y las tablas técnicas de BCF/CAD/FreeCAD.
EXPORTABLES = (
    "clientes",
    "expedientes",
    "encargos",
    "tareas",
    "actas",
    "ordenes",
    "certificaciones",
    "licencias",
    "honorarios",
    "peritaciones",
    "lecciones",
    "apuntes",
    "backlog",
    "horas",
    "diario_obra",
    "economia",
    "politica_precio",
    "proyectos",
    "mediciones",
    "planos",
)
EXPORTABLES_ESTUDIO = ("estudio_datos",)

EXPORTABLES_MODELOS = {
    "clientes": Cliente,
    "expedientes": Expediente,
    "encargos": Encargo,
    "tareas": Tarea,
    "actas": Acta,
    "ordenes": Orden,
    "certificaciones": Certificacion,
    "licencias": Licencia,
    "honorarios": PropuestaHonorarios,
    "peritaciones": Peritacion,
    "lecciones": Leccion,
    "apuntes": Apunte,
    "backlog": BacklogItem,
    "horas": Hora,
    "diario_obra": DiarioObra,
    "economia": Economia,
    "politica_precio": PoliticaPrecio,
    "proyectos": Proyecto,
    "mediciones": Medicion,
    "planos": Plano,
    "estudio_datos": EstudioDatos,
}

CAPITULO_DE = {
    "longitud": "Longitudes",
    "area": "Superficies",
    "recuento": "Unidades",
}


# ---------------------------------------------------------------------------
# Caché de descarga única (un trabajador)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Exportacion:
    contenido: bytes
    asiento_id: uuid.UUID
    expira_en: float


_LOCK = threading.Lock()
_EXPORTACIONES: dict[str, _Exportacion] = {}


def _purgar(ahora: float) -> None:
    for clave in [clave for clave, entrada in _EXPORTACIONES.items() if entrada.expira_en <= ahora]:
        _EXPORTACIONES.pop(clave, None)


def guardar(asiento_id: uuid.UUID, contenido: bytes) -> str:
    if len(contenido) > MAX_ZIP_BYTES:
        raise ErrorApi(
            413,
            "EXPORTACION_DEMASIADO_GRANDE",
            f"el ZIP supera el límite de {MAX_ZIP_BYTES // (1024 * 1024)} MB",
        )
    ahora = time.monotonic()
    with _LOCK:
        _purgar(ahora)
        if len(_EXPORTACIONES) >= MAX_ENTRADAS:
            mas_vieja = min(
                _EXPORTACIONES,
                key=lambda clave: _EXPORTACIONES[clave].expira_en,
            )
            _EXPORTACIONES.pop(mas_vieja, None)
        identificador = str(uuid.uuid4())
        _EXPORTACIONES[identificador] = _Exportacion(
            contenido=contenido,
            asiento_id=asiento_id,
            expira_en=ahora + TTL_SEGUNDOS,
        )
    return identificador


def tomar(export_id: str, asiento_id: uuid.UUID) -> bytes:
    with _LOCK:
        entrada = _EXPORTACIONES.get(export_id)
        if entrada is None or entrada.asiento_id != asiento_id:
            raise ErrorApi(404, "EXPORTACION_NO_EXISTE")
        if entrada.expira_en <= time.monotonic():
            _EXPORTACIONES.pop(export_id, None)
            raise ErrorApi(404, "EXPORTACION_CADUCADA")
        _EXPORTACIONES.pop(export_id, None)
        return entrada.contenido


# ---------------------------------------------------------------------------
# Serialización
# ---------------------------------------------------------------------------


def _jsonable(valor: Any) -> Any:
    if isinstance(valor, uuid.UUID):
        return str(valor)
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    return valor


def _columnas(modelo) -> list[str]:
    return [columna.name for columna in modelo.__table__.columns if columna.name != "asiento_id"]


def _fila(objeto) -> dict[str, Any]:
    return {nombre: _jsonable(getattr(objeto, nombre)) for nombre in _columnas(type(objeto))}


def _coleccion(db: Session, modelo) -> list:
    tabla = modelo.__table__
    orden = None
    for nombre in ("creado_en", "t", "id"):
        if nombre in tabla.c:
            orden = tabla.c[nombre]
            break
    if orden is None:
        orden = next(iter(tabla.c))
    return list(db.scalars(select(modelo).order_by(orden)))


def _datos_exportables(db: Session, incluir_estudio: bool) -> dict[str, list[dict]]:
    tablas = list(EXPORTABLES)
    if incluir_estudio:
        tablas.extend(EXPORTABLES_ESTUDIO)
    return {
        tabla: [_fila(objeto) for objeto in _coleccion(db, EXPORTABLES_MODELOS[tabla])]
        for tabla in tablas
    }


def _csv(filas: list[dict[str, Any]], columnas: list[str]) -> str:
    lineas = [";".join(columnas)]
    for fila in filas:
        valores = []
        for columna in columnas:
            valor = fila.get(columna)
            texto = "" if valor is None else str(valor)
            valores.append('"' + texto.replace('"', '""') + '"')
        lineas.append(";".join(valores))
    # BOM como el CSV del legacy; los valores ya van entre comillas.
    return "\ufeff" + "\n".join(lineas)


def nombre_seguro(nombre: Any, respaldo: str) -> str:
    """Nombre de fichero sin rutas ni caracteres de control."""
    base = ("" if nombre is None else str(nombre)).replace("\\", "/").split("/")[-1]
    normalizado = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    limpio = "".join(
        caracter for caracter in normalizado if caracter.isalnum() or caracter in " ._()-"
    ).strip(" .")
    return (limpio or respaldo)[:160]


def partidas_de(proyecto: dict[str, Any]) -> list[dict[str, Any]]:
    partidas: list[dict[str, Any]] = []
    for item in proyecto.get("items", []):
        cantidad = item.get("cantidad")
        if cantidad is None:
            cantidad = item.get("valor", 0)
        partidas.append(
            {
                "capitulo": CAPITULO_DE.get(item.get("tipo"), "Mediciones"),
                "texto": item.get("etiqueta") or "Partida",
                "unidad": item.get("unidad") or "ud",
                "cantidad": cantidad,
                "precio": item.get("precio", 0),
                "desperdicio": item.get("desperdicio", 0),
                "comentario": (f"origen {item['origen']}" if item.get("origen") else ""),
            }
        )
    return partidas


def _docx(expediente: Expediente) -> bytes:
    ref = escape(expediente.ref or "")
    titulo = escape(expediente.titulo or "")
    estado = escape(expediente.estado or "—")
    honorarios = (
        f"{float(expediente.honorarios):.2f} €" if expediente.honorarios is not None else "—"
    )
    documento = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body>'
        f"<w:p><w:r><w:t>{ref} — {titulo}</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>Estado: {estado}</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>Honorarios: {honorarios}</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as docx:
        docx.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
            'content-types"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        docx.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
            'relationships"><Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>",
        )
        docx.writestr(
            "word/_rels/document.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
            'relationships"/>',
        )
        docx.writestr("word/document.xml", documento)
    return salida.getvalue()


# ---------------------------------------------------------------------------
# Construcción y descarga
# ---------------------------------------------------------------------------


def construir_zip(db: Session, asiento_id: uuid.UUID, rol: str) -> tuple[bytes, dict[str, int]]:
    incluir_estudio = rol in ROLES_CON_ESTUDIO
    datos = _datos_exportables(db, incluir_estudio)

    salida = io.BytesIO()
    proyectos_bc3 = 0
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as paquete:
        paquete.writestr(
            "datos-completos.json",
            json.dumps(datos, ensure_ascii=False, indent=2),
        )

        for tabla, filas in datos.items():
            if not filas:
                continue
            columnas = [c for c in _columnas(EXPORTABLES_MODELOS[tabla])]
            paquete.writestr(f"{tabla}.csv", _csv(filas, columnas))

        for proyecto in _coleccion(db, Proyecto):
            leido = mesa.obtener(db, proyecto.id)
            if not leido.items:
                continue
            contenido, _ = bc3.exportar_bc3(
                partidas_de(leido.model_dump(mode="json", by_alias=True)),
                {
                    "nombre": leido.nombre,
                    "fechaISO": datetime.now(UTC).isoformat(),
                    "aplicacion": "TERRAL-IA-BC3",
                },
            )
            paquete.writestr(f"proyecto-{str(proyecto.id)[:8]}.bc3", contenido)
            proyectos_bc3 += 1

        usados: set[str] = set()
        expedientes = _coleccion(db, Expediente)[:MAX_DOCX]
        for expediente in expedientes:
            base = nombre_seguro(expediente.ref, str(expediente.id)[:8])
            nombre = f"expediente-{base}.docx"
            if nombre in usados:
                nombre = f"expediente-{base}-{len(usados)}.docx"
            usados.add(nombre)
            paquete.writestr(nombre, _docx(expediente))

    contenido = salida.getvalue()
    if len(contenido) > MAX_ZIP_BYTES:
        raise ErrorApi(
            413,
            "EXPORTACION_DEMASIADO_GRANDE",
            f"el ZIP supera el límite de {MAX_ZIP_BYTES // (1024 * 1024)} MB",
        )
    return contenido, {"bc3": proyectos_bc3, "docx": len(expedientes)}


def generar(db: Session, asiento_id: uuid.UUID, rol: str) -> dict[str, Any]:
    contenido, meta = construir_zip(db, asiento_id, rol)
    identificador = guardar(asiento_id, contenido)
    return {
        "id": identificador,
        "tamanoKB": round(len(contenido) / 1024),
        "bc3": meta["bc3"],
    }
