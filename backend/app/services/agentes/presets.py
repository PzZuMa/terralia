"""Ámbitos de los agentes: presets, ``cubreVista`` y validación (EX-21).

Los presets son **datos de configuración** re-derivados de ``agentes.js`` y de
la tabla de ``GROKBOT.md``. No se amplían: ``Vigilancia``, ``DatosEstudio`` y
``Trazas`` solo se conceden con ámbito explícito (``Sistema`` incluye
``Trazas``).

Divergencia documentada: ``GET /api/agentes/skills`` **expande** ``Mesa:*`` a
todas las vistas de mesa. El legacy no lo hacía (iteraba los ámbitos y
``Mesa:*`` no es una clave del banco), lo que dejaba un ámbito que autorizaba
la ejecución pero ocultaba el catálogo. La expansión es de solo lectura y no
amplía permisos: el rol efectivo sigue filtrando.
"""

from __future__ import annotations

from typing import Any

from app.core.errores import ErrorApi
from app.services.ia import catalogo

AMBITOS_PRESETS: dict[str, tuple[str, ...]] = {
    "Panel": ("Panel",),
    "Captar trabajo": ("Clientes", "Encargos", "Peritaciones"),
    "Obra y expedientes": (
        "Expedientes",
        "Ordenes",
        "Certificaciones",
        "Actas",
        "Licencias",
        "Tareas",
        "Mesa:*",
    ),
    "Economía": ("Honorarios", "Economia"),
    "Equipo IA": ("Organizacion",),
    "Normativa e IA": ("Normativa", "IADatos"),
    "Aprender y guías": ("GuiaMesa", "Curso", "Lecciones"),
    "Mi estudio": ("Estudio",),
    "Sistema": ("Trazas",),
}

MAX_AMBITOS = 30
MAX_AMBITO = 40

# El agente no tiene rol propio. El rol efectivo es el mínimo del asiento: el
# token nunca concede datos internos ni económicos por sí solo. Los ámbitos
# explícitos no amplían este rol; solo restringen más.
ROL_EFECTIVO = "operator"


def cubre_vista(ambitos: Any, vista: str) -> bool:
    """``True`` si el ámbito cubre la vista (``Mesa:*`` cubre toda la mesa)."""
    if not isinstance(ambitos, (list, tuple)):
        return False
    if vista in ambitos:
        return True
    return bool(
        isinstance(vista, str)
        and vista.startswith("Mesa:")
        and "Mesa:*" in ambitos
    )


def _lista(ambitos: Any) -> list[str]:
    if ambitos is None:
        return []
    if isinstance(ambitos, str):
        return [parte.strip() for parte in ambitos.split(",") if parte.strip()]
    if not isinstance(ambitos, (list, tuple)):
        raise ErrorApi(400, "AMBITO_INVALIDO", "Los ámbitos deben ser una lista.")
    return [str(ambito).strip() for ambito in ambitos if str(ambito).strip()]


def _valido(ambito: str) -> bool:
    if ambito == "Mesa:*":
        return True
    return catalogo.vista_existe(ambito)


def normalizar_ambitos(
    ambitos: Any = None, seccion: str | None = None
) -> list[str]:
    """Lista final de ámbitos: preset si no hay lista, validada y deduplicada."""
    lista = _lista(ambitos)
    if not lista:
        preset = AMBITOS_PRESETS.get(str(seccion or ""))
        if preset is None:
            raise ErrorApi(
                400,
                "SECCION_INVALIDA",
                "Sección sin preset: pasa ámbitos explícitos.",
            )
        lista = list(preset)

    salida: list[str] = []
    for bruto in lista:
        ambito = bruto[:MAX_AMBITO]
        if not _valido(ambito):
            raise ErrorApi(
                400, "AMBITO_INVALIDO", f"Ámbito desconocido: {ambito}"
            )
        if ambito not in salida:
            salida.append(ambito)
    if not salida:
        raise ErrorApi(400, "AMBITO_INVALIDO", "Hace falta al menos un ámbito.")
    if len(salida) > MAX_AMBITOS:
        raise ErrorApi(
            400,
            "AMBITO_INVALIDO",
            f"Máximo {MAX_AMBITOS} ámbitos por agente.",
        )
    return salida


def vistas_expandidas(ambitos: Any) -> list[str]:
    """Vistas del banco cubiertas por los ámbitos, en orden estable."""
    salida: list[str] = []
    for ambito in _lista(ambitos):
        if ambito == "Mesa:*":
            candidatas = [vista for vista in catalogo.BANCO if vista.startswith("Mesa:")]
        elif catalogo.vista_existe(ambito):
            candidatas = [ambito]
        else:
            candidatas = []
        for vista in candidatas:
            if vista not in salida:
                salida.append(vista)
    return salida


def vistas_permitidas(
    ambitos: Any, rol: str = ROL_EFECTIVO
) -> list[str]:
    """Vistas expandidas que el rol efectivo puede ver (sin ampliar rol)."""
    return [
        vista
        for vista in vistas_expandidas(ambitos)
        if catalogo.permiso_vista(rol, vista) is None
    ]
