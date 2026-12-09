"""Contratos por módulo: resolución de ruta y caché del contrato.

El contrato vive en la tabla global ``modulos_contrato`` (seed de la migración
0004). La resolución reproduce la regla del sistema anterior: se recorre la
tabla en el **orden de declaración** y gana el primer módulo cuyos prefijos
coinciden de forma exacta o como prefijo seguido de ``/``. Nunca se usa un
``startswith`` simple: ``/api/horasx`` no pertenece a ``/api/horas``.

La lectura se hace cambiando a ``terralia_app`` dentro de la transacción. Así
la revocación de SELECT sobre ``modulos_contrato`` ejerce de verdad: aunque el
proceso conecte como propietario (que se salta privilegios y RLS), el rol
efectivo de la consulta es el de ejecución.

La tabla es dato de plataforma, no de asiento: no tiene RLS. La caché evita
consultar la BD en cada petición; un fallo de carga **no** se cachea, de modo
que la siguiente petición vuelve a intentarlo (y el DELETE gateado responde
503 si persiste).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from sqlalchemy import text

from app.database.base import engine
from app.database.rls import RUNTIME_ROLE

TABLA = "modulos_contrato"
MODULO_FALLBACK = "plataforma"


class ContratoNoDisponible(RuntimeError):
    """No se pudo cargar el contrato; el DELETE gateado debe fallar cerrado."""


@dataclass(frozen=True)
class ContratoModulo:
    id: str
    version: str
    orden: int
    prefijos_ruta: tuple[str, ...]
    autonomia: int
    permite: tuple[str, ...]
    gate_humano_borrado: bool


_CACHE: tuple[ContratoModulo, ...] | None = None
_LOCK = threading.Lock()


def _cargar() -> tuple[ContratoModulo, ...]:
    try:
        with engine.connect() as connection:
            with connection.begin():
                connection.exec_driver_sql(f"SET LOCAL ROLE {RUNTIME_ROLE}")
                filas = (
                    connection.execute(
                        text(
                            f"""
                            SELECT id, version, orden, prefijos_ruta, autonomia,
                                   permite, gate_humano_borrado
                            FROM {TABLA}
                            ORDER BY orden
                            """
                        )
                    )
                    .mappings()
                    .all()
                )
    except Exception as exc:  # privilegios, conexión, tabla ausente...
        raise ContratoNoDisponible(
            "No se pudo leer modulos_contrato con el rol de ejecución"
        ) from exc

    if not filas:
        raise ContratoNoDisponible("modulos_contrato está vacía")

    return tuple(
        ContratoModulo(
            id=fila["id"],
            version=fila["version"],
            orden=fila["orden"],
            prefijos_ruta=tuple(fila["prefijos_ruta"]),
            autonomia=fila["autonomia"],
            permite=tuple(fila["permite"]),
            gate_humano_borrado=fila["gate_humano_borrado"],
        )
        for fila in filas
    )


def _modulos() -> tuple[ContratoModulo, ...]:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    with _LOCK:
        # Doble comprobación: dos peticiones simultáneas no cargan dos veces.
        if _CACHE is None:
            _CACHE = _cargar()  # si falla, _CACHE sigue siendo None
        return _CACHE


def recargar_contratos() -> None:
    """Vacía la caché; la próxima resolución vuelve a leer la tabla."""
    global _CACHE
    with _LOCK:
        _CACHE = None


def resolver_modulo(ruta: str) -> ContratoModulo:
    """Primer módulo del contrato que matchea ``ruta``; plataforma de comodín."""
    modulos = _modulos()
    for modulo in modulos:
        for prefijo in modulo.prefijos_ruta:
            if ruta == prefijo or ruta.startswith(prefijo + "/"):
                return modulo

    for modulo in modulos:
        if modulo.id == MODULO_FALLBACK:
            return modulo

    raise ContratoNoDisponible(f"El contrato no declara el módulo de fallback {MODULO_FALLBACK!r}")
