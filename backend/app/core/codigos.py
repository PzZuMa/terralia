"""Códigos de acceso por usuario.

Formato acordado: ``TER-<código del estudio>-<código generado>``. Los admins
de plataforma no tienen estudio, así que usan ``PLAT`` como prefijo. La parte
generada evita caracteres ambiguos (0/O, 1/I) y se mantiene en mayúsculas.
"""

from __future__ import annotations

import secrets

ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LONGITUD_GENERADA = 10
PREFIJO_SIN_ESTUDIO = "PLAT"


def generar_codigo_usuario(codigo_estudio: str | None) -> str:
    """Devuelve un código nuevo; la unicidad se comprueba en la base de datos."""
    prefijo = (codigo_estudio or PREFIJO_SIN_ESTUDIO).strip().upper()
    generado = "".join(secrets.choice(ALFABETO) for _ in range(LONGITUD_GENERADA))
    return f"TER-{prefijo}-{generado}"
