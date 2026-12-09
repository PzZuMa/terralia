"""Banco de skills del copiloto: catálogo público y permisos (EX-17).

El banco completo (metadatos + ``instr``) vive como dato en
``prompts/banco.json``. Este módulo solo expone la **proyección pública**
—``id``, ``nombre``, ``desc``, ``ref``, ``refObligatoria``, ``entrada``,
``salida`` y ``col``— y decide qué vistas puede ver cada rol.

La matriz de permisos replica (y nunca amplía) las rutas de datos que
alimentan cada vista:

* ``DatosEstudio``/``Vigilancia``/``Estudio``: solo ``estudio``/``gestor``
  (``SOLO_ESTUDIO_TITULAR``). ``Estudio`` se añade a la lista porque su ruta
  ``/api/oficina/estudio`` ya está restringida y los hechos leen ese documento.
* ``Economia``/``Honorarios``/``PanelPrecio``: solo ``socio``/``estudio``/
  ``gestor`` (``ROL_SIN_ACCESO``), como ``require_economia``.
* ``Certificaciones``: vetada al ``delineante`` (divergencia heredada).
* ``PanelPrecio`` queda fuera del catálogo general y solo se sirve si se pide
  explícitamente con ``?vista=PanelPrecio``.
* Las skills de mesa (``Mesa:<vista>``) exigen ``proyectoId`` en ejecución y
  están disponibles para todos los roles del asiento.
"""

from __future__ import annotations

import copy
from typing import Any

from app.services.ia.prompts import BANCO

VISTAS_MESA = tuple(vista for vista in BANCO if vista.startswith("Mesa:"))
VISTAS_OFICINA = tuple(
    vista for vista in BANCO if not vista.startswith("Mesa:") and vista != "PanelPrecio"
)
VISTAS_EXTRA = frozenset({"PanelPrecio"})

VISTAS_SOLO_ESTUDIO = frozenset({"DatosEstudio", "Vigilancia", "Estudio"})
VISTAS_ECONOMIA = frozenset({"Economia", "Honorarios", "PanelPrecio"})
VISTAS_VETADAS_DELINEANTE = frozenset({"Certificaciones"})

# Vistas cuyo módulo de origen no se porta en este paquete. Se responde con
# hechos disponibles (o ninguno) y un aviso explícito; nunca se simulan datos
# ni se llama al proveedor para que improvise una fuente.
#
# ``Organizacion`` sale de esta lista en EX-20: su vista ya devuelve hechos
# reales de ``org_ciclos``/``org_bandeja``/``org_estado`` con RLS.
VISTAS_NO_PORTADAS = frozenset({"Normativa", "Mesa:Terral"})

ROLES_ESTUDIO = frozenset({"estudio", "gestor"})
ROLES_ECONOMIA = frozenset({"socio", "estudio", "gestor"})

# Lista blanca exacta del saneado de propuestas. Los tipos no contemplados en
# el saneado (``numero`` y ``cliente``) se conservan como declaración del
# contrato, pero no se copian: por eso ninguna propuesta puede llevar importes.
CAMPOS_PROPUESTA: dict[str, dict[str, Any]] = {
    "expedientes": {
        "ref": "texto",
        "titulo": "texto",
        "clienteId": "cliente",
        "honorarios": "numero",
        "estado": ["en tramitación", "en obra", "terminado", "archivado"],
        "tipo": "texto",
        "municipio": "texto",
    },
    "tareas": {
        "titulo": "texto",
        "vence": "fecha",
        "expedienteId": "expediente",
        "estado": ["pendiente", "en_curso", "hecha"],
        "notas": "texto",
    },
    "actas": {
        "fecha": "fecha",
        "expedienteId": "expediente",
        "tipo": ["replanteo", "seguridad", "seguimiento", "entrega", "otra"],
        "participantes": "texto",
        "resumen": "texto",
    },
    "ordenes": {
        "fecha": "fecha",
        "expedienteId": "expediente",
        "tipo": [
            "replanteo",
            "inicio de obra",
            "seguimiento",
            "suspensión",
            "reanudación",
            "obra terminada",
            "visado",
            "otra",
        ],
        "descripcion": "texto",
    },
    "lecciones": {
        "fecha": "fecha",
        "ambito": [
            "técnica",
            "gestión",
            "coordinación",
            "cliente",
            "proveedor",
        ],
        "titulo": "texto",
        "detalle": "texto",
        "expedienteId": "expediente",
    },
    "licencias": {
        "expedienteId": "expediente",
        "tramite": "texto",
        "organismo": "texto",
        "estado": [
            "pendiente de presentar",
            "presentada",
            "subsanación",
            "concedida",
            "denegada",
            "visada",
        ],
        "notas": "texto",
    },
    "encargos": {
        "titulo": "texto",
        "cliente": "texto",
        "tipo": [
            "encargo directo",
            "concurso",
            "propuesta comercial",
            "licitación",
        ],
        "fecha": "fecha",
        "estado": ["lead"],
        "notas": "texto",
    },
}

OBLIGATORIOS: dict[str, tuple[str, ...]] = {
    "expedientes": ("ref", "titulo"),
    "tareas": ("titulo",),
    "actas": ("fecha", "expedienteId", "resumen"),
    "ordenes": ("fecha", "expedienteId", "descripcion"),
    "lecciones": ("fecha", "titulo", "detalle"),
    "licencias": ("expedienteId", "tramite"),
    "encargos": ("titulo",),
}


# ---------------------------------------------------------------------------
# Consultas del banco
# ---------------------------------------------------------------------------


def es_mesa(vista: str) -> bool:
    return vista.startswith("Mesa:")


def vista_existe(vista: str) -> bool:
    return vista in BANCO


def skills_de(vista: str) -> list[dict]:
    return BANCO.get(vista, [])


def skill_def(vista: str, skill_id: str) -> dict | None:
    return next((skill for skill in BANCO.get(vista, []) if skill["id"] == skill_id), None)


def _publico(skill: dict) -> dict:
    return {
        "id": skill["id"],
        "nombre": skill["nombre"],
        "desc": skill["desc"],
        "ref": skill.get("ref"),
        "refObligatoria": bool(skill.get("req")),
        "entrada": skill.get("entrada"),
        "salida": skill.get("salida", "texto"),
        "col": skill.get("col"),
    }


def catalogo_publico(vista: str | None = None) -> dict[str, list[dict]]:
    """Catálogo sin ``instr`` ni prompts; general o de una vista concreta."""
    if vista is not None:
        if vista not in BANCO:
            return {}
        return {vista: [_publico(skill) for skill in BANCO[vista]]}

    return {nombre: [_publico(skill) for skill in BANCO[nombre]] for nombre in VISTAS_OFICINA}


def permiso_vista(rol: str, vista: str) -> str | None:
    """Código de error estable para la vista, o ``None`` si el rol puede verla."""
    if vista in VISTAS_SOLO_ESTUDIO and rol not in ROLES_ESTUDIO:
        return "SOLO_ESTUDIO_TITULAR"
    if vista in VISTAS_ECONOMIA and rol not in ROLES_ECONOMIA:
        return "ROL_SIN_ACCESO"
    if vista in VISTAS_VETADAS_DELINEANTE and rol == "delineante":
        return "ROL_SIN_ACCESO"
    return None


def catalogo_permitido(rol: str) -> dict[str, list[dict]]:
    """Catálogo general filtrado por rol (las vistas vetadas se omiten)."""
    catalogo = catalogo_publico(None)
    return {
        vista: skills for vista, skills in catalogo.items() if permiso_vista(rol, vista) is None
    }


def aviso_no_portada(vista: str) -> str:
    if vista == "Normativa":
        return (
            "El módulo normativo (Terral/UrbaLex) no está portado en este "
            "paquete (EX-19): no se consultan fuentes ni se responde de memoria."
        )
    if vista == "Mesa:Terral":
        return (
            "El módulo normativo de la mesa (Terral) no está portado en este "
            "paquete (EX-19): no se consultan fuentes."
        )
    return "Vista no portada en este paquete."


def copia_segura(banco: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """Copia profunda para tests o para no exponer el dato mutable interno."""
    return copy.deepcopy(banco)
