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


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class LoginCodigoRequest(BaseModel):
    codigo: str = Field(min_length=4, max_length=64)


class PerfilUpdate(BaseModel):
    """Cambios que el propio usuario puede hacer en sus datos personales.

    El email no se puede cambiar desde el perfil: es el identificador de
    acceso y su unicidad se controla entre dos tablas. Un cambio de email
    exige una operación de plataforma.
    """

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=200)

    @field_validator("full_name")
    @classmethod
    def normalizar_nombre(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 200:
            raise ValueError("nombre debe tener entre 1 y 200 caracteres")
        return value


class CambioPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=72)
    new_password: SecretStr

    @field_validator("new_password")
    @classmethod
    def validar_password(cls, value: SecretStr) -> SecretStr:
        crudo = value.get_secret_value()
        if len(crudo) < 12:
            raise ValueError("la contraseña debe tener al menos 12 caracteres")
        if len(crudo.encode("utf-8")) > 72:
            raise ValueError("la contraseña no puede superar 72 bytes")
        return value


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    codigo: str | None
    full_name: str
    role: str
    is_active: bool
    asiento_id: uuid.UUID | None
    last_login: datetime | None
    created_at: datetime
