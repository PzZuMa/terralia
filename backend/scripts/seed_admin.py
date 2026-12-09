#!/usr/bin/env python3
"""Crea o actualiza la cuenta administradora de plataforma inicial. Idempotente.

Uso:
    cd backend
    APP_ENV=development python -m scripts.seed_admin

Una cuenta de plataforma vive en ``platform_admins`` y no se convierte en
usuario de estudio. Si el email de ``ADMIN_EMAIL`` ya pertenece a un usuario de
estudio, el script falla: hay que elegir otro email.
"""

import sys

from sqlalchemy import select

from app.config import settings
from app.core.codigos import generar_codigo_usuario
from app.core.security import hash_password
from app.database.base import SessionLocal
from app.models.platform_admin import PlatformAdmin
from app.models.user import User


def _codigo_libre(db) -> str:
    for _ in range(20):
        codigo = generar_codigo_usuario(None)
        if (
            db.scalar(select(PlatformAdmin.id).where(PlatformAdmin.codigo == codigo)) is None
            and db.scalar(select(User.id).where(User.codigo == codigo)) is None
        ):
            return codigo
    raise RuntimeError("No se pudo generar un código de usuario único")


def main() -> int:
    email = (settings.ADMIN_EMAIL or "").strip().lower()
    password = settings.ADMIN_PASSWORD or ""
    full_name = settings.ADMIN_NAME.strip() or "Administrador"

    if not email or not password:
        print("ERROR: define ADMIN_EMAIL y ADMIN_PASSWORD en el .env", file=sys.stderr)
        return 1
    if len(password.encode("utf-8")) > 72:
        print(
            "ERROR: ADMIN_PASSWORD no puede superar 72 bytes (límite de bcrypt)",
            file=sys.stderr,
        )
        return 1

    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == email)) is not None:
            print(
                "ERROR: ese email pertenece a un usuario de estudio. Las cuentas "
                "de plataforma y de estudio son independientes: elige otro "
                "ADMIN_EMAIL; no se convierte la cuenta.",
                file=sys.stderr,
            )
            return 1

        admin = db.scalar(select(PlatformAdmin).where(PlatformAdmin.email == email))
        if admin is None:
            admin = PlatformAdmin(
                email=email,
                codigo=_codigo_libre(db),
                hashed_password=hash_password(password),
                full_name=full_name,
                is_active=True,
            )
            db.add(admin)
            action = "creado"
        else:
            if not admin.codigo:
                admin.codigo = _codigo_libre(db)
            admin.hashed_password = hash_password(password)
            admin.full_name = full_name
            admin.is_active = True
            action = "actualizado"
        db.commit()
        db.refresh(admin)

    print(f"Administrador de plataforma {action}: {admin.email}")
    if len(password) < 12:
        print(
            "AVISO: ADMIN_PASSWORD tiene menos de 12 caracteres; es válida para "
            "este seed, pero no la uses en producción.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
