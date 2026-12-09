#!/usr/bin/env python3
"""CLI de tokens de agente (EX-21).

    python -m scripts.agentes_cli crear --nombre "Panel" --asiento ORG-A --seccion Panel
    python -m scripts.agentes_cli crear --nombre "Sistema" --asiento ORG-A --ambitos Trazas,Vigilancia
    python -m scripts.agentes_cli listar [--asiento ORG-A]
    python -m scripts.agentes_cli revocar <id>
    python -m scripts.agentes_cli ambitos <id> --anadir Mesa:* --quitar Trazas

El token se imprime **una sola vez** por stdout al crear. Nunca se escribe en
logs, en el listado ni en el JSON del agente. No hay rutas HTTP de alta ni de
revocación: este CLI es el camino sancionado.
"""

from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import select

from app.core.errores import ErrorApi
from app.database.base import SessionLocal
from app.models.asiento import Asiento
from app.services.agentes import tokens


def _asiento(db, codigo: str | None):
    if not codigo:
        return None
    asiento = db.scalar(select(Asiento).where(Asiento.codigo == codigo))
    if asiento is None:
        raise ErrorApi(400, "ASIENTO_INVALIDO", f"Asiento desconocido: {codigo}")
    return asiento


def _ambitos(valor: str | None) -> list[str] | None:
    if valor is None:
        return None
    return [parte.strip() for parte in valor.split(",") if parte.strip()]


def _crear(args) -> int:
    with SessionLocal() as db:
        asiento = _asiento(db, args.asiento)
        agente, token = tokens.crear(
            db,
            nombre=args.nombre,
            asiento_id=asiento.id,
            ambitos=_ambitos(args.ambitos),
            seccion=args.seccion,
        )
        publico = tokens.serializar_publico(agente, asiento.codigo)
        print("AGENTE CREADO (guarda el token AHORA: no se volverá a mostrar)")
        print(json.dumps(publico, indent=1, ensure_ascii=False))
        print("TOKEN: " + token)
    return 0


def _listar(args) -> int:
    with SessionLocal() as db:
        asiento = _asiento(db, args.asiento)
        lista = tokens.listar(
            db, asiento.id if asiento is not None else None
        )
    print(
        json.dumps(lista, indent=1, ensure_ascii=False)
        if lista
        else "(sin agentes)"
    )
    return 0


def _revocar(args) -> int:
    with SessionLocal() as db:
        publico = tokens.revocar(db, args.id)
    print(json.dumps(publico, indent=1, ensure_ascii=False))
    return 0


def _cambiar_ambitos(args) -> int:
    anadir = args.anadir or args.anadir_sin_tilde
    if not anadir and not args.quitar:
        print("FALLO: indica --anadir y/o --quitar", file=sys.stderr)
        return 2
    with SessionLocal() as db:
        publico = tokens.cambiar_ambitos(
            db,
            args.id,
            anadir=_ambitos(anadir),
            quitar=_ambitos(args.quitar),
        )
    if anadir:
        print("AÑADIDOS: " + (anadir or "(ninguno)"))
    if args.quitar:
        print("QUITADOS: " + args.quitar)
    print("ÁMBITOS FINALES: " + ", ".join(publico["ambitos"]))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentes_cli", description="Tokens de agente de Terralia (EX-21)."
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    crear = sub.add_parser("crear", help="Crea un agente y muestra el token una vez.")
    crear.add_argument("--nombre", required=True)
    crear.add_argument("--asiento", required=True, help="Código de asiento.")
    crear.add_argument("--seccion", default=None, help="Preset de ámbitos.")
    crear.add_argument("--ambitos", default=None, help="Lista separada por comas.")
    crear.set_defaults(func=_crear)

    listar = sub.add_parser("listar", help="Lista agentes activos (sin secretos).")
    listar.add_argument("--asiento", default=None, help="Código de asiento.")
    listar.set_defaults(func=_listar)

    revocar = sub.add_parser("revocar", help="Revoca un agente.")
    revocar.add_argument("id")
    revocar.set_defaults(func=_revocar)

    ambitos = sub.add_parser("ambitos", help="Añade o quita ámbitos.")
    ambitos.add_argument("id")
    ambitos.add_argument("--anadir", default=None)
    ambitos.add_argument("--añadir", dest="anadir_sin_tilde", default=None)
    ambitos.add_argument("--quitar", default=None)
    ambitos.set_defaults(func=_cambiar_ambitos)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.func(args))
    except ErrorApi as error:
        detalle = f" · {error.detalle}" if error.detalle else ""
        print(f"FALLO: {error.codigo}{detalle}", file=sys.stderr)
        return 1
    except Exception:
        print("FALLO: ERROR_INTERNO", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
