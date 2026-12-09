import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from app.config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


SCOPE_ESTUDIO = "tenant"
SCOPE_PLATAFORMA = "platform"
SCOPES = frozenset({SCOPE_ESTUDIO, SCOPE_PLATAFORMA})


def _encode(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    scope: str | None = None,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + expires_delta,
    }
    if scope is not None:
        payload["scope"] = scope
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(subject: str, scope: str = SCOPE_ESTUDIO) -> str:
    return _encode(
        subject,
        "access",
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        scope,
    )


def create_refresh_token(subject: str, scope: str = SCOPE_ESTUDIO) -> str:
    return _encode(
        subject,
        "refresh",
        timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        scope,
    )


# Tokens de los formularios públicos. El sujeto es el código del formulario y
# el ``type`` impide que valga como token de plataforma (o al revés).
TOKEN_FORMULARIO_DIAG = "diag"
TOKEN_FORMULARIO_F2 = "f2"
FORMULARIO_TOKEN_HORAS = 24


def create_formulario_token(codigo: str, tipo: str) -> str:
    if tipo not in (TOKEN_FORMULARIO_DIAG, TOKEN_FORMULARIO_F2):
        raise ValueError(f"tipo de token de formulario inválido: {tipo!r}")
    return _encode(codigo, tipo, timedelta(hours=FORMULARIO_TOKEN_HORAS))


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any] | None:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.InvalidTokenError:
        return None
    if expected_type is not None and payload.get("type") != expected_type:
        return None
    return payload
