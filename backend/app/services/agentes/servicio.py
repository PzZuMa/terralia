"""Servicio de ejecución de los agentes (EX-21).

Concentra las rutas para que el router no tenga lógica de negocio. Reutiliza
sin duplicar ``ia.ejecutar``/hechos/propuestas, ``organizacion.bandeja``,
``organizacion.servicio``, ``mesa``, ``freecad``, ``cad_dxf`` y
``urbalex.consulta``.

Reglas de seguridad:

* El rol efectivo del agente es ``operator`` (mínimo del asiento): el token no
  concede datos internos ni económicos por sí solo. Los ámbitos solo
  restringen más; nunca amplían el rol.
* Los datos se leen con RLS del asiento del agente. El proyecto/modelo ajeno
  responde 404 como el inexistente (no se filtra su existencia).
* Las propuestas se sanean antes (``ia.ejecutar``) y se encolan con
  ``encolar_externo`` y ``origen=agente:<id>``; al agente se le devuelve
  ``propuesta: []``. Nada se aplica solo.
* Los capítulos de mesa (``col='partidas-capitulo'``) **no** se encolan: la
  bandeja mantiene sus seis colecciones de oficina (exclusión documentada).
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.cad_ex11 import FreecadModelo
from app.models.mesa_ex10 import Proyecto
from app.models.oficina import Expediente
from app.models.organizacion_ex20 import OrgBandeja
from app.services import cad_dxf, chat, freecad, mesa
from app.services.agentes import presets, tokens
from app.services.ia import catalogo
from app.services.ia import ejecutar as ia_ejecutar
from app.services.organizacion import bandeja as org_bandeja
from app.services.organizacion import servicio as org_servicio
from app.services.urbalex import consulta as urbalex_consulta

MAX_PROYECTOS = 30
MAX_MODELOS = 10
MAX_FREECAD_ITEMS = 500
MAX_CONSULTA_NORMATIVA = 2000
MIN_CONSULTA_NORMATIVA = 5

AVISO_CAPITULOS = (
    "Los capítulos de mesa no se encolan en EX-21: la bandeja de la "
    "organización solo admite las seis colecciones de oficina. La propuesta "
    "se descarta y no se aplica sola."
)


def _usuario() -> SimpleNamespace:
    """Actor mínimo para reutilizar ``ia.ejecutar`` sin un usuario real."""
    return SimpleNamespace(
        id=None, role=presets.ROL_EFECTIVO, email="", full_name=""
    )


def _fuera_de_ambito(vista: str) -> ErrorApi:
    return ErrorApi(
        403,
        "FUERA_DE_AMBITO",
        f"Este agente no cubre la vista {vista or '—'}.",
    )


def exigir_ambito(agente: tokens.AgenteVerificado, vista: str) -> None:
    if not presets.cubre_vista(agente.ambitos, vista):
        raise _fuera_de_ambito(vista)


def tiene_mesa(agente: tokens.AgenteVerificado) -> bool:
    return "Mesa:*" in agente.ambitos or any(
        ambito.startswith("Mesa:") for ambito in agente.ambitos
    )


def exigir_mesa(agente: tokens.AgenteVerificado) -> None:
    if not tiene_mesa(agente):
        raise _fuera_de_ambito("Mesa")


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------


def yo(agente: tokens.AgenteVerificado) -> dict[str, Any]:
    return {
        "ok": True,
        "agente": {
            "id": str(agente.id),
            "nombre": agente.nombre,
            "asiento": agente.asiento_codigo,
            "seccion": agente.seccion,
        },
        "ambitos": list(agente.ambitos),
        "rol": presets.ROL_EFECTIVO,
    }


def skills(agente: tokens.AgenteVerificado) -> dict[str, Any]:
    vistas = presets.vistas_permitidas(agente.ambitos)
    catalogo_publico: dict[str, list[dict[str, Any]]] = {}
    for vista in vistas:
        catalogo_publico[vista] = catalogo.catalogo_publico(vista)[vista]
    config = chat.configuracion_llm()
    return {
        "ok": True,
        "llm": config is not None,
        "skills": catalogo_publico,
        "ambitos": list(agente.ambitos),
        "rol": presets.ROL_EFECTIVO,
    }


def organizacion(agente: tokens.AgenteVerificado, db: Session) -> dict[str, Any]:
    exigir_ambito(agente, "Organizacion")
    datos = org_servicio.resumen(db, agente.asiento_id)
    boletin = datos.get("boletin")
    pendientes = db.scalar(
        select(func.count())
        .select_from(OrgBandeja)
        .where(
            OrgBandeja.asiento_id == agente.asiento_id,
            OrgBandeja.estado == "pendiente",
        )
    )
    return {
        "ok": True,
        "ultimoCiclo": datos["estado"]["ultimoCiclo"],
        "boletin": (
            {"texto": boletin.get("texto"), "fin": boletin.get("fin")}
            if boletin and boletin.get("texto")
            else None
        ),
        "bandejaPendiente": int(pendientes or 0),
    }


def cad(agente: tokens.AgenteVerificado, db: Session) -> dict[str, Any]:
    exigir_mesa(agente)
    filas = db.scalars(
        select(FreecadModelo)
        .where(FreecadModelo.asiento_id == agente.asiento_id)
        .order_by(FreecadModelo.creado_en.desc(), FreecadModelo.id.desc())
        .limit(MAX_MODELOS)
    ).all()
    modelos = []
    for fila in filas:
        informe = fila.informe if isinstance(fila.informe, dict) else {}
        modelos.append(
            {
                "id": str(fila.id),
                "creadoEn": fila.creado_en.isoformat() if fila.creado_en else None,
                "segmentos": informe.get("segmentos"),
                "losas": informe.get("losas"),
                "volumenMurosM3": informe.get("volumen_muros_m3"),
            }
        )
    return {
        "ok": True,
        "dxf": cad_dxf.estado_dxf(),
        "freecad": freecad.estado(),
        "modelos": modelos,
    }


def proyectos(agente: tokens.AgenteVerificado, db: Session) -> dict[str, Any]:
    exigir_mesa(agente)
    resumenes = mesa.listar(db)[:MAX_PROYECTOS]
    ids = [resumen.id for resumen in resumenes]
    proyectos_db = (
        {
            fila.id: fila
            for fila in db.scalars(select(Proyecto).where(Proyecto.id.in_(ids)))
        }
        if ids
        else {}
    )
    expedientes: dict[str, str] = {}
    if ids:
        for fila in db.scalars(
            select(Expediente)
            .where(Expediente.obra_id.in_(ids))
            .order_by(Expediente.creado_en, Expediente.id)
        ):
            expedientes.setdefault(str(fila.obra_id), str(fila.id))

    salida = []
    for resumen in resumenes:
        proyecto = proyectos_db.get(resumen.id)
        salida.append(
            {
                "id": str(resumen.id),
                "nombre": resumen.nombre,
                "expedienteId": expedientes.get(str(resumen.id)),
                "partidas": resumen.num_items,
                "escala": proyecto.escala if proyecto is not None else None,
                "conPlano": resumen.plano is not None,
                "actualizadoEn": (
                    resumen.actualizado_en.isoformat()
                    if resumen.actualizado_en
                    else None
                ),
            }
        )
    return {"ok": True, "proyectos": salida}


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------


def _con_propuestas(
    db: Session,
    agente: tokens.AgenteVerificado,
    resultado: dict[str, Any],
    vista: str,
    skill: str,
) -> dict[str, Any]:
    propuesta = resultado.get("propuesta") or []
    a_bandeja = 0
    detalle = None
    if propuesta:
        col = resultado.get("col")
        if col in org_bandeja.MODELOS:
            items = [
                {**item, "origen": f"agente:{agente.id}"}
                for item in propuesta
                if isinstance(item, dict)
            ]
            encolado = org_bandeja.encolar_externo(
                db,
                agente.asiento_id,
                {
                    "agente": str(agente.id),
                    "nombre": agente.nombre,
                    "vista": vista,
                    "skill": skill,
                },
                col,
                items,
            )
            a_bandeja = int(encolado.get("añadidas", 0))
            if a_bandeja:
                detalle = (
                    f"{a_bandeja} propuesta(s) añadidas a la bandeja del estudio "
                    "(ninguna se aplica sola)."
                )
        else:
            detalle = AVISO_CAPITULOS
    return {
        **resultado,
        "propuesta": [],
        "aBandeja": a_bandeja,
        "detalleBandeja": detalle,
    }


async def ejecutar(
    agente: tokens.AgenteVerificado,
    db: Session,
    *,
    vista: str,
    skill: str,
    entrada: str | None = None,
    ref_id: str | None = None,
) -> dict[str, Any]:
    if not catalogo.vista_existe(vista):
        raise ErrorApi(404, "VISTA_INVALIDA")
    if catalogo.es_mesa(vista):
        exigir_ambito(agente, vista)
        raise ErrorApi(
            400,
            "PROYECTO_REQUERIDO",
            "Las skills de mesa se ejecutan en /api/agentes/skill-mesa.",
        )
    exigir_ambito(agente, vista)
    resultado = await ia_ejecutar.ejecutar_skill(
        db,
        _usuario(),
        agente.asiento_id,
        vista=vista,
        skill_id=skill,
        entrada=entrada,
        ref_id=ref_id,
        proyecto_id=None,
        clave_cuota=f"agente:{agente.id}",
        todas_las_horas=True,
        registrar_ia_uso=False,
    )
    return _con_propuestas(db, agente, resultado, vista, skill)


async def ejecutar_mesa(
    agente: tokens.AgenteVerificado,
    db: Session,
    *,
    vista: str,
    skill: str,
    proyecto_id: str,
    entrada: str | None = None,
) -> dict[str, Any]:
    if not catalogo.es_mesa(vista):
        raise ErrorApi(
            400, "VISTA_INVALIDA", "skill-mesa solo admite vistas Mesa:."
        )
    exigir_ambito(agente, vista)
    if not str(proyecto_id or "").strip():
        raise ErrorApi(
            400, "PROYECTO_REQUERIDO", "Falta el proyecto de la mesa."
        )
    resultado = await ia_ejecutar.ejecutar_skill(
        db,
        _usuario(),
        agente.asiento_id,
        vista=vista,
        skill_id=skill,
        entrada=entrada,
        ref_id=None,
        proyecto_id=str(proyecto_id),
        clave_cuota=f"agente:{agente.id}",
        todas_las_horas=True,
        registrar_ia_uso=False,
    )
    return _con_propuestas(db, agente, resultado, vista, skill)


# ---------------------------------------------------------------------------
# FreeCAD
# ---------------------------------------------------------------------------


def _items_freecad(proyecto) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in proyecto.items:
        datos = json.loads(
            json.dumps(item.model_dump(), default=str, ensure_ascii=False)
        )
        puntos = datos.get("puntos")
        if datos.get("cantidad") is None and isinstance(puntos, list) and len(puntos) >= 2:
            items.append(datos)
    return items[:MAX_FREECAD_ITEMS]


def generar_freecad(
    agente: tokens.AgenteVerificado,
    db: Session,
    *,
    proyecto_id: str,
    parametros: dict[str, Any] | None = None,
) -> dict[str, Any]:
    exigir_mesa(agente)
    if not freecad.disponible():
        raise ErrorApi(
            501,
            "FREECAD_NO_DISPONIBLE",
            "freecadcmd no está instalado en el servidor",
        )
    proyecto = mesa.obtener(db, proyecto_id)
    if not tokens.consumir_cuota_freecad(agente.id):
        raise ErrorApi(
            429,
            "CUOTA_FREECAD_AGENTE",
            "Máximo 3 modelos por hora y agente.",
        )
    items = _items_freecad(proyecto)
    if not items:
        raise ErrorApi(400, "SIN_PARTIDAS")
    datos = SimpleNamespace(
        nombre=f"Agente: {agente.nombre}"[:120],
        escala=proyecto.escala,
        items=items,
        parametros=parametros,
    )
    identificador, informe = freecad.generar_modelo(db, agente.asiento_id, datos)
    return {"ok": True, "id": str(identificador), "informe": informe}


def obtener_freecad(
    agente: tokens.AgenteVerificado, db: Session, modelo_id: str
) -> dict[str, Any]:
    exigir_mesa(agente)
    modelo = freecad.obtener_modelo(db, modelo_id)
    return {"ok": True, "id": str(modelo.id), "informe": modelo.informe}


# ---------------------------------------------------------------------------
# Normativa
# ---------------------------------------------------------------------------


async def normativa(
    agente: tokens.AgenteVerificado,
    db: Session,
    *,
    consulta: str,
    expediente_id: str | None = None,
) -> dict[str, Any]:
    exigir_ambito(agente, "Normativa")
    q = str(consulta or "").strip()
    if not MIN_CONSULTA_NORMATIVA <= len(q) <= MAX_CONSULTA_NORMATIVA:
        raise ErrorApi(
            400,
            "CONSULTA_INVALIDA",
            "La consulta admite entre 5 y 2000 caracteres.",
        )
    if expediente_id:
        try:
            clave = uuid.UUID(str(expediente_id))
        except (TypeError, ValueError):
            raise ErrorApi(404, "EXPEDIENTE_NO_EXISTE") from None
        if db.get(Expediente, clave) is None:
            raise ErrorApi(404, "EXPEDIENTE_NO_EXISTE")

    resultado = await urbalex_consulta.consultar(
        db,
        agente.asiento_id,
        None,
        q,
        limit=5,
        clave_cuota=f"agente:{agente.id}",
        registrar_ia_uso=False,
    )
    redaccion = resultado["redaccion"]
    respuesta = None
    if redaccion is not None:
        respuesta = {
            "citacion_valida": redaccion.get("citacion_valida", False),
            "texto": redaccion.get("respuesta"),
            "citas": redaccion.get("citas", []),
            "urls": redaccion.get("urls", {}),
        }
        if redaccion.get("detalle"):
            respuesta["detalle"] = redaccion["detalle"]
    return {
        "ok": True,
        "abstencion": resultado["abstencion"],
        "fuentes": resultado["resultado"]["primary_evidence"],
        "respuesta": respuesta,
        "aviso": resultado["aviso"],
        "llm": resultado["llm"],
    }
