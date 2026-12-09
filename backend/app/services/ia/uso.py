"""Registro y transparencia del uso de IA (EX-17).

``registrar`` escribe **una fila por ejecución** en ``ia_uso``: también en la
degradación sin LLM (``llm=false``) y en los fallos del proveedor (``ok=false``
con el código en ``error``). Nunca guarda entrada, hechos, texto, propuestas,
contexto ni claves.

``respuesta_uso`` alimenta ``GET /api/ia-uso`` con conteos del asiento de la
sesión (RLS) y descripciones estáticas. La automedición (EX-18) cuenta sus
llamadas reales y la organización (EX-20) suma sus ciclos desde ``org_uso``:
una fila por ciclo con motor/modelo, llamadas, propuestas, errores, ms y ok.
No se declaran cifras inventadas.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ia_ex17 import IaUso
from app.models.organizacion_ex20 import OrgUso
from app.services.ia import eee

logger = logging.getLogger(__name__)

CLAVE_CHAT = "chat"
SKILL_CHAT = "asistente"
CLAVE_AUTOMEDICION = "Mesa:IA"
SKILL_AUTOMEDIR = "automedir"
CLAVE_URBALEX = "UrbaLex"
SKILL_REDACTOR = "redactor"
CLAVE_ORGANIZACION = "organizacion"


def registrar(
    db: Session,
    *,
    asiento_id: uuid.UUID,
    usuario_id: uuid.UUID | None,
    vista: str | None,
    skill: str | None,
    llm: bool,
    proveedor: str | None = None,
    modelo: str | None = None,
    propuestas: int = 0,
    descartados: int = 0,
    duracion_ms: int = 0,
    ok: bool = True,
    error: str | None = None,
) -> None:
    """Añade la traza. Un fallo de escritura no tumba la respuesta de la skill."""
    try:
        db.add(
            IaUso(
                asiento_id=asiento_id,
                usuario_id=usuario_id,
                vista=vista,
                skill=skill,
                llm=llm,
                proveedor=proveedor,
                modelo=modelo,
                propuestas=max(0, int(propuestas)),
                descartados=max(0, int(descartados)),
                duracion_ms=max(0, int(duracion_ms)),
                ok=ok,
                error=error,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("No se pudo registrar el uso de IA en ia_uso")


def _cubo() -> dict[str, int]:
    return {"eventos": 0, "llm": 0, "propuestas": 0, "errores": 0}


def resumen_asiento(db: Session) -> dict[str, Any]:
    """Conteos por función (copiloto/asistente/automedición/normativa) por RLS."""
    funciones = {
        "copiloto": _cubo(),
        "asistente": _cubo(),
        "automedicion": _cubo(),
        "normativa": _cubo(),
        CLAVE_ORGANIZACION: _cubo(),
    }
    from app.services.agentes import uso as agentes_uso

    funciones["agentes"] = agentes_uso.resumen_asiento(db)
    vistas: dict[str, int] = {}
    for fila in db.scalars(select(IaUso).order_by(IaUso.creado_en, IaUso.id)):
        if fila.vista == CLAVE_AUTOMEDICION and fila.skill == SKILL_AUTOMEDIR:
            clave = "automedicion"
        elif fila.vista == CLAVE_URBALEX:
            clave = "normativa"
        elif fila.vista == CLAVE_CHAT:
            clave = "asistente"
        else:
            clave = "copiloto"
        cubo = funciones[clave]
        cubo["eventos"] += 1
        if fila.llm:
            cubo["llm"] += 1
        cubo["propuestas"] += fila.propuestas
        if not fila.ok:
            cubo["errores"] += 1
        nombre = fila.vista or "sin vista"
        vistas[nombre] = vistas.get(nombre, 0) + 1

    # La organización no usa ``ia_uso``: una fila de ``org_uso`` por ciclo.
    # ``llm`` son los ciclos con motor; ``propuestas`` y ``errores`` son las
    # sumas reales del ciclo (mismo significado que en el legacy).
    for fila in db.scalars(
        select(OrgUso).order_by(OrgUso.creado_en, OrgUso.id)
    ):
        cubo = funciones[CLAVE_ORGANIZACION]
        cubo["eventos"] += 1
        if fila.motor:
            cubo["llm"] += 1
        cubo["propuestas"] += fila.propuestas
        cubo["errores"] += fila.errores
    return {"funciones": funciones, "vistas": vistas}


def _funcion(clave: str, nombre: str, datos: str, claves: str, cubo: dict[str, int]) -> dict:
    return {
        "clave": clave,
        "nombre": nombre,
        "datos": datos,
        "claves": claves,
        "eventos": cubo["eventos"],
        "delAsiento": cubo["eventos"],
        "llm": cubo["llm"],
        "propuestas": cubo["propuestas"],
        "errores": cubo["errores"],
    }


def respuesta_uso(db: Session) -> dict[str, Any]:
    resumen = resumen_asiento(db)
    funciones = resumen["funciones"]
    return {
        "ok": True,
        "funciones": [
            _funcion(
                "copiloto",
                "Copiloto de la oficina (skills por pestaña)",
                "Al ejecutar una skill se envían al proveedor LLM los hechos "
                "calculados y los registros de esa pestaña de TU asiento. Las "
                "propuestas no se guardan hasta que pulsas «Aplicar».",
                "La clave del LLM vive solo en el servidor; el navegador nunca "
                "la recibe.",
                funciones["copiloto"],
            ),
            _funcion(
                "asistente",
                "Asistente de obra (LLM)",
                "El contexto del proyecto (mediciones y comprobaciones, sin "
                "ficheros) se envía al proveedor LLM configurado para responder "
                "preguntas. La conversación no se persiste.",
                "La clave del LLM vive solo en el servidor; el navegador nunca "
                "la recibe.",
                funciones["asistente"],
            ),
            {
                **_funcion(
                    "automedicion",
                    "Automedición de planos (IA)",
                    "Tras tu clic explícito, el servidor lee el plano raster del "
                    "proyecto y envía una copia de la imagen al proveedor de "
                    "visión configurado. El fichero original no sale del "
                    "servidor. Los elementos son propuestas: nada se guarda "
                    "hasta que pulsas «Aplicar».",
                    "La clave de visión vive solo en el servidor; el navegador "
                    "nunca la recibe.",
                    funciones["automedicion"],
                ),
                "disponible": True,
            },
            {
                **_funcion(
                    "normativa",
                    "Normativa UrbaLex (redactor con citas)",
                    "La consulta viaja por el conector privado del servidor al "
                    "sidecar UrbaLex. Solo cuando interviene el redactor LLM se "
                    "registra esta traza; el texto se redacta únicamente sobre "
                    "las unidades entregadas y cada afirmación lleva su cita. "
                    "La abstención y las fuentes extractivas no son IA "
                    "generativa.",
                    "Las claves del sidecar y del LLM viven solo en el servidor; "
                    "el navegador nunca las recibe.",
                    funciones["normativa"],
                ),
                "disponible": True,
            },
            {
                **_funcion(
                    CLAVE_ORGANIZACION,
                    "Organización virtual (departamentos y boletín)",
                    "En cada ciclo los departamentos leen los hechos del asiento "
                    "y, si Grok/xAI está configurado, investigan en web y X; las "
                    "propuestas esperan tu aprobación en la bandeja. La traza es "
                    "una fila por ciclo: no guarda claves, entrada, hechos ni "
                    "texto. Sin proveedor, el ciclo sigue con hechos "
                    "deterministas.",
                    "XAI_API_KEY y la URL interna viven solo en el servidor; el "
                    "navegador nunca las recibe.",
                    funciones[CLAVE_ORGANIZACION],
                ),
                "disponible": True,
            },
            {
                **_funcion(
                    "agentes",
                    "Agentes externos (tokens por ámbitos)",
                    "Cada llamada de un agente deja una fila en agentes_uso "
                    "(método, ruta, estado, vista/skill y conteos reales). El "
                    "agente ejecuta skills con hechos deterministas y sus "
                    "propuestas van a la bandeja; nunca recibe propuestas "
                    "accionables ni datos de otro asiento. La traza no guarda "
                    "token, hash, sal, cuerpo, hechos ni texto.",
                    "El token obra_ag_ se muestra una sola vez y se guarda solo "
                    "como hash con sal; la clave del proveedor vive en el "
                    "servidor.",
                    funciones["agentes"],
                ),
                "disponible": True,
            },
        ],
        "subencargados": eee.registro_publico(),
        "guardiaEEE": eee.guardia_estado(),
        "doctrina": (
            "Ninguna cifra la produce la IA: los hechos y cálculos salen de "
            "funciones deterministas del servidor; el LLM redacta y propone. "
            "Las propuestas esperan una decisión humana y no se persisten."
        ),
    }
