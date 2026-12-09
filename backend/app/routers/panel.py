"""Rutas del Panel de la oficina (EX-08).

Decisión de ruta, documentada también en el handoff: el plan de exportación
cita ``/api/estado``, pero en el sistema anterior esa ruta **no era un panel**
(``server.js`` solo la usa como alias del proxy TERRAL del sidecar normativo,
que no se porta: EX-19). Para no inventar un ``/api/estado`` con semántica de
health, el nombre canónico es ``GET /api/panel`` y ``GET /api/estado`` se
mantiene como alias exacto del mismo cuerpo, oculto de OpenAPI.

El panel es **solo lectura**: es un GET, no escribe en el ledger y no tiene
rutas de escritura ni acción «aplicar». El asiento sale siempre de
``get_tenant_context``; la query ``asiento`` se ignora y RLS filtra las filas.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.api.deps import TenantContext, get_tenant_context
from app.schemas.panel import PanelRespuesta
from app.services.panel import cargar_panel

router = APIRouter(tags=["panel"])


def _panel(context: TenantContext) -> dict:
    return cargar_panel(context.db, datetime.now(UTC))


@router.get("/api/panel", response_model=PanelRespuesta)
def panel(context: TenantContext = Depends(get_tenant_context)):
    """Panel de la oficina: tarjetas, certificaciones por mes e indicadores."""
    return _panel(context)


@router.get("/api/estado", response_model=PanelRespuesta, include_in_schema=False)
def estado(context: TenantContext = Depends(get_tenant_context)):
    """Alias del mismo cuerpo que ``/api/panel`` (nombre citado por el plan)."""
    return _panel(context)
