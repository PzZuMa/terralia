"""Proxy autorizado al sidecar BCF y utilidades de propiedad (EX-12).

El sidecar ``obra-bcf-core`` es un **servicio externo** (BCF-API 3.0 +
ifcopenshell). No viaja en Docker ni se leen sus ficheros locales: se configura
con ``BCF_CORE_URL`` + ``BCF_CORE_KEY``. Sin configuración, todo ``/api/bcf/*``
responde 503 ``BCF_NO_CONFIGURADO`` y el resto de la aplicación sigue igual.

Reglas de autorización:

* el asiento sale siempre de la sesión (nunca de la query ni del cuerpo);
* solo se proxya el contrato de rutas: ``/estado``, ``/ifc/*`` y
  ``/3.0/*`` (las incidencias siempre anidadas por proyecto);
* el proyecto debe existir en ``proyectos`` y ser del asiento; ajeno o
  inexistente → 404 ``PROYECTO_NO_EXISTE``;
* el modelo debe estar registrado en ``bcf_modelos`` para el asiento; ajeno o
  inexistente → 404 ``MODELO_NO_ENCONTRADO``;
* la clave del sidecar nunca sale al cliente, ni se escribe en logs ni en el
  ledger.

La normalización QTO → Mediciones se hace en servidor: el navegador recibe
``{etiqueta, cantidad, unidad, guid, origen, ref, precio}`` ya calculado y no
reproduce la prioridad de unidades ni la escala.
"""

from __future__ import annotations

import json
import math
import os
import re
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx2 as httpx
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errores import ErrorApi
from app.models.bcf_ex12 import BcfModelo
from app.models.mesa_ex10 import Proyecto

TIMEOUT_SEGUNDOS = 180.0
TIMEOUT_CORTO_SEGUNDOS = 10.0
MAX_CUERPO = 25 * 1024 * 1024
MOTOR = "obra-bcf-core (sidecar externo, BCF-API 3.0)"
MODELO_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
LARGO_NOMBRE = 120

# Prioridad de cantidad por partida (misma que la fuente): la primera clave
# presente gana; el exponente sirve para aplicar ``unit_scale``.
PRIORIDAD_QTO: tuple[tuple[str, str, int], ...] = (
    ("NetVolume", "m³", 3),
    ("GrossVolume", "m³", 3),
    ("BboxVolume", "m³", 3),
    ("NetArea", "m²", 2),
    ("GrossArea", "m²", 2),
    ("BboxFootprintArea", "m²", 2),
    ("Length", "m", 1),
    ("BboxLength", "m", 1),
    ("Height", "m", 1),
    ("BboxHeight", "m", 1),
    ("Width", "m", 1),
    ("BboxWidth", "m", 1),
)


def configuracion() -> tuple[str, str] | None:
    """URL y clave del sidecar, o ``None`` si no está configurado.

    Se lee del entorno en cada llamada (los tests lo redirigen sin recargar
    ``settings``) y se valida el esquema para no aceptar URLs raras.
    """
    url = (os.environ.get("BCF_CORE_URL") or settings.BCF_CORE_URL or "").strip()
    clave = (
        os.environ.get("BCF_CORE_KEY") or settings.BCF_CORE_KEY or ""
    ).strip()
    if not url or not clave:
        return None
    partes = urlparse(url)
    if partes.scheme not in {"http", "https"} or not partes.netloc:
        return None
    return url.rstrip("/"), clave


def _sin_configuracion() -> ErrorApi:
    return ErrorApi(
        503,
        "BCF_NO_CONFIGURADO",
        "El sidecar BIM no está configurado (BCF_CORE_URL/BCF_CORE_KEY). "
        "El resto de la aplicación funciona sin coordinación BCF.",
    )


def exigir_configurado() -> None:
    """Sin sidecar, toda la superficie BCF responde 503 antes de mirar datos."""
    if configuracion() is None:
        raise _sin_configuracion()


async def llamar(
    metodo: str,
    ruta: str,
    *,
    cabeceras: dict[str, str] | None = None,
    cuerpo: bytes | None = None,
    query: str = "",
    timeout: float | None = None,
) -> httpx.Response:
    """Llama al sidecar con la clave en cabecera y traduce fallos de red a 503."""
    config = configuracion()
    if config is None:
        raise _sin_configuracion()
    base, clave = config
    url = base + ruta + (f"?{query}" if query else "")
    enviadas = {"X-API-Key": clave}
    if cabeceras:
        enviadas.update(cabeceras)
    try:
        async with httpx.AsyncClient(timeout=timeout or TIMEOUT_SEGUNDOS) as cliente:
            return await cliente.request(
                metodo, url, headers=enviadas, content=cuerpo
            )
    except httpx.TimeoutException:
        raise ErrorApi(
            503,
            "BCF_NO_DISPONIBLE",
            "El sidecar BIM no responde (timeout).",
        ) from None
    except httpx.HTTPError:
        # No se incluye la URL: podría llevar credenciales en el userinfo.
        raise ErrorApi(
            503, "BCF_NO_DISPONIBLE", "El sidecar BIM no está disponible."
        ) from None


def respuesta_proxy(respuesta: httpx.Response) -> Response:
    tipo = respuesta.headers.get("content-type") or "application/json; charset=utf-8"
    return Response(
        content=respuesta.content,
        status_code=respuesta.status_code,
        headers={"Content-Type": tipo, "Cache-Control": "no-store"},
    )


def json_sidecar(respuesta: httpx.Response) -> Any:
    try:
        return respuesta.json()
    except ValueError:
        raise ErrorApi(
            502, "BCF_RESPUESTA_INVALIDA", "El sidecar devolvió una respuesta ilegible."
        ) from None


# ---------------------------------------------------------------------------
# Propiedad
# ---------------------------------------------------------------------------


def proyecto_propio(db: Session, asiento_id: uuid.UUID, proyecto_id: Any) -> uuid.UUID:
    try:
        valor = uuid.UUID(str(proyecto_id))
    except (TypeError, ValueError, AttributeError):
        raise ErrorApi(404, "PROYECTO_NO_EXISTE") from None
    existe = db.execute(
        select(Proyecto.id).where(
            Proyecto.id == valor, Proyecto.asiento_id == asiento_id
        )
    ).scalar_one_or_none()
    if existe is None:
        raise ErrorApi(404, "PROYECTO_NO_EXISTE")
    return existe


def modelo_propio(db: Session, model_id: str) -> BcfModelo:
    if not MODELO_RE.fullmatch(model_id or ""):
        raise ErrorApi(404, "MODELO_NO_ENCONTRADO")
    modelo = db.execute(
        select(BcfModelo).where(BcfModelo.model_id == model_id)
    ).scalar_one_or_none()
    if modelo is None:
        raise ErrorApi(404, "MODELO_NO_ENCONTRADO")
    return modelo


def modelos_propios(db: Session) -> set[str]:
    return set(db.execute(select(BcfModelo.model_id)).scalars())


def _nombre(datos: dict[str, Any]) -> str:
    for clave in ("name", "nombre", "project_name"):
        valor = datos.get(clave)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()[:LARGO_NOMBRE]
    return "Modelo IFC"


def registrar_modelo(
    db: Session, asiento_id: uuid.UUID, datos: Any
) -> BcfModelo:
    """Registra la propiedad del modelo tras una subida correcta al sidecar."""
    if not isinstance(datos, dict):
        raise ErrorApi(
            502, "BCF_RESPUESTA_INVALIDA", "El sidecar no devolvió el modelo creado."
        )
    model_id = str(datos.get("model_id") or "").strip()
    if not MODELO_RE.fullmatch(model_id):
        raise ErrorApi(
            502, "BCF_RESPUESTA_INVALIDA", "El sidecar no devolvió un model_id válido."
        )
    existente = db.execute(
        select(BcfModelo).where(BcfModelo.model_id == model_id)
    ).scalar_one_or_none()
    if existente is not None:
        if existente.asiento_id != asiento_id:
            raise ErrorApi(409, "MODELO_YA_REGISTRADO")
        return existente

    try:
        conteo = int(datos.get("element_count") or 0)
    except (TypeError, ValueError):
        conteo = 0
    modelo = BcfModelo(
        model_id=model_id,
        asiento_id=asiento_id,
        nombre=_nombre(datos),
        schema=str(datos.get("schema") or "")[:80],
        element_count=max(conteo, 0),
    )
    db.add(modelo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existente = db.execute(
            select(BcfModelo).where(BcfModelo.model_id == model_id)
        ).scalar_one_or_none()
        if existente is None or existente.asiento_id != asiento_id:
            raise ErrorApi(409, "MODELO_YA_REGISTRADO") from None
        return existente
    db.refresh(modelo)
    return modelo


# ---------------------------------------------------------------------------
# Normalización QTO → Mediciones
# ---------------------------------------------------------------------------


def _cantidad_elegida(
    cantidades: dict[str, Any],
) -> tuple[str, str, int, float] | None:
    for clave, unidad, potencia in PRIORIDAD_QTO:
        for nombre, bruto in cantidades.items():
            if clave not in str(nombre):
                continue
            if isinstance(bruto, bool):
                continue
            try:
                valor = float(bruto)
            except (TypeError, ValueError):
                continue
            if math.isfinite(valor):
                return str(nombre), unidad, potencia, valor
    return None


def qto_a_mediciones(model_id: str, datos: Any) -> dict[str, Any]:
    """Convierte las filas QTO del sidecar en ítems listos para Mediciones."""
    if not isinstance(datos, dict):
        raise ErrorApi(502, "BCF_RESPUESTA_INVALIDA")
    filas = datos.get("rows")
    if not isinstance(filas, list):
        raise ErrorApi(502, "BCF_RESPUESTA_INVALIDA")
    try:
        escala = float(datos.get("unit_scale") or 1)
    except (TypeError, ValueError):
        escala = 1.0
    if not math.isfinite(escala) or escala <= 0:
        escala = 1.0

    items: list[dict[str, Any]] = []
    saltadas = 0
    vistos: set[str] = set()
    for indice, fila in enumerate(filas):
        if not isinstance(fila, dict):
            saltadas += 1
            continue
        cantidades = fila.get("quantities")
        elegida = (
            _cantidad_elegida(cantidades)
            if isinstance(cantidades, dict)
            else None
        )
        if elegida is None:
            saltadas += 1
            continue
        _nombre_cantidad, unidad, potencia, valor = elegida
        cantidad = round(valor * math.pow(escala, potencia), 3)
        guid = str(fila.get("guid") or "").strip()
        referencia = f"ifc:{model_id}:{guid or indice}"
        if referencia in vistos:
            saltadas += 1
            continue
        vistos.add(referencia)
        clase = str(fila.get("ifc_class") or "IfcElement")
        nombre = str(fila.get("name") or "").strip()
        items.append(
            {
                "etiqueta": clase + (f" · {nombre}" if nombre else ""),
                "cantidad": cantidad,
                "unidad": unidad,
                "guid": guid or None,
                "origen": "ifc",
                "ref": referencia,
                "precio": 0,
            }
        )

    return {
        "model_id": model_id,
        "unit_scale": escala,
        "items": items,
        "saltadas": saltadas,
    }


# ---------------------------------------------------------------------------
# Utilidades de petición
# ---------------------------------------------------------------------------


def cuerpo_json(cuerpo: bytes) -> dict[str, Any]:
    try:
        datos = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorApi(
            422, "BCF_PETICION_INVALIDA", "El cuerpo no es JSON válido."
        ) from None
    if not isinstance(datos, dict):
        raise ErrorApi(
            422, "BCF_PETICION_INVALIDA", "El cuerpo JSON debe ser un objeto."
        )
    return datos


def validar_modelos_del_cuerpo(
    db: Session, datos: dict[str, Any]
) -> None:
    """Valida los modelos referenciados por el cuerpo (clash, topics)."""
    for clave in ("a", "b"):
        bloque = datos.get(clave)
        if isinstance(bloque, dict) and bloque.get("model"):
            modelo_propio(db, str(bloque["model"]))
    if datos.get("ifc_model_id"):
        modelo_propio(db, str(datos["ifc_model_id"]))


async def asegurar_proyecto_sidecar(proyecto_id: str) -> None:
    """Crea el proyecto en el sidecar si aún no existe (idempotente).

    Es la misma garantía que daba el servidor de la fuente antes de crear un
    topic: el proyecto BCF nace con el uso BIM, sin pedir al cliente que lo
    cree. Si la comprobación falla, el reenvío devolverá el error real.
    """
    try:
        listado = await llamar(
            "GET", "/bcf/3.0/projects", timeout=TIMEOUT_CORTO_SEGUNDOS
        )
        if listado.status_code != 200:
            return
        proyectos = json_sidecar(listado)
        if isinstance(proyectos, list) and any(
            isinstance(proyecto, dict)
            and str(proyecto.get("project_id")) == proyecto_id
            for proyecto in proyectos
        ):
            return
        await llamar(
            "POST",
            "/bcf/3.0/projects",
            cabeceras={"Content-Type": "application/json"},
            cuerpo=json.dumps(
                {"project_id": proyecto_id, "name": f"Obra {proyecto_id[:8]}"}
            ).encode("utf-8"),
            timeout=TIMEOUT_CORTO_SEGUNDOS,
        )
    except ErrorApi:
        # El reenvío principal dará el error definitivo.
        return
