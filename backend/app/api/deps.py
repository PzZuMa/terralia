import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.core.security import SCOPE_ESTUDIO, SCOPE_PLATAFORMA, SCOPES, decode_token
from app.database.base import get_db
from app.database.rls import apply_tenant_context
from app.models.asiento import Asiento
from app.models.platform_admin import PlatformAdmin
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _forbidden(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=detail,
    )


def _token_payload(credentials: HTTPAuthorizationCredentials | None) -> dict:
    if credentials is None:
        raise _unauthorized()

    payload = decode_token(credentials.credentials, expected_type="access")
    if payload is None:
        raise _unauthorized("Invalid or expired token")
    return payload


def get_current_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | PlatformAdmin:
    """Carga la identidad del token según su ámbito.

    Los tokens antiguos sin ``scope`` se tratan como de estudio: es el único
    ámbito que existía antes de EX-27. Un token con un ``scope`` desconocido
    se rechaza.
    """
    payload = _token_payload(credentials)
    scope = str(payload.get("scope") or SCOPE_ESTUDIO)
    if scope not in SCOPES:
        raise _unauthorized("Invalid token scope")

    try:
        identidad_id = uuid.UUID(str(payload.get("sub")))
    except (TypeError, ValueError):
        raise _unauthorized("Invalid token subject") from None

    if scope == SCOPE_PLATAFORMA:
        admin = db.get(PlatformAdmin, identidad_id)
        if admin is None or not admin.is_active:
            raise _unauthorized("Platform admin not found or inactive")
        return admin

    user = db.get(User, identidad_id)
    if user is None or not user.is_active:
        raise _unauthorized("User not found or inactive")
    return user


def get_current_user(
    identidad: User | PlatformAdmin = Depends(get_current_identity),
) -> User:
    """Identidad de estudio. Una credencial de plataforma recibe 403."""
    if isinstance(identidad, PlatformAdmin):
        raise _forbidden("Platform credentials cannot access tenant routes")
    return identidad


def get_current_platform_admin(
    identidad: User | PlatformAdmin = Depends(get_current_identity),
) -> PlatformAdmin:
    """Identidad de plataforma. Una credencial de estudio recibe 403."""
    if not isinstance(identidad, PlatformAdmin):
        raise _forbidden("Platform admin access required")
    return identidad


def require_platform_admin(
    admin: PlatformAdmin = Depends(get_current_platform_admin),
) -> PlatformAdmin:
    """Administrador de plataforma (tabla ``platform_admins``).

    No es un gestor de estudio: su ámbito no incluye la oficina de ningún
    asiento. Las rutas de plataforma usan la conexión de propietario porque no
    hay asiento; esta dependencia acota ese privilegio.
    """
    return admin


@dataclass(frozen=True)
class TenantContext:
    user: User
    db: Session
    asiento_id: uuid.UUID


def get_tenant_context(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantContext:
    """Sesión con RLS activa en el asiento del usuario autenticado.

    Un estudio inactivo no permite operar a sus usuarios: se comprueba aquí,
    después de activar RLS, para que la comprobación no dependa de la ruta.
    El backoffice de plataforma no pasa por esta dependencia.
    """
    if user.asiento_id is None:
        raise _forbidden("User is not assigned to an asiento")
    apply_tenant_context(db, user.asiento_id)
    asiento = db.get(Asiento, user.asiento_id)
    if asiento is None or not asiento.activo:
        raise ErrorApi(403, "ASIENTO_INACTIVO")
    return TenantContext(user=user, db=db, asiento_id=user.asiento_id)


def require_gestor(
    context: TenantContext = Depends(get_tenant_context),
) -> TenantContext:
    if context.user.role != "gestor":
        raise _forbidden("Gestor access required")
    return context


ROLES_ESTUDIO_TITULAR = frozenset({"estudio", "gestor"})


def require_estudio_titular(
    context: TenantContext = Depends(get_tenant_context),
) -> TenantContext:
    """Datos del estudio: solo ``estudio`` y ``gestor``.

    Divergencia deliberada del ``esInterno`` legacy, que también dejaba entrar
    a socio y técnico. El plan manda que los datos del estudio sean solo del
    titular; el resto recibe 403 ``SOLO_ESTUDIO_TITULAR``.
    """
    if context.user.role not in ROLES_ESTUDIO_TITULAR:
        raise ErrorApi(403, "SOLO_ESTUDIO_TITULAR")
    return context


ROLES_ECONOMIA = frozenset({"socio", "estudio", "gestor"})


def require_economia(
    context: TenantContext = Depends(get_tenant_context),
) -> TenantContext:
    """Economía: solo ``socio``, ``estudio`` y ``gestor``.

    Divergencia deliberada del legacy, que dejaba leer el plan a técnicos y
    operadores y solo bloqueaba al delineante. El plan y el panel de precio
    contienen salarios y costes de personas: el resto del asiento recibe 403
    ``ROL_SIN_ACCESO``.
    """
    if context.user.role not in ROLES_ECONOMIA:
        raise ErrorApi(403, "ROL_SIN_ACCESO")
    return context
