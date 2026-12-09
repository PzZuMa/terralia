"""Tests del seed de usuarios base."""

from __future__ import annotations

from sqlalchemy import select

from app.core.security import verify_password
from app.database.base import SessionLocal
from app.models.asiento import Asiento
from app.models.platform_admin import PlatformAdmin
from app.models.user import User
from scripts import seed_usuarios


def test_sembrar_crea_todas_las_cuentas():
    with SessionLocal() as db:
        resumen = seed_usuarios.sembrar(db)
        db.commit()

    assert resumen.asiento_codigo == "BASE"
    assert resumen.asiento_creado is True
    assert resumen.plataforma_creado is True
    assert len(resumen.usuarios_creados) == 6

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == "BASE"))
        assert asiento is not None
        admin = db.scalar(select(PlatformAdmin).where(PlatformAdmin.email == "admin@terralia.com"))
        assert admin is not None
        assert admin.is_active is True
        assert admin.codigo is not None and admin.codigo.startswith("TER-PLAT-")
        assert verify_password("secret123", admin.hashed_password)

        usuarios = list(db.scalars(select(User).order_by(User.email)))
        assert {usuario.email for usuario in usuarios} == {
            "socio@terralia.com",
            "estudio@terralia.com",
            "gestor@terralia.com",
            "tecnico@terralia.com",
            "delineante@terralia.com",
            "operador@terralia.com",
        }
        assert {usuario.role for usuario in usuarios} == {
            "socio",
            "estudio",
            "gestor",
            "tecnico",
            "delineante",
            "operator",
        }
        assert all(usuario.asiento_id == asiento.id for usuario in usuarios)
        assert all(usuario.is_active for usuario in usuarios)
        assert all(verify_password("secret123", usuario.hashed_password) for usuario in usuarios)
        assert all(
            usuario.codigo and usuario.codigo.startswith("TER-BASE-") for usuario in usuarios
        )


def test_sembrar_es_idempotente():
    with SessionLocal() as db:
        seed_usuarios.sembrar(db)
        db.commit()

    with SessionLocal() as db:
        resumen = seed_usuarios.sembrar(db)
        db.commit()

    assert resumen.asiento_creado is False
    assert resumen.plataforma_creado is False
    assert resumen.usuarios_creados == []
    assert len(resumen.usuarios_actualizados) == 6

    with SessionLocal() as db:
        assert len(list(db.scalars(select(User)))) == 6
        assert len(list(db.scalars(select(PlatformAdmin)))) == 1
        assert len(list(db.scalars(select(Asiento)))) == 1


def test_no_convierte_usuario_de_estudio_en_plataforma():
    with SessionLocal() as db:
        asiento = Asiento(codigo="OTRO", nombre="Otro estudio")
        db.add(asiento)
        db.flush()
        db.add(
            User(
                email="admin@terralia.com",
                codigo="TER-OTRO-ABCDEFGHIJ",
                hashed_password="hash",
                full_name="Choque",
                role="gestor",
                asiento_id=asiento.id,
            )
        )
        db.commit()

    with SessionLocal() as db:
        try:
            seed_usuarios.sembrar(db)
        except ValueError as exc:
            assert "admin@terralia.com" in str(exc)
        else:  # pragma: no cover - el test debe fallar si no aborta
            raise AssertionError("El seed debía abortar por el email ocupado")


def test_no_mueve_usuarios_de_otro_asiento():
    with SessionLocal() as db:
        asiento = Asiento(codigo="OTRO", nombre="Otro estudio")
        db.add(asiento)
        db.flush()
        db.add(
            User(
                email="socio@terralia.com",
                codigo="TER-OTRO-ABCDEFGHIJ",
                hashed_password="hash",
                full_name="Socio ajeno",
                role="socio",
                asiento_id=asiento.id,
            )
        )
        db.commit()

    with SessionLocal() as db:
        try:
            seed_usuarios.sembrar(db)
        except ValueError as exc:
            assert "otro asiento" in str(exc)
        else:  # pragma: no cover - el test debe fallar si no aborta
            raise AssertionError("El seed no debe mover usuarios entre asientos")


def test_main_bloquea_produccion(monkeypatch):
    monkeypatch.setattr(seed_usuarios.settings, "APP_ENV", "production")
    assert seed_usuarios.main([]) == 1


def test_main_dry_run_no_escribe():
    assert seed_usuarios.main(["--dry-run"]) == 0
    with SessionLocal() as db:
        assert db.scalar(select(User.id)) is None
        assert db.scalar(select(PlatformAdmin.id)) is None
        assert db.scalar(select(Asiento.id)) is None
