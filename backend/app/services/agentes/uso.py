"""Traza de uso de los agentes (EX-21).

Una fila por llamada HTTP autenticada (GET o POST). La escribe el middleware
``UsoAgentesMiddleware`` con el contexto RLS del asiento del agente. Nunca
guarda token, hash, sal, cuerpo, hechos ni texto: solo método, ruta, estado,
duración, vista/skill y conteos reales.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.agente_ex21 import AgenteUso

logger = logging.getLogger(__name__)

MAX_RUTA = 200
MAX_VISTA = 80
MAX_SKILL = 120
MAX_ERROR = 80


def registrar(
    db: Session,
    *,
    asiento_id: uuid.UUID,
    agente_id: uuid.UUID,
    metodo: str,
    ruta: str,
    estado: int,
    duracion_ms: int,
    error: str | None = None,
    vista: str | None = None,
    skill: str | None = None,
    llm: bool = False,
    propuestas: int = 0,
    descartados: int = 0,
) -> None:
    """Añade la fila; un fallo de traza no tumba la respuesta del agente."""
    try:
        db.add(
            AgenteUso(
                id=uuid.uuid4(),
                asiento_id=asiento_id,
                agente_id=agente_id,
                metodo=metodo,
                ruta=str(ruta)[:MAX_RUTA],
                estado=int(estado),
                ok=200 <= int(estado) < 400,
                error=(str(error)[:MAX_ERROR] if error else None),
                duracion_ms=max(0, int(duracion_ms)),
                vista=(str(vista)[:MAX_VISTA] if vista else None),
                skill=(str(skill)[:MAX_SKILL] if skill else None),
                llm=bool(llm),
                propuestas=max(0, int(propuestas)),
                descartados=max(0, int(descartados)),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("No se pudo registrar el uso del agente %s", agente_id)


def resumen_asiento(db: Session) -> dict[str, Any]:
    """Conteos reales para ``GET /api/ia-uso`` (con RLS del asiento)."""
    from sqlalchemy import func, select

    filas = db.execute(
        select(
            func.count(AgenteUso.id),
            func.count(AgenteUso.id).filter(AgenteUso.llm.is_(True)),
            func.coalesce(func.sum(AgenteUso.propuestas), 0),
            func.count(AgenteUso.id).filter(AgenteUso.ok.is_(False)),
        )
    ).one()
    return {
        "eventos": int(filas[0] or 0),
        "llm": int(filas[1] or 0),
        "propuestas": int(filas[2] or 0),
        "errores": int(filas[3] or 0),
    }
