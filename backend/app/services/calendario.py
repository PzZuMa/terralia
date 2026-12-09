"""Calendario ICS de vencimientos (EX-06).

Derivación exacta de ``/api/calendario.ics`` del sistema anterior:

* la clave resuelve el asiento y fija RLS antes de leer; la ruta no tiene
  sesión y el legacy no tenía rutas de alta/revocación de claves (se gestionan
  por seed/SQL);
* tareas con ``vence`` → evento en esa fecha; licencias con
  ``fechaSolicitud`` → +60 días; certificaciones ``emitida`` con ``fecha`` →
  +30 días; encargos ``lead`` con ``fecha`` → +14 días;
* RFC 5545: líneas CRLF, ``DTSTAMP`` UTC, ``DTSTART;VALUE=DATE``,
  ``SUMMARY``/``DESCRIPTION`` saneados (``,`` y ``;`` → espacio, recorte a 70)
  y UID ``terr-t/l/c/e<i>@terralia`` con el índice de la lista filtrada.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.oficina import Encargo
from app.models.oficina_ex05 import Certificacion, Licencia
from app.models.oficina_ex06 import CalendarioClave, Tarea

MAX_TEXTO = 70
SANEADO = re.compile(r"[,;]")


def resolver_asiento(db: Session, clave: str) -> uuid.UUID | None:
    """Asiento de una clave vigente; ``None`` si no existe o está revocada."""
    if not clave:
        return None
    return db.scalar(
        select(CalendarioClave.asiento_id).where(
            CalendarioClave.clave == clave,
            CalendarioClave.revocada.is_(False),
        )
    )


def _limpiar(valor: object) -> str:
    return SANEADO.sub(" ", str(valor or ""))[:MAX_TEXTO]


def _mas_dias(fecha: date, dias: int) -> date:
    return fecha + timedelta(days=dias)


def _eventos(db: Session) -> list[tuple[date, str, str, str]]:
    eventos: list[tuple[date, str, str, str]] = []

    tareas = db.scalars(
        select(Tarea)
        .where(Tarea.vence.is_not(None))
        .order_by(Tarea.creado_en, Tarea.id)
    )
    for indice, tarea in enumerate(tareas):
        eventos.append(
            (
                tarea.vence,
                "Tarea: " + tarea.titulo,
                tarea.estado or "pendiente",
                f"terr-t{indice}@terralia",
            )
        )

    licencias = db.scalars(
        select(Licencia)
        .where(Licencia.fecha_solicitud.is_not(None))
        .order_by(Licencia.creado_en, Licencia.id)
    )
    for indice, licencia in enumerate(licencias):
        eventos.append(
            (
                _mas_dias(licencia.fecha_solicitud, 60),
                "Licencia 60d: " + licencia.tramite,
                licencia.estado or "",
                f"terr-l{indice}@terralia",
            )
        )

    certificaciones = db.scalars(
        select(Certificacion)
        .where(
            Certificacion.estado == "emitida",
            Certificacion.fecha.is_not(None),
        )
        .order_by(Certificacion.creado_en, Certificacion.id)
    )
    for indice, certificacion in enumerate(certificaciones):
        eventos.append(
            (
                _mas_dias(certificacion.fecha, 30),
                "Reclamar cert. " + certificacion.numero,
                "Pendiente de cobro",
                f"terr-c{indice}@terralia",
            )
        )

    encargos = db.scalars(
        select(Encargo)
        .where(Encargo.estado == "lead", Encargo.fecha.is_not(None))
        .order_by(Encargo.creado_en, Encargo.id)
    )
    for indice, encargo in enumerate(encargos):
        eventos.append(
            (
                _mas_dias(encargo.fecha, 14),
                "Seguir encargo: " + encargo.titulo,
                "Lead sin respuesta",
                f"terr-e{indice}@terralia",
            )
        )

    return eventos


def construir_ics(db: Session) -> str:
    """Cuerpo ICS del asiento ya fijado en la sesión (RLS activa)."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lineas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TerralIA//ES", "CALSCALE:GREGORIAN"]
    for fecha, titulo, descripcion, uid in _eventos(db):
        lineas.extend(
            [
                "BEGIN:VEVENT",
                "UID:" + uid,
                "DTSTAMP:" + stamp,
                "DTSTART;VALUE=DATE:" + fecha.strftime("%Y%m%d"),
                "SUMMARY:" + _limpiar(titulo),
                "DESCRIPTION:" + _limpiar(descripcion),
                "END:VEVENT",
            ]
        )
    lineas.append("END:VCALENDAR")
    return "\r\n".join(lineas) + "\r\n"
