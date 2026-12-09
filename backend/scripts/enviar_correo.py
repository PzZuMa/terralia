#!/usr/bin/env python3
"""CLI de prueba del servicio de correo.

Ejemplos::

    cd backend
    APP_ENV=development python -m scripts.enviar_correo --estado
    APP_ENV=development python -m scripts.enviar_correo \\
        --para cliente@example.com --asunto "Prueba" --texto "Hola"

La configuración se toma del ``.env``/entorno (SMTP_*). El comando no imprime
credenciales ni cuerpos de mensajes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.core.errores import ErrorApi
from app.services import correo


def _contexto(valor: str | None) -> dict:
    if not valor:
        return {}
    if valor.startswith("@"):
        return json.loads(Path(valor[1:]).read_text(encoding="utf-8"))
    return json.loads(valor)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Envía un correo de prueba.")
    parser.add_argument(
        "--estado", action="store_true", help="Muestra si el correo está configurado."
    )
    parser.add_argument("--para", action="append", default=[], help="Destinatario (repetible).")
    parser.add_argument("--cc", action="append", default=[], help="Copia visible (repetible).")
    parser.add_argument("--bcc", action="append", default=[], help="Copia oculta (repetible).")
    parser.add_argument("--asunto", default="Prueba de correo de Terralia")
    parser.add_argument("--texto", default=None, help="Cuerpo de texto.")
    parser.add_argument("--html", default=None, help="Cuerpo HTML.")
    parser.add_argument("--plantilla", default=None, help="Plantilla de app/templates/email.")
    parser.add_argument(
        "--contexto",
        default=None,
        help="JSON con el contexto de la plantilla, o @ruta.json.",
    )
    parser.add_argument("--reply-to", default=None)
    parser.add_argument(
        "--adjunto", action="append", default=[], help="Ruta de adjunto (repetible)."
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.estado:
        print(json.dumps(correo.estado(), ensure_ascii=False, indent=2))
        return 0
    if not args.para:
        print("ERROR: indica al menos un --para.", file=sys.stderr)
        return 1

    try:
        if args.plantilla:
            resultado = correo.enviar_plantilla(
                args.plantilla,
                _contexto(args.contexto),
                destinatarios=args.para,
                asunto=args.asunto,
                cc=args.cc or None,
                bcc=args.bcc or None,
                reply_to=args.reply_to,
                adjuntos=args.adjunto or None,
            )
        else:
            resultado = correo.enviar(
                args.para,
                args.asunto,
                texto=args.texto,
                html=args.html,
                cc=args.cc or None,
                bcc=args.bcc or None,
                reply_to=args.reply_to,
                adjuntos=args.adjunto or None,
            )
    except ErrorApi as exc:
        print(f"ERROR {exc.codigo}: {exc.detalle or exc.codigo}", file=sys.stderr)
        return 1
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"Correo entregado a {len(resultado.destinatarios)} destinatario(s).")
    print(f"Message-ID: {resultado.mensaje_id}")
    print(f"Intentos: {resultado.intentos}; duración: {resultado.duracion_ms} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
