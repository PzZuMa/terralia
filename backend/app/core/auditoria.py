"""Ledger de auditoría append-only con cadena de hashes (GD5).

Forma canónica (contrato fijado por ``tests/test_ledger.py``)
-------------------------------------------------------------

Cada evento se hashea así::

    event_hash = sha256(prev_hash || json_canonico(campos)).hexdigest()

donde ``campos`` contiene exactamente, con ``None`` convertido a ``null``:

* ``ts``: ISO-8601 UTC con milisegundos y sufijo ``Z``
  (``2026-10-21T10:15:30.123Z``);
* ``request_id``, ``asiento_id`` y ``actor_id``: UUID en forma canónica
  (minúsculas con guiones), o ``null``;
* ``evento`` (``intent``/``result``), ``metodo``, ``ruta``, ``estado``
  (``null`` en el intent), ``modulo`` y ``payload``.

El JSON canónico ordena las claves recursivamente, usa ``","`` y ``":"`` sin
espacios, codifica en UTF-8 con ``ensure_ascii=False`` y prohíbe ``NaN``/
``Infinity``. ``seq`` queda fuera del hash: es orden de almacenamiento, no
contenido del evento. ``prev_hash`` y ``event_hash`` tampoco entran (son la
entrada y la salida del cálculo).

Append y concurrencia
---------------------

La escritura toma un advisory lock transaccional global, lee la cabeza de la
cadena y solo entonces inserta. Dos peticiones concurrentes no pueden leer el
mismo ``prev_hash``; además, ``prev_hash`` y ``event_hash`` son únicos en la
tabla, de modo que una bifurcación es imposible incluso fuera de este servicio.

Límite de confianza
-------------------

La app escribe como ``terralia_app`` (sin UPDATE/DELETE). El propietario de la
tabla puede re-concederse privilegios y desactivar el trigger: un DDL así no se
puede impedir desde la propia base. Lo que sí garantiza el ledger es
**evidencia**: cualquier reescritura de eventos hace que ``verificar_cadena``
devuelva ``ok=False`` con ``roto_en`` en la posición alterada.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database.base import SessionLocal
from app.database.rls import RUNTIME_ROLE
from app.models.auditoria import AuditoriaEvento

GENESIS = "GENESIS"
EVENTO_INTENT = "intent"
EVENTO_RESULT = "result"
EVENTO_ORIGEN_HISTORICO = "audit.jsonl"
METODOS_AUDITADOS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# Clave estable del advisory lock que serializa los appends del ledger global.
ADVISORY_LOCK_KEY = 0x54455252414C4941  # "TERRALIA" en ASCII


def timestamp_canonico(ts: datetime) -> str:
    """``2026-10-21T10:15:30.123Z``: UTC, milisegundos, sufijo Z."""
    return ts.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def json_canonico(campos: dict[str, Any]) -> str:
    return json.dumps(
        campos,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def calcular_hash(prev_hash: str, campos: dict[str, Any]) -> str:
    return hashlib.sha256((prev_hash + json_canonico(campos)).encode("utf-8")).hexdigest()


def _campos(
    *,
    ts: datetime,
    request_id: uuid.UUID,
    evento: str,
    metodo: str,
    ruta: str,
    estado: int | None,
    asiento_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    modulo: str | None,
    payload: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "ts": timestamp_canonico(ts),
        "request_id": str(request_id),
        "evento": evento,
        "metodo": metodo,
        "ruta": ruta,
        "estado": estado,
        "asiento_id": str(asiento_id) if asiento_id else None,
        "actor_id": str(actor_id) if actor_id else None,
        "modulo": modulo,
        "payload": payload or {},
    }


def _campos_de_fila(fila: AuditoriaEvento) -> dict[str, Any]:
    return _campos(
        ts=fila.ts,
        request_id=fila.request_id,
        evento=fila.evento,
        metodo=fila.metodo,
        ruta=fila.ruta,
        estado=fila.estado,
        asiento_id=fila.asiento_id,
        actor_id=fila.actor_id,
        modulo=fila.modulo,
        payload=fila.payload,
    )


def _ahora() -> datetime:
    """Ahora en UTC truncado a milisegundos (lo que se serializa en el hash)."""
    ahora = datetime.now(UTC)
    return ahora.replace(microsecond=(ahora.microsecond // 1000) * 1000)


@contextmanager
def _abrir_ledger() -> Iterator[Session]:
    """Sesión con el rol de ejecución: solo INSERT/SELECT sobre el ledger."""
    db = SessionLocal()
    try:
        db.execute(text(f"SET LOCAL ROLE {RUNTIME_ROLE}"))
        yield db
    finally:
        db.close()


def append_evento(
    *,
    evento: str,
    request_id: uuid.UUID,
    metodo: str,
    ruta: str,
    estado: int | None = None,
    asiento_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    modulo: str | None = None,
    payload: dict[str, Any] | None = None,
) -> str:
    """Añade un evento al final de la cadena y devuelve su ``event_hash``.

    Lanza si no se puede escribir: el llamador decide abortar la operación
    (fail-closed en el middleware para el intent).
    """
    if evento not in (EVENTO_INTENT, EVENTO_RESULT):
        raise ValueError(f"evento inválido: {evento!r}")
    if metodo not in METODOS_AUDITADOS:
        raise ValueError(f"método no auditable: {metodo!r}")

    ts = _ahora()
    campos = _campos(
        ts=ts,
        request_id=request_id,
        evento=evento,
        metodo=metodo,
        ruta=ruta,
        estado=estado,
        asiento_id=asiento_id,
        actor_id=actor_id,
        modulo=modulo,
        payload=payload,
    )

    with _abrir_ledger() as db:
        try:
            db.execute(
                text("SELECT pg_advisory_xact_lock(:clave)"),
                {"clave": ADVISORY_LOCK_KEY},
            )
            prev_hash = (
                db.scalar(
                    select(AuditoriaEvento.event_hash)
                    .order_by(AuditoriaEvento.seq.desc())
                    .limit(1)
                )
                or GENESIS
            )
            event_hash = calcular_hash(prev_hash, campos)
            db.add(
                AuditoriaEvento(
                    ts=ts,
                    request_id=request_id,
                    evento=evento,
                    metodo=metodo,
                    ruta=ruta,
                    estado=estado,
                    asiento_id=asiento_id,
                    actor_id=actor_id,
                    modulo=modulo,
                    payload=campos["payload"],
                    prev_hash=prev_hash,
                    event_hash=event_hash,
                )
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
    return event_hash


# ---------------------------------------------------------------------------
# Re-encadenado de un histórico ya canónico (importación EX-23)
# ---------------------------------------------------------------------------


def _lotes(request_ids: Sequence[uuid.UUID], tamano: int = 1000):
    for inicio in range(0, len(request_ids), tamano):
        yield request_ids[inicio : inicio + tamano]


def _historicos_existentes(db: Session, request_ids: Sequence[uuid.UUID]) -> set:
    existentes: set[uuid.UUID] = set()
    for lote in _lotes(request_ids):
        existentes.update(
            db.scalars(
                select(AuditoriaEvento.request_id).where(
                    AuditoriaEvento.request_id.in_(lote),
                    AuditoriaEvento.payload["origen"].astext
                    == EVENTO_ORIGEN_HISTORICO,
                )
            )
        )
    return existentes


def _historicos_en_conflicto(db: Session, request_ids: Sequence[uuid.UUID]) -> int:
    total = 0
    for lote in _lotes(request_ids):
        total += (
            db.scalar(
                select(func.count())
                .select_from(AuditoriaEvento)
                .where(
                    AuditoriaEvento.request_id.in_(lote),
                    func.coalesce(
                        AuditoriaEvento.payload["origen"].astext, ""
                    )
                    != EVENTO_ORIGEN_HISTORICO,
                )
            )
            or 0
        )
    return total


def append_eventos_historicos(
    eventos: Sequence[dict[str, Any]],
    *,
    aplicar: bool = True,
) -> dict[str, int]:
    """Añade un lote histórico ya validado y canónico al final de la cadena.

    Cada elemento debe traer ``ts`` (``datetime``), ``request_id``,
    ``evento``, ``metodo``, ``ruta``, ``estado``, ``asiento_id``,
    ``actor_id``, ``modulo`` y ``payload``. La función no interpreta el
    histórico: eso es responsabilidad del importador, que solo le pasa eventos
    conformes con el contrato del ledger.

    La idempotencia se apoya en un ``request_id`` determinista (el importador
    lo deriva del hash legacy) y en ``payload["origen"] = "audit.jsonl"``. El
    advisory lock y la lectura del head se hacen en la misma transacción que
    los INSERT, de modo que dos importaciones concurrentes no bifurcan la
    cadena. Con ``aplicar=False`` solo cuenta lo que ya existe y lo que
    faltaría.
    """
    if not eventos:
        return {"insertados": 0, "ya_importados": 0, "a_importar": 0}

    request_ids = [evento["request_id"] for evento in eventos]
    with _abrir_ledger() as db:
        try:
            if aplicar:
                db.execute(
                    text("SELECT pg_advisory_xact_lock(:clave)"),
                    {"clave": ADVISORY_LOCK_KEY},
                )
            conflictos = _historicos_en_conflicto(db, request_ids)
            if conflictos:
                raise ValueError(
                    "request_id histórico ya usado por un evento que no procede "
                    f"de {EVENTO_ORIGEN_HISTORICO}"
                )
            existentes = _historicos_existentes(db, request_ids)
            if not aplicar:
                db.rollback()
                return {
                    "insertados": 0,
                    "ya_importados": len(existentes),
                    "a_importar": len(eventos) - len(existentes),
                }

            prev_hash = (
                db.scalar(
                    select(AuditoriaEvento.event_hash)
                    .order_by(AuditoriaEvento.seq.desc())
                    .limit(1)
                )
                or GENESIS
            )
            insertados = 0
            for evento in eventos:
                if evento["request_id"] in existentes:
                    continue
                campos = _campos(
                    ts=evento["ts"],
                    request_id=evento["request_id"],
                    evento=evento["evento"],
                    metodo=evento["metodo"],
                    ruta=evento["ruta"],
                    estado=evento["estado"],
                    asiento_id=evento["asiento_id"],
                    actor_id=evento["actor_id"],
                    modulo=evento["modulo"],
                    payload=evento["payload"],
                )
                event_hash = calcular_hash(prev_hash, campos)
                db.add(
                    AuditoriaEvento(
                        ts=evento["ts"],
                        request_id=evento["request_id"],
                        evento=evento["evento"],
                        metodo=evento["metodo"],
                        ruta=evento["ruta"],
                        estado=evento["estado"],
                        asiento_id=evento["asiento_id"],
                        actor_id=evento["actor_id"],
                        modulo=evento["modulo"],
                        payload=campos["payload"],
                        prev_hash=prev_hash,
                        event_hash=event_hash,
                    )
                )
                prev_hash = event_hash
                insertados += 1
            db.commit()
        except Exception:
            db.rollback()
            raise

    return {
        "insertados": insertados,
        "ya_importados": len(existentes),
        "a_importar": len(eventos) - len(existentes) - insertados,
    }


def _leer_eventos(ultimos: int | None = None) -> list[AuditoriaEvento]:
    with _abrir_ledger() as db:
        consulta = select(AuditoriaEvento).order_by(AuditoriaEvento.seq)
        if ultimos is not None:
            cola = (
                select(AuditoriaEvento.seq)
                .order_by(AuditoriaEvento.seq.desc())
                .limit(ultimos)
                .subquery()
            )
            consulta = consulta.where(AuditoriaEvento.seq.in_(select(cola.c.seq)))
        return list(db.scalars(consulta))


def _verificar_filas(
    filas: list[AuditoriaEvento], prev_inicial: str
) -> dict[str, Any]:
    prev = prev_inicial
    for posicion, fila in enumerate(filas, start=1):
        if fila.prev_hash != prev:
            return {"ok": False, "roto_en": posicion}
        if fila.event_hash != calcular_hash(prev, _campos_de_fila(fila)):
            return {"ok": False, "roto_en": posicion}
        prev = fila.event_hash
    return {"ok": True, "eventos": len(filas)}


def verificar_cadena(ultimos: int | None = None) -> dict[str, Any]:
    """Verifica la cadena completa (o solo las últimas ``ultimos`` filas).

    En la verificación completa la primera fila debe encadenar con ``GENESIS``.
    En una verificación parcial se arranca desde el ``prev_hash`` de la primera
    fila seleccionada, como hacía el sistema anterior con su ventana de N.
    """
    filas = _leer_eventos(ultimos)
    if not filas:
        return {"ok": True, "eventos": 0}
    prev_inicial = GENESIS if ultimos is None else filas[0].prev_hash
    return _verificar_filas(filas, prev_inicial)


def total_eventos() -> int:
    with _abrir_ledger() as db:
        return db.scalar(select(func.count()).select_from(AuditoriaEvento)) or 0


def resumen() -> dict[str, Any]:
    """Resumen para ``GET /api/audit``: recuento y estado, nunca filas crudas.

    Lee la tabla una sola vez para que el recuento y la verificación
    correspondan a la misma foto de la cadena.
    """
    filas = _leer_eventos()
    return {"eventos": len(filas), "cadena": _verificar_filas(filas, GENESIS)}
