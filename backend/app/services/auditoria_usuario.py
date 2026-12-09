"""Aplicación de la autoría por fila en los servicios de escritura."""

from __future__ import annotations

from typing import Any

from app.models.user import User


def etiqueta_actor(usuario: User | None) -> str | None:
    """Nombre visible del actor; el email es el respaldo estable."""
    if usuario is None:
        return None
    return (usuario.full_name or "").strip() or usuario.email


def marcar_creacion(registro: Any, usuario: User | None) -> None:
    """Rellena creado_por/actualizado_por si el modelo tiene esas columnas."""
    if usuario is None:
        return
    etiqueta = etiqueta_actor(usuario)
    if hasattr(registro, "creado_por_id"):
        registro.creado_por_id = usuario.id
        registro.creado_por = etiqueta
    if hasattr(registro, "actualizado_por_id"):
        registro.actualizado_por_id = usuario.id
        registro.actualizado_por = etiqueta


def marcar_actualizacion(registro: Any, usuario: User | None) -> None:
    if usuario is None:
        return
    if hasattr(registro, "actualizado_por_id"):
        registro.actualizado_por_id = usuario.id
        registro.actualizado_por = etiqueta_actor(usuario)
