import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_identity
from app.config import settings
from app.core.errores import ErrorApi
from app.core.rate_limit import limiter
from app.core.security import (
    SCOPE_ESTUDIO,
    SCOPE_PLATAFORMA,
    SCOPES,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.database.base import get_db
from app.models.platform_admin import PlatformAdmin
from app.models.user import User
from app.schemas.auth import (
    CambioPasswordRequest,
    LoginCodigoRequest,
    LoginRequest,
    PerfilUpdate,
    TokenResponse,
    UserRead,
)
from app.schemas.plataforma import ROL_PLATAFORMA

router = APIRouter(prefix="/api/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/auth"
PREFIJO_CODIGO_PLATAFORMA = "TER-PLAT-"


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        path=REFRESH_COOKIE_PATH,
    )


def _token_response(identidad: User | PlatformAdmin, scope: str) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(str(identidad.id), scope),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


def _load_active_identity(db: Session, subject: str | None, scope: str) -> User | PlatformAdmin:
    try:
        parsed_id = uuid.UUID(str(subject))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject"
        ) from None

    if scope == SCOPE_PLATAFORMA:
        admin = db.get(PlatformAdmin, parsed_id)
        if admin is None or not admin.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Platform admin not found or inactive",
            )
        return admin

    user = db.get(User, parsed_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    return user


def _buscar_por_email(db: Session, email: str) -> tuple[User | PlatformAdmin | None, str | None]:
    """Busca la credencial en ambas tablas.

    El trigger de la migración 0024 impide que el email exista en las dos, así
    que el orden solo importa para datos heredados.
    """
    normalizado = email.strip().lower()
    admin = db.scalar(select(PlatformAdmin).where(func.lower(PlatformAdmin.email) == normalizado))
    if admin is not None:
        return admin, SCOPE_PLATAFORMA
    user = db.scalar(select(User).where(func.lower(User.email) == normalizado))
    if user is not None:
        return user, SCOPE_ESTUDIO
    return None, None


def _buscar_por_codigo(db: Session, codigo: str) -> tuple[User | PlatformAdmin | None, str | None]:
    """El prefijo ``TER-PLAT-`` separa los espacios de códigos."""
    if codigo.startswith(PREFIJO_CODIGO_PLATAFORMA):
        admin = db.scalar(select(PlatformAdmin).where(PlatformAdmin.codigo == codigo))
        return (admin, SCOPE_PLATAFORMA) if admin is not None else (None, None)

    user = db.scalar(select(User).where(User.codigo == codigo))
    return (user, SCOPE_ESTUDIO) if user is not None else (None, None)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("5/minute")
def login(
    request: Request,
    data: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    identidad, scope = _buscar_por_email(db, data.email)
    if (
        identidad is None
        or scope is None
        or not verify_password(data.password, identidad.hashed_password)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not identidad.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")

    identidad.last_login = datetime.now(UTC)
    db.commit()

    _set_refresh_cookie(response, create_refresh_token(str(identidad.id), scope))
    return _token_response(identidad, scope)


@router.post("/login-codigo", response_model=TokenResponse)
@limiter.limit("5/minute")
def login_codigo(
    request: Request,
    data: LoginCodigoRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Acceso con el código personal del usuario.

    El código es una credencial: se genera aleatorio, es único y no se registra
    en el ledger. Se aplica el mismo límite de intentos que al login por email.
    """
    codigo = data.codigo.strip().upper()
    identidad, scope = _buscar_por_codigo(db, codigo)
    if identidad is None or scope is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access code")
    if not identidad.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")

    identidad.last_login = datetime.now(UTC)
    db.commit()

    _set_refresh_cookie(response, create_refresh_token(str(identidad.id), scope))
    return _token_response(identidad, scope)


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    response: Response,
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    db: Session = Depends(get_db),
) -> TokenResponse:
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No refresh token")

    payload = decode_token(refresh_token, expected_type="refresh")
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token"
        )

    scope = str(payload.get("scope") or SCOPE_ESTUDIO)
    if scope not in SCOPES:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh scope"
        )

    identidad = _load_active_identity(db, payload.get("sub"), scope)
    _set_refresh_cookie(response, create_refresh_token(str(identidad.id), scope))
    return _token_response(identidad, scope)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)


def _read_identidad(identidad: User | PlatformAdmin) -> UserRead:
    if isinstance(identidad, PlatformAdmin):
        return UserRead(
            id=identidad.id,
            email=identidad.email,
            codigo=identidad.codigo,
            full_name=identidad.full_name,
            role=ROL_PLATAFORMA,
            is_active=identidad.is_active,
            asiento_id=None,
            last_login=identidad.last_login,
            created_at=identidad.created_at,
        )
    return UserRead.model_validate(identidad)


@router.get("/me", response_model=UserRead)
def me(identidad: User | PlatformAdmin = Depends(get_current_identity)) -> UserRead:
    return _read_identidad(identidad)


@router.patch("/me", response_model=UserRead)
def actualizar_perfil(
    data: PerfilUpdate,
    identidad: User | PlatformAdmin = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> UserRead:
    """Cambia el nombre visible de la propia cuenta.

    Sirve tanto a usuarios de estudio como a administradores de plataforma:
    ambos tienen ``full_name`` y la identidad ya viene resuelta por el token.
    """
    identidad.full_name = data.full_name
    db.commit()
    db.refresh(identidad)
    return _read_identidad(identidad)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def cambiar_password(
    data: CambioPasswordRequest,
    identidad: User | PlatformAdmin = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> None:
    """Cambio de contraseña autoservicio, con la contraseña actual como prueba.

    No se devuelve ningún secreto ni se regeneran tokens: la sesión abierta
    sigue valiendo. Para cortar un acceso comprometido se desactiva la cuenta
    desde plataforma.
    """
    if not verify_password(data.current_password, identidad.hashed_password):
        raise ErrorApi(400, "PASSWORD_ACTUAL_INCORRECTA")

    nueva = data.new_password.get_secret_value()
    if verify_password(nueva, identidad.hashed_password):
        raise ErrorApi(422, "PASSWORD_SIN_CAMBIOS")

    identidad.hashed_password = hash_password(nueva)
    db.commit()
