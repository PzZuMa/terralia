"""Tokens de agente: alta, revocación, verificación y cuotas (EX-21).

* El token se genera con ``secrets.token_urlsafe(24)`` y prefijo ``obra_ag_``.
  Se guarda **solo** ``sha256(sal + ':' + token)`` y la sal; el valor se
  devuelve una vez al crear y no se puede recuperar.
* La verificación se hace con el rol propietario en una sesión corta: el token
  no tiene asiento hasta que se resuelve y la tabla tiene RLS. La consulta
  proyecta solo las columnas necesarias y la comparación es en tiempo
  constante (``hmac.compare_digest``). La fila revocada se excluye en cada
  llamada: la revocación es inmediata.
* ``ultimo_uso`` se actualiza como máximo una vez por minuto con un ``UPDATE``
  condicional, no en cada petición.
* Cuotas en memoria por proceso (``UVICORN_WORKERS=1``): 30 llamadas/min por
  token y 3 modelos FreeCAD/hora por agente. No se añade Redis.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.database.base import SessionLocal
from app.models.agente_ex21 import Agente
from app.models.asiento import Asiento
from app.services.agentes import presets

logger = logging.getLogger(__name__)

PREFIJO = "obra_ag_"
MAX_TOKEN = 200
MAX_NOMBRE = 60
MAX_SECCION = 60
MAX_AGENTES_ACTIVOS = 50
DIAS_RETENCION_REVOCADOS = 365
MAX_USO_POR_ASIENTO = 5000

CUOTA_AGENTE = 30
VENTANA_AGENTE = 60.0
CUOTA_FREECAD_AGENTE = 3
VENTANA_FREECAD = 3600.0

_LOCK = threading.Lock()
_CUOTA_AGENTE: dict[str, list[float]] = {}
_CUOTA_FREECAD: dict[str, list[float]] = {}


@dataclass(frozen=True)
class AgenteVerificado:
    id: uuid.UUID
    asiento_id: uuid.UUID
    asiento_codigo: str
    nombre: str
    ambitos: tuple[str, ...]
    seccion: str | None


# ---------------------------------------------------------------------------
# Hash y serialización
# ---------------------------------------------------------------------------


def hashear(sal: str, token: str) -> str:
    return hashlib.sha256(f"{sal}:{token}".encode()).hexdigest()


def serializar_publico(agente: Agente, asiento_codigo: str | None = None) -> dict[str, Any]:
    """Vista pública: nunca incluye ``hash`` ni ``sal``."""
    return {
        "id": str(agente.id),
        "nombre": agente.nombre,
        "asiento": asiento_codigo or str(agente.asiento_id),
        "ambitos": list(agente.ambitos or []),
        "seccion": agente.seccion,
        "creadoEn": agente.creado_en.isoformat() if agente.creado_en else None,
        "ultimoUso": agente.ultimo_uso.isoformat() if agente.ultimo_uso else None,
        "revocado": bool(agente.revocado),
        "revocadoEn": agente.revocado_en.isoformat() if agente.revocado_en else None,
    }


def _uuid(valor: Any, codigo: str = "AGENTE_NO_EXISTE") -> uuid.UUID:
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        raise ErrorApi(404, codigo) from None


# ---------------------------------------------------------------------------
# Alta, listado, revocación y ámbitos
# ---------------------------------------------------------------------------


def podar_revocados(
    db: Session, asiento_id: uuid.UUID | None = None, dias: int = DIAS_RETENCION_REVOCADOS
) -> int:
    """Elimina agentes revocados hace más de ``dias`` (retención de auditoría)."""
    limite = datetime.now(UTC) - timedelta(days=dias)
    consulta = delete(Agente).where(
        Agente.revocado.is_(True), Agente.revocado_en < limite
    )
    if asiento_id is not None:
        consulta = consulta.where(Agente.asiento_id == asiento_id)
    resultado = db.execute(consulta)
    db.commit()
    return int(resultado.rowcount or 0)


def crear(
    db: Session,
    *,
    nombre: str,
    asiento_id: uuid.UUID,
    ambitos: Any = None,
    seccion: str | None = None,
) -> tuple[Agente, str]:
    """Crea el agente y devuelve ``(fila, token)``; el token no se repite."""
    limpio = str(nombre or "").strip()[:MAX_NOMBRE]
    if not limpio:
        raise ErrorApi(400, "NOMBRE_REQUERIDO")
    seccion_limpia = (
        str(seccion).strip()[:MAX_SECCION] or None if seccion is not None else None
    )
    lista = presets.normalizar_ambitos(ambitos, seccion_limpia)

    asiento = db.get(Asiento, asiento_id)
    if asiento is None or not asiento.activo:
        raise ErrorApi(400, "ASIENTO_INVALIDO")

    podar_revocados(db, asiento_id)
    podar_uso(db, asiento_id)
    activos = db.scalar(
        select(func.count())
        .select_from(Agente)
        .where(Agente.asiento_id == asiento_id, Agente.revocado.is_(False))
    )
    if int(activos or 0) >= MAX_AGENTES_ACTIVOS:
        raise ErrorApi(
            409,
            "LIMITE_AGENTES",
            f"Máximo {MAX_AGENTES_ACTIVOS} agentes activos por asiento.",
        )

    token = PREFIJO + secrets.token_urlsafe(24)
    sal = secrets.token_hex(16)
    agente = Agente(
        id=uuid.uuid4(),
        asiento_id=asiento_id,
        nombre=limpio,
        ambitos=lista,
        seccion=seccion_limpia,
        sal=sal,
        hash=hashear(sal, token),
        revocado=False,
    )
    db.add(agente)
    db.commit()
    db.refresh(agente)
    return agente, token


def listar(
    db: Session,
    asiento_id: uuid.UUID | None = None,
    *,
    incluir_revocados: bool = False,
) -> list[dict[str, Any]]:
    consulta = select(Agente, Asiento.codigo).join(
        Asiento, Asiento.id == Agente.asiento_id
    )
    if asiento_id is not None:
        consulta = consulta.where(Agente.asiento_id == asiento_id)
    if not incluir_revocados:
        consulta = consulta.where(Agente.revocado.is_(False))
    consulta = consulta.order_by(Agente.creado_en.desc(), Agente.id.desc())
    return [
        serializar_publico(agente, codigo)
        for agente, codigo in db.execute(consulta).all()
    ]


def revocar(db: Session, agente_id: Any) -> dict[str, Any]:
    clave = _uuid(agente_id)
    agente = db.get(Agente, clave)
    if agente is None or agente.revocado:
        raise ErrorApi(404, "AGENTE_NO_EXISTE")
    agente.revocado = True
    agente.revocado_en = datetime.now(UTC)
    db.commit()
    db.refresh(agente)
    codigo = db.scalar(select(Asiento.codigo).where(Asiento.id == agente.asiento_id))
    return serializar_publico(agente, codigo)


def _lista_ambitos(valor: Any) -> list[str]:
    if valor is None:
        return []
    if isinstance(valor, str):
        return [parte.strip() for parte in valor.split(",") if parte.strip()]
    if isinstance(valor, (list, tuple)):
        return [str(parte).strip() for parte in valor if str(parte).strip()]
    raise ErrorApi(400, "AMBITO_INVALIDO", "Los ámbitos deben ser una lista.")


def cambiar_ambitos(
    db: Session,
    agente_id: Any,
    *,
    anadir: Any = None,
    quitar: Any = None,
) -> dict[str, Any]:
    clave = _uuid(agente_id)
    agente = db.get(Agente, clave)
    if agente is None or agente.revocado:
        raise ErrorApi(404, "AGENTE_NO_EXISTE")

    sumar_bruto = _lista_ambitos(anadir)
    sumar = presets.normalizar_ambitos(sumar_bruto, None) if sumar_bruto else []
    fuera = set(_lista_ambitos(quitar))
    final = [ambito for ambito in (agente.ambitos or []) if ambito not in fuera]
    for ambito in sumar:
        if ambito not in final:
            final.append(ambito)
    if not final:
        raise ErrorApi(400, "AMBITO_INVALIDO", "El agente no puede quedarse sin ámbitos.")
    agente.ambitos = presets.normalizar_ambitos(final, None)
    db.commit()
    db.refresh(agente)
    codigo = db.scalar(select(Asiento.codigo).where(Asiento.id == agente.asiento_id))
    return serializar_publico(agente, codigo)


# ---------------------------------------------------------------------------
# Verificación
# ---------------------------------------------------------------------------


def _tocar_ultimo_uso(db: Session, agente_id: uuid.UUID) -> None:
    """``ultimo_uso`` como máximo una vez por minuto (UPDATE condicional)."""
    ahora = datetime.now(UTC)
    limite = ahora - timedelta(minutes=1)
    try:
        resultado = db.execute(
            update(Agente)
            .where(
                Agente.id == agente_id,
                or_(Agente.ultimo_uso.is_(None), Agente.ultimo_uso < limite),
            )
            .values(ultimo_uso=ahora)
        )
        if resultado.rowcount:
            db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.exception("No se pudo actualizar ultimo_uso del agente %s", agente_id)


def verificar(token: str) -> AgenteVerificado | None:
    """Agente del token, o ``None``. Nunca lanza por un token inválido."""
    crudo = str(token or "")
    if not crudo.startswith(PREFIJO) or len(crudo) > MAX_TOKEN:
        return None

    with SessionLocal() as db:
        filas = db.execute(
            select(Agente, Asiento.codigo)
            .join(Asiento, Asiento.id == Agente.asiento_id)
            .where(Agente.revocado.is_(False), Asiento.activo.is_(True))
        ).all()
        for agente, codigo in filas:
            calculado = hashear(agente.sal, crudo)
            if hmac.compare_digest(calculado, agente.hash):
                _tocar_ultimo_uso(db, agente.id)
                return AgenteVerificado(
                    id=agente.id,
                    asiento_id=agente.asiento_id,
                    asiento_codigo=codigo,
                    nombre=agente.nombre,
                    ambitos=tuple(agente.ambitos or []),
                    seccion=agente.seccion,
                )
    return None


# ---------------------------------------------------------------------------
# Cuotas en memoria
# ---------------------------------------------------------------------------


def _consumir(
    mapa: dict[str, list[float]], clave: str, maximo: int, ventana: float
) -> bool:
    ahora = time.monotonic()
    with _LOCK:
        marcas = [marca for marca in mapa.get(clave, []) if ahora - marca < ventana]
        if len(marcas) >= maximo:
            mapa[clave] = marcas
            return False
        marcas.append(ahora)
        mapa[clave] = marcas
        if len(mapa) > 512:
            _podar(ahora)
        return True


def _podar(ahora: float) -> None:
    for mapa, ventana in ((_CUOTA_AGENTE, VENTANA_AGENTE), (_CUOTA_FREECAD, VENTANA_FREECAD)):
        for clave in [
            clave
            for clave, marcas in mapa.items()
            if not marcas or ahora - marcas[-1] >= ventana
        ]:
            mapa.pop(clave, None)


def consumir_cuota(
    agente_id: Any, maximo: int = CUOTA_AGENTE, ventana: float = VENTANA_AGENTE
) -> bool:
    return _consumir(_CUOTA_AGENTE, str(agente_id), maximo, ventana)


def consumir_cuota_freecad(agente_id: Any) -> bool:
    return _consumir(
        _CUOTA_FREECAD, str(agente_id), CUOTA_FREECAD_AGENTE, VENTANA_FREECAD
    )


def limpiar_cuotas() -> None:
    with _LOCK:
        _CUOTA_AGENTE.clear()
        _CUOTA_FREECAD.clear()


# ---------------------------------------------------------------------------
# Retención de la traza
# ---------------------------------------------------------------------------


def podar_uso(
    db: Session, asiento_id: uuid.UUID, maximo: int = MAX_USO_POR_ASIENTO
) -> int:
    """Conserva las ``maximo`` filas más recientes de ``agentes_uso``."""
    from app.models.agente_ex21 import AgenteUso

    total = db.scalar(
        select(func.count())
        .select_from(AgenteUso)
        .where(AgenteUso.asiento_id == asiento_id)
    ) or 0
    if int(total) <= maximo:
        return 0
    sobrantes = db.scalars(
        select(AgenteUso.id)
        .where(AgenteUso.asiento_id == asiento_id)
        .order_by(AgenteUso.creado_en.desc(), AgenteUso.id.desc())
        .offset(maximo)
    ).all()
    if not sobrantes:
        return 0
    resultado = db.execute(delete(AgenteUso).where(AgenteUso.id.in_(sobrantes)))
    db.commit()
    return int(resultado.rowcount or 0)
