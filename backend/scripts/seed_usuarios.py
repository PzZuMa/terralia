#!/usr/bin/env python3
"""Crea los usuarios base de Terralia (plataforma y estudio). Idempotente.

Un usuario por cada tipo de rol:

* ``admin@terralia.com`` — cuenta única de plataforma (sin asiento).
* ``socio@terralia.com`` — rol ``socio``.
* ``estudio@terralia.com`` — rol ``estudio``.
* ``gestor@terralia.com`` — rol ``gestor`` (el Gestor del estudio).
* ``tecnico@terralia.com`` — rol ``tecnico``.
* ``delineante@terralia.com`` — rol ``delineante``.
* ``operador@terralia.com`` — rol ``operator``.

Todos comparten la contraseña ``secret123`` salvo que se indique otra con
``--password``. Es una credencial de arranque: cámbiala antes de usar el
sistema con datos reales.

El script crea (si falta) un asiento de trabajo, por defecto ``BASE``, y es
idempotente: volver a ejecutarlo actualiza contraseña, rol, nombre y estado sin
duplicar filas. Si un email ya pertenece a otra tabla o a otro asiento, aborta
en lugar de moverlo.

Uso::

    cd backend
    APP_ENV=development python -m scripts.seed_usuarios
    APP_ENV=development python -m scripts.seed_usuarios --password otra-clave
    APP_ENV=development python -m scripts.seed_usuarios --dry-run

En producción el script se niega a ejecutarse salvo que se pase
``--permitir-produccion`` de forma explícita.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.codigos import generar_codigo_usuario
from app.core.security import hash_password
from app.database.base import SessionLocal
from app.models.asiento import Asiento
from app.models.platform_admin import PlatformAdmin
from app.models.user import User

PASSWORD_POR_DEFECTO = "secret123"
ASIENTO_CODIGO_POR_DEFECTO = "BASE"
ASIENTO_NOMBRE_POR_DEFECTO = "Estudio base"
EMAIL_PLATAFORMA = "admin@terralia.com"
NOMBRE_PLATAFORMA = "Administrador de plataforma"


@dataclass(frozen=True)
class UsuarioBase:
    email: str
    nombre: str
    rol: str


USUARIOS_BASE: tuple[UsuarioBase, ...] = (
    UsuarioBase("socio@terralia.com", "Socio base", "socio"),
    UsuarioBase("estudio@terralia.com", "Estudio base", "estudio"),
    UsuarioBase("gestor@terralia.com", "Gestor base", "gestor"),
    UsuarioBase("tecnico@terralia.com", "Técnico base", "tecnico"),
    UsuarioBase("delineante@terralia.com", "Delineante base", "delineante"),
    UsuarioBase("operador@terralia.com", "Operador base", "operator"),
)


@dataclass
class ResumenSeed:
    asiento_codigo: str
    asiento_creado: bool
    plataforma_creado: bool
    usuarios_creados: list[str] = field(default_factory=list)
    usuarios_actualizados: list[str] = field(default_factory=list)


def _codigo_libre(db: Session, codigo_estudio: str | None) -> str:
    for _ in range(20):
        codigo = generar_codigo_usuario(codigo_estudio)
        if (
            db.scalar(select(User.id).where(User.codigo == codigo)) is None
            and db.scalar(select(PlatformAdmin.id).where(PlatformAdmin.codigo == codigo)) is None
        ):
            return codigo
    raise RuntimeError("No se pudo generar un código de usuario único")


def _por_email(db: Session, modelo, email: str):
    return db.scalar(select(modelo).where(func.lower(modelo.email) == email))


def _sembrar_plataforma(db: Session, password: str, resumen: ResumenSeed) -> None:
    if _por_email(db, User, EMAIL_PLATAFORMA) is not None:
        raise ValueError(
            f"{EMAIL_PLATAFORMA} ya pertenece a un usuario de estudio; "
            "no se puede convertir en cuenta de plataforma."
        )

    admin = _por_email(db, PlatformAdmin, EMAIL_PLATAFORMA)
    if admin is None:
        db.add(
            PlatformAdmin(
                email=EMAIL_PLATAFORMA,
                codigo=_codigo_libre(db, None),
                hashed_password=hash_password(password),
                full_name=NOMBRE_PLATAFORMA,
                is_active=True,
            )
        )
        resumen.plataforma_creado = True
    else:
        if not admin.codigo:
            admin.codigo = _codigo_libre(db, None)
        admin.email = EMAIL_PLATAFORMA
        admin.hashed_password = hash_password(password)
        admin.full_name = NOMBRE_PLATAFORMA
        admin.is_active = True
    db.flush()


def _sembrar_asiento(
    db: Session,
    codigo: str,
    nombre: str,
    resumen: ResumenSeed,
) -> Asiento:
    asiento = db.scalar(select(Asiento).where(Asiento.codigo == codigo))
    if asiento is None:
        asiento = Asiento(codigo=codigo, nombre=nombre)
        db.add(asiento)
        db.flush()
        resumen.asiento_creado = True
    return asiento


def _sembrar_usuario(
    db: Session,
    asiento: Asiento,
    base: UsuarioBase,
    password: str,
    resumen: ResumenSeed,
) -> None:
    if _por_email(db, PlatformAdmin, base.email) is not None:
        raise ValueError(
            f"{base.email} ya pertenece a una cuenta de plataforma; "
            "elige otro email para el usuario de estudio."
        )

    usuario = _por_email(db, User, base.email)
    if usuario is None:
        db.add(
            User(
                email=base.email,
                codigo=_codigo_libre(db, asiento.codigo),
                hashed_password=hash_password(password),
                full_name=base.nombre,
                role=base.rol,
                is_active=True,
                asiento_id=asiento.id,
            )
        )
        resumen.usuarios_creados.append(base.email)
        db.flush()
        return

    if usuario.asiento_id != asiento.id:
        raise ValueError(
            f"{base.email} ya existe en otro asiento. Este seed no mueve "
            "usuarios entre estudios; resuélvelo manualmente."
        )
    if not usuario.codigo:
        usuario.codigo = _codigo_libre(db, asiento.codigo)
    usuario.email = base.email
    usuario.hashed_password = hash_password(password)
    usuario.full_name = base.nombre
    usuario.role = base.rol
    usuario.is_active = True
    resumen.usuarios_actualizados.append(base.email)
    db.flush()


def sembrar(
    db: Session,
    *,
    password: str = PASSWORD_POR_DEFECTO,
    asiento_codigo: str = ASIENTO_CODIGO_POR_DEFECTO,
    asiento_nombre: str = ASIENTO_NOMBRE_POR_DEFECTO,
) -> ResumenSeed:
    """Deja la base con las cuentas base, sin commit (lo decide el llamador)."""
    if not password:
        raise ValueError("La contraseña no puede estar vacía.")
    asiento_codigo = asiento_codigo.strip().upper()
    if not asiento_codigo:
        raise ValueError("El código del asiento no puede estar vacío.")

    resumen = ResumenSeed(
        asiento_codigo=asiento_codigo,
        asiento_creado=False,
        plataforma_creado=False,
    )
    _sembrar_plataforma(db, password, resumen)
    asiento = _sembrar_asiento(
        db, asiento_codigo, asiento_nombre.strip() or ASIENTO_NOMBRE_POR_DEFECTO, resumen
    )
    for base in USUARIOS_BASE:
        _sembrar_usuario(db, asiento, base, password, resumen)
    return resumen


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Crea los usuarios base de plataforma y estudio (idempotente).",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("SEED_BASE_PASSWORD") or PASSWORD_POR_DEFECTO,
        help="Contraseña común para todas las cuentas base (defecto: secret123).",
    )
    parser.add_argument(
        "--asiento-codigo",
        default=ASIENTO_CODIGO_POR_DEFECTO,
        help="Código del asiento de trabajo (defecto: BASE).",
    )
    parser.add_argument(
        "--asiento-nombre",
        default=ASIENTO_NOMBRE_POR_DEFECTO,
        help="Nombre del asiento de trabajo (defecto: Estudio base).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula el seeding y deshace los cambios al terminar.",
    )
    parser.add_argument(
        "--permitir-produccion",
        action="store_true",
        help="Permite ejecutar el seed con APP_ENV=production.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if settings.APP_ENV == "production" and not args.permitir_produccion:
        print(
            "ERROR: APP_ENV=production. Este seed crea cuentas con una contraseña "
            "conocida; ejecútalo solo en desarrollo o pasa "
            "--permitir-produccion de forma consciente.",
            file=sys.stderr,
        )
        return 1

    with SessionLocal() as db:
        try:
            resumen = sembrar(
                db,
                password=args.password,
                asiento_codigo=args.asiento_codigo,
                asiento_nombre=args.asiento_nombre,
            )
        except ValueError as exc:
            db.rollback()
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

        if args.dry_run:
            db.rollback()
            print("Simulación completada; no se ha escrito nada.")
        else:
            db.commit()
            print("Usuarios base listos.")

    print(
        f"Asiento: {resumen.asiento_codigo} ({'creado' if resumen.asiento_creado else 'existente'})"
    )
    print(
        f"Plataforma: {EMAIL_PLATAFORMA} (nueva)"
        if resumen.plataforma_creado
        else f"Plataforma: {EMAIL_PLATAFORMA} (actualizada)"
    )
    for email in resumen.usuarios_creados:
        print(f"  Estudio: {email} (nuevo)")
    for email in resumen.usuarios_actualizados:
        print(f"  Estudio: {email} (actualizado)")
    print("Contraseña común aplicada a todas las cuentas.")
    if len(args.password) < 12:
        print(
            "AVISO: la contraseña tiene menos de 12 caracteres; es válida para "
            "este seed, pero no la uses en producción.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
