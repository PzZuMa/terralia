"""Búsqueda global de oficina (EX-04).

GET autenticado; no se audita (el middleware solo registra mutaciones). El
ámbito es el asiento de la sesión por RLS; el parámetro ``asiento`` no existe
en esta ruta.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import TenantContext, get_tenant_context
from app.schemas.oficina import RespuestaBusqueda
from app.services.oficina import buscar

router = APIRouter(tags=["busqueda"])


@router.get("/api/buscar", response_model=RespuestaBusqueda)
def buscar_global(
    q: str | None = None,
    context: TenantContext = Depends(get_tenant_context),
):
    return {"ok": True, "resultados": buscar(context.db, q or "")}
