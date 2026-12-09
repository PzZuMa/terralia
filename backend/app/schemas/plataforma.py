"""Esquemas del backoffice de plataforma (EX-26).

La contraseña viaja como ``SecretStr`` y nunca se serializa en una respuesta.
La validación de rol se hace en el router para devolver el código estable
``ROL_INVALIDO``; la de contraseña (12 caracteres y 72 bytes) vive aquí.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
)

CODIGO_ESTUDIO = re.compile(r"^[A-Za-z0-9_-]{4,24}$")

ROLES_USUARIO = frozenset({"socio", "estudio", "gestor", "tecnico", "delineante", "operator"})
# El gestor del estudio gestiona su equipo, pero no a otros gestores: esa
# capacidad queda reservada a plataforma.
ROLES_EQUIPO = ROLES_USUARIO - {"gestor"}
ROL_PLATAFORMA = "platform_admin"
# El backend existente usa ``operator``; se acepta el alias español y se
# guarda el rol canónico.
ALIAS_ROL = {"operador": "operator"}


def normalizar_rol(valor: str) -> str | None:
    """Devuelve el rol canónico o ``None`` si no es válido."""
    rol = str(valor or "").strip().lower()
    rol = ALIAS_ROL.get(rol, rol)
    return rol if rol in ROLES_USUARIO else None


def normalizar_rol_equipo(valor: str) -> str | None:
    """Rol que puede gestionar un gestor (nunca ``gestor``)."""
    rol = normalizar_rol(valor)
    return rol if rol in ROLES_EQUIPO else None


def _validar_password(valor: SecretStr) -> SecretStr:
    crudo = valor.get_secret_value()
    if len(crudo) < 12:
        raise ValueError("la contraseña debe tener al menos 12 caracteres")
    if len(crudo.encode("utf-8")) > 72:
        raise ValueError("la contraseña no puede superar 72 bytes")
    return valor


class GestorNuevo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: SecretStr

    @field_validator("email")
    @classmethod
    def normalizar_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("full_name")
    @classmethod
    def normalizar_nombre(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value

    @field_validator("password")
    @classmethod
    def validar_password(cls, value: SecretStr) -> SecretStr:
        return _validar_password(value)


class PlatformAdminCreate(BaseModel):
    """Alta de otra cuenta de plataforma. No admite rol ni asiento."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: SecretStr

    @field_validator("email")
    @classmethod
    def normalizar_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("full_name")
    @classmethod
    def normalizar_nombre(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value

    @field_validator("password")
    @classmethod
    def validar_password(cls, value: SecretStr) -> SecretStr:
        return _validar_password(value)


class PlatformAdminUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = None
    is_active: bool | None = None

    @field_validator("full_name")
    @classmethod
    def normalizar_nombre(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value


class EstudioCreate(BaseModel):
    """Alta de estudio.

    ``codigo`` y ``gestor`` son opcionales: el código se genera a partir del
    nombre cuando no se indica (pensado para el alta rápida desde la UI) y el
    primer gestor puede crearse después. El alta conjunta sigue soportada para
    importaciones y clientes existentes.
    """

    model_config = ConfigDict(extra="forbid")

    codigo: str | None = None
    nombre: str
    gestor: GestorNuevo | None = None

    @field_validator("codigo")
    @classmethod
    def normalizar_codigo(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip().upper()
        if not CODIGO_ESTUDIO.fullmatch(value):
            raise ValueError("código inválido: 4-24 caracteres [A-Za-z0-9_-]")
        if value == "PLAT" or value.startswith("PLAT-"):
            raise ValueError("código reservado para las cuentas de plataforma")
        return value

    @field_validator("nombre")
    @classmethod
    def normalizar_nombre(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value


class EstudioUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str | None = None
    activo: bool | None = None

    @field_validator("nombre")
    @classmethod
    def normalizar_nombre(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value


class UsuarioEstudioCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: SecretStr
    role: str = "operador"

    @field_validator("email")
    @classmethod
    def normalizar_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("full_name")
    @classmethod
    def normalizar_nombre(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value

    @field_validator("password")
    @classmethod
    def validar_password(cls, value: SecretStr) -> SecretStr:
        return _validar_password(value)


class UsuarioCreate(UsuarioEstudioCreate):
    """Alta de un usuario de estudio desde plataforma.

    ``asiento_id`` es obligatorio: las cuentas de plataforma se crean por
    ``POST /api/plataforma/admins`` y no comparten tabla ni rol.
    """

    asiento_id: uuid.UUID


class UsuarioEquipoCreate(BaseModel):
    """Alta de un usuario no-gestor por el gestor de su propio estudio."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: SecretStr
    role: str = "operador"

    @field_validator("email")
    @classmethod
    def normalizar_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("full_name")
    @classmethod
    def normalizar_nombre(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value

    @field_validator("password")
    @classmethod
    def validar_password(cls, value: SecretStr) -> SecretStr:
        return _validar_password(value)


class UsuarioEquipoUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = None
    role: str | None = None
    is_active: bool | None = None

    @field_validator("full_name")
    @classmethod
    def normalizar_nombre(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value


class UsuarioUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = None
    role: str | None = None
    is_active: bool | None = None

    @field_validator("full_name")
    @classmethod
    def normalizar_nombre(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: SecretStr

    @field_validator("password")
    @classmethod
    def validar_password(cls, value: SecretStr) -> SecretStr:
        return _validar_password(value)


class AsignacionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asiento_id: uuid.UUID


class EstudioRead(BaseModel):
    id: uuid.UUID
    codigo: str
    nombre: str
    activo: bool
    created_at: datetime
    updated_at: datetime
    usuarios: int
    usuarios_activos: int


class SeccionBorradoEstudio(BaseModel):
    tabla: str
    etiqueta: str
    cantidad: int


class BorradoEstudioRead(BaseModel):
    id: uuid.UUID
    codigo: str
    nombre: str
    usuarios: int
    total_registros: int
    secciones: list[SeccionBorradoEstudio]
    auditoria_eventos: int


class UsuarioPlataformaRead(BaseModel):
    """Usuario de estudio visto desde el backoffice de plataforma."""

    id: uuid.UUID
    email: EmailStr
    codigo: str | None
    full_name: str
    role: str
    is_active: bool
    asiento_id: uuid.UUID
    asiento_codigo: str
    last_login: datetime | None
    created_at: datetime
    updated_at: datetime


class PlatformAdminRead(BaseModel):
    """Cuenta de plataforma. El rol es sintético: no vive en la tabla."""

    id: uuid.UUID
    email: EmailStr
    codigo: str | None
    full_name: str
    role: str = ROL_PLATAFORMA
    is_active: bool
    asiento_id: None = None
    asiento_codigo: None = None
    last_login: datetime | None
    created_at: datetime
    updated_at: datetime


class ContadoresAsientos(BaseModel):
    total: int
    activos: int


class ContadoresUsuarios(BaseModel):
    total: int
    activos: int
    plataforma: int


class EstadoLedger(BaseModel):
    eventos: int
    ok: bool
    roto_en: int | None = None


class EstadoPlataforma(BaseModel):
    ok: bool = True
    app: str
    version: str
    entorno: str
    salud: str
    asientos: ContadoresAsientos
    usuarios: ContadoresUsuarios
    ledger: EstadoLedger


class EventoAuditoria(BaseModel):
    """Evento del ledger visto por plataforma, con estudio y actor resueltos.

    ``actor_tipo`` distingue un usuario de estudio de un admin de plataforma.
    Si la cuenta o el estudio ya no existen, sus etiquetas quedan en ``None``
    pero el evento se conserva: el ledger es append-only.
    """

    seq: int
    t: str
    evento: str
    metodo: str
    ruta: str
    estado: int | None
    modulo: str | None
    asiento_id: uuid.UUID | None
    asiento_codigo: str | None
    asiento_nombre: str | None
    actor_id: uuid.UUID | None
    actor_email: str | None
    actor_nombre: str | None
    actor_tipo: str | None


class RespuestaAuditoria(BaseModel):
    ok: bool = True
    total: int
    eventos: list[EventoAuditoria]
    modulos: list[str]
