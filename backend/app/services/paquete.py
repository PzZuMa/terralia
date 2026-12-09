"""Paquete de obra ``obra-paquete/1``: exportación e importación (EX-14).

Contrato heredado y adaptado:

* el paquete es **JSON**, no un ZIP (el ZIP de descarga única es
  ``/api/exportar``). Lleva ``formato``, ``generado``, ``origen`` con el código
  humano del asiento, ``expediente``, ``proyecto`` con items, ``evidencias``
  del expediente (EX-19), ``bcf`` con ``obraIdOriginal`` y ``topics``, y
  ``manifiesto`` con fuentes, conteos y limitaciones;
* nunca incluye ``asiento_id``, ``asientoId``, ledger ni secretos;
* la importación deduplica el expediente y las evidencias por id dentro del
  asiento destino, crea un proyecto **nuevo** con UUID nuevo (nunca una
  segunda obra por reimportar), normaliza los items con
  ``mesa.normalizar_medicion`` y solo añade: no modifica las mediciones
  existentes;
* si el id del expediente ya existe en otro asiento, RLS lo oculta y la PK
  global chocaría: se reintenta con un UUID nuevo (adaptación documentada);
* los topics BCF son opcionales. Sin sidecar el paquete sale con ``topics: []``
  y la importación no falla; con sidecar se crean deduplicando por
  ``clash_ref`` (también dentro del propio paquete).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.asiento import Asiento
from app.models.mesa_ex10 import Medicion, Proyecto
from app.models.oficina import Expediente
from app.services import bcf, mesa
from app.services.urbalex import evidencias as evidencias_service

FORMATO = "obra-paquete/1"
MAX_PAQUETE_BYTES = 10 * 1024 * 1024
MAX_ITEMS = 5000
LIMITACIONES = (
    "Los viewpoints y comentarios BCF no viajan en esta versión del paquete; "
    "los ficheros IFC y certificados no se incrustan (se referencian por id). "
    "El archivo histórico de Paperless no se incluye: las evidencias viajan "
    "con su certificado_id y se pueden volver a archivar en el destino."
)
CAMPOS_TOPIC = (
    "title",
    "topic_type",
    "topic_status",
    "labels",
    "description",
    "clash_ref",
    "ifc_model_id",
    "creation_author",
)


def _iso(valor: datetime | None) -> str | None:
    return valor.isoformat() if valor is not None else None


def _serializar_expediente(expediente: Expediente) -> dict[str, Any]:
    return {
        "id": str(expediente.id),
        "ref": expediente.ref,
        "titulo": expediente.titulo,
        "clienteId": (
            str(expediente.cliente_id) if expediente.cliente_id else None
        ),
        "obraId": str(expediente.obra_id) if expediente.obra_id else None,
        "direccion": expediente.direccion,
        "municipio": expediente.municipio,
        "tipo": expediente.tipo,
        "estado": expediente.estado,
        "honorarios": (
            float(expediente.honorarios)
            if expediente.honorarios is not None
            else None
        ),
        "horasPrevistas": (
            float(expediente.horas_previstas)
            if expediente.horas_previstas is not None
            else None
        ),
        "notas": expediente.notas,
        "creadoEn": _iso(expediente.creado_en),
        "actualizadoEn": _iso(expediente.actualizado_en),
    }


def _serializar_proyecto(proyecto: Proyecto, db: Session) -> dict[str, Any]:
    leido = mesa.obtener(db, proyecto.id)
    return leido.model_dump(mode="json", by_alias=True)


async def _topics_de(proyecto_id: uuid.UUID) -> list[dict[str, Any]]:
    if bcf.configuracion() is None:
        return []
    try:
        respuesta = await bcf.llamar(
            "GET",
            f"/bcf/3.0/projects/{quote(str(proyecto_id), safe='')}/topics",
            timeout=bcf.TIMEOUT_CORTO_SEGUNDOS,
        )
        if respuesta.status_code != 200:
            return []
        lista = bcf.json_sidecar(respuesta)
    except Exception:  # noqa: BLE001 - sin sidecar el paquete sale sin topics
        return []
    if not isinstance(lista, list):
        return []
    return [
        {campo: topic.get(campo) for campo in CAMPOS_TOPIC}
        for topic in lista
        if isinstance(topic, dict)
    ]


async def exportar_paquete(
    db: Session, asiento_id: uuid.UUID, expediente_id: Any
) -> dict[str, Any]:
    try:
        identificador = uuid.UUID(str(expediente_id))
    except (TypeError, ValueError):
        raise ErrorApi(404, "EXPEDIENTE_NO_EXISTE") from None

    expediente = db.get(Expediente, identificador)
    if expediente is None:
        raise ErrorApi(404, "EXPEDIENTE_NO_EXISTE")

    proyecto = (
        db.get(Proyecto, expediente.obra_id) if expediente.obra_id else None
    )
    topics = await _topics_de(proyecto.id) if proyecto is not None else []
    asiento = db.get(Asiento, asiento_id)
    evidencias = evidencias_service.listar_para_paquete(db, expediente.id)

    paquete = {
        "formato": FORMATO,
        "generado": datetime.now(UTC).isoformat(),
        "origen": {
            "asiento": asiento.codigo if asiento is not None else "",
            "etiqueta": asiento.nombre if asiento is not None else "",
            "expedienteId": str(expediente.id),
        },
        "expediente": _serializar_expediente(expediente),
        "proyecto": (
            _serializar_proyecto(proyecto, db) if proyecto is not None else None
        ),
        "evidencias": evidencias,
        "bcf": {
            "obraIdOriginal": str(proyecto.id) if proyecto is not None else None,
            "topics": topics,
        },
        "manifiesto": {
            "fuentes": [
                "oficina/expedientes",
                f"proyectos/{proyecto.id if proyecto is not None else '—'}",
                "oficina/evidencias",
                "sidecar /bcf/3.0/projects/"
                f"{proyecto.id if proyecto is not None else '—'}/topics",
            ],
            "conteos": {
                "evidencias": len(evidencias),
                "topics": len(topics),
                "proyecto": 1 if proyecto is not None else 0,
            },
            "limitaciones": LIMITACIONES,
        },
    }
    return paquete


def _validar(
    paquete: Any,
) -> tuple[uuid.UUID, dict, dict | None, list, list]:
    if not isinstance(paquete, dict) or paquete.get("formato") != FORMATO:
        raise ErrorApi(
            400,
            "PAQUETE_INVALIDO",
            "Se espera formato obra-paquete/1 con expediente.",
        )
    expediente = paquete.get("expediente")
    if not isinstance(expediente, dict):
        raise ErrorApi(
            400,
            "PAQUETE_INVALIDO",
            "Se espera formato obra-paquete/1 con expediente.",
        )
    try:
        identificador = uuid.UUID(str(expediente.get("id")))
    except (TypeError, ValueError):
        raise ErrorApi(400, "PAQUETE_INVALIDO", "El expediente no tiene id.") from None
    if not str(expediente.get("ref") or "").strip():
        raise ErrorApi(400, "PAQUETE_INVALIDO", "El expediente no tiene ref.")
    if not str(expediente.get("titulo") or "").strip():
        raise ErrorApi(400, "PAQUETE_INVALIDO", "El expediente no tiene título.")

    proyecto = paquete.get("proyecto")
    if proyecto is not None and not isinstance(proyecto, dict):
        raise ErrorApi(400, "PAQUETE_INVALIDO", "El proyecto no es un objeto.")
    if proyecto is not None and not isinstance(proyecto.get("items", []), list):
        raise ErrorApi(400, "PAQUETE_INVALIDO", "Los items no son una lista.")
    if proyecto is not None and len(proyecto.get("items", [])) > MAX_ITEMS:
        raise ErrorApi(
            413,
            "PAQUETE_DEMASIADO_GRANDE",
            f"el paquete trae más de {MAX_ITEMS} items",
        )

    bcf_datos = paquete.get("bcf") or {}
    topics = bcf_datos.get("topics") if isinstance(bcf_datos, dict) else []
    if not isinstance(topics, list):
        raise ErrorApi(400, "PAQUETE_INVALIDO", "Los topics no son una lista.")

    evidencias = paquete.get("evidencias") or []
    if not isinstance(evidencias, list):
        raise ErrorApi(400, "PAQUETE_INVALIDO", "Las evidencias no son una lista.")

    return identificador, expediente, proyecto, topics, evidencias


def _numero(valor: Any, defecto: float) -> float:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return defecto


def _crear_proyecto(
    db: Session, asiento_id: uuid.UUID, datos: dict, expediente: dict
) -> tuple[Proyecto, int]:
    nombre = (
        "Importado · "
        f"{expediente.get('ref', '')} {expediente.get('titulo', '')}"
    ).strip()[:120] or "Proyecto sin nombre"
    proyecto = Proyecto(
        id=uuid.uuid4(),
        asiento_id=asiento_id,
        nombre=nombre,
        escala=(
            _numero(datos.get("escala"), 0) or None
            if datos.get("escala") is not None
            else None
        ),
        sistema=datos.get("sistema") if datos.get("sistema") in ("m", "ft") else "m",
        pagina=max(1, int(_numero(datos.get("pagina"), 1))),
        zona=str(datos.get("zona") or ""),
        plano_id=None,
        comprobaciones=(
            datos.get("comprobaciones")
            if isinstance(datos.get("comprobaciones"), list)
            else []
        ),
        conversacion=[],
        coordinaciones=(
            datos.get("coordinaciones")
            if isinstance(datos.get("coordinaciones"), list)
            else []
        ),
    )
    db.add(proyecto)
    db.flush()

    refs: set[str] = set()
    for orden, item in enumerate(datos.get("items", [])):
        if not isinstance(item, dict):
            raise ErrorApi(422, "MEDICION_INVALIDA", "ítem inválido")
        try:
            valores = mesa.normalizar_medicion(item, orden)
        except mesa.MedicionInvalida as exc:
            raise ErrorApi(422, "MEDICION_INVALIDA", str(exc)) from None
        ref = valores.get("ref")
        if ref is not None:
            if ref in refs:
                raise ErrorApi(422, "MEDICION_INVALIDA", "ref duplicada")
            refs.add(ref)
        db.add(
            Medicion(
                id=uuid.uuid4(),
                asiento_id=asiento_id,
                proyecto_id=proyecto.id,
                **valores,
            )
        )
    db.flush()
    return proyecto, len(datos.get("items", []))


def _crear_expediente(
    db: Session,
    asiento_id: uuid.UUID,
    candidato: uuid.UUID,
    datos: dict,
    proyecto_id: uuid.UUID | None,
) -> Expediente:
    campos = {
        "ref": str(datos.get("ref"))[:100],
        "titulo": str(datos.get("titulo"))[:300],
        # El cliente del asiento origen no existe (o no debe exponerse) en el
        # destino: el enlace se reconstruye a mano, nunca se filtra un UUID.
        "cliente_id": None,
        "obra_id": proyecto_id,
        "direccion": datos.get("direccion"),
        "municipio": datos.get("municipio"),
        "tipo": datos.get("tipo"),
        "estado": datos.get("estado"),
        "honorarios": datos.get("honorarios"),
        "horas_previstas": datos.get("horasPrevistas"),
        "notas": datos.get("notas"),
    }
    intento = Expediente(id=candidato, asiento_id=asiento_id, **campos)
    try:
        with db.begin_nested():
            db.add(intento)
            db.flush()
        return intento
    except IntegrityError:
        try:
            db.expunge(intento)
        except Exception:  # noqa: BLE001 - ya puede estar desligado
            pass
        nuevo = Expediente(id=uuid.uuid4(), asiento_id=asiento_id, **campos)
        db.add(nuevo)
        db.flush()
        return nuevo


async def _crear_topics(
    proyecto_id: uuid.UUID, topics: list
) -> tuple[int, int]:
    """Crea topics en el sidecar; devuelve ``(creados, omitidos)``."""
    if not topics or bcf.configuracion() is None:
        return 0, 0
    creados = 0
    omitidos = 0
    try:
        await bcf.asegurar_proyecto_sidecar(str(proyecto_id))
        respuesta = await bcf.llamar(
            "GET",
            f"/bcf/3.0/projects/{quote(str(proyecto_id), safe='')}/topics",
            timeout=bcf.TIMEOUT_CORTO_SEGUNDOS,
        )
        actuales = (
            bcf.json_sidecar(respuesta) if respuesta.status_code == 200 else []
        )
        refs = {
            topic.get("clash_ref")
            for topic in actuales
            if isinstance(topic, dict) and topic.get("clash_ref")
        } if isinstance(actuales, list) else set()
    except Exception:  # noqa: BLE001 - el paquete no debe romper por BCF
        return 0, 0

    for topic in topics:
        if not isinstance(topic, dict):
            omitidos += 1
            continue
        ref = topic.get("clash_ref")
        if ref and ref in refs:
            omitidos += 1
            continue
        cuerpo = {
            campo: topic.get(campo)
            for campo in CAMPOS_TOPIC
            if topic.get(campo) is not None
        }
        cuerpo.setdefault("title", "Topic importado")
        try:
            alta = await bcf.llamar(
                "POST",
                f"/bcf/3.0/projects/{quote(str(proyecto_id), safe='')}/topics",
                cabeceras={"Content-Type": "application/json"},
                cuerpo=json.dumps(cuerpo, ensure_ascii=False).encode("utf-8"),
                timeout=bcf.TIMEOUT_CORTO_SEGUNDOS,
            )
        except Exception:  # noqa: BLE001
            omitidos += 1
            continue
        if alta.status_code in (200, 201):
            creados += 1
            if ref:
                refs.add(ref)
        else:
            omitidos += 1
    return creados, omitidos


async def importar_paquete(
    db: Session,
    asiento_id: uuid.UUID,
    paquete: Any,
    usuario_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    (
        candidato,
        datos_exp,
        datos_proyecto,
        topics,
        datos_evidencias,
    ) = _validar(paquete)

    existente = db.get(Expediente, candidato)
    omitidos = {
        "expediente": existente is not None,
        "evidencias": 0,
        "topics": 0,
    }
    importado: dict[str, Any] = {
        "expediente": False,
        "proyectoId": None,
        "evidencias": 0,
        "topics": 0,
    }

    necesita_obra = (
        (existente is None or existente.obra_id is None)
        and (datos_proyecto is not None or bool(topics))
    )

    proyecto: Proyecto | None = None
    if necesita_obra:
        proyecto, _ = _crear_proyecto(
            db, asiento_id, datos_proyecto or {}, datos_exp
        )
        importado["proyectoId"] = str(proyecto.id)

    expediente = existente
    if expediente is None:
        expediente = _crear_expediente(
            db, asiento_id, candidato, datos_exp, proyecto.id if proyecto else None
        )
        importado["expediente"] = True
    elif proyecto is not None and expediente.obra_id is None:
        expediente.obra_id = proyecto.id
        expediente.actualizado_en = datetime.now(UTC)

    if proyecto is not None:
        creados, omitidos_topics = await _crear_topics(proyecto.id, topics)
        importado["topics"] = creados
        omitidos["topics"] = omitidos_topics

    for datos_evidencia in datos_evidencias:
        creada = evidencias_service.importar_evidencia(
            db,
            asiento_id,
            usuario_id,
            datos_evidencia,
            expediente.id,
            expediente.obra_id,
        )
        if creada is None:
            omitidos["evidencias"] += 1
        else:
            importado["evidencias"] += 1

    db.commit()
    return {"ok": True, "importado": importado, "omitidos": omitidos}
