"""Calendario ICS de vencimientos (EX-06).

Ruta **sin sesión** (la clave es la credencial): resuelve el asiento en
``calendario`` y activa RLS antes de leer las colecciones. Desconocida o
revocada → 401 ``CLAVE_INVALIDA``. No se audita: es un GET.

Se mantiene fuera del módulo de contrato ``oficina`` (resuelve ``plataforma``,
gate false) porque no tiene sesión ni mutaciones; solo el prefijo ``/api`` la
cubre.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.database.base import get_db
from app.database.rls import apply_tenant_context
from app.services.calendario import construir_ics, resolver_asiento

router = APIRouter(tags=["calendario"])


@router.get("/api/calendario.ics")
def calendario_ics(k: str = "", db: Session = Depends(get_db)):
    asiento_id = resolver_asiento(db, k)
    if asiento_id is None:
        raise ErrorApi(401, "CLAVE_INVALIDA")

    apply_tenant_context(db, asiento_id)
    return Response(
        content=construir_ics(db),
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="terralia.ics"',
            "Cache-Control": "no-store",
        },
    )
