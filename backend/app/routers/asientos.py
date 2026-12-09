import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    TenantContext,
    get_db,
    get_tenant_context,
    require_gestor,
    require_platform_admin,
)
from app.core.codigos import generar_codigo_usuario
from app.core.errores import ErrorApi
from app.core.security import hash_password
from app.models.asiento import Asiento
from app.models.platform_admin import PlatformAdmin
from app.models.user import User
from app.schemas.asiento import AsientoCreate, AsientoRead, UsuarioRead
from app.schemas.plataforma import (
    PasswordReset,
    UsuarioEquipoCreate,
    UsuarioEquipoUpdate,
    normalizar_rol,
)

router = APIRouter(prefix="/api/asientos", tags=["asientos"])


def _uuid_or_404(value: str, recurso: str) -> uuid.UUID:
    """Un id malformado se trata como inexistente: no se revela ni se propaga."""
    try:
        return uuid.UUID(value)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"{recurso} no encontrado"
        ) from None


def _usuario_read(usuario: User) -> UsuarioRead:
    return UsuarioRead(
        id=usuario.id,
        email=usuario.email,
        codigo=usuario.codigo,
        full_name=usuario.full_name,
        role=usuario.role,
        is_active=usuario.is_active,
        asiento_id=usuario.asiento_id,
        last_login=usuario.last_login,
        created_at=usuario.created_at,
        updated_at=usuario.updated_at,
        es_gestionable=usuario.role != "gestor",
    )


def _codigo_libre(db: Session, codigo_estudio: str) -> str:
    for _ in range(20):
        codigo = generar_codigo_usuario(codigo_estudio)
        if db.scalar(select(User.id).where(User.codigo == codigo)) is None:
            return codigo
    raise ErrorApi(500, "CODIGO_NO_GENERADO")


def _rol_equipo(valor: str) -> str:
    rol = normalizar_rol(valor)
    if rol is None:
        raise ErrorApi(422, "ROL_INVALIDO")
    if rol == "gestor":
        raise ErrorApi(403, "USUARIO_NO_GESTIONABLE")
    return rol


def _email_existe(db: Session, email: str) -> bool:
    return db.scalar(select(User.id).where(func.lower(User.email) == email.lower())) is not None


@router.get("/me", response_model=AsientoRead)
def mi_asiento(context: TenantContext = Depends(get_tenant_context)) -> Asiento:
    asiento = context.db.get(Asiento, context.asiento_id)
    if asiento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asiento no encontrado")
    return asiento


@router.get("/me/usuarios", response_model=list[UsuarioRead])
def usuarios_del_asiento(
    context: TenantContext = Depends(require_gestor),
) -> list[UsuarioRead]:
    """Usuarios del propio estudio. Solo el gestor del estudio puede verlos."""
    usuarios = context.db.scalars(select(User).order_by(User.email))
    return [_usuario_read(usuario) for usuario in usuarios]


@router.post(
    "/me/usuarios",
    response_model=UsuarioRead,
    status_code=status.HTTP_201_CREATED,
)
def crear_usuario_del_asiento(
    data: UsuarioEquipoCreate,
    context: TenantContext = Depends(require_gestor),
) -> UsuarioRead:
    """Alta de un rol no-gestor dentro del propio estudio."""
    asiento = context.db.get(Asiento, context.asiento_id)
    if asiento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asiento no encontrado")

    rol = _rol_equipo(data.role)
    email = str(data.email).strip().lower()
    if _email_existe(context.db, email):
        raise ErrorApi(409, "USUARIO_YA_EXISTE")

    usuario = User(
        email=email,
        codigo=_codigo_libre(context.db, asiento.codigo),
        hashed_password=hash_password(data.password.get_secret_value()),
        full_name=data.full_name,
        role=rol,
        is_active=True,
        asiento_id=context.asiento_id,
    )
    context.db.add(usuario)
    try:
        context.db.commit()
    except IntegrityError:
        context.db.rollback()
        raise ErrorApi(409, "USUARIO_YA_EXISTE") from None
    context.db.refresh(usuario)
    return _usuario_read(usuario)


@router.patch("/me/usuarios/{user_id}", response_model=UsuarioRead)
def actualizar_usuario_del_asiento(
    user_id: str,
    data: UsuarioEquipoUpdate,
    context: TenantContext = Depends(require_gestor),
) -> UsuarioRead:
    if data.full_name is None and data.role is None and data.is_active is None:
        raise ErrorApi(422, "USUARIO_SIN_CAMBIOS")

    target_id = _uuid_or_404(user_id, "Usuario")
    usuario = context.db.get(User, target_id)
    if usuario is None:
        raise ErrorApi(404, "USUARIO_NO_EXISTE")
    if usuario.role == "gestor":
        raise ErrorApi(403, "USUARIO_NO_GESTIONABLE")

    if data.role is not None:
        usuario.role = _rol_equipo(data.role)
    if data.full_name is not None:
        usuario.full_name = data.full_name
    if data.is_active is not None:
        usuario.is_active = data.is_active
    context.db.commit()
    context.db.refresh(usuario)
    return _usuario_read(usuario)


@router.post("/me/usuarios/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def resetear_password_del_asiento(
    user_id: str,
    data: PasswordReset,
    context: TenantContext = Depends(require_gestor),
) -> None:
    target_id = _uuid_or_404(user_id, "Usuario")
    usuario = context.db.get(User, target_id)
    if usuario is None:
        raise ErrorApi(404, "USUARIO_NO_EXISTE")
    if usuario.role == "gestor":
        raise ErrorApi(403, "USUARIO_NO_GESTIONABLE")

    usuario.hashed_password = hash_password(data.password.get_secret_value())
    context.db.commit()


@router.delete("/me/usuarios/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def desactivar_usuario(
    user_id: str,
    context: TenantContext = Depends(require_gestor),
) -> None:
    target_id = _uuid_or_404(user_id, "Usuario")
    usuario = context.db.get(User, target_id)
    if usuario is None or not usuario.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    if usuario.role == "gestor":
        raise ErrorApi(403, "USUARIO_NO_GESTIONABLE")
    usuario.is_active = False
    context.db.commit()


@router.get("", response_model=list[AsientoRead])
def listar_asientos(
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[Asiento]:
    return list(db.scalars(select(Asiento).order_by(Asiento.codigo)))


@router.post("", response_model=AsientoRead, status_code=status.HTTP_201_CREATED)
def crear_asiento(
    data: AsientoCreate,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> Asiento:
    if db.scalar(select(Asiento.id).where(Asiento.codigo == data.codigo)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un asiento con ese código",
        )

    asiento = Asiento(codigo=data.codigo, nombre=data.nombre)
    db.add(asiento)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un asiento con ese código",
        ) from None
    db.refresh(asiento)
    return asiento


@router.post("/{asiento_id}/usuarios/{user_id}", response_model=UsuarioRead)
def asignar_usuario(
    asiento_id: str,
    user_id: str,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> UsuarioRead:
    """Ruta heredada de asignación directa. No admite cuentas de plataforma."""
    destino_id = _uuid_or_404(asiento_id, "Asiento")
    usuario_id = _uuid_or_404(user_id, "Usuario")

    asiento = db.get(Asiento, destino_id)
    if asiento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asiento no encontrado")
    usuario = db.get(User, usuario_id)
    if usuario is None:
        if db.get(PlatformAdmin, usuario_id) is not None:
            raise ErrorApi(409, "CUENTA_PLATAFORMA_NO_ASIGNABLE")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    if usuario.asiento_id != asiento.id:
        usuario.codigo = _codigo_libre(db, asiento.codigo)
    usuario.asiento_id = asiento.id
    db.commit()
    db.refresh(usuario)
    return _usuario_read(usuario)


@router.get("/{asiento_id}", response_model=AsientoRead)
def leer_asiento(
    asiento_id: str,
    context: TenantContext = Depends(get_tenant_context),
) -> Asiento:
    destino_id = _uuid_or_404(asiento_id, "Asiento")
    asiento = context.db.get(Asiento, destino_id)
    if asiento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asiento no encontrado")
    return asiento
