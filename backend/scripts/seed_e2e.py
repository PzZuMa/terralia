#!/usr/bin/env python3
"""Crea el asiento y el usuario que usan los tests Playwright. Idempotente.

Solo se ejecuta con ``APP_ENV=test``: nunca toca las bases de desarrollo ni de
producción. Las credenciales son de test y viven en el repo a propósito.
"""

import sys

from sqlalchemy import select

from app.config import settings
from app.core.codigos import generar_codigo_usuario
from app.core.security import hash_password
from app.database.base import SessionLocal
from app.models.asiento import Asiento
from app.models.estudio_ex09 import DiagnosticoCodigo, Formulario2Codigo
from app.models.platform_admin import PlatformAdmin
from app.models.user import User

EMAIL = "e2e@terralia.es"
# Usuario sin acceso a Economía: fija el 403 de rol en el E2E de EX-13.
EMAIL_DELINEANTE = "e2e-delineante@terralia.es"
# Admin de plataforma (sin asiento) para el backoffice de EX-26.
EMAIL_PLATAFORMA = "plataforma@terralia.es"
PASSWORD = "e2e-password-123"
CODIGO = "E2E-01"
# Códigos de los formularios públicos. Son semi-secretos: no se imprimen en
# los logs del seed; los tests los conocen como constantes de test.
CODIGO_DIAG = "E2E-DIAG-0001"
CODIGO_F2 = "E2E-F2-0001"
EMPRESA_FORMULARIOS = "Empresa E2E"


def _codigo_libre(db, codigo_estudio: str | None) -> str:
    for _ in range(20):
        codigo = generar_codigo_usuario(codigo_estudio)
        if (
            db.scalar(select(User.id).where(User.codigo == codigo)) is None
            and db.scalar(select(PlatformAdmin.id).where(PlatformAdmin.codigo == codigo)) is None
        ):
            return codigo
    raise RuntimeError("No se pudo generar un código de usuario único")


def _sembrar_codigos(db) -> None:
    for modelo, codigo in (
        (DiagnosticoCodigo, CODIGO_DIAG),
        (Formulario2Codigo, CODIGO_F2),
    ):
        entrada = db.scalar(select(modelo).where(modelo.codigo == codigo))
        if entrada is None:
            db.add(
                modelo(
                    codigo=codigo,
                    empresa=EMPRESA_FORMULARIOS,
                    rol="empresa",
                )
            )
        else:
            entrada.empresa = EMPRESA_FORMULARIOS
            entrada.rol = "empresa"


def main() -> int:
    if settings.APP_ENV != "test":
        print("ERROR: seed_e2e solo se ejecuta con APP_ENV=test", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == CODIGO))
        if asiento is None:
            asiento = Asiento(codigo=CODIGO, nombre="Asiento E2E")
            db.add(asiento)
            db.flush()

        usuario = db.scalar(select(User).where(User.email == EMAIL))
        if usuario is None:
            usuario = User(
                email=EMAIL,
                codigo=_codigo_libre(db, CODIGO),
                hashed_password=hash_password(PASSWORD),
                full_name="Usuario E2E",
                role="gestor",
                is_active=True,
                asiento_id=asiento.id,
            )
            db.add(usuario)
        else:
            if not usuario.codigo:
                usuario.codigo = _codigo_libre(db, CODIGO)
            usuario.hashed_password = hash_password(PASSWORD)
            usuario.full_name = "Usuario E2E"
            usuario.role = "gestor"
            usuario.is_active = True
            usuario.asiento_id = asiento.id

        _sembrar_codigos(db)

        delineante = db.scalar(select(User).where(User.email == EMAIL_DELINEANTE))
        if delineante is None:
            delineante = User(
                email=EMAIL_DELINEANTE,
                codigo=_codigo_libre(db, CODIGO),
                hashed_password=hash_password(PASSWORD),
                full_name="Delineante E2E",
                role="delineante",
                is_active=True,
                asiento_id=asiento.id,
            )
            db.add(delineante)
        else:
            if not delineante.codigo:
                delineante.codigo = _codigo_libre(db, CODIGO)
            delineante.hashed_password = hash_password(PASSWORD)
            delineante.full_name = "Delineante E2E"
            delineante.role = "delineante"
            delineante.is_active = True
            delineante.asiento_id = asiento.id

        plataforma = db.scalar(select(PlatformAdmin).where(PlatformAdmin.email == EMAIL_PLATAFORMA))
        if plataforma is None:
            plataforma = PlatformAdmin(
                email=EMAIL_PLATAFORMA,
                codigo=_codigo_libre(db, None),
                hashed_password=hash_password(PASSWORD),
                full_name="Admin Plataforma E2E",
                is_active=True,
            )
            db.add(plataforma)
        else:
            if not plataforma.codigo:
                plataforma.codigo = _codigo_libre(db, None)
            plataforma.hashed_password = hash_password(PASSWORD)
            plataforma.full_name = "Admin Plataforma E2E"
            plataforma.is_active = True

        db.commit()

    print(f"E2E listo: {EMAIL} en el asiento {CODIGO}")
    print(f"Plataforma E2E lista: {EMAIL_PLATAFORMA} (sin asiento)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
