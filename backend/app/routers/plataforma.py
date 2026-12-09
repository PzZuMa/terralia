"""Backoffice de plataforma (EX-26/EX-27).

Todas las rutas exigen ``require_platform_admin`` (identidad de
``platform_admins``). Usan la conexión de propietario (``get_db``) porque no
hay asiento: es la excepción deliberada y acotada al backoffice. Las rutas de
asiento siguen pasando por ``get_tenant_context`` y RLS.

El ledger se escribe en el middleware global: ``POST``/``PATCH``/``DELETE``
dejan ``intent``/``result`` con módulo ``plataforma`` y solo metadatos
(estado, duración, actor y asiento). Nunca se guardan cuerpos, emails,
contraseñas ni hashes.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_platform_admin
from app.config import settings
from app.core import auditoria
from app.core.auditoria import METODOS_AUDITADOS
from app.core.codigos import generar_codigo_usuario
from app.core.errores import ErrorApi
from app.core.security import hash_password
from app.models.asiento import Asiento
from app.models.platform_admin import PlatformAdmin
from app.models.user import User
from app.schemas.plataforma import (
    AsignacionRequest,
    BorradoEstudioRead,
    ContadoresAsientos,
    ContadoresUsuarios,
    EstadoLedger,
    EstadoPlataforma,
    EstudioCreate,
    EstudioRead,
    EstudioUpdate,
    PasswordReset,
    PlatformAdminCreate,
    PlatformAdminRead,
    PlatformAdminUpdate,
    RespuestaAuditoria,
    SeccionBorradoEstudio,
    UsuarioCreate,
    UsuarioEstudioCreate,
    UsuarioPlataformaRead,
    UsuarioUpdate,
    normalizar_rol,
)
from app.services.trazas import consultar_trazas_plataforma

router = APIRouter(prefix="/api/plataforma", tags=["plataforma"])

LIMITE_LISTADO = 200


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _uuid_o_404(valor: str, codigo: str) -> uuid.UUID:
    """Un id malformado es un 404: no se propaga ni revela detalles."""
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        raise ErrorApi(404, codigo) from None


def _estudio_o_404(db: Session, valor: str | uuid.UUID) -> Asiento:
    destino = valor if isinstance(valor, uuid.UUID) else _uuid_o_404(valor, "ESTUDIO_NO_EXISTE")
    asiento = db.get(Asiento, destino)
    if asiento is None:
        raise ErrorApi(404, "ESTUDIO_NO_EXISTE")
    return asiento


def _usuario_o_404(db: Session, valor: str | uuid.UUID) -> User:
    destino = valor if isinstance(valor, uuid.UUID) else _uuid_o_404(valor, "USUARIO_NO_EXISTE")
    usuario = db.get(User, destino)
    if usuario is None:
        raise ErrorApi(404, "USUARIO_NO_EXISTE")
    return usuario


def _admin_o_404(db: Session, valor: str | uuid.UUID) -> PlatformAdmin:
    destino = valor if isinstance(valor, uuid.UUID) else _uuid_o_404(valor, "ADMIN_NO_EXISTE")
    admin = db.get(PlatformAdmin, destino)
    if admin is None:
        raise ErrorApi(404, "ADMIN_NO_EXISTE")
    return admin


def _es_id_plataforma(db: Session, valor: str | uuid.UUID) -> bool:
    try:
        destino = valor if isinstance(valor, uuid.UUID) else uuid.UUID(str(valor))
    except (TypeError, ValueError):
        return False
    return db.get(PlatformAdmin, destino) is not None


def _rol_valido(valor: str) -> str:
    rol = normalizar_rol(valor)
    if rol is None:
        raise ErrorApi(422, "ROL_INVALIDO")
    return rol


def _email_existe(db: Session, email: str) -> bool:
    normalizado = email.strip().lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == normalizado)) is not None:
        return True
    return (
        db.scalar(select(PlatformAdmin.id).where(func.lower(PlatformAdmin.email) == normalizado))
        is not None
    )


def _codigo_base(nombre: str) -> str:
    """Slug legible y válido para el CHECK de ``asientos.codigo``."""
    sin_acentos = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^A-Za-z0-9]+", "-", sin_acentos).strip("-").upper()
    base = base[:20].strip("-")
    if not base or len(base) < 4:
        base = "ESTU"
    # ``PLAT`` y ``PLAT-*`` quedan reservados al prefijo de plataforma.
    if base == "PLAT" or base.startswith("PLAT-"):
        base = "ESTU"
    return base


def _codigo_libre(db: Session, nombre: str) -> str:
    """Genera un código único a partir del nombre del estudio."""
    base = _codigo_base(nombre)
    candidato = base
    sufijo = 2
    while db.scalar(select(Asiento.id).where(Asiento.codigo == candidato)) is not None:
        sufijo_texto = f"-{sufijo}"
        candidato = f"{base[: 24 - len(sufijo_texto)].strip('-')}{sufijo_texto}"
        sufijo += 1
    return candidato


def _codigo_usuario_libre(db: Session, codigo_estudio: str | None) -> str:
    """Código de acceso de un usuario de estudio.

    El prefijo del estudio es único y nunca empieza por ``PLAT-``, así que no
    puede colisionar con un código de plataforma.
    """
    for _ in range(20):
        codigo = generar_codigo_usuario(codigo_estudio)
        if db.scalar(select(User.id).where(User.codigo == codigo)) is None:
            return codigo
    raise ErrorApi(500, "CODIGO_NO_GENERADO")


def _codigo_plataforma_libre(db: Session) -> str:
    for _ in range(20):
        codigo = generar_codigo_usuario(None)
        if (
            db.scalar(select(PlatformAdmin.id).where(PlatformAdmin.codigo == codigo)) is None
            and db.scalar(select(User.id).where(User.codigo == codigo)) is None
        ):
            return codigo
    raise ErrorApi(500, "CODIGO_NO_GENERADO")


def _codigo_asiento(db: Session, asiento_id: uuid.UUID) -> str:
    codigo = db.scalar(select(Asiento.codigo).where(Asiento.id == asiento_id))
    return codigo or ""


def _conteos_por_asiento(
    db: Session, asientos: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int]]:
    if not asientos:
        return {}
    filas = db.execute(
        select(
            User.asiento_id,
            func.count(User.id),
            func.count(User.id).filter(User.is_active.is_(True)),
        )
        .where(User.asiento_id.in_(asientos))
        .group_by(User.asiento_id)
    ).all()
    return {fila[0]: (int(fila[1]), int(fila[2])) for fila in filas if fila[0] is not None}


def _estudio_read(
    db: Session, asiento: Asiento, conteos: dict[uuid.UUID, tuple[int, int]] | None = None
) -> EstudioRead:
    if conteos is None:
        conteos = _conteos_por_asiento(db, [asiento.id])
    total, activos = conteos.get(asiento.id, (0, 0))
    return EstudioRead(
        id=asiento.id,
        codigo=asiento.codigo,
        nombre=asiento.nombre,
        activo=asiento.activo,
        created_at=asiento.created_at,
        updated_at=asiento.updated_at,
        usuarios=total,
        usuarios_activos=activos,
    )


def _usuario_read(
    db: Session, usuario: User, asiento_codigo: str | None = None
) -> UsuarioPlataformaRead:
    return UsuarioPlataformaRead(
        id=usuario.id,
        email=usuario.email,
        codigo=usuario.codigo,
        full_name=usuario.full_name,
        role=usuario.role,
        is_active=usuario.is_active,
        asiento_id=usuario.asiento_id,
        asiento_codigo=(
            asiento_codigo
            if asiento_codigo is not None
            else _codigo_asiento(db, usuario.asiento_id)
        ),
        last_login=usuario.last_login,
        created_at=usuario.created_at,
        updated_at=usuario.updated_at,
    )


def _admin_read(admin: PlatformAdmin) -> PlatformAdminRead:
    return PlatformAdminRead(
        id=admin.id,
        email=admin.email,
        codigo=admin.codigo,
        full_name=admin.full_name,
        is_active=admin.is_active,
        last_login=admin.last_login,
        created_at=admin.created_at,
        updated_at=admin.updated_at,
    )


def _admins_plataforma_activos(db: Session, excluir: uuid.UUID | None = None) -> int:
    consulta = select(func.count(PlatformAdmin.id)).where(PlatformAdmin.is_active.is_(True))
    if excluir is not None:
        consulta = consulta.where(PlatformAdmin.id != excluir)
    return int(db.scalar(consulta) or 0)


def _proteger_ultimo_admin(db: Session, admin: PlatformAdmin) -> None:
    if admin.is_active and _admins_plataforma_activos(db, excluir=admin.id) == 0:
        raise ErrorApi(409, "ULTIMO_ADMIN_PLATAFORMA")


# Etiquetas legibles para el resumen de borrado. Si aparece una tabla nueva con
# ``asiento_id`` y no está aquí, se muestra su nombre técnico en vez de
# silenciarla: el borrado debe enseñar todo lo que se va a eliminar.
ETIQUETAS_BORRADO_ESTUDIO = {
    "acta_evaluacion_pronunciamientos": "Pronunciamientos de actas de evaluación",
    "acta_evaluaciones": "Actas de evaluación",
    "actas": "Actas",
    "agentes": "Agentes",
    "agentes_uso": "Uso de agentes",
    "apuntes": "Apuntes",
    "backlog": "Backlog",
    "bcf_modelos": "Modelos BCF",
    "cad_dxf": "CAD / DXF",
    "calendario": "Calendario",
    "certificaciones": "Certificaciones",
    "clientes": "Clientes",
    "diario_adjuntos": "Adjuntos del diario",
    "diario_obra": "Diario de obra",
    "economia": "Economía",
    "encargos": "Encargos",
    "estudio_datos": "Datos del estudio",
    "evidencias": "Evidencias",
    "expedientes": "Expedientes",
    "freecad_modelos": "Modelos FreeCAD",
    "honorarios": "Honorarios",
    "horas": "Horas imputadas",
    "ia_uso": "Uso de IA",
    "lecciones": "Lecciones aprendidas",
    "licencias": "Licencias",
    "mediciones": "Mediciones",
    "ordenes": "Órdenes",
    "org_bandeja": "Organización: bandeja",
    "org_ciclos": "Organización: ciclos",
    "org_estado": "Organización: estado",
    "org_uso": "Organización: uso",
    "panel_precio": "Panel de precios",
    "peritaciones": "Peritaciones",
    "planos": "Planos",
    "politica_precio": "Política de precios",
    "proyectos": "Proyectos",
    "tareas": "Tareas",
    "users": "Usuarios",
}


def _ident(nombre: str) -> str:
    """Identificador SQL entre comillas (los nombres vienen de information_schema)."""
    return '"' + nombre.replace('"', '""') + '"'


def _tablas_borrado_estudio(db: Session) -> list[str]:
    """Tablas con ``asiento_id`` que se vacían al borrar un estudio.

    Se excluyen ``asientos`` (se borra al final) y ``auditoria_eventos`` (el
    ledger es append-only y debe conservarse).
    """
    consulta = text(
        """
        SELECT c.table_name
        FROM information_schema.columns c
        JOIN information_schema.tables t
          ON t.table_schema = c.table_schema
         AND t.table_name = c.table_name
        WHERE c.table_schema = 'public'
          AND c.column_name = 'asiento_id'
          AND t.table_type = 'BASE TABLE'
          AND c.table_name NOT IN ('asientos', 'auditoria_eventos')
        ORDER BY c.table_name
        """
    )
    return list(db.execute(consulta).scalars().all())


def _resumen_borrado_estudio(db: Session, asiento: Asiento) -> BorradoEstudioRead:
    secciones: list[SeccionBorradoEstudio] = []
    for tabla in _tablas_borrado_estudio(db):
        cantidad = int(
            db.execute(
                text(f"SELECT count(*) FROM {_ident(tabla)} WHERE asiento_id = :asiento"),
                {"asiento": asiento.id},
            ).scalar_one()
            or 0
        )
        if cantidad:
            secciones.append(
                SeccionBorradoEstudio(
                    tabla=tabla,
                    etiqueta=ETIQUETAS_BORRADO_ESTUDIO.get(tabla, tabla),
                    cantidad=cantidad,
                )
            )

    secciones.sort(key=lambda seccion: (-seccion.cantidad, seccion.etiqueta))
    eventos = int(
        db.execute(
            text("SELECT count(*) FROM auditoria_eventos WHERE asiento_id = :asiento"),
            {"asiento": asiento.id},
        ).scalar_one()
        or 0
    )
    usuarios = next((seccion.cantidad for seccion in secciones if seccion.tabla == "users"), 0)
    return BorradoEstudioRead(
        id=asiento.id,
        codigo=asiento.codigo,
        nombre=asiento.nombre,
        usuarios=usuarios,
        total_registros=sum(seccion.cantidad for seccion in secciones),
        secciones=secciones,
        auditoria_eventos=eventos,
    )


# ---------------------------------------------------------------------------
# Estudios
# ---------------------------------------------------------------------------


@router.get("/estudios", response_model=list[EstudioRead])
def listar_estudios(
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[EstudioRead]:
    asientos = list(db.scalars(select(Asiento).order_by(Asiento.codigo)))
    conteos = _conteos_por_asiento(db, [asiento.id for asiento in asientos])
    return [_estudio_read(db, asiento, conteos) for asiento in asientos]


@router.post("/estudios", response_model=EstudioRead, status_code=status.HTTP_201_CREATED)
def crear_estudio(
    data: EstudioCreate,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> EstudioRead:
    """Crea el asiento y, si se indica, su primer gestor en una transacción.

    El código es opcional: si falta se genera del nombre. El primer gestor
    también es opcional, de modo que la UI puede dar de alta el estudio y
    añadir sus usuarios después. Si el código o el email ya existen se hace
    rollback completo: no queda un asiento sin gestor ni un usuario huérfano.
    """
    if data.codigo is None:
        codigo = _codigo_libre(db, data.nombre)
    else:
        codigo = data.codigo
        if db.scalar(select(Asiento.id).where(Asiento.codigo == codigo)) is not None:
            raise ErrorApi(409, "ESTUDIO_YA_EXISTE")

    email: str | None = None
    if data.gestor is not None:
        email = str(data.gestor.email).strip().lower()
        if _email_existe(db, email):
            raise ErrorApi(409, "USUARIO_YA_EXISTE")

    asiento = Asiento(codigo=codigo, nombre=data.nombre)
    db.add(asiento)
    try:
        db.flush()
        if data.gestor is not None and email is not None:
            db.add(
                User(
                    email=email,
                    codigo=_codigo_usuario_libre(db, codigo),
                    hashed_password=hash_password(data.gestor.password.get_secret_value()),
                    full_name=data.gestor.full_name,
                    role="gestor",
                    is_active=True,
                    asiento_id=asiento.id,
                )
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        # Carrera entre la comprobación y el INSERT: se devuelve el mismo
        # código estable que en el camino normal.
        if db.scalar(select(Asiento.id).where(Asiento.codigo == codigo)) is not None:
            raise ErrorApi(409, "ESTUDIO_YA_EXISTE") from None
        raise ErrorApi(409, "USUARIO_YA_EXISTE") from None

    db.refresh(asiento)
    return _estudio_read(db, asiento)


@router.get("/estudios/{estudio_id}", response_model=EstudioRead)
def detalle_estudio(
    estudio_id: str,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> EstudioRead:
    return _estudio_read(db, _estudio_o_404(db, estudio_id))


@router.patch("/estudios/{estudio_id}", response_model=EstudioRead)
def actualizar_estudio(
    estudio_id: str,
    data: EstudioUpdate,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> EstudioRead:
    if data.nombre is None and data.activo is None:
        raise ErrorApi(422, "ESTUDIO_SIN_CAMBIOS")

    asiento = _estudio_o_404(db, estudio_id)
    if data.nombre is not None:
        asiento.nombre = data.nombre
    if data.activo is not None:
        asiento.activo = data.activo
    db.commit()
    db.refresh(asiento)
    return _estudio_read(db, asiento)


@router.get("/estudios/{estudio_id}/borrado", response_model=BorradoEstudioRead)
def resumen_borrado_estudio(
    estudio_id: str,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> BorradoEstudioRead:
    """Devuelve todo lo que se eliminaría al borrar el estudio."""
    return _resumen_borrado_estudio(db, _estudio_o_404(db, estudio_id))


@router.delete("/estudios/{estudio_id}", status_code=status.HTTP_204_NO_CONTENT)
def borrar_estudio(
    estudio_id: str,
    confirmar: str = Query(min_length=1, max_length=24),
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    """Borra el estudio y todos sus datos, conservando el ledger.

    El borrado es físico y en una sola transacción. Se vacían todas las tablas
    con ``asiento_id`` (incluidos los usuarios del estudio) y, por último, el
    asiento. ``auditoria_eventos`` no se toca: el historial de seguridad se
    conserva. Para evitar borrados accidentales hay que repetir el código del
    estudio en ``?confirmar=``.
    """
    asiento = _estudio_o_404(db, estudio_id)
    if confirmar.strip().upper() != asiento.codigo.upper():
        raise ErrorApi(409, "CONFIRMACION_INCORRECTA")

    tablas = _tablas_borrado_estudio(db)
    try:
        for tabla in tablas:
            db.execute(
                text(f"DELETE FROM {_ident(tabla)} WHERE asiento_id = :asiento"),
                {"asiento": asiento.id},
            )
        db.delete(asiento)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ErrorApi(409, "ESTUDIO_CON_DEPENDENCIAS") from None


@router.get(
    "/estudios/{estudio_id}/usuarios",
    response_model=list[UsuarioPlataformaRead],
)
def usuarios_del_estudio(
    estudio_id: str,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[UsuarioPlataformaRead]:
    asiento = _estudio_o_404(db, estudio_id)
    usuarios = list(
        db.scalars(select(User).where(User.asiento_id == asiento.id).order_by(User.email))
    )
    return [_usuario_read(db, usuario, asiento.codigo) for usuario in usuarios]


@router.post(
    "/estudios/{estudio_id}/usuarios",
    response_model=UsuarioPlataformaRead,
    status_code=status.HTTP_201_CREATED,
)
def crear_usuario_de_estudio(
    estudio_id: str,
    data: UsuarioEstudioCreate,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> UsuarioPlataformaRead:
    asiento = _estudio_o_404(db, estudio_id)
    rol = _rol_valido(data.role)
    email = str(data.email).strip().lower()

    if _email_existe(db, email):
        raise ErrorApi(409, "USUARIO_YA_EXISTE")

    usuario = User(
        email=email,
        codigo=_codigo_usuario_libre(db, asiento.codigo),
        hashed_password=hash_password(data.password.get_secret_value()),
        full_name=data.full_name,
        role=rol,
        is_active=True,
        asiento_id=asiento.id,
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ErrorApi(409, "USUARIO_YA_EXISTE") from None
    db.refresh(usuario)
    return _usuario_read(db, usuario, asiento.codigo)


# ---------------------------------------------------------------------------
# Usuarios de estudio (global)
# ---------------------------------------------------------------------------


@router.get("/usuarios", response_model=list[UsuarioPlataformaRead])
def listar_usuarios(
    q: str | None = Query(default=None, max_length=200),
    asiento_id: uuid.UUID | None = None,
    activo: bool | None = None,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[UsuarioPlataformaRead]:
    consulta = select(User, Asiento.codigo).outerjoin(Asiento, User.asiento_id == Asiento.id)
    termino = (q or "").strip()
    if termino:
        patron = f"%{termino}%"
        consulta = consulta.where(
            or_(
                User.email.ilike(patron),
                User.full_name.ilike(patron),
                User.codigo.ilike(patron),
            )
        )
    if asiento_id is not None:
        consulta = consulta.where(User.asiento_id == asiento_id)
    if activo is not None:
        consulta = consulta.where(User.is_active.is_(activo))
    consulta = consulta.order_by(User.email).limit(LIMITE_LISTADO)

    return [
        _usuario_read(db, usuario, codigo or "") for usuario, codigo in db.execute(consulta).all()
    ]


@router.post(
    "/usuarios",
    response_model=UsuarioPlataformaRead,
    status_code=status.HTTP_201_CREATED,
)
def crear_usuario(
    data: UsuarioCreate,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> UsuarioPlataformaRead:
    """Crea un usuario de estudio. Las cuentas de plataforma van por /admins."""
    rol = _rol_valido(data.role)
    asiento = _estudio_o_404(db, data.asiento_id)
    email = str(data.email).strip().lower()

    if _email_existe(db, email):
        raise ErrorApi(409, "USUARIO_YA_EXISTE")

    usuario = User(
        email=email,
        codigo=_codigo_usuario_libre(db, asiento.codigo),
        hashed_password=hash_password(data.password.get_secret_value()),
        full_name=data.full_name,
        role=rol,
        is_active=True,
        asiento_id=asiento.id,
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ErrorApi(409, "USUARIO_YA_EXISTE") from None
    db.refresh(usuario)
    return _usuario_read(db, usuario, asiento.codigo)


@router.patch("/usuarios/{usuario_id}", response_model=UsuarioPlataformaRead)
def actualizar_usuario(
    usuario_id: str,
    data: UsuarioUpdate,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> UsuarioPlataformaRead:
    if data.full_name is None and data.role is None and data.is_active is None:
        raise ErrorApi(422, "USUARIO_SIN_CAMBIOS")

    usuario = _usuario_o_404(db, usuario_id)
    if data.full_name is not None:
        usuario.full_name = data.full_name
    if data.role is not None:
        usuario.role = _rol_valido(data.role)
    if data.is_active is not None:
        usuario.is_active = data.is_active
    db.commit()
    db.refresh(usuario)
    return _usuario_read(db, usuario)


@router.post("/usuarios/{usuario_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def resetear_password(
    usuario_id: str,
    data: PasswordReset,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    usuario = _usuario_o_404(db, usuario_id)
    usuario.hashed_password = hash_password(data.password.get_secret_value())
    db.commit()


@router.post("/usuarios/{usuario_id}/asiento", response_model=UsuarioPlataformaRead)
def asignar_usuario(
    usuario_id: str,
    data: AsignacionRequest,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> UsuarioPlataformaRead:
    if _es_id_plataforma(db, usuario_id):
        raise ErrorApi(409, "CUENTA_PLATAFORMA_NO_ASIGNABLE")

    usuario = _usuario_o_404(db, usuario_id)
    asiento = _estudio_o_404(db, data.asiento_id)

    if usuario.asiento_id != asiento.id:
        usuario.codigo = _codigo_usuario_libre(db, asiento.codigo)
    usuario.asiento_id = asiento.id
    db.commit()
    db.refresh(usuario)
    return _usuario_read(db, usuario, asiento.codigo)


@router.delete("/usuarios/{usuario_id}", status_code=status.HTTP_204_NO_CONTENT)
def desactivar_usuario(
    usuario_id: str,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    usuario = _usuario_o_404(db, usuario_id)
    if not usuario.is_active:
        raise ErrorApi(404, "USUARIO_NO_EXISTE")
    usuario.is_active = False
    db.commit()


@router.delete("/usuarios/{usuario_id}/definitivo", status_code=status.HTTP_204_NO_CONTENT)
def borrar_usuario_definitivo(
    usuario_id: str,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    """Borra la fila del usuario de estudio.

    Las referencias de negocio (horas, diario, evidencias, uso de IA) están
    declaradas ``ON DELETE SET NULL``: se conservan los datos, sin autor. Un
    un gestor de estudio se puede borrar: el estudio queda sin gestor, pero
    conserva todos sus datos.
    """
    usuario = _usuario_o_404(db, usuario_id)
    try:
        db.delete(usuario)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ErrorApi(409, "USUARIO_CON_DEPENDENCIAS") from None


# ---------------------------------------------------------------------------
# Admins de plataforma
# ---------------------------------------------------------------------------


@router.get("/admins", response_model=list[PlatformAdminRead])
def listar_admins(
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[PlatformAdminRead]:
    admins = list(db.scalars(select(PlatformAdmin).order_by(PlatformAdmin.email)))
    return [_admin_read(admin) for admin in admins]


@router.post("/admins", response_model=PlatformAdminRead, status_code=status.HTTP_201_CREATED)
def crear_admin(
    data: PlatformAdminCreate,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> PlatformAdminRead:
    email = str(data.email).strip().lower()
    if _email_existe(db, email):
        raise ErrorApi(409, "USUARIO_YA_EXISTE")

    admin = PlatformAdmin(
        email=email,
        codigo=_codigo_plataforma_libre(db),
        hashed_password=hash_password(data.password.get_secret_value()),
        full_name=data.full_name,
        is_active=True,
    )
    db.add(admin)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ErrorApi(409, "USUARIO_YA_EXISTE") from None
    db.refresh(admin)
    return _admin_read(admin)


@router.patch("/admins/{admin_id}", response_model=PlatformAdminRead)
def actualizar_admin(
    admin_id: str,
    data: PlatformAdminUpdate,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> PlatformAdminRead:
    if data.full_name is None and data.is_active is None:
        raise ErrorApi(422, "USUARIO_SIN_CAMBIOS")

    admin = _admin_o_404(db, admin_id)
    if data.is_active is False:
        _proteger_ultimo_admin(db, admin)
    if data.full_name is not None:
        admin.full_name = data.full_name
    if data.is_active is not None:
        admin.is_active = data.is_active
    db.commit()
    db.refresh(admin)
    return _admin_read(admin)


@router.post("/admins/{admin_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def resetear_password_admin(
    admin_id: str,
    data: PasswordReset,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    admin = _admin_o_404(db, admin_id)
    admin.hashed_password = hash_password(data.password.get_secret_value())
    db.commit()


@router.delete("/admins/{admin_id}", status_code=status.HTTP_204_NO_CONTENT)
def desactivar_admin(
    admin_id: str,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    admin = _admin_o_404(db, admin_id)
    if not admin.is_active:
        raise ErrorApi(404, "ADMIN_NO_EXISTE")
    _proteger_ultimo_admin(db, admin)
    admin.is_active = False
    db.commit()


@router.delete("/admins/{admin_id}/definitivo", status_code=status.HTTP_204_NO_CONTENT)
def borrar_admin_definitivo(
    admin_id: str,
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    admin = _admin_o_404(db, admin_id)
    _proteger_ultimo_admin(db, admin)
    if admin.id == _admin.id:
        raise ErrorApi(409, "NO_PUEDES_BORRARTE")
    db.delete(admin)
    db.commit()


# ---------------------------------------------------------------------------
# Estado
# ---------------------------------------------------------------------------


@router.get("/estado", response_model=EstadoPlataforma)
def estado_plataforma(
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> EstadoPlataforma:
    db.execute(text("SELECT 1"))
    total_asientos = int(db.scalar(select(func.count(Asiento.id))) or 0)
    asientos_activos = int(
        db.scalar(select(func.count(Asiento.id)).where(Asiento.activo.is_(True))) or 0
    )
    total_usuarios = int(db.scalar(select(func.count(User.id))) or 0)
    usuarios_activos = int(
        db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0
    )
    admins_plataforma = int(
        db.scalar(select(func.count(PlatformAdmin.id)).where(PlatformAdmin.is_active.is_(True)))
        or 0
    )
    resumen_ledger = auditoria.resumen()
    cadena = resumen_ledger["cadena"]
    return EstadoPlataforma(
        app=settings.APP_NAME,
        version=settings.APP_VERSION,
        entorno=settings.APP_ENV,
        salud="ok",
        asientos=ContadoresAsientos(total=total_asientos, activos=asientos_activos),
        usuarios=ContadoresUsuarios(
            total=total_usuarios,
            activos=usuarios_activos,
            plataforma=admins_plataforma,
        ),
        ledger=EstadoLedger(
            eventos=int(resumen_ledger["eventos"]),
            ok=bool(cadena.get("ok")),
            roto_en=cadena.get("roto_en"),
        ),
    )


# ---------------------------------------------------------------------------
# Auditoría (EX-29)
# ---------------------------------------------------------------------------


@router.get("/auditoria", response_model=RespuestaAuditoria)
def listar_auditoria(
    estudio_id: uuid.UUID | None = None,
    sin_asiento: bool = False,
    actor_id: uuid.UUID | None = None,
    modulo: str | None = Query(default=None, max_length=64),
    metodo: str | None = Query(default=None, max_length=10),
    evento: str | None = Query(default=None, max_length=10),
    resultado: str | None = Query(default=None, max_length=10),
    desde: datetime | None = None,
    hasta: datetime | None = None,
    q: str | None = Query(default=None, max_length=200),
    limite: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _admin: PlatformAdmin = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> RespuestaAuditoria:
    """Trazas del ledger global con filtros para el backoffice.

    ``estudio_id`` limita a un asiento; ``sin_asiento`` deja solo los eventos
    de plataforma y formularios públicos. El resto de filtros son opcionales:
    la respuesta incluye el total sin paginar y la lista de módulos vistos para
    que la UI pueda ofrecer un selector real.
    """
    if metodo is not None:
        metodo = metodo.upper()
        if metodo not in METODOS_AUDITADOS:
            raise ErrorApi(422, "METODO_INVALIDO")
    if evento is not None and evento not in ("intent", "result"):
        raise ErrorApi(422, "EVENTO_INVALIDO")
    if resultado is not None and resultado not in ("ok", "error"):
        raise ErrorApi(422, "RESULTADO_INVALIDO")
    # FastAPI acepta fechas sin zona; el ledger está en UTC y no se comparan
    # valores naive con aware.
    if desde is not None and desde.tzinfo is None:
        desde = desde.replace(tzinfo=UTC)
    if hasta is not None and hasta.tzinfo is None:
        hasta = hasta.replace(tzinfo=UTC)
    if desde is not None and hasta is not None and desde > hasta:
        raise ErrorApi(422, "RANGO_INVALIDO")

    datos = consultar_trazas_plataforma(
        db,
        asiento_id=estudio_id,
        sin_asiento=sin_asiento,
        actor_id=actor_id,
        modulo=modulo,
        metodo=metodo,
        evento=evento,
        resultado=resultado,
        desde=desde,
        hasta=hasta,
        q=q,
        limite=limite,
        offset=offset,
    )
    return RespuestaAuditoria(**datos)
