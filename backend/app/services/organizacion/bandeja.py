"""Bandeja de propuestas de la organización (EX-20).

Nada se escribe en la oficina hasta que una persona pulsa «Aplicar». La
bandeja es la única fuente de propuestas y el punto de integración con los
agentes (``encolar_externo``), sin una ruta HTTP nueva.

Concurrencia y dedupe:

* la fila ``org_estado`` se bloquea con ``SELECT ... FOR UPDATE`` durante el
  leer-modificar-escribir de la bandeja, de modo que 20 escritores concurrentes
  se serializan;
* el índice único parcial ``uq_org_bandeja_pendiente`` es la segunda barrera;
* el dedupe compara títulos normalizados contra los registros existentes
  (ignorando tareas hechas) y contra las propuestas pendientes, con la regla
  del legacy: si una de las dos no lleva expediente, el título basta.

``Aplicar`` revalida contra las tablas actuales, crea el registro con
``origen`` y devuelve ``registroId``. ``Descartar`` no escribe. Una doble
decisión responde 409 ``PROPUESTA_YA_DECIDIDA`` y una propuesta invalidada
(expediente borrado o registro ya creado) 409 ``PROPUESTA_YA_NO_VALIDA``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.oficina import Encargo, Expediente
from app.models.oficina_ex05 import Acta, Licencia, Orden
from app.models.oficina_ex06 import Leccion, Tarea
from app.models.organizacion_ex20 import OrgBandeja, OrgEstado
from app.services.ia.propuestas import sanear_propuesta
from app.services.organizacion.departamentos import norm

MAX_PROPUESTAS = 12
MAX_BANDEJA = 500

MODELOS: dict[str, type] = {
    "tareas": Tarea,
    "actas": Acta,
    "ordenes": Orden,
    "lecciones": Leccion,
    "licencias": Licencia,
    "encargos": Encargo,
}

CAMPOS_CAMEL = {
    "expedienteId": "expediente_id",
    "clienteId": "cliente_id",
}
CAMPOS_FECHA = {"fecha", "vence"}


def _titulo(item: dict[str, Any]) -> str | None:
    valor = item.get("titulo") or item.get("tramite")
    return str(valor) if valor else None


def clave_item(col: str, item: dict[str, Any]) -> str:
    titulo = _titulo(item)
    if titulo is None:
        titulo = (
            str(item.get("tipo") or "")
            + str(item.get("resumen") or item.get("descripcion") or item.get("detalle") or "")[:80]
        )
    expediente = str(item.get("expedienteId") or "")
    return f"{col}|{norm(titulo)}|{expediente}"[:600]


def _ya_existe(db: Session, col: str, item: dict[str, Any]) -> bool:
    titulo = _titulo(item)
    if not titulo:
        return False
    esperado = norm(titulo)
    expediente = item.get("expedienteId")
    for fila in db.scalars(select(MODELOS[col])):
        propio = norm(getattr(fila, "titulo", None) or getattr(fila, "tramite", None))
        if propio != esperado:
            continue
        if expediente and str(getattr(fila, "expediente_id", "") or "") != str(expediente):
            continue
        if col == "tareas" and (
            (getattr(fila, "estado", None) or "pendiente") == "hecha"
            or bool(getattr(fila, "hecha", False))
        ):
            continue
        return True
    return False


def _dup_pendiente(
    db: Session, asiento_id: uuid.UUID, col: str, item: dict[str, Any]
) -> bool:
    titulo = _titulo(item)
    if not titulo:
        return False
    esperado = norm(titulo)
    expediente = str(item.get("expedienteId") or "")
    filas = db.scalars(
        select(OrgBandeja).where(
            OrgBandeja.asiento_id == asiento_id,
            OrgBandeja.estado == "pendiente",
            OrgBandeja.col == col,
        )
    )
    for fila in filas:
        otro = fila.item if isinstance(fila.item, dict) else {}
        if norm(_titulo(otro)) != esperado:
            continue
        otro_expediente = str(otro.get("expedienteId") or "")
        if not otro_expediente or not expediente or otro_expediente == expediente:
            return True
    return False


def _limpiar_origen(origen: Any) -> dict[str, Any]:
    if not isinstance(origen, dict):
        return {}
    limpio: dict[str, Any] = {}
    for clave, valor in list(origen.items())[:8]:
        nombre = str(clave)[:40]
        if isinstance(valor, (str, int, float, bool)):
            limpio[nombre] = valor if isinstance(valor, (int, float, bool)) else str(valor)[:200]
    return limpio


def bloquear_estado(db: Session, asiento_id: uuid.UUID) -> OrgEstado:
    """Crea si falta y bloquea la fila de estado del asiento."""
    db.execute(
        pg_insert(OrgEstado)
        .values(asiento_id=asiento_id)
        .on_conflict_do_nothing(index_elements=[OrgEstado.asiento_id])
    )
    estado = db.scalar(
        select(OrgEstado)
        .where(OrgEstado.asiento_id == asiento_id)
        .with_for_update()
    )
    return estado


def _expedientes(db: Session) -> list[dict[str, Any]]:
    return [
        {"id": str(fila.id), "ref": fila.ref}
        for fila in db.scalars(select(Expediente))
    ]


def encolar(
    db: Session,
    asiento_id: uuid.UUID,
    departamento: str,
    origen: dict[str, Any],
    col: str,
    items: Any,
    *,
    ciclo_id: uuid.UUID | None = None,
    ahora: datetime | None = None,
) -> dict[str, int]:
    """Añade propuestas ya saneadas; devuelve cuántas entraron."""
    if col not in MODELOS:
        raise ErrorApi(400, "COL_INVALIDA")
    if not isinstance(items, list) or not items:
        return {"añadidas": 0}

    bloquear_estado(db, asiento_id)
    expedientes = _expedientes(db)
    hoy = (ahora or datetime.now(UTC)).date()
    origen_limpio = _limpiar_origen(origen)
    añadidas = 0

    for bruto in items[:MAX_PROPUESTAS]:
        if not isinstance(bruto, dict):
            continue
        limpios = sanear_propuesta(col, [bruto], expedientes, None, hoy)
        if not limpios:
            continue
        item = limpios[0]
        item["origen"] = (
            str(bruto.get("origen"))[:200]
            if str(bruto.get("origen") or "").startswith("agente:")
            else f"organizacion:{departamento}"
        )
        if _ya_existe(db, col, item) or _dup_pendiente(db, asiento_id, col, item):
            continue
        fila = OrgBandeja(
            id=uuid.uuid4(),
            asiento_id=asiento_id,
            ciclo_id=ciclo_id,
            departamento=departamento[:80],
            origen=origen_limpio,
            col=col,
            item=item,
            clave_dedupe=clave_item(col, item),
            estado="pendiente",
        )
        punto = db.begin_nested()
        try:
            db.add(fila)
            punto.commit()
        except IntegrityError:
            punto.rollback()
            continue
        añadidas += 1

    db.commit()
    return {"añadidas": añadidas}


def encolar_externo(
    db: Session,
    asiento_id: uuid.UUID,
    origen: dict[str, Any],
    col: str,
    items: Any,
    *,
    ahora: datetime | None = None,
) -> dict[str, int]:
    """Escritor de los agentes (EX-21): mismo lock y dedupe, sin ruta HTTP."""
    return encolar(
        db,
        asiento_id,
        "agente",
        origen,
        col,
        items,
        ahora=ahora,
    )


def serializar(fila: OrgBandeja) -> dict[str, Any]:
    return {
        "id": str(fila.id),
        "departamento": fila.departamento,
        "origen": fila.origen or {},
        "col": fila.col,
        "item": fila.item or {},
        "estado": fila.estado,
        "registroId": str(fila.registro_id) if fila.registro_id else None,
        "creadoEn": fila.creado_en.isoformat() if fila.creado_en else None,
        "decididoEn": fila.decidido_en.isoformat() if fila.decidido_en else None,
        "decididoPor": fila.decidido_por,
    }


def listar(
    db: Session, asiento_id: uuid.UUID, limite: int = 150
) -> list[dict[str, Any]]:
    filas = db.scalars(
        select(OrgBandeja)
        .where(OrgBandeja.asiento_id == asiento_id)
        .order_by(OrgBandeja.creado_en.desc(), OrgBandeja.id.desc())
        .limit(limite)
    )
    return [serializar(fila) for fila in filas]


def _campos_registro(col: str, item: dict[str, Any]) -> dict[str, Any]:
    campos: dict[str, Any] = {}
    for clave, valor in item.items():
        if clave == "origen":
            continue
        atributo = CAMPOS_CAMEL.get(clave, clave)
        if valor is None or valor == "":
            continue
        if atributo == "expediente_id":
            campos[atributo] = uuid.UUID(str(valor))
        elif atributo in CAMPOS_FECHA:
            campos[atributo] = date.fromisoformat(str(valor))
        else:
            campos[atributo] = valor
    if col == "tareas":
        campos.setdefault("estado", "pendiente")
        campos["hecha"] = campos["estado"] == "hecha"
    return campos


def decidir(
    db: Session,
    asiento_id: uuid.UUID,
    propuesta_id: str,
    accion: str,
    actor: str | None,
    *,
    ahora: datetime | None = None,
) -> dict[str, Any]:
    if accion not in ("aplicar", "descartar"):
        raise ErrorApi(400, "ACCION_INVALIDA")
    try:
        clave = uuid.UUID(str(propuesta_id))
    except (TypeError, ValueError):
        raise ErrorApi(400, "ID_INVALIDO") from None

    # ``FOR UPDATE`` serializa dos decisiones simultáneas sobre la misma
    # propuesta: la segunda espera y recibe 409 en vez de crear un duplicado.
    fila = db.scalar(
        select(OrgBandeja)
        .where(OrgBandeja.id == clave)
        .with_for_update()
    )
    if fila is None:
        raise ErrorApi(404, "PROPUESTA_NO_EXISTE")
    if fila.estado != "pendiente":
        raise ErrorApi(409, "PROPUESTA_YA_DECIDIDA")

    if accion == "aplicar":
        item = dict(fila.item or {})
        hoy = (ahora or datetime.now(UTC)).date()
        limpios = sanear_propuesta(
            fila.col, [item], _expedientes(db), None, hoy
        )
        if not limpios:
            raise ErrorApi(409, "PROPUESTA_YA_NO_VALIDA")
        limpio = limpios[0]
        limpio["origen"] = item.get("origen")
        if _ya_existe(db, fila.col, limpio):
            raise ErrorApi(409, "PROPUESTA_YA_NO_VALIDA")
        campos = _campos_registro(fila.col, limpio)
        registro = MODELOS[fila.col](
            asiento_id=asiento_id,
            origen=limpio.get("origen"),
            **campos,
        )
        db.add(registro)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise ErrorApi(409, "PROPUESTA_YA_NO_VALIDA") from None
        fila.registro_id = registro.id

    fila.estado = "aplicada" if accion == "aplicar" else "descartada"
    fila.decidido_en = ahora or datetime.now(UTC)
    fila.decidido_por = (actor or "")[:200] or None
    db.commit()
    db.refresh(fila)
    return serializar(fila)


def podar(
    db: Session, asiento_id: uuid.UUID, maximo: int = MAX_BANDEJA
) -> None:
    total = db.scalar(
        select(func.count())
        .select_from(OrgBandeja)
        .where(OrgBandeja.asiento_id == asiento_id)
    ) or 0
    if total <= maximo:
        return
    pendientes = db.scalar(
        select(func.count())
        .select_from(OrgBandeja)
        .where(
            OrgBandeja.asiento_id == asiento_id,
            OrgBandeja.estado == "pendiente",
        )
    ) or 0
    conservar = max(0, maximo - int(pendientes))
    sobrantes = db.scalars(
        select(OrgBandeja.id)
        .where(
            OrgBandeja.asiento_id == asiento_id,
            OrgBandeja.estado != "pendiente",
        )
        .order_by(OrgBandeja.creado_en.desc(), OrgBandeja.id.desc())
        .offset(conservar)
    ).all()
    if sobrantes:
        db.execute(delete(OrgBandeja).where(OrgBandeja.id.in_(sobrantes)))
        db.commit()
