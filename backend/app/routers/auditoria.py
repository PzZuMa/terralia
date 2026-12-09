from fastapi import APIRouter, Depends

from app.api.deps import get_current_identity
from app.core import auditoria
from app.models.platform_admin import PlatformAdmin
from app.models.user import User

router = APIRouter(prefix="/api/audit", tags=["auditoria"])


@router.get("")
def resumen_ledger(
    _identidad: User | PlatformAdmin = Depends(get_current_identity),
) -> dict:
    """Resumen para cualquier sesión válida: recuento y estado de la cadena.

    Nunca devuelve eventos crudos ni datos de un asiento concreto: el ledger
    es global y el detalle se consulta en el servidor.
    """
    return {"ok": True, "auditoria": auditoria.resumen()}
