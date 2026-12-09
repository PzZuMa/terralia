"""Evidencias normativas del asiento (EX-19).

* La revisión por cambio de corpus se **deriva** de ``sentinel/status``: se
  guarda la generación del momento y solo se afirma ``vigente``/``revisada``.
  La caché dura 5 minutos y, si el sidecar no responde, conserva la última
  generación conocida (nunca inventa una nueva).
* El ``payload`` pasa por la lista blanca de :mod:`saneado`; el archivo
  histórico de Paperless/Gotenberg es opcional y sin configuración responde
  501 ``ARCHIVO_NO_CONFIGURADO`` (nunca se simula).
* La selección «última consulta citada» del expediente es pura y no toca el
  sidecar: solo lectura de evidencias ya registradas.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx2 as httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.evidencia_ex19 import Evidencia
from app.models.mesa_ex10 import Proyecto
from app.models.oficina import Expediente
from app.services.urbalex import cliente, saneado

TIPOS = ("consulta", "vigencia", "certificado", "jurisprudencia")
REVISIONES = ("vigente", "revisada")
CACHE_GENERACION_SEGUNDOS = 300.0
MAX_HTML_CERTIFICADO = 4 * 1024 * 1024
MAX_PDF = 20 * 1024 * 1024
MAX_RESUMEN = 300
TIMEOUT_PAPERLESS = 20.0
TIMEOUT_GOTENBERG = 120.0
TIMEOUT_SUBIDA = 90.0
ETIQUETAS_PAPERLESS = ("urbalex", "certificado-vigencia")

_CACHE = {"t": 0.0, "valor": None}
_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# Generación del corpus
# ---------------------------------------------------------------------------


def limpiar_cache() -> None:
    with _LOCK:
        _CACHE["t"] = 0.0
        _CACHE["valor"] = None


async def generacion_actual() -> str | None:
    """Generación del corpus, o la última conocida si el sidecar no responde."""
    if not cliente.esta_configurado():
        return None
    with _LOCK:
        if time.monotonic() - _CACHE["t"] < CACHE_GENERACION_SEGUNDOS:
            return _CACHE["valor"]
    try:
        respuesta = await cliente.llamar(
            "GET", "/sentinel/status", timeout=cliente.TIMEOUT_SALUD
        )
        datos = respuesta.json()
    except Exception:  # noqa: BLE001 - la revisión no debe romper la lectura
        with _LOCK:
            return _CACHE["valor"]
    valor = None
    if isinstance(datos, dict):
        valor = saneado.texto(datos.get("generation"), 80)
    with _LOCK:
        _CACHE["t"] = time.monotonic()
        _CACHE["valor"] = valor
    return valor


def revision_efectiva(evidencia: Evidencia, generacion: str | None) -> str:
    if (
        evidencia.generacion
        and generacion
        and evidencia.generacion != generacion
        and evidencia.revision != "revisada"
    ):
        return "pendiente_revision"
    return evidencia.revision or "vigente"


# ---------------------------------------------------------------------------
# Serialización y selección pura
# ---------------------------------------------------------------------------


def _iso(valor: datetime | None) -> str | None:
    return valor.isoformat() if valor is not None else None


def serializar(evidencia: Evidencia, generacion: str | None) -> dict[str, Any]:
    return {
        "id": str(evidencia.id),
        "tipo": evidencia.tipo,
        "expedienteId": (
            str(evidencia.expediente_id) if evidencia.expediente_id else None
        ),
        "obraId": str(evidencia.obra_id) if evidencia.obra_id else None,
        "ifc_model_id": (
            str(evidencia.ifc_model_id) if evidencia.ifc_model_id else None
        ),
        "ifc_guid": evidencia.ifc_guid,
        "norm_id": evidencia.norm_id,
        "article": evidencia.article,
        "certificado_id": evidencia.certificado_id,
        "resumen": evidencia.resumen or "",
        "payload": evidencia.payload or {},
        "revision": evidencia.revision,
        "revision_efectiva": revision_efectiva(evidencia, generacion),
        "generacion": evidencia.generacion,
        "dossier": bool(evidencia.dossier),
        "archivo": evidencia.archivo or [],
        "creadoEn": _iso(evidencia.creado_en),
        "actualizadoEn": _iso(evidencia.actualizado_en),
    }


def seleccionar_ultima_consulta(evidencias: Any) -> dict[str, dict[str, Any]]:
    """Solo ``tipo='consulta'``, con expediente y la más reciente por fecha."""
    mapa: dict[str, dict[str, Any]] = {}
    if not isinstance(evidencias, list):
        return mapa
    for evidencia in evidencias:
        if not isinstance(evidencia, dict):
            continue
        if evidencia.get("tipo") != "consulta" or not evidencia.get("expedienteId"):
            continue
        previa = mapa.get(evidencia["expedienteId"])
        if previa is None or str(evidencia.get("creadoEn") or "") > str(
            previa.get("creadoEn") or ""
        ):
            mapa[evidencia["expedienteId"]] = evidencia
    return mapa


def datos_visibles(evidencia: Any) -> dict[str, Any] | None:
    if not isinstance(evidencia, dict):
        return None
    payload = evidencia.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    pregunta = (
        payload.get("pregunta_original")
        or payload.get("q")
        or payload.get("pregunta")
        or evidencia.get("resumen")
        or "(consulta sin texto guardado)"
    )
    return {"pregunta": str(pregunta), "creadoEn": evidencia.get("creadoEn")}


# ---------------------------------------------------------------------------
# Validación de anclas y campos
# ---------------------------------------------------------------------------


def _uuid(valor: Any, codigo: str, detalle: str | None = None) -> uuid.UUID:
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        raise ErrorApi(422, codigo, detalle) from None


def _expediente(db: Session, valor: Any) -> uuid.UUID:
    identificador = _uuid(valor, "EVIDENCIA_INVALIDA", "expedienteId inválido")
    if db.get(Expediente, identificador) is None:
        raise ErrorApi(404, "EXPEDIENTE_NO_EXISTE")
    return identificador


def _obra(db: Session, valor: Any) -> uuid.UUID:
    identificador = _uuid(valor, "EVIDENCIA_INVALIDA", "obraId inválido")
    if db.get(Proyecto, identificador) is None:
        raise ErrorApi(404, "OBRA_NO_EXISTE")
    return identificador


def _norma(valor: Any) -> str | None:
    if valor in (None, ""):
        return None
    recortado = str(valor).strip()
    if not saneado.RE_NORMA.match(recortado):
        raise ErrorApi(422, "EVIDENCIA_INVALIDA", "norm_id no es BOE-A-año-número.")
    return recortado


def _articulo(valor: Any) -> str | None:
    if valor in (None, ""):
        return None
    recortado = str(valor).strip()
    if not saneado.RE_ARTICULO.match(recortado):
        raise ErrorApi(422, "EVIDENCIA_INVALIDA", "article inválido.")
    return recortado


def _certificado(valor: Any, tipo: str) -> str | None:
    if valor in (None, ""):
        if tipo == "certificado":
            raise ErrorApi(
                422, "EVIDENCIA_INVALIDA", "El certificado necesita certificado_id."
            )
        return None
    recortado = str(valor).strip()
    if not saneado.RE_CERTIFICADO.match(recortado):
        raise ErrorApi(422, "EVIDENCIA_INVALIDA", "certificado_id inválido.")
    return recortado


def _guid(valor: Any) -> str | None:
    if valor in (None, ""):
        return None
    recortado = str(valor).strip()
    if not saneado.RE_IFC_GUID.match(recortado):
        raise ErrorApi(422, "EVIDENCIA_INVALIDA", "ifc_guid inválido.")
    return recortado


def _modelo_ifc(valor: Any) -> uuid.UUID | None:
    if valor in (None, ""):
        return None
    return _uuid(valor, "EVIDENCIA_INVALIDA", "ifc_model_id inválido")


def _validar_norma_por_tipo(tipo: str, norma: str | None) -> str | None:
    if tipo in ("vigencia", "certificado") and norma is None:
        raise ErrorApi(
            422, "EVIDENCIA_INVALIDA", "La vigencia y el certificado exigen norm_id."
        )
    return norma


def _campos_comunes(db: Session, datos: dict[str, Any]) -> dict[str, Any]:
    tipo = str(datos.get("tipo") or "").strip()
    if tipo not in TIPOS:
        raise ErrorApi(422, "EVIDENCIA_INVALIDA", "tipo inválido.")
    norma = _validar_norma_por_tipo(tipo, _norma(datos.get("norm_id")))
    campos: dict[str, Any] = {
        "tipo": tipo,
        "expediente_id": None,
        "obra_id": None,
        "ifc_model_id": _modelo_ifc(datos.get("ifc_model_id")),
        "ifc_guid": _guid(datos.get("ifc_guid")),
        "norm_id": norma,
        "article": _articulo(datos.get("article")),
        "certificado_id": _certificado(datos.get("certificado_id"), tipo),
        "resumen": str(datos.get("resumen") or "")[:MAX_RESUMEN],
        "payload": saneado.sanear_payload(datos.get("payload")),
        "dossier": bool(datos.get("dossier") or False),
    }
    if datos.get("expedienteId") not in (None, ""):
        campos["expediente_id"] = _expediente(db, datos["expedienteId"])
    if datos.get("obraId") not in (None, ""):
        campos["obra_id"] = _obra(db, datos["obraId"])
    return campos


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


async def crear(
    db: Session,
    asiento_id: uuid.UUID,
    usuario_id: uuid.UUID | None,
    datos: dict[str, Any],
) -> dict[str, Any]:
    campos = _campos_comunes(db, datos)
    evidencia = Evidencia(
        id=uuid.uuid4(),
        asiento_id=asiento_id,
        usuario_id=usuario_id,
        generacion=await generacion_actual(),
        revision="vigente",
        **campos,
    )
    db.add(evidencia)
    db.commit()
    db.refresh(evidencia)
    return serializar(evidencia, await generacion_actual())


def _consulta(db: Session, expediente_id: uuid.UUID | None = None):
    consulta = select(Evidencia).order_by(
        Evidencia.creado_en.desc(), Evidencia.id.desc()
    )
    if expediente_id is not None:
        consulta = consulta.where(Evidencia.expediente_id == expediente_id)
    return consulta


async def listar(
    db: Session, expediente_id: uuid.UUID | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    generacion = await generacion_actual()
    filas = db.scalars(_consulta(db, expediente_id)).all()
    return [serializar(fila, generacion) for fila in filas], generacion


def _obtener(db: Session, evidencia_id: Any) -> Evidencia:
    try:
        identificador = uuid.UUID(str(evidencia_id))
    except (TypeError, ValueError):
        raise ErrorApi(404, "EVIDENCIA_NO_EXISTE") from None
    evidencia = db.get(Evidencia, identificador)
    if evidencia is None:
        raise ErrorApi(404, "EVIDENCIA_NO_EXISTE")
    return evidencia


async def actualizar(
    db: Session, evidencia_id: Any, datos: dict[str, Any]
) -> dict[str, Any]:
    evidencia = _obtener(db, evidencia_id)
    if "revision" in datos:
        revision = str(datos.get("revision") or "")
        if revision not in REVISIONES:
            raise ErrorApi(422, "EVIDENCIA_INVALIDA", "revision inválida.")
        evidencia.revision = revision
    if "dossier" in datos:
        evidencia.dossier = bool(datos.get("dossier"))
    if "resumen" in datos:
        evidencia.resumen = str(datos.get("resumen") or "")[:MAX_RESUMEN]
    if "payload" in datos:
        evidencia.payload = saneado.sanear_payload(datos.get("payload"))
    if "norm_id" in datos:
        evidencia.norm_id = _validar_norma_por_tipo(
            evidencia.tipo, _norma(datos.get("norm_id"))
        )
    if "article" in datos:
        evidencia.article = _articulo(datos.get("article"))
    if "certificado_id" in datos:
        evidencia.certificado_id = _certificado(
            datos.get("certificado_id"), evidencia.tipo
        )
    if "ifc_model_id" in datos:
        evidencia.ifc_model_id = _modelo_ifc(datos.get("ifc_model_id"))
    if "ifc_guid" in datos:
        evidencia.ifc_guid = _guid(datos.get("ifc_guid"))
    if "expedienteId" in datos:
        evidencia.expediente_id = (
            _expediente(db, datos["expedienteId"])
            if datos.get("expedienteId") not in (None, "")
            else None
        )
    if "obraId" in datos:
        evidencia.obra_id = (
            _obra(db, datos["obraId"])
            if datos.get("obraId") not in (None, "")
            else None
        )
    db.commit()
    db.refresh(evidencia)
    return serializar(evidencia, await generacion_actual())


def borrar(db: Session, evidencia_id: Any) -> None:
    evidencia = _obtener(db, evidencia_id)
    db.delete(evidencia)
    db.commit()


# ---------------------------------------------------------------------------
# Paquete (EX-14) y dossier (EX-15)
# ---------------------------------------------------------------------------


def serializar_paquete(evidencia: Evidencia) -> dict[str, Any]:
    """Evidencia portable: sin asiento, usuario, archivo externo ni secretos."""
    return {
        "id": str(evidencia.id),
        "tipo": evidencia.tipo,
        "norm_id": evidencia.norm_id,
        "article": evidencia.article,
        "certificado_id": evidencia.certificado_id,
        "ifc_model_id": (
            str(evidencia.ifc_model_id) if evidencia.ifc_model_id else None
        ),
        "ifc_guid": evidencia.ifc_guid,
        "resumen": evidencia.resumen or "",
        "payload": evidencia.payload or {},
        "revision": evidencia.revision,
        "generacion": evidencia.generacion,
        "dossier": bool(evidencia.dossier),
        "creadoEn": _iso(evidencia.creado_en),
    }


def listar_para_paquete(
    db: Session, expediente_id: uuid.UUID
) -> list[dict[str, Any]]:
    filas = db.scalars(
        select(Evidencia)
        .where(Evidencia.expediente_id == expediente_id)
        .order_by(Evidencia.creado_en, Evidencia.id)
    ).all()
    return [serializar_paquete(fila) for fila in filas]


def listar_para_dossier(
    db: Session, proyecto_id: uuid.UUID, generacion: str | None
) -> list[dict[str, Any]]:
    filas = db.scalars(
        select(Evidencia)
        .join(Expediente, Evidencia.expediente_id == Expediente.id)
        .where(
            Expediente.obra_id == proyecto_id,
            Evidencia.dossier.is_(True),
        )
        .order_by(Evidencia.creado_en, Evidencia.id)
    ).all()
    salida = []
    for evidencia in filas:
        contenido = " · ".join(
            parte
            for parte in (
                evidencia.norm_id or "",
                f"art. {evidencia.article}" if evidencia.article else "",
                evidencia.resumen or "",
            )
            if parte
        )
        efectiva = revision_efectiva(evidencia, generacion)
        salida.append(
            {
                "fecha": (
                    evidencia.creado_en.strftime("%Y-%m-%d")
                    if evidencia.creado_en
                    else ""
                ),
                "tipo": evidencia.tipo,
                "contenido": contenido,
                "revision": (
                    "revisar: corpus cambió"
                    if efectiva == "pendiente_revision"
                    else efectiva
                ),
                "certificado": (
                    f"{evidencia.certificado_id[:16]}…"
                    if evidencia.certificado_id
                    else "—"
                ),
            }
        )
    return salida


def _fecha_paquete(valor: Any) -> datetime | None:
    if not isinstance(valor, str) or not valor.strip():
        return None
    try:
        fecha = datetime.fromisoformat(valor.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=UTC)
    return fecha


def importar_evidencia(
    db: Session,
    asiento_id: uuid.UUID,
    usuario_id: uuid.UUID | None,
    datos: Any,
    expediente_id: uuid.UUID,
    obra_id: uuid.UUID | None,
) -> Evidencia | None:
    """Crea una evidencia del paquete o devuelve ``None`` si no es válida.

    El dedupe es por id dentro del asiento (RLS). Si el id existe en otro
    asiento, la PK global choca y se reintenta con un UUID nuevo, igual que el
    expediente de EX-14.
    """
    if not isinstance(datos, dict):
        return None
    try:
        identificador = uuid.UUID(str(datos.get("id")))
    except (TypeError, ValueError):
        return None
    if db.get(Evidencia, identificador) is not None:
        return None
    # Si el id existe en otro asiento, RLS lo oculta pero la PK global choca.
    # El reimport usa un UUID derivado y estable para deduplicar sin revelar
    # la existencia del otro asiento.
    derivado = uuid.uuid5(
        uuid.NAMESPACE_URL, f"terralia:evidencia:{asiento_id}:{identificador}"
    )
    if db.get(Evidencia, derivado) is not None:
        return None
    tipo = str(datos.get("tipo") or "")
    if tipo not in TIPOS:
        return None
    revision = str(datos.get("revision") or "vigente")
    if revision not in REVISIONES:
        return None
    try:
        norma = _validar_norma_por_tipo(tipo, _norma(datos.get("norm_id")))
        certificado = _certificado(datos.get("certificado_id"), tipo)
        ifc_model_id = _modelo_ifc(datos.get("ifc_model_id"))
        ifc_guid = _guid(datos.get("ifc_guid"))
        article = _articulo(datos.get("article"))
    except ErrorApi:
        return None

    campos = {
        "asiento_id": asiento_id,
        "usuario_id": usuario_id,
        "tipo": tipo,
        "expediente_id": expediente_id,
        "obra_id": obra_id,
        "ifc_model_id": ifc_model_id,
        "ifc_guid": ifc_guid,
        "norm_id": norma,
        "article": article,
        "certificado_id": certificado,
        "resumen": str(datos.get("resumen") or "")[:MAX_RESUMEN],
        "payload": saneado.sanear_payload(datos.get("payload")),
        "revision": revision,
        "generacion": saneado.texto(datos.get("generacion"), 80),
        "dossier": bool(datos.get("dossier") or False),
        "archivo": [],
        "creado_en": _fecha_paquete(datos.get("creadoEn")) or datetime.now(UTC),
    }
    intento = Evidencia(id=identificador, **campos)
    try:
        with db.begin_nested():
            db.add(intento)
            db.flush()
        return intento
    except IntegrityError:
        try:
            db.expunge(intento)
        except Exception:  # noqa: BLE001 - ya puede estar desligado
            pass
        nuevo = Evidencia(id=derivado, **campos)
        db.add(nuevo)
        db.flush()
        return nuevo


# ---------------------------------------------------------------------------
# Archivo histórico opcional (Paperless + Gotenberg)
# ---------------------------------------------------------------------------


def _config_archivo() -> tuple[str, str, str] | None:
    purl = (os.environ.get("PAPERLESS_URL") or "").strip().rstrip("/")
    ptok = (os.environ.get("PAPERLESS_TOKEN") or "").strip()
    got = (os.environ.get("GOTENBERG_URL") or "").strip().rstrip("/")
    if not purl or not ptok or not got:
        return None
    for valor in (purl, got):
        partes = urlparse(valor)
        if partes.scheme not in {"http", "https"} or not partes.netloc:
            return None
        if partes.username or partes.password:
            return None
    return purl, ptok, got


def _multipart(campos: list[tuple[str, str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----Terralia{secrets.token_hex(12)}"
    piezas: list[bytes] = []
    for nombre, nombre_archivo, contenido, tipo in campos:
        piezas.append(f"--{boundary}\r\n".encode())
        if nombre_archivo:
            piezas.append(
                f'Content-Disposition: form-data; name="{nombre}"; '
                f'filename="{nombre_archivo}"\r\n'
                f"Content-Type: {tipo}\r\n\r\n".encode()
            )
            piezas.append(contenido)
        else:
            piezas.append(
                f'Content-Disposition: form-data; name="{nombre}"\r\n\r\n'.encode()
            )
            piezas.append(contenido)
        piezas.append(b"\r\n")
    piezas.append(f"--{boundary}--\r\n".encode())
    return b"".join(piezas), f"multipart/form-data; boundary={boundary}"


async def _etiquetas(purl: str, ptok: str) -> list[int]:
    cabeceras = {"authorization": f"Token {ptok}"}
    async with httpx.AsyncClient(
        timeout=TIMEOUT_PAPERLESS, follow_redirects=False
    ) as http:
        existentes: list[dict[str, Any]] = []
        try:
            respuesta = await http.get(
                purl + "/api/tags/?page_size=200", headers=cabeceras
            )
            if respuesta.is_success:
                datos = respuesta.json()
                if isinstance(datos, dict) and isinstance(datos.get("results"), list):
                    existentes = datos["results"]
        except (httpx.HTTPError, ValueError):
            existentes = []
        por_nombre = {
            etiqueta.get("name"): etiqueta.get("id")
            for etiqueta in existentes
            if isinstance(etiqueta, dict)
        }
        ids: list[int] = []
        for nombre in ETIQUETAS_PAPERLESS:
            identificador = por_nombre.get(nombre)
            if identificador is None:
                respuesta = await http.post(
                    purl + "/api/tags/",
                    headers={**cabeceras, "content-type": "application/json"},
                    json={"name": nombre, "colour": 1},
                )
                if respuesta.is_success:
                    creada = respuesta.json()
                    if isinstance(creada, dict):
                        identificador = creada.get("id")
            if isinstance(identificador, int):
                ids.append(identificador)
        return ids


async def archivar(db: Session, evidencia_id: Any) -> list[dict[str, Any]]:
    evidencia = _obtener(db, evidencia_id)
    if not evidencia.certificado_id:
        raise ErrorApi(
            400,
            "SIN_CERTIFICADO",
            "La evidencia no tiene un certificado que archivar.",
        )
    config = _config_archivo()
    if config is None:
        raise ErrorApi(
            501,
            "ARCHIVO_NO_CONFIGURADO",
            "El archivo histórico necesita PAPERLESS_URL, PAPERLESS_TOKEN y "
            "GOTENBERG_URL en el servidor. El certificado queda accesible por "
            "el conector (html/json) y en el dossier.",
        )
    purl, ptok, got = config
    try:
        html = await cliente.llamar(
            "GET",
            f"/official/certificates/{evidencia.certificado_id}.html",
            timeout=cliente.TIMEOUT_DESCARGA_CERTIFICADO,
        )
        if len(html.texto.encode("utf-8")) > MAX_HTML_CERTIFICADO:
            raise ValueError("certificado demasiado grande")
        cuerpo, tipo = _multipart(
            [
                (
                    "files",
                    "index.html",
                    html.texto.encode("utf-8"),
                    "text/html; charset=utf-8",
                )
            ]
        )
        async with httpx.AsyncClient(
            timeout=TIMEOUT_GOTENBERG, follow_redirects=False
        ) as http:
            respuesta = await http.post(
                got + "/forms/chromium/convert/html",
                headers={"content-type": tipo},
                content=cuerpo,
            )
            if not respuesta.is_success:
                raise ValueError("gotenberg")
            pdf = respuesta.content
        if not pdf or len(pdf) > MAX_PDF:
            raise ValueError("pdf")

        etiquetas = await _etiquetas(purl, ptok)
        titulo = f"Certificado documental {evidencia.norm_id or ''}"
        if evidencia.article:
            titulo += f" art. {evidencia.article}"
        partes: list[tuple[str, str, bytes, str]] = [
            (
                "document",
                f"certificado-{evidencia.certificado_id[:12]}.pdf",
                pdf,
                "application/pdf",
            ),
            ("title", "", titulo.encode("utf-8"), "text/plain"),
        ]
        partes.extend(
            ("tags", "", str(etiqueta).encode("utf-8"), "text/plain")
            for etiqueta in etiquetas
        )
        cuerpo, tipo = _multipart(partes)
        async with httpx.AsyncClient(
            timeout=TIMEOUT_SUBIDA, follow_redirects=False
        ) as http:
            respuesta = await http.post(
                purl + "/api/documents/post_document/",
                headers={
                    "authorization": f"Token {ptok}",
                    "content-type": tipo,
                },
                content=cuerpo,
            )
            if not respuesta.is_success:
                raise ValueError("paperless")
            papel = respuesta.text.strip().strip('"')
    except ErrorApi as error:
        if error.codigo in {"URBALEX_NO_CONFIGURADO", "URBALEX_TIMEOUT"}:
            raise ErrorApi(
                502,
                "ARCHIVO_FALLIDO",
                "No se pudo obtener el certificado del conector.",
            ) from None
        raise
    except Exception:  # noqa: BLE001 - el detalle interno no se expone
        raise ErrorApi(
            502,
            "ARCHIVO_FALLIDO",
            "El archivo histórico no pudo completarse; el certificado sigue "
            "accesible por el conector y en el dossier.",
        ) from None

    entrada = {
        "papel": papel,
        "t": datetime.now(UTC).isoformat(),
        "certificado_id": evidencia.certificado_id,
        "pdf_kb": max(1, round(len(pdf) / 1024)),
    }
    evidencia.archivo = [*(evidencia.archivo or []), entrada]
    db.commit()
    db.refresh(evidencia)
    return evidencia.archivo
