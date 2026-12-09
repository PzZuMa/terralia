import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator

CODIGO_ASIENTO = re.compile(r"^[A-Za-z0-9_-]{4,24}$")


class AsientoCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codigo: str
    nombre: str

    @field_validator("codigo")
    @classmethod
    def normalizar_codigo(cls, value: str) -> str:
        value = value.strip().upper()
        if not CODIGO_ASIENTO.fullmatch(value):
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


class AsientoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    codigo: str
    nombre: str
    activo: bool
    created_at: datetime
    updated_at: datetime


class UsuarioRead(BaseModel):
    """Usuario del estudio visto por su gestor.

    ``es_gestionable`` es falso para las cuentas con rol ``gestor``: esas las
    gestiona plataforma. El código de acceso se incluye para que el gestor
    pueda entregarlo al usuario.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    codigo: str | None
    full_name: str
    role: str
    is_active: bool
    asiento_id: uuid.UUID
    last_login: datetime | None
    created_at: datetime
    updated_at: datetime
    es_gestionable: bool = True
