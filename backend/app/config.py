import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración única para API, Alembic y scripts.

    En local se lee el `.env` del proyecto (../.env respecto a backend/).
    En Docker las variables llegan mediante `env_file` de Compose.
    """

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # Aplicación
    APP_NAME: str = "Terralia"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["production", "development", "test"] = "production"
    DEBUG: bool = False

    # Adjuntos del diario de obra (binarios fuera de la base).
    # En producción debe apuntar a un volumen persistente; ver README-OPS.
    DIARIO_ADJUNTOS_DIR: str = "data/diario"

    # Planos de la mesa (binarios fuera de la base). Igual que los adjuntos,
    # en producción debe ser un volumen persistente; ver README-OPS.
    PLANOS_DIR: str = "data/planos"

    # Modelos FreeCAD (modelo.ifc, modelo.FCStd e informe.json). Volumen
    # persistente en producción; los tests y E2E lo redirigen a /tmp.
    FREECAD_DIR: str = "data/freecad"
    # Ruta opcional del binario freecadcmd; si falta se busca en PATH.
    FREECAD_CMD: str | None = None
    # Reservado para un conversor DWG externo. EX-11 no lo usa: DWG responde
    # 415 DWG_NO_SOPORTADO (ver README-OPS).
    CAD_DWG2DXF: str | None = None

    # Sidecar BCF externo (obra-bcf-core). Opcional: sin URL/clave, todo
    # /api/bcf/* responde 503 BCF_NO_CONFIGURADO. No va en Docker y la clave
    # nunca se imprime ni se escribe en el ledger. Ver README-OPS.
    BCF_CORE_URL: str | None = None
    BCF_CORE_KEY: str | None = None

    # Base de datos
    DATABASE_URL: str
    DEV_DATABASE_URL: str | None = None
    TEST_DATABASE_URL: str | None = None

    # JWT
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Cookies
    COOKIE_SECURE: bool = True
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"

    # CORS (solo necesario si el frontend llama a la API sin pasar por Nginx)
    # NoDecode permite aceptar "a,b" además de un JSON array.
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:5176"]

    # Seed del administrador inicial
    ADMIN_EMAIL: str | None = None
    ADMIN_PASSWORD: str | None = None
    ADMIN_NAME: str = "Administrador"

    # Correo saliente (SMTP). El servicio es opcional: sin SMTP_HOST o sin
    # remitente, app.services.correo responde 503 EMAIL_NO_CONFIGURADO y el
    # resto de la aplicación sigue funcionando. Ninguna de estas variables se
    # envía al navegador ni se escribe en el ledger.
    SMTP_HOST: str | None = None
    SMTP_PORT: int | None = None
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM_EMAIL: str | None = None
    SMTP_FROM_NAME: str = "Terralia"
    SMTP_REPLY_TO: str | None = None
    # starttls (587), ssl (465) o none (solo para un relay local de confianza).
    # Se acepta «tls» como alias de starttls; la validación final vive en
    # app.services.correo para no impedir el arranque por un valor laxo.
    SMTP_SECURITY: str | None = None
    SMTP_TIMEOUT: float = 20.0
    SMTP_VERIFY_CERTS: bool = True
    SMTP_REINTENTOS: int = 2
    SMTP_ESPERA_REINTENTO: float = 1.0
    SMTP_MAX_DESTINATARIOS: int = 100

    @field_validator("DEBUG", "COOKIE_SECURE", "SMTP_VERIFY_CERTS", mode="before")
    @classmethod
    def coerce_bool(cls, value):
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on"}:
                return True
            if normalized in {"0", "false", "no", "off"}:
                return False
        return value

    @field_validator("APP_ENV", mode="before")
    @classmethod
    def coerce_app_env(cls, value):
        if value is None:
            return "production"
        normalized = str(value).strip().lower()
        if normalized not in {"production", "development", "test"}:
            raise ValueError("APP_ENV must be 'production', 'development' or 'test'")
        return normalized

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def coerce_cors_origins(cls, value):
        if value is None or isinstance(value, list):
            return value
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def validate_environment(self):
        if self.APP_ENV == "production":
            if not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SECURE must be true in production")
            if len(self.SECRET_KEY) < 32:
                raise ValueError("SECRET_KEY must be at least 32 characters in production")
            if "CHANGE_ME" in self.SECRET_KEY or "CHANGE_ME" in self.DATABASE_URL:
                raise ValueError("Production secrets still contain CHANGE_ME placeholders")
        if self.APP_ENV == "development" and not self.DEV_DATABASE_URL:
            raise ValueError("DEV_DATABASE_URL is required when APP_ENV is 'development'")
        return self

    @property
    def effective_database_url(self) -> str:
        """Alembic, tests y API usan la base adecuada según APP_ENV."""
        if self.APP_ENV == "development":
            return self.DEV_DATABASE_URL or self.DATABASE_URL
        if self.APP_ENV == "test":
            return self.TEST_DATABASE_URL or self.DEV_DATABASE_URL or self.DATABASE_URL
        return self.DATABASE_URL

    @property
    def rate_limit_enabled(self) -> bool:
        return self.APP_ENV != "test"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
