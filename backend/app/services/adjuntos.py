"""Adjuntos del diario en disco (EX-07).

El legacy guardaba las fotos como dataURL dentro de la entrada y el tope de
3 MB era la única defensa. El plan de exportación manda adjuntos en disco con
la ruta registrada en tabla; este servicio implementa esa adaptación:

* el dataURL se decodifica y el MIME se valida por *magic bytes* (JPEG, PNG o
  WebP), no por lo que declare el cliente;
* el nombre del fichero lo genera el servidor (UUID + extensión real); el
  nombre del cliente solo se conserva como dato de presentación, nunca se usa
  para construir una ruta;
* las rutas guardadas son relativas al directorio ``DIARIO_ADJUNTOS_DIR``, que
  se lee en cada llamada para que los tests puedan redirigirlo;
* al reemplazar o borrar una entrada se eliminan los ficheros que sobran.
"""

from __future__ import annotations

import base64
import binascii
import logging
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.config import settings
from app.core.errores import ErrorApi
from app.models.oficina_ex07 import DiarioAdjunto

logger = logging.getLogger(__name__)

MAX_FOTOS = 3
MIMES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
FIRMAS = (
    ("image/jpeg", b"\xff\xd8\xff"),
    ("image/png", b"\x89PNG\r\n\x1a\n"),
)


class FotoInvalida(ValueError):
    """Foto descartable: la API responde 422 y la importación la omite."""


@dataclass(frozen=True)
class FotoPreparada:
    nombre: str | None
    contenido: bytes
    mime: str
    extension: str


def directorio_adjuntos() -> Path:
    """Lee el ajuste en cada llamada (los tests lo redirigen con monkeypatch)."""
    return Path(os.environ.get("DIARIO_ADJUNTOS_DIR") or settings.DIARIO_ADJUNTOS_DIR)


def _mime_real(contenido: bytes) -> tuple[str, str] | None:
    for mime, firma in FIRMAS:
        if contenido.startswith(firma):
            return mime, MIMES[mime]
    if (
        len(contenido) >= 12
        and contenido[:4] == b"RIFF"
        and contenido[8:12] == b"WEBP"
    ):
        return "image/webp", MIMES["image/webp"]
    return None


def _decodificar(datos: str) -> bytes:
    if not isinstance(datos, str) or "," not in datos:
        raise FotoInvalida("dataURL inválido")
    cabecera, payload = datos.split(",", 1)
    if not cabecera.lower().startswith("data:image/") or ";base64" not in cabecera.lower():
        raise FotoInvalida("dataURL inválido")
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise FotoInvalida("base64 inválido") from exc


def preparar_foto(foto) -> FotoPreparada:
    contenido = _decodificar(getattr(foto, "datos", None))
    if not contenido:
        raise FotoInvalida("foto vacía")
    real = _mime_real(contenido)
    if real is None:
        raise FotoInvalida("formato de imagen no admitido")
    mime, extension = real
    nombre = getattr(foto, "nombre", None)
    return FotoPreparada(
        nombre=str(nombre) if nombre is not None else None,
        contenido=contenido,
        mime=mime,
        extension=extension,
    )


def preparar_fotos(fotos: list | None) -> list[FotoPreparada]:
    """Valida el conjunto completo antes de escribir nada (todo o nada)."""
    if fotos is None:
        return []
    if len(fotos) > MAX_FOTOS:
        raise ErrorApi(422, "FOTOS_DEMASIADAS")
    preparadas = []
    for foto in fotos:
        try:
            preparadas.append(preparar_foto(foto))
        except FotoInvalida as exc:
            raise ErrorApi(422, "FOTO_INVALIDA", str(exc)) from None
    return preparadas


def ruta_fisica(ruta_relativa: str, base: Path | None = None) -> Path:
    """Resuelve una ruta registrada sin permitir que escape del directorio."""
    raiz = (base or directorio_adjuntos()).resolve()
    destino = (raiz / ruta_relativa).resolve()
    if destino != raiz and raiz not in destino.parents:
        raise ValueError("ruta de adjunto fuera del directorio")
    return destino


def escribir_fotos(
    db,
    asiento_id: uuid.UUID,
    diario_id: uuid.UUID,
    preparadas: list[FotoPreparada],
    base: Path | None = None,
) -> list[DiarioAdjunto]:
    """Escribe los binarios y crea sus filas (sin commit)."""
    raiz = (base or directorio_adjuntos()).resolve()
    creados: list[DiarioAdjunto] = []
    escritos: list[Path] = []
    try:
        for preparada in preparadas:
            ruta_relativa = (
                f"{diario_id}/{uuid.uuid4().hex}{preparada.extension}"
            )
            destino = ruta_fisica(ruta_relativa, raiz)
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(preparada.contenido)
            escritos.append(destino)
            adjunto = DiarioAdjunto(
                id=uuid.uuid4(),
                asiento_id=asiento_id,
                diario_id=diario_id,
                nombre=preparada.nombre,
                ruta=ruta_relativa,
                mime=preparada.mime,
                bytes=len(preparada.contenido),
            )
            db.add(adjunto)
            creados.append(adjunto)
        db.flush()
    except Exception:
        for ruta in escritos:
            ruta.unlink(missing_ok=True)
        raise
    return creados


def borrar_ficheros(
    adjuntos: list[DiarioAdjunto], base: Path | None = None
) -> None:
    """Borra los binarios de las filas dadas; nunca falla por un fichero ausente."""
    raiz = (base or directorio_adjuntos()).resolve()
    for adjunto in adjuntos:
        try:
            destino = ruta_fisica(adjunto.ruta, raiz)
        except ValueError:
            logger.warning("Ruta de adjunto inválida en la base: %s", adjunto.ruta)
            continue
        destino.unlink(missing_ok=True)
        # El directorio por entrada se retira solo si queda vacío: en un PUT que
        # reemplaza fotos puede contener ya los ficheros nuevos.
        try:
            destino.parent.rmdir()
        except OSError:
            pass


def url_adjunto(diario_id: uuid.UUID, adjunto_id: uuid.UUID) -> str:
    return f"/api/oficina/diarioobra/{diario_id}/adjuntos/{adjunto_id}"
