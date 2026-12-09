#!/usr/bin/env python3
"""Bucle de la organización virtual (EX-20).

Sustituye al bucle del sistema anterior en la pila nueva. No es un worker Arq:
este host no tiene Arq ni Redis y el paquete no añade servicios. El bucle vive
en el CLI y el estado/cola en PostgreSQL; se puede ejecutar desde cron o
systemd:

    cd /opt/apps/terralia/repo/backend
    set -a; . ../../.env; set +a
    .venv/bin/python -m scripts.organizacion_bucle --una-vez

Opciones: ``--una-vez``, ``--cada MINUTOS``, ``--forzar``, ``--departamento ID``,
``--asiento CODIGO`` y ``--estado``. Respeta ``ORG_ASIENTOS``, ``ORG_HORARIO``
(``7-21``, hora de Madrid), ``ORG_MAX_LLAMADAS`` y ``ORG_MAX_EXPEDIENTES``.
Cada ciclo deja su fila en ``org_ciclos`` y ``org_uso``; no se inventan eventos
``BUCLE`` en el ledger (el ledger solo registra peticiones HTTP).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.database.base import SessionLocal
from app.database.rls import apply_tenant_context
from app.models.asiento import Asiento
from app.models.user import User
from app.services.organizacion import runner, servicio

TZ = ZoneInfo("Europe/Madrid")
ROLES_TITULAR = ("estudio", "gestor")


def _asientos(db) -> list[Asiento]:
    return list(
        db.scalars(select(Asiento).where(Asiento.activo.is_(True)).order_by(Asiento.codigo))
    )


def _usuarios_titulares(db, asiento_id):
    return list(
        db.scalars(
            select(User)
            .where(
                User.asiento_id == asiento_id,
                User.role.in_(ROLES_TITULAR),
                User.is_active.is_(True),
            )
            .order_by(User.role.desc(), User.email)
        )
    )


def _objetivo(db, asiento: str | None) -> list[Asiento]:
    asientos = _asientos(db)
    if asiento:
        return [fila for fila in asientos if fila.codigo == asiento]
    explicitos = [
        codigo.strip()
        for codigo in (os.environ.get("ORG_ASIENTOS") or "").split(",")
        if codigo.strip()
    ]
    if explicitos:
        return [fila for fila in asientos if fila.codigo in explicitos]
    return asientos


def _en_horario(ahora: datetime) -> bool:
    coincidencia = re.match(r"^(\d{1,2})-(\d{1,2})$", os.environ.get("ORG_HORARIO") or "")
    if not coincidencia:
        return True
    hora = ahora.astimezone(TZ).hour
    return int(coincidencia.group(1)) <= hora < int(coincidencia.group(2))


def _vuelta(
    *,
    asiento: str | None,
    departamento: str | None,
    forzar: bool,
) -> int:
    fallos = 0
    with SessionLocal() as owner:
        objetivo = _objetivo(owner, asiento)
        for fila in objetivo:
            usuarios = _usuarios_titulares(owner, fila.id)
            if not usuarios:
                print(f"  {fila.codigo} ✗ sin usuario estudio/gestor; se omite")
                continue
            usuario = usuarios[0]
            db = SessionLocal()
            try:
                apply_tenant_context(db, fila.id)
                informe = runner.ejecutar_ciclo_sincrono(
                    db,
                    fila.id,
                    usuario,
                    forzar=forzar,
                    solo_departamento=departamento,
                )
                print(
                    f"  {fila.codigo} ✓ ciclo {informe['id']} · "
                    f"{informe['llamadas']} llamadas · "
                    f"{informe['propuestas']} propuestas · "
                    f"{informe['errores']} errores · "
                    f"bandeja {informe.get('bandejaPendiente', 0)}"
                )
                if informe["errores"]:
                    fallos += 1
            except Exception as error:
                fallos += 1
                print(f"  {fila.codigo} ✗ {type(error).__name__}: {error}")
            finally:
                db.close()
    return fallos


def _mostrar_estado(asiento: str | None) -> None:
    with SessionLocal() as owner:
        for fila in _objetivo(owner, asiento):
            db = SessionLocal()
            try:
                apply_tenant_context(db, fila.id)
                datos = servicio.resumen(db, fila.id)
                ultimo = datos["estado"]["ultimoCiclo"]
                en_curso = datos["estado"]["enCurso"]
                pendientes = [
                    propuesta
                    for propuesta in datos["bandeja"]
                    if propuesta["estado"] == "pendiente"
                ]
                print(f"\n== {fila.codigo} ==")
                print(
                    "Último ciclo: "
                    + (
                        f"{ultimo['fin']} · {ultimo['propuestas']} propuestas · "
                        f"{ultimo['errores']} errores"
                        if ultimo
                        else "—"
                    )
                )
                print("En curso: " + (en_curso["inicio"] if en_curso else "no"))
                print(f"Bandeja pendiente: {len(pendientes)}")
            finally:
                db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bucle de la organización virtual")
    parser.add_argument("--una-vez", action="store_true")
    parser.add_argument("--cada", type=int, default=None)
    parser.add_argument("--forzar", action="store_true")
    parser.add_argument("--departamento", default=None)
    parser.add_argument("--asiento", default=None)
    parser.add_argument("--estado", action="store_true")
    args = parser.parse_args(argv)

    if args.estado:
        _mostrar_estado(args.asiento)
        return 0

    if args.cada is not None:
        horario = os.environ.get("ORG_HORARIO")
        print(
            f"Bucle de organización cada {args.cada} min"
            + (f" · horario {horario} (Madrid)" if horario else "")
        )
        try:
            while True:
                if _en_horario(datetime.now(UTC)):
                    _vuelta(
                        asiento=args.asiento,
                        departamento=args.departamento,
                        forzar=args.forzar,
                    )
                else:
                    print("Fuera de horario: no se ejecuta.")
                time.sleep(max(1, args.cada) * 60)
        except KeyboardInterrupt:
            print("Bucle detenido.")
            return 0

    print("Vuelta de organización")
    return (
        1
        if _vuelta(
            asiento=args.asiento,
            departamento=args.departamento,
            forzar=args.forzar,
        )
        else 0
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
