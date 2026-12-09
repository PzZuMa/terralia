"""Departamentos, investigaciones y cadencias (EX-20).

Se re-deriva del comportamiento del sistema anterior y de su especificación
ejecutable, no se copia código. La cifra verificada es **10 departamentos**, no
los 9 del plan: el décimo es ``oficina-bim`` (revisión de las mesas de obra y
conciliación de partidas), exigido por el test de referencia. La divergencia se
documenta en el cierre.

Reglas que viven aquí (puras, sin ORM ni HTTP):

* claves de tarea y de ajuste de cadencia;
* ``toca`` con día local Europe/Madrid y ventana semanal de 6,5 días;
* contexto del estudio (municipios, tipos, clientes-persona jurídica);
* consulta de cada investigación a partir de ese contexto.

Las instrucciones y plantillas de las investigaciones son **datos de
configuración** (``prompts/investigaciones.json``), revisados en el cierre.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.services.ia import catalogo

TZ = ZoneInfo("Europe/Madrid")
DIA = timedelta(days=1)
VENTANA_SEMANAL = timedelta(days=6.5)

RE_EMPRESA = re.compile(r"^[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]$", re.IGNORECASE)
RE_ESPACIOS_NIF = re.compile(r"[\s.-]")

_RUTA_PROMPTS = Path(__file__).resolve().parent / "prompts"


def _cargar_investigaciones() -> dict[str, dict[str, Any]]:
    with (_RUTA_PROMPTS / "investigaciones.json").open(encoding="utf-8") as fichero:
        return json.load(fichero)


INVESTIGACIONES: dict[str, dict[str, Any]] = _cargar_investigaciones()

DEPARTAMENTOS: list[dict[str, Any]] = [
    {
        "id": "secretaria",
        "nombre": "Secretaría de dirección",
        "icono": "✉",
        "mision": "Agenda, prioridades del día y boletín de dirección que cierra cada ciclo.",
        "tareas": [
            {"tipo": "skill", "vista": "Panel", "skill": "parte-dia", "cadencia": "ciclo"},
            {
                "tipo": "skill",
                "vista": "Tareas",
                "skill": "planificar-semana",
                "cadencia": "diaria",
            },
            {
                "tipo": "skill",
                "vista": "Panel",
                "skill": "plan-semana",
                "cadencia": "semanal",
            },
        ],
    },
    {
        "id": "gestion",
        "nombre": "Gestión y operaciones",
        "icono": "⚙",
        "mision": "Riesgos operativos, coherencia de la dirección de obra, estado del estudio y auditoría de actividad.",
        "tareas": [
            {"tipo": "skill", "vista": "Panel", "skill": "riesgos", "cadencia": "diaria"},
            {"tipo": "skill", "vista": "Ordenes", "skill": "coherencia", "cadencia": "diaria"},
            {
                "tipo": "skill",
                "vista": "Estudio",
                "skill": "revision-estudio",
                "cadencia": "semanal",
            },
            {
                "tipo": "skill",
                "vista": "Trazas",
                "skill": "auditoria-actividad",
                "cadencia": "semanal",
            },
        ],
    },
    {
        "id": "contable",
        "nombre": "Contabilidad y finanzas",
        "icono": "€",
        "mision": "Cobros pendientes, tesorería, lectura del plan económico y rentabilidad de propuestas.",
        "tareas": [
            {
                "tipo": "skill",
                "vista": "Certificaciones",
                "skill": "control-cobros",
                "cadencia": "diaria",
            },
            {
                "tipo": "skill",
                "vista": "Economia",
                "skill": "tesoreria",
                "cadencia": "diaria",
            },
            {
                "tipo": "skill",
                "vista": "Economia",
                "skill": "lectura-plan",
                "cadencia": "semanal",
            },
            {
                "tipo": "skill",
                "vista": "Honorarios",
                "skill": "revision",
                "cadencia": "semanal",
            },
        ],
    },
    {
        "id": "oportunidades",
        "nombre": "Seguimiento de oportunidades",
        "icono": "◎",
        "mision": "Pipeline comercial, cartera de clientes y búsqueda de licitaciones y concursos (propone leads).",
        "tareas": [
            {"tipo": "skill", "vista": "Encargos", "skill": "priorizar", "cadencia": "diaria"},
            {"tipo": "investigacion", "id": "licitaciones", "cadencia": "diaria"},
            {
                "tipo": "skill",
                "vista": "Clientes",
                "skill": "calidad-datos",
                "cadencia": "semanal",
            },
        ],
    },
    {
        "id": "proyectos",
        "nombre": "Jefes de proyecto",
        "icono": "▣",
        "mision": "Un jefe de proyecto por expediente activo: estado, próximos pasos y compromisos de actas (propone tareas).",
        "tareas": [
            {
                "tipo": "skill",
                "vista": "Expedientes",
                "skill": "proximos-pasos",
                "cadencia": "diaria",
                "por": "expediente",
            },
            {
                "tipo": "skill",
                "vista": "Actas",
                "skill": "compromisos",
                "cadencia": "diaria",
                "por": "expediente",
                "si_hay": "actas",
            },
            {
                "tipo": "skill",
                "vista": "Expedientes",
                "skill": "estado-expediente",
                "cadencia": "semanal",
                "por": "expediente",
            },
        ],
    },
    {
        "id": "normativa",
        "nombre": "Normativa y licencias",
        "icono": "§",
        "mision": "Seguimiento de trámites, mapa normativo por expediente y vigilancia de publicaciones oficiales (sin dictaminar: remite a UrbaLex).",
        "tareas": [
            {
                "tipo": "skill",
                "vista": "Licencias",
                "skill": "seguimiento",
                "cadencia": "diaria",
            },
            {
                "tipo": "skill",
                "vista": "Normativa",
                "skill": "mapa-normativo",
                "cadencia": "semanal",
                "por": "expediente",
            },
            {"tipo": "investigacion", "id": "novedadesNormativas", "cadencia": "semanal"},
        ],
    },
    {
        "id": "investigacion",
        "nombre": "Investigación en el campo",
        "icono": "⚗",
        "mision": "I+D técnica aplicada a los proyectos, patrones de lecciones aprendidas e hipótesis de peritaciones abiertas.",
        "tareas": [
            {"tipo": "investigacion", "id": "tecnica", "cadencia": "semanal"},
            {
                "tipo": "skill",
                "vista": "Lecciones",
                "skill": "patrones",
                "cadencia": "semanal",
            },
            {
                "tipo": "skill",
                "vista": "Peritaciones",
                "skill": "hipotesis",
                "cadencia": "semanal",
                "por": "peritacion",
            },
        ],
    },
    {
        "id": "observatorio",
        "nombre": "Observatorio de mercado y territorio",
        "icono": "◔",
        "mision": "Mercado de la construcción y la vivienda, costes, ayudas y planeamiento donde trabaja el estudio.",
        "tareas": [
            {"tipo": "investigacion", "id": "mercado", "cadencia": "semanal"},
            {"tipo": "investigacion", "id": "planeamiento", "cadencia": "semanal"},
        ],
    },
    {
        "id": "prensa",
        "nombre": "Noticias en prensa",
        "icono": "❝",
        "mision": "Menciones del estudio y de clientes-empresa, noticias de los municipios y del sector (web y X).",
        "tareas": [
            {"tipo": "investigacion", "id": "prensa", "cadencia": "diaria"},
        ],
    },
    {
        "id": "oficina-bim",
        "nombre": "Oficina técnica / BIM",
        "icono": "⬢",
        "mision": "Por obra con mesa: revisa partidas y automedición, y concilia los volúmenes del modelo FreeCAD con las partidas (determinista).",
        "tareas": [
            {
                "tipo": "skill",
                "vista": "Mesa:Med",
                "skill": "revisar-partidas",
                "cadencia": "semanal",
                "por": "proyecto",
            },
            {
                "tipo": "skill",
                "vista": "Mesa:IA",
                "skill": "revisar-automedicion",
                "cadencia": "semanal",
                "por": "proyecto",
            },
            {
                "tipo": "skill",
                "vista": "Horas",
                "skill": "desviacion-horas",
                "cadencia": "semanal",
            },
            {
                "tipo": "skill",
                "vista": "Diario",
                "skill": "resumen-semana",
                "cadencia": "semanal",
            },
        ],
    },
]

DEPARTAMENTOS_POR_ID = {departamento["id"]: departamento for departamento in DEPARTAMENTOS}
ORDEN_CADENCIA = {"ciclo": 0, "diaria": 1, "semanal": 2}


def clave(dep_id: str, tarea: dict[str, Any], ref_id: str | None = None) -> str:
    if tarea["tipo"] == "skill":
        base = f"{dep_id}:{tarea['vista']}/{tarea['skill']}"
    else:
        base = f"{dep_id}:inv/{tarea['id']}"
    return base + (f"@{ref_id}" if ref_id else "")


def clave_ajuste(tarea: dict[str, Any]) -> str:
    if tarea["tipo"] == "skill":
        return f"{tarea['vista']}/{tarea['skill']}"
    return f"inv/{tarea['id']}"


def tarea_por_clave(clave_ajuste_buscada: str) -> dict[str, Any] | None:
    for departamento in DEPARTAMENTOS:
        for tarea in departamento["tareas"]:
            if clave_ajuste(tarea) == clave_ajuste_buscada:
                return {**tarea, "departamento": departamento["id"]}
    return None


def etiqueta_tarea(tarea: dict[str, Any], ref_id: str | None = None, ref: str | None = None) -> str:
    if tarea["tipo"] == "skill":
        definicion = catalogo.skill_def(tarea["vista"], tarea["skill"]) or {}
        etiqueta = str(definicion.get("nombre") or tarea["skill"])
        if ref_id:
            etiqueta += " · " + (ref or "registro")
        return etiqueta
    investigacion = INVESTIGACIONES.get(tarea["id"], {})
    etiqueta = str(investigacion.get("etiqueta") or tarea["id"])
    return etiqueta + (" · web + X" if investigacion.get("x") else " · web")


def _momento(valor: Any) -> datetime | None:
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=UTC)
    if isinstance(valor, str) and valor.strip():
        try:
            momento = datetime.fromisoformat(valor.replace("Z", "+00:00"))
        except ValueError:
            return None
        return momento if momento.tzinfo else momento.replace(tzinfo=UTC)
    return None


def hoy_local(ahora: datetime) -> str:
    return ahora.astimezone(TZ).date().isoformat()


def menos_dias(dias: int, ahora: datetime) -> str:
    return (ahora - dias * DIA).astimezone(TZ).date().isoformat()


def toca(cadencia: str, ultima: Any, ahora: datetime) -> bool:
    momento = _momento(ultima)
    if momento is None or cadencia == "ciclo":
        return True
    if cadencia == "diaria":
        return hoy_local(momento) != hoy_local(ahora)
    if cadencia == "semanal":
        return ahora - momento >= VENTANA_SEMANAL
    return True


def norm(texto: Any) -> str:
    bajo = str(texto or "").lower()
    descompuesto = unicodedata.normalize("NFD", bajo)
    return re.sub(r"[^a-z0-9]", "", descompuesto)


def recorta(texto: Any, maximo: int) -> str:
    valor = "" if texto is None else str(texto)
    return valor[:maximo] + "…" if len(valor) > maximo else valor


def es_empresa(nif: Any) -> bool:
    return bool(RE_EMPRESA.match(RE_ESPACIOS_NIF.sub("", str(nif or ""))))


def contexto_estudio(datos: dict[str, Any]) -> dict[str, Any]:
    expedientes = [fila for fila in datos.get("expedientes") or [] if isinstance(fila, dict)]
    activos = [
        fila
        for fila in expedientes
        if str(fila.get("estado") or "").lower() not in ("terminado", "archivado")
    ]
    municipios = sorted(
        {str(fila["municipio"]) for fila in expedientes if fila.get("municipio")}
    )
    tipos = sorted({str(fila["tipo"]) for fila in activos if fila.get("tipo")})
    empresas = [
        str(cliente["nombre"])
        for cliente in datos.get("clientes") or []
        if isinstance(cliente, dict) and cliente.get("nombre") and es_empresa(cliente.get("nif"))
    ][:8]
    estudio = datos.get("estudio") or {}
    return {
        "nombre": estudio.get("nombre") if isinstance(estudio, dict) else None,
        "municipios": municipios,
        "tipos": tipos,
        "activos": activos,
        "empresas_cliente": empresas,
    }


def consulta_investigacion(
    investigacion_id: str, contexto: dict[str, Any], ahora: datetime
) -> tuple[str, str]:
    """Devuelve ``(consulta, instrucción)`` de la investigación."""
    definicion = INVESTIGACIONES[investigacion_id]
    municipios = contexto.get("municipios") or []
    municipios_texto = ", ".join(municipios)
    tipos = contexto.get("tipos") or []
    nombre = contexto.get("nombre")
    empresas = contexto.get("empresas_cliente") or []
    destinatarios = ", ".join(
        f"«{elemento}»" for elemento in [nombre, *empresas] if elemento
    ) or "al estudio"
    consulta = str(definicion["consulta"]).format(
        hoy=hoy_local(ahora),
        desde7=menos_dias(7, ahora),
        municipios_clausula=(
            f"en {municipios_texto} y su provincia" if municipios else "en España"
        ),
        municipios_area=(
            f"en {municipios_texto}" if municipios else "en el área del estudio"
        ),
        municipios_normativa=(
            f" que afecten a {municipios_texto}" if municipios else " en España"
        ),
        municipios_prensa=(
            f", y noticias de urbanismo, licencias y construcción en {municipios_texto}"
            if municipios
            else ""
        ),
        tipos=", ".join(tipos) if tipos else "rehabilitación y obra nueva residencial",
        destinatarios=destinatarios,
    )
    return consulta, str(definicion["instr"])
