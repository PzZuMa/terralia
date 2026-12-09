"""Servicio de lectura y decisiones humanas de la organización (EX-20).

Concentra lo que comparten la API, el runner y el copiloto:

* resumen de departamentos, tareas, cadencia efectiva y última ejecución;
* bandeja (150 en el resumen, métricas sobre la bandeja completa);
* aprendizaje derivado de las decisiones reales;
* ajuste de cadencia con pasos, topes, historial de quién y traza;
* lectura de un ciclo y del estado del motor (Grok / respaldo / sin LLM).

No hay lógica de negocio en el router ni en el cliente. Los GET no mutan nada:
si la fila ``org_estado`` no existe, se devuelven valores vacíos sin crearla.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.oficina import Encargo
from app.models.oficina_ex05 import Acta, Licencia, Orden
from app.models.oficina_ex06 import Leccion, Tarea
from app.models.organizacion_ex20 import (
    ESTADOS_PROPUESTA,
    OrgBandeja,
    OrgCiclo,
    OrgEstado,
)
from app.services.organizacion import aprendizaje, bandeja, grok
from app.services.organizacion.departamentos import (
    DEPARTAMENTOS,
    ORDEN_CADENCIA,
    clave,
    clave_ajuste,
    etiqueta_tarea,
    tarea_por_clave,
)

MAX_CICLOS_RESUMEN = 20
MAX_HISTORIAL_CADENCIA = 100
COLECCIONES_COPILOTO = (Tarea, Acta, Orden, Leccion, Licencia, Encargo)


def _iso(valor: datetime | None) -> str | None:
    return valor.isoformat() if valor is not None else None


def _dict(valor: Any) -> dict[str, Any]:
    return valor if isinstance(valor, dict) else {}


def _lista(valor: Any) -> list[Any]:
    return valor if isinstance(valor, list) else []


def leer_estado(
    db: Session, asiento_id: uuid.UUID
) -> tuple[dict[str, str], dict[str, str], list[dict[str, Any]]]:
    """Ajustes, últimas ejecuciones e historial; un estado corrupto se regenera.

    El ``CHECK`` de JSONB impide un JSON malformado (el fichero del legacy sí
    podía corromperse). La corrupción posible en la base es **semántica**:
    una cadencia inventada, una marca de última ejecución que no es texto o
    una entrada de historial que no es objeto. Se descarta y se reescribe la
    fila saneada, que es lo que exige el test de estado corrupto.
    """
    fila = db.get(OrgEstado, asiento_id)
    if fila is None:
        return {}, {}, []
    ajustes_crudos = fila.ajustes
    ultimas_crudas = fila.ultimas
    historial_crudo = fila.historial_cadencia
    ajustes = {
        str(clave): str(valor)
        for clave, valor in _dict(ajustes_crudos).items()
        if str(valor) in ORDEN_CADENCIA
        and tarea_por_clave(str(clave)) is not None
    }
    ultimas = {
        str(clave): str(valor)
        for clave, valor in _dict(ultimas_crudas).items()
        if isinstance(valor, str)
    }
    historial = [
        entrada for entrada in _lista(historial_crudo) if isinstance(entrada, dict)
    ][-MAX_HISTORIAL_CADENCIA:]
    if (
        not isinstance(ajustes_crudos, dict)
        or not isinstance(ultimas_crudas, dict)
        or not isinstance(historial_crudo, list)
        or ajustes != ajustes_crudos
        or ultimas != ultimas_crudas
        or historial != historial_crudo[-MAX_HISTORIAL_CADENCIA:]
    ):
        fila.ajustes = ajustes
        fila.ultimas = ultimas
        fila.historial_cadencia = historial
        db.commit()
    return ajustes, ultimas, historial


def motor_estado() -> dict[str, Any]:
    from app.services import chat

    config_grok = grok.configuracion()
    config_llm = chat.configuracion_llm()
    return {
        "grok": config_grok is not None,
        "modelo": config_grok.modelo if config_grok is not None else None,
        "respaldo": (
            f"{config_llm.proveedor}:{config_llm.modelo}"
            if config_grok is None and config_llm is not None
            else None
        ),
    }


def _departamentos_resumen(
    ajustes: dict[str, str], ultimas: dict[str, str]
) -> list[dict[str, Any]]:
    salida: list[dict[str, Any]] = []
    for departamento in DEPARTAMENTOS:
        tareas: list[dict[str, Any]] = []
        for tarea in departamento["tareas"]:
            ajuste = clave_ajuste(tarea)
            prefijo = clave(departamento["id"], tarea, None)
            marcas = [
                valor
                for marca, valor in ultimas.items()
                if marca.startswith(prefijo)
            ]
            tareas.append(
                {
                    "tipo": tarea["tipo"],
                    "cadencia": ajustes.get(ajuste) or tarea["cadencia"],
                    "por": tarea.get("por"),
                    "clave": ajuste,
                    "etiqueta": etiqueta_tarea(tarea),
                    "ultima": max(marcas) if marcas else None,
                }
            )
        salida.append(
            {
                "id": departamento["id"],
                "nombre": departamento["nombre"],
                "icono": departamento["icono"],
                "mision": departamento["mision"],
                "tareas": tareas,
            }
        )
    return salida


def _ciclos(db: Session, asiento_id: uuid.UUID, limite: int) -> list[OrgCiclo]:
    return list(
        db.scalars(
            select(OrgCiclo)
            .where(OrgCiclo.asiento_id == asiento_id)
            .order_by(OrgCiclo.inicio.desc(), OrgCiclo.id.desc())
            .limit(limite)
        )
    )


def _resumen_ciclo(fila: OrgCiclo) -> dict[str, Any]:
    informe = _dict(fila.informe)
    return {
        "id": str(fila.id),
        "inicio": _iso(fila.inicio),
        "fin": _iso(fila.fin),
        "llamadas": fila.llamadas,
        "propuestas": fila.propuestas,
        "errores": fila.errores,
        "motor": informe.get("motor"),
        "ms": (
            int((fila.fin - fila.inicio).total_seconds() * 1000)
            if fila.fin is not None
            else None
        ),
    }


def resumen(db: Session, asiento_id: uuid.UUID) -> dict[str, Any]:
    ajustes, ultimas, historial = leer_estado(db, asiento_id)
    ciclos = _ciclos(db, asiento_id, MAX_CICLOS_RESUMEN)
    ultimo = next((fila for fila in ciclos if fila.estado != "en_curso"), None)
    en_curso = next((fila for fila in ciclos if fila.estado == "en_curso"), None)
    boletin = next(
        (
            fila
            for fila in ciclos
            if fila.estado != "en_curso" and _dict(fila.informe).get("texto")
        ),
        None,
    )
    return {
        "departamentos": _departamentos_resumen(ajustes, ultimas),
        "estado": {
            "ultimoCiclo": _resumen_ciclo(ultimo) if ultimo is not None else None,
            "enCurso": (
                {
                    "id": str(en_curso.id),
                    "inicio": _iso(en_curso.inicio),
                    "latido": _iso(en_curso.latido),
                }
                if en_curso is not None
                else None
            ),
        },
        "boletin": (
            {
                "id": str(boletin.id),
                "fin": _iso(boletin.fin),
                "motor": _dict(boletin.informe).get("motor"),
                "texto": _dict(boletin.informe).get("texto"),
            }
            if boletin is not None
            else None
        ),
        "bandeja": bandeja.listar(db, asiento_id, limite=150),
        "ciclos": [str(fila.id) for fila in ciclos],
        "historialCadencia": historial[-5:],
    }


def metricas(
    db: Session,
    asiento_id: uuid.UUID,
    ajustes: dict[str, str] | None = None,
) -> dict[str, Any]:
    if ajustes is None:
        ajustes, _ultimas, _historial = leer_estado(db, asiento_id)
    filas = list(
        db.scalars(
            select(OrgBandeja)
            .where(OrgBandeja.asiento_id == asiento_id)
            .order_by(OrgBandeja.creado_en, OrgBandeja.id)
            .limit(bandeja.MAX_BANDEJA)
        )
    )
    datos = [
        {
            "estado": fila.estado,
            "origen": fila.origen,
            "departamento": fila.departamento,
            "creado_en": fila.creado_en,
            "decidido_en": fila.decidido_en,
        }
        for fila in filas
        if fila.estado in ESTADOS_PROPUESTA
    ]
    resultado = aprendizaje.metricas(datos, ajustes=ajustes)
    resultado["delCopiloto"] = {
        modelo.__tablename__: int(
            db.scalar(
                select(func.count())
                .select_from(modelo)
                .where(modelo.origen == "ia-propuesta")
            )
            or 0
        )
        for modelo in COLECCIONES_COPILOTO
    }
    return resultado


def ajustar_cadencia(
    db: Session,
    asiento_id: uuid.UUID,
    clave_buscada: str,
    direccion: str,
    quien: str | None,
    usuario_id: uuid.UUID | None,
    *,
    ahora: datetime | None = None,
) -> dict[str, Any]:
    if direccion not in ("subir", "bajar"):
        raise ErrorApi(400, "DIRECCION_INVALIDA")
    clave_limpia = (clave_buscada or "").strip()[:200]
    tarea = tarea_por_clave(clave_limpia)
    if tarea is None:
        raise ErrorApi(404, "TAREA_NO_EXISTE")

    estado = bandeja.bloquear_estado(db, asiento_id)
    ajustes, _ultimas, historial = leer_estado(db, asiento_id)
    actual = ajustes.get(clave_limpia) or tarea["cadencia"]
    indice = ORDEN_CADENCIA.get(actual, 1)
    destino = max(0, indice - 1) if direccion == "subir" else min(2, indice + 1)
    nueva = {valor: nombre for nombre, valor in ORDEN_CADENCIA.items()}[destino]
    if nueva == actual:
        db.commit()
        return {
            "clave": clave_limpia,
            "cadencia": actual,
            "sinCambio": True,
            "motivo": "ya está en el " + ("máximo" if direccion == "subir" else "mínimo"),
        }

    momento = ahora or datetime.now(UTC)
    ajustes[clave_limpia] = nueva
    historial = [
        *historial,
        {
            "t": momento.isoformat(),
            "clave": clave_limpia,
            "de": actual,
            "a": nueva,
            "quien": (quien or "")[:200] or None,
            "usuarioId": str(usuario_id) if usuario_id else None,
        },
    ][-MAX_HISTORIAL_CADENCIA:]
    estado.ajustes = ajustes
    estado.historial_cadencia = historial
    estado.actualizado_en = momento
    db.commit()
    return {"clave": clave_limpia, "de": actual, "a": nueva}


def leer_ciclo(db: Session, asiento_id: uuid.UUID, ciclo_id: str) -> dict[str, Any]:
    try:
        clave = uuid.UUID(str(ciclo_id))
    except (TypeError, ValueError):
        raise ErrorApi(400, "ID_INVALIDO") from None
    fila = db.get(OrgCiclo, clave)
    if fila is None:
        raise ErrorApi(404, "CICLO_NO_EXISTE")
    informe = _dict(fila.informe)
    if not informe:
        informe = {
            "id": str(fila.id),
            "inicio": _iso(fila.inicio),
            "estado": fila.estado,
        }
    return informe


def resumen_para_copiloto(db: Session, asiento_id: uuid.UUID) -> dict[str, Any]:
    datos = resumen(db, asiento_id)
    resultado = metricas(db, asiento_id)
    pendientes = [
        fila for fila in datos["bandeja"] if fila["estado"] == "pendiente"
    ][:50]
    return {
        "departamentos": datos["departamentos"],
        "estado": datos["estado"],
        "boletin": datos["boletin"],
        "bandeja": pendientes,
        "aprendizajes": resultado["aprendizajes"],
    }
