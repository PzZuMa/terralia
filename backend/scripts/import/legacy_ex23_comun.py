"""Utilidades compartidas por los importadores de EX-23.

No es un paquete de negocio: solo conversión de valores, ids estables,
recuentos y checksums. La lógica de cada colección vive en su importador y la
orquestación en ``legacy_ex23.py``. El directorio ``scripts/import`` no puede
llamarse ``import`` como paquete de Python; por eso los módulos se cargan por
ruta o se importan con el directorio en ``sys.path``.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

NAMESPACE = uuid.NAMESPACE_URL
PREFIJO = "terralia:ex23"
MAX_TEXTO = 4000


class Invalido(Exception):
    """Fila descartada: se cuenta y se informa, no tumba la importación."""


class CadenaLegacyRota(Exception):
    """La cadena legacy no verifica: no se escribe nada."""

    def __init__(self, roto_en: int, motivo: str, fichero: str) -> None:
        self.roto_en = roto_en
        self.motivo = motivo
        self.fichero = fichero
        super().__init__(f"cadena legacy rota en {roto_en}: {motivo}")


def stats(extra: tuple[str, ...] = ()) -> dict[str, int]:
    base = {
        "leidos": 0,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    for clave in extra:
        base[clave] = 0
    return base


def uuid_estable(*partes: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, PREFIJO + ":" + ":".join(str(p) for p in partes))


def id_legacy(valor: Any, *partes: str, indice: int | None = None) -> uuid.UUID:
    if valor in (None, ""):
        if indice is None:
            raise Invalido("falta el id")
        return uuid_estable(*partes, str(indice))
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        return uuid_estable(*partes, str(valor))


def uuid_o_none(valor: Any) -> uuid.UUID | None:
    if valor in (None, ""):
        return None
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        return None


def texto(valor: Any, maximo: int | None = None) -> str | None:
    if valor is None:
        return None
    resultado = str(valor)
    if maximo is not None and len(resultado) > maximo:
        raise Invalido(f"texto de {len(resultado)} caracteres; máximo {maximo}")
    return resultado


def obligatorio(valor: Any, maximo: int | None = None) -> str:
    resultado = texto(valor, maximo)
    if resultado is None or not resultado.strip():
        raise Invalido("campo obligatorio vacío")
    return resultado.strip()


def fecha_hora(valor: Any, defecto: datetime | None = None) -> datetime | None:
    if valor in (None, ""):
        return defecto
    if not isinstance(valor, str):
        raise Invalido("fecha/hora no es texto")
    try:
        convertida = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError as exc:
        raise Invalido(f"fecha/hora inválida: {valor!r}") from exc
    return convertida if convertida.tzinfo else convertida.replace(tzinfo=UTC)


def dia(valor: Any) -> date | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError as exc:
        raise Invalido(f"fecha inválida: {valor!r}") from exc


def decimal(valor: Any) -> Decimal | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, bool):
        raise Invalido("importe booleano")
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError) as exc:
        raise Invalido(f"importe inválido: {valor!r}") from exc
    if not numero.is_finite():
        raise Invalido("importe no finito")
    return numero


def entero(valor: Any, defecto: int | None = None) -> int | None:
    if valor in (None, ""):
        return defecto
    if isinstance(valor, bool):
        raise Invalido("entero booleano")
    try:
        numero = int(valor)
    except (TypeError, ValueError) as exc:
        raise Invalido(f"entero inválido: {valor!r}") from exc
    return numero


def json_canonico(valor: Any) -> str:
    return json.dumps(
        valor,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
        default=str,
    )


def checksum(payload: Any) -> str:
    return hashlib.sha256(json_canonico(payload).encode("utf-8")).hexdigest()


def leer_json(ruta):
    if not ruta.is_file():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "INVALIDO"
