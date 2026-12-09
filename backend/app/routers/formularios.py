"""Rutas de los formularios públicos y su vigilancia (EX-09).

Los formularios no usan la sesión de plataforma: se autorizan con un código y
un token propio de 24 h (``type`` ``diag``/``f2``) que viaja en
``X-Diag-Session`` / ``X-F2-Session``. El código de las rutas de datos sale
siempre del token verificado; el cuerpo y la query se ignoran.

``/api/formulario2/admin`` **no existe**: en la fuente el HTML lo llamaba pero
el servidor nunca lo implementó; la vigilancia de oficina cubre el caso. El
test fija el 404.

Los GET no se auditan; login y PUT dejan intent/result con el módulo real
(``diagnostico``/``formulario2``) y el estado HTTP verdadero.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, require_estudio_titular
from app.core.errores import ErrorApi
from app.core.rate_limit import limiter
from app.core.security import (
    TOKEN_FORMULARIO_DIAG,
    TOKEN_FORMULARIO_F2,
    create_formulario_token,
    decode_token,
)
from app.database.base import get_db
from app.schemas.formularios import (
    AdminDiagnosticoRespuesta,
    GuardarSeccionEntrada,
    LoginDiagRespuesta,
    LoginEntrada,
    LoginF2Respuesta,
    RespuestaDatos,
    RespuestaGuardado,
    VigilanciaDiagnostico,
    VigilanciaF2,
)
from app.services.formularios import (
    ERROR_CODIGO,
    ERROR_SESION,
    admin_diagnostico,
    buscar_codigo,
    guardar_seccion,
    leer_datos,
    normalizar_codigo,
    registrar_acceso,
    vigilancia_diagnostico,
    vigilancia_formulario2,
)

router = APIRouter(prefix="/api", tags=["formularios"])

TIPO_TOKEN = {
    "diagnostico": TOKEN_FORMULARIO_DIAG,
    "formulario2": TOKEN_FORMULARIO_F2,
}


@dataclass(frozen=True)
class SesionFormulario:
    db: Session
    codigo: str
    empresa: str
    rol: str


def _resolver_sesion(
    db: Session, formulario: str, token: str | None
) -> SesionFormulario:
    payload = (
        decode_token(token, expected_type=TIPO_TOKEN[formulario]) if token else None
    )
    codigo = normalizar_codigo(payload.get("sub")) if payload else ""
    entrada = buscar_codigo(db, formulario, codigo) if codigo else None
    if entrada is None:
        raise ErrorApi(
            401,
            ERROR_SESION[formulario],
            "Vuelve a entrar con tu código del formulario.",
        )
    return SesionFormulario(
        db=db,
        codigo=entrada.codigo,
        empresa=entrada.empresa,
        rol=entrada.rol,
    )


def sesion_diagnostico(
    x_diag_session: str | None = Header(default=None, alias="X-Diag-Session"),
    db: Session = Depends(get_db),
) -> SesionFormulario:
    return _resolver_sesion(db, "diagnostico", x_diag_session)


def sesion_formulario2(
    x_f2_session: str | None = Header(default=None, alias="X-F2-Session"),
    db: Session = Depends(get_db),
) -> SesionFormulario:
    return _resolver_sesion(db, "formulario2", x_f2_session)


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------


@router.post("/diagnostico/login", response_model=LoginDiagRespuesta)
@limiter.limit("5/minute")
def login_diagnostico(
    request: Request,
    payload: LoginEntrada,
    db: Session = Depends(get_db),
):
    codigo = normalizar_codigo(payload.codigo)
    entrada = buscar_codigo(db, "diagnostico", codigo)
    registrar_acceso(
        db, "diagnostico", codigo, entrada is not None, entrada.empresa if entrada else None
    )
    if entrada is None:
        raise ErrorApi(401, ERROR_CODIGO["diagnostico"])
    return {
        "ok": True,
        "token": create_formulario_token(entrada.codigo, TOKEN_FORMULARIO_DIAG),
        "empresa": entrada.empresa,
    }


@router.post("/formulario2/login", response_model=LoginF2Respuesta)
@limiter.limit("5/minute")
def login_formulario2(
    request: Request,
    payload: LoginEntrada,
    db: Session = Depends(get_db),
):
    codigo = normalizar_codigo(payload.codigo)
    entrada = buscar_codigo(db, "formulario2", codigo)
    registrar_acceso(
        db, "formulario2", codigo, entrada is not None, entrada.empresa if entrada else None
    )
    if entrada is None:
        raise ErrorApi(401, ERROR_CODIGO["formulario2"])
    return {
        "ok": True,
        "token": create_formulario_token(entrada.codigo, TOKEN_FORMULARIO_F2),
        "empresa": entrada.empresa,
        "rol": entrada.rol,
    }


# ---------------------------------------------------------------------------
# Datos del diagnóstico
# ---------------------------------------------------------------------------


@router.get("/diagnostico/datos", response_model=RespuestaDatos)
def get_datos_diagnostico(
    sesion: SesionFormulario = Depends(sesion_diagnostico),
):
    return {
        "ok": True,
        "datos": leer_datos(sesion.db, "diagnostico", sesion.codigo),
        "empresa": sesion.empresa,
    }


@router.put("/diagnostico/datos", response_model=RespuestaGuardado)
def put_datos_diagnostico(
    payload: GuardarSeccionEntrada,
    sesion: SesionFormulario = Depends(sesion_diagnostico),
):
    completadas = guardar_seccion(
        sesion.db,
        "diagnostico",
        sesion.codigo,
        sesion.empresa,
        payload.seccion,
        payload.datos,
    )
    return {"ok": True, "completadas": completadas}


@router.get("/diagnostico/admin", response_model=AdminDiagnosticoRespuesta)
def get_admin_diagnostico(
    sesion: SesionFormulario = Depends(sesion_diagnostico),
):
    if sesion.rol != "admin":
        raise ErrorApi(403, "NO_ADMIN")
    return admin_diagnostico(sesion.db)


# ---------------------------------------------------------------------------
# Datos del Formulario 2
# ---------------------------------------------------------------------------


@router.get("/formulario2/datos", response_model=RespuestaDatos)
def get_datos_formulario2(
    sesion: SesionFormulario = Depends(sesion_formulario2),
):
    return {
        "ok": True,
        "datos": leer_datos(sesion.db, "formulario2", sesion.codigo),
        "empresa": sesion.empresa,
    }


@router.put("/formulario2/datos", response_model=RespuestaGuardado)
def put_datos_formulario2(
    payload: GuardarSeccionEntrada,
    sesion: SesionFormulario = Depends(sesion_formulario2),
):
    completadas = guardar_seccion(
        sesion.db,
        "formulario2",
        sesion.codigo,
        sesion.empresa,
        payload.seccion,
        payload.datos,
    )
    return {"ok": True, "completadas": completadas}


# ---------------------------------------------------------------------------
# Vigilancia (sesión de plataforma, solo estudio/admin)
# ---------------------------------------------------------------------------


@router.get("/diagnostico/vigilancia", response_model=VigilanciaDiagnostico)
def get_vigilancia_diagnostico(
    context: TenantContext = Depends(require_estudio_titular),
):
    return vigilancia_diagnostico(context.db)


@router.get("/formulario2/vigilancia", response_model=VigilanciaF2)
def get_vigilancia_formulario2(
    context: TenantContext = Depends(require_estudio_titular),
):
    return vigilancia_formulario2(context.db)
