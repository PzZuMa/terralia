"""Servicio de proyectos, mediciones y planos de la mesa (EX-10).

Re-deriva el comportamiento de ``server.js`` con las adaptaciones del plan:

* el asiento sale siempre de ``get_tenant_context``; no hay
  ``ASENTO_REQUERIDO`` ni ``PROYECTO_DE_OTRO_ASENTO``: un id ajeno o
  inexistente responde el mismo 404 ``PROYECTO_NO_EXISTE``;
* el PUT fusiona campos, recorta el nombre a 120, la conversación a las
  últimas 60 y las coordinaciones a las últimas 30, y reemplaza el conjunto de
  mediciones de forma atómica (actualiza por id, inserta y elimina las que ya
  no están);
* los valores geométricos se calculan aquí (``geometria.valor_item``); el
  cliente no recalcula nada;
* los planos se guardan en disco con nombre generado y magic bytes validados;
  la descarga es una ruta autenticada con RLS;
* el DELETE solo borra la fila: no hay snapshot (EX-25) ni se borra el plano.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.mesa_ex10 import TIPOS_MEDICION, Medicion, Plano, Proyecto
from app.schemas.mesa import (
    MedicionLeida,
    PlanoLeido,
    ProyectoLeido,
    ProyectoResumen,
)
from app.services.geometria import a_metros, valor_item

NOMBRE_DEFECTO = "Proyecto sin nombre"
LONGITUD_NOMBRE = 120
MAX_PLANO_BYTES = 25 * 1024 * 1024
MAX_CONVERSACION = 60
MAX_COORDINACIONES = 30
LONGITUD_ORIGINAL = 160

TIPOS_PLANO = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "application/pdf": "pdf",
}
ARCHIVO_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"\.(png|jpg|jpeg|webp|pdf)$",
    re.IGNORECASE,
)
# Los DXF se registran por /api/cad/dxf (EX-11); aquí solo se vinculan.
ARCHIVO_DXF_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.dxf$",
    re.IGNORECASE,
)


class MedicionInvalida(ValueError):
    """El ítem no cumple el contrato de mediciones (422 MEDICION_INVALIDA)."""


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


def directorio_planos() -> Path:
    """Lee el ajuste en cada llamada para que los tests lo redirijan."""
    return Path(os.environ.get("PLANOS_DIR") or settings.PLANOS_DIR)


def _uuid_o_404(valor: Any) -> uuid.UUID:
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        raise ErrorApi(404, "PROYECTO_NO_EXISTE") from None


def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor)


def _recortar_nombre(valor: str) -> str:
    limpio = valor.strip()
    return (limpio or NOMBRE_DEFECTO)[:LONGITUD_NOMBRE]


def _fecha_utc(valor: Any) -> datetime:
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=UTC)
    if isinstance(valor, str) and valor.strip():
        try:
            fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
        except ValueError:
            return utcnow()
        return fecha if fecha.tzinfo else fecha.replace(tzinfo=UTC)
    return utcnow()


def tipo_plano_real(contenido: bytes) -> str | None:
    """Magic bytes reales; nunca se confía en la cabecera del cliente."""
    if contenido.startswith(b"\x89PNG"):
        return "image/png"
    if contenido.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if (
        len(contenido) >= 12
        and contenido[:4] == b"RIFF"
        and contenido[8:12] == b"WEBP"
    ):
        return "image/webp"
    if contenido.startswith(b"%PDF"):
        return "application/pdf"
    return None


def _nombre_seguro(nombre: str | None, respaldo: str) -> str:
    """Nombre para ``Content-Disposition``: sin rutas, comillas ni controles."""
    base = (nombre or "").replace("\\", "/").split("/")[-1]
    normalizado = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    limpio = re.sub(r'[^A-Za-z0-9 ._()\-]', "_", normalizado).strip(" .")
    if not limpio:
        limpio = respaldo
    return limpio[:LONGITUD_ORIGINAL]


def _serializar_plano(plano: Plano | None) -> PlanoLeido | None:
    if plano is None:
        return None
    return PlanoLeido(
        id=plano.id,
        archivo=plano.archivo,
        tipo=plano.tipo,
        original=plano.original,
        bytes=plano.bytes,
    )


# ---------------------------------------------------------------------------
# Validación de mediciones
# ---------------------------------------------------------------------------


def _numero(valor: Any, *, defecto: float = 0.0) -> float:
    if valor is None:
        return defecto
    if isinstance(valor, bool):
        raise MedicionInvalida("booleano no es un número")
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        raise MedicionInvalida("número inválido") from None
    if not math.isfinite(numero):
        raise MedicionInvalida("número no finito")
    return numero


def _puntos_validos(valor: Any) -> list[dict[str, float]]:
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise MedicionInvalida("puntos debe ser una lista")
    puntos: list[dict[str, float]] = []
    for punto in valor:
        if not isinstance(punto, dict) or "x" not in punto or "y" not in punto:
            raise MedicionInvalida("punto inválido")
        x = _numero(punto.get("x"))
        y = _numero(punto.get("y"))
        puntos.append({"x": x, "y": y})
    return puntos


def normalizar_medicion(
    datos: Any, orden: int, existente: Medicion | None = None
) -> dict[str, Any]:
    """Valida y normaliza un ítem; lanza ``MedicionInvalida`` si no cumple.

    No escribe en la base: el llamante valida todo el conjunto antes de
    reemplazarlo, para que un ítem malo no deje el proyecto a medias.
    """
    if not isinstance(datos, dict):
        raise MedicionInvalida("ítem inválido")
    tipo = datos.get("tipo")
    if tipo not in TIPOS_MEDICION:
        raise MedicionInvalida("tipo inválido")
    puntos = _puntos_validos(datos.get("puntos", []))
    if tipo == "longitud" and len(puntos) < 2:
        raise MedicionInvalida("longitud necesita 2 puntos")
    if tipo == "area" and len(puntos) < 3:
        raise MedicionInvalida("área necesita 3 puntos")
    if tipo == "recuento" and len(puntos) < 1:
        raise MedicionInvalida("recuento necesita 1 punto")
    if tipo in ("ifc", "bc3") and puntos:
        raise MedicionInvalida("una partida IFC/BC3 no tiene puntos")

    cantidad = None
    unidad = None
    if tipo in ("ifc", "bc3"):
        cantidad_dato = datos.get("cantidad")
        if tipo == "ifc" and cantidad_dato is None:
            raise MedicionInvalida("IFC necesita cantidad")
        cantidad = (
            1.0
            if cantidad_dato is None and tipo == "bc3"
            else _numero(cantidad_dato)
        )
        unidad = _texto(datos.get("unidad")).strip()
        if not unidad:
            if tipo == "ifc":
                raise MedicionInvalida("IFC necesita unidad")
            unidad = "ud"
        unidad = unidad[:40]

    etiqueta_defecto = existente.etiqueta if existente is not None else ""
    etiqueta = _texto(datos.get("etiqueta", etiqueta_defecto))
    precio = _numero(
        datos.get("precio", existente.precio if existente is not None else 0)
    )
    desperdicio = _numero(
        datos.get("desperdicio", existente.desperdicio if existente is not None else 0)
    )
    if precio < 0 or desperdicio < 0:
        raise MedicionInvalida("precio/desperdicio negativos")

    confianza = datos.get(
        "confianza", existente.confianza if existente is not None else None
    )
    if confianza is not None:
        confianza = _numero(confianza)
        if confianza < 0 or confianza > 1:
            raise MedicionInvalida("confianza fuera de 0..1")

    pagina = datos.get(
        "pagina", existente.pagina if existente is not None else 1
    )
    if isinstance(pagina, bool):
        raise MedicionInvalida("página inválida")
    try:
        pagina = int(pagina)
    except (TypeError, ValueError):
        raise MedicionInvalida("página inválida") from None
    if pagina < 1:
        raise MedicionInvalida("página inválida")

    origen = _texto(
        datos.get("origen", existente.origen if existente is not None else "manual")
    ) or "manual"
    capitulo = _texto(
        datos.get("capitulo", existente.capitulo if existente is not None else None)
    ).strip()[:60] or None
    ref = datos.get("ref", existente.ref if existente is not None else None)
    if ref is not None:
        ref = _texto(ref).strip()[:240] or None
    creado = datos.get("creadoEn")
    if existente is not None:
        creado_en = existente.creado_en
    elif creado is not None:
        creado_en = _fecha_utc(creado)
    else:
        creado_en = utcnow()

    return {
        "tipo": tipo,
        "etiqueta": etiqueta,
        "puntos": puntos,
        "precio": precio,
        "desperdicio": desperdicio,
        "origen": origen[:40],
        "ref": ref,
        "confianza": confianza,
        "cantidad": cantidad,
        "unidad": unidad,
        "capitulo": capitulo,
        "orden": orden,
        "pagina": pagina,
        "creado_en": creado_en,
    }


def _mediciones_de(db: Session, proyecto_id: uuid.UUID) -> list[Medicion]:
    return list(
        db.scalars(
            select(Medicion)
            .where(Medicion.proyecto_id == proyecto_id)
            .order_by(Medicion.orden, Medicion.id)
        )
    )


def _serializar_medicion(
    medicion: Medicion, escala: float | None, sistema: str
) -> MedicionLeida:
    datos = {
        "tipo": medicion.tipo,
        "puntos": medicion.puntos or [],
        "cantidad": medicion.cantidad,
        "unidad": medicion.unidad,
    }
    valor, unidad = valor_item(datos, escala, sistema)
    return MedicionLeida(
        id=medicion.id,
        tipo=medicion.tipo,
        etiqueta=medicion.etiqueta,
        puntos=medicion.puntos or [],
        precio=float(medicion.precio),
        desperdicio=float(medicion.desperdicio),
        origen=medicion.origen,
        ref=medicion.ref,
        confianza=medicion.confianza,
        creado_en=medicion.creado_en,
        pagina=medicion.pagina,
        valor=float(valor),
        unidad=unidad,
        cantidad=float(medicion.cantidad) if medicion.cantidad is not None else None,
        capitulo=medicion.capitulo,
    )


def _items_de(db: Session, proyecto: Proyecto) -> list[MedicionLeida]:
    return [
        _serializar_medicion(medicion, proyecto.escala, proyecto.sistema)
        for medicion in _mediciones_de(db, proyecto.id)
    ]


def _proyecto_o_404(db: Session, proyecto_id: Any) -> Proyecto:
    proyecto = db.get(Proyecto, _uuid_o_404(proyecto_id))
    if proyecto is None:
        raise ErrorApi(404, "PROYECTO_NO_EXISTE")
    return proyecto


def _serializar_proyecto(db: Session, proyecto: Proyecto) -> ProyectoLeido:
    plano = db.get(Plano, proyecto.plano_id) if proyecto.plano_id else None
    return ProyectoLeido(
        id=proyecto.id,
        nombre=proyecto.nombre,
        escala=proyecto.escala,
        sistema=proyecto.sistema,
        pagina=proyecto.pagina,
        zona=proyecto.zona,
        plano=_serializar_plano(plano),
        items=_items_de(db, proyecto),
        comprobaciones=proyecto.comprobaciones or [],
        conversacion=proyecto.conversacion or [],
        coordinaciones=proyecto.coordinaciones or [],
        creado_en=proyecto.creado_en,
        actualizado_en=proyecto.actualizado_en,
    )


# ---------------------------------------------------------------------------
# Proyectos
# ---------------------------------------------------------------------------


def listar(db: Session) -> list[ProyectoResumen]:
    proyectos = list(
        db.scalars(
            select(Proyecto).order_by(Proyecto.actualizado_en.desc(), Proyecto.id.desc())
        )
    )
    if not proyectos:
        return []
    conteos = dict(
        db.execute(
            select(Medicion.proyecto_id, func.count(Medicion.id)).group_by(
                Medicion.proyecto_id
            )
        ).all()
    )
    planos = {
        plano.id: plano
        for plano in db.scalars(
            select(Plano).where(
                Plano.id.in_(
                    [p.plano_id for p in proyectos if p.plano_id is not None]
                )
            )
        )
    } if any(p.plano_id for p in proyectos) else {}
    return [
        ProyectoResumen(
            id=proyecto.id,
            nombre=proyecto.nombre,
            actualizado_en=proyecto.actualizado_en,
            num_items=conteos.get(proyecto.id, 0),
            plano=_serializar_plano(planos.get(proyecto.plano_id)),
        )
        for proyecto in proyectos
    ]


def obtener(db: Session, proyecto_id: Any) -> ProyectoLeido:
    return _serializar_proyecto(db, _proyecto_o_404(db, proyecto_id))


def _resolver_plano(db: Session, referencia: Any) -> Plano | None:
    if referencia is None:
        return None
    if isinstance(referencia, dict):
        archivo = _texto(referencia.get("archivo")).strip()
    else:
        archivo = _texto(getattr(referencia, "archivo", "")).strip()
    if not archivo:
        return None
    if archivo.lower().endswith(".dxf"):
        # El DXF se sube por /api/cad/dxf (EX-11); aquí solo se vincula un
        # registro ya existente del asiento. El tipo se deriva del registro.
        if not ARCHIVO_DXF_RE.fullmatch(archivo):
            raise ErrorApi(404, "PLANO_NO_EXISTE")
        plano = db.scalar(
            select(Plano).where(
                Plano.archivo == archivo, Plano.tipo == "application/dxf"
            )
        )
        if plano is None:
            raise ErrorApi(404, "PLANO_NO_EXISTE")
        return plano
    if not ARCHIVO_RE.fullmatch(archivo):
        raise ErrorApi(404, "PLANO_NO_EXISTE")
    plano = db.scalar(select(Plano).where(Plano.archivo == archivo))
    if plano is None:
        raise ErrorApi(404, "PLANO_NO_EXISTE")
    return plano


def crear(db: Session, asiento_id: uuid.UUID, datos: Any) -> ProyectoLeido:
    plano = _resolver_plano(db, datos.plano)
    proyecto = Proyecto(
        asiento_id=asiento_id,
        nombre=_recortar_nombre(_texto(datos.nombre)),
        escala=None,
        sistema="m",
        pagina=1,
        zona="",
        plano_id=plano.id if plano is not None else None,
        comprobaciones=[],
        conversacion=[],
        coordinaciones=[],
    )
    db.add(proyecto)
    db.commit()
    db.refresh(proyecto)
    return _serializar_proyecto(db, proyecto)


def _reemplazar_mediciones(
    db: Session, proyecto: Proyecto, items: list[dict[str, Any]]
) -> None:
    existentes = {medicion.id: medicion for medicion in _mediciones_de(db, proyecto.id)}
    preparados: list[tuple[uuid.UUID | None, dict[str, Any]]] = []
    refs_vistas: set[str] = set()
    for orden, datos in enumerate(items):
        elegido: uuid.UUID | None = None
        if isinstance(datos, dict):
            try:
                candidato = uuid.UUID(str(datos.get("id")))
            except (TypeError, ValueError):
                candidato = None
            if candidato in existentes:
                elegido = candidato
        valores = normalizar_medicion(datos, orden, existentes.get(elegido))
        ref = valores.get("ref")
        if ref is not None:
            if ref in refs_vistas:
                raise MedicionInvalida("ref duplicada")
            refs_vistas.add(ref)
        preparados.append((elegido, valores))

    conservados: set[uuid.UUID] = set()
    for elegido, valores in preparados:
        if elegido is not None:
            medicion = existentes[elegido]
            for clave, valor in valores.items():
                setattr(medicion, clave, valor)
            conservados.add(elegido)
        else:
            medicion = Medicion(
                id=uuid.uuid4(),
                asiento_id=proyecto.asiento_id,
                proyecto_id=proyecto.id,
                **valores,
            )
            db.add(medicion)
    for medicion_id, medicion in existentes.items():
        if medicion_id not in conservados:
            db.delete(medicion)
    db.flush()


def actualizar(db: Session, proyecto_id: Any, datos: Any) -> dict[str, Any]:
    proyecto = _proyecto_o_404(db, proyecto_id)
    campos = datos.model_dump(exclude_unset=True)

    if "nombre" in campos and campos["nombre"] is not None:
        proyecto.nombre = _recortar_nombre(_texto(campos["nombre"]))
    if "escala" in campos:
        escala = campos["escala"]
        if escala is None or escala == 0:
            proyecto.escala = None
        elif not math.isfinite(float(escala)) or float(escala) < 0:
            raise ErrorApi(422, "ESCALA_INVALIDA")
        else:
            proyecto.escala = float(escala)
    if "sistema" in campos and campos["sistema"] is not None:
        if campos["sistema"] not in ("m", "ft"):
            raise ErrorApi(422, "ESCALA_INVALIDA")
        proyecto.sistema = campos["sistema"]
    if "pagina" in campos and campos["pagina"] is not None:
        if int(campos["pagina"]) < 1:
            raise ErrorApi(422, "PROYECTO_INVALIDO")
        proyecto.pagina = int(campos["pagina"])
    if "zona" in campos and campos["zona"] is not None:
        proyecto.zona = _texto(campos["zona"])
    if "comprobaciones" in campos and campos["comprobaciones"] is not None:
        proyecto.comprobaciones = campos["comprobaciones"]
    if "conversacion" in campos and campos["conversacion"] is not None:
        proyecto.conversacion = campos["conversacion"][-MAX_CONVERSACION:]
    if "coordinaciones" in campos and campos["coordinaciones"] is not None:
        proyecto.coordinaciones = campos["coordinaciones"][-MAX_COORDINACIONES:]

    if "items" in campos and campos["items"] is not None:
        try:
            _reemplazar_mediciones(db, proyecto, campos["items"])
        except MedicionInvalida as exc:
            db.rollback()
            raise ErrorApi(422, "MEDICION_INVALIDA", str(exc)) from None

    proyecto.actualizado_en = utcnow()
    try:
        db.commit()
    except IntegrityError:
        # El índice único parcial de `ref` es la última defensa ante carreras.
        db.rollback()
        raise ErrorApi(422, "MEDICION_INVALIDA", "ref duplicada") from None
    db.refresh(proyecto)
    return {
        "ok": True,
        "actualizado_en": proyecto.actualizado_en,
        "items": _items_de(db, proyecto),
    }


def borrar(db: Session, proyecto_id: Any) -> None:
    proyecto = _proyecto_o_404(db, proyecto_id)
    db.delete(proyecto)
    db.commit()


# ---------------------------------------------------------------------------
# Calibración y sugerencias
# ---------------------------------------------------------------------------


def calibrar(px: Any, valor: Any, unidad: Any) -> float:
    if unidad not in ("m", "cm", "mm", "ft"):
        raise ErrorApi(422, "ESCALA_INVALIDA")
    try:
        px_numero = float(px)
        valor_numero = float(valor)
    except (TypeError, ValueError):
        raise ErrorApi(422, "ESCALA_INVALIDA") from None
    if (
        not math.isfinite(px_numero)
        or not math.isfinite(valor_numero)
        or px_numero <= 0
        or valor_numero <= 0
    ):
        raise ErrorApi(422, "ESCALA_INVALIDA")
    return a_metros(valor_numero, unidad) / px_numero


# ---------------------------------------------------------------------------
# Planos
# ---------------------------------------------------------------------------


def _recortar_original(original: Any) -> str | None:
    if original is None:
        return None
    texto = _texto(original).strip()
    return texto[:LONGITUD_ORIGINAL] if texto else None


def crear_plano(
    db: Session,
    asiento_id: uuid.UUID,
    contenido: bytes,
    tipo_declarado: str | None,
    original: str | None = None,
) -> Plano:
    declarado = _texto(tipo_declarado).strip().lower()
    if declarado not in TIPOS_PLANO:
        raise ErrorApi(415, "TIPO_NO_ADMITIDO")
    if len(contenido) > MAX_PLANO_BYTES:
        raise ErrorApi(413, "PLANO_DEMASIADO_GRANDE")
    real = tipo_plano_real(contenido)
    if real is None or real != declarado:
        raise ErrorApi(415, "CONTENIDO_NO_COINCIDE")

    archivo = f"{uuid.uuid4()}.{TIPOS_PLANO[real]}"
    raiz = directorio_planos()
    raiz.mkdir(parents=True, exist_ok=True)
    destino = raiz / archivo
    try:
        destino.write_bytes(contenido)
        plano = Plano(
            id=uuid.uuid4(),
            asiento_id=asiento_id,
            archivo=archivo,
            tipo=real,
            original=_recortar_original(original),
            bytes=len(contenido),
            sha256=hashlib.sha256(contenido).hexdigest(),
        )
        db.add(plano)
        db.commit()
        db.refresh(plano)
    except Exception:
        db.rollback()
        destino.unlink(missing_ok=True)
        raise
    return plano


def obtener_plano(db: Session, archivo: str) -> tuple[Plano, Path]:
    if not ARCHIVO_RE.fullmatch(_texto(archivo)):
        raise ErrorApi(404, "PLANO_NO_EXISTE")
    plano = db.scalar(select(Plano).where(Plano.archivo == archivo))
    if plano is None:
        raise ErrorApi(404, "PLANO_NO_EXISTE")
    raiz = directorio_planos().resolve()
    destino = (raiz / plano.archivo).resolve()
    if destino.parent != raiz or not destino.is_file():
        raise ErrorApi(404, "PLANO_NO_EXISTE")
    return plano, destino


def cabecera_disposicion(plano: Plano) -> str:
    return f'inline; filename="{_nombre_seguro(plano.original, plano.archivo)}"'
