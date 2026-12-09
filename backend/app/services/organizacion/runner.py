"""Runner DB-backed de la organización (EX-20).

El plan pedía un worker Arq con colas por asiento. Este host no tiene Arq ni
Redis y el paquete no añade servicios: la adaptación documentada es un runner
**en proceso** con la cola y el lock en PostgreSQL.

Garantías:

* **Un ciclo por asiento.** ``org_ciclos`` tiene un índice único parcial para
  ``estado='en_curso'``; un segundo lanzamiento responde 409 ``CICLO_EN_CURSO``.
* **Recuperación.** ``latido`` se actualiza al terminar cada departamento. Un
  ciclo con más de 30 minutos sin latido se marca ``interrumpido`` al lanzar el
  siguiente. Si el proceso muere, la fila queda visible y se recupera igual.
* **Sin pérdida de propuestas.** La bandeja no se reescribe entera: cada
  propuesta es un INSERT con índice único parcial y el lock de ``org_estado``.
  Las propuestas de agentes que llegan durante el ciclo no se pisan.
* **Presupuesto y cuota.** ``ORG_MAX_LLAMADAS`` (30) y ``ORG_MAX_EXPEDIENTES``
  (5) se leen por ciclo. Lo que no cabe queda ``aplazada`` con
  ``PRESUPUESTO_AGOTADO``/``CUOTA_LLM`` y **no** se marca como ejecutado.
* **Trazas.** Una fila en ``org_uso`` por ciclo (modelo, llamadas, propuestas,
  errores, ms, ok). El ledger solo registra las peticiones HTTP; aquí no se
  inventan eventos ``BUCLE``.

El ciclo es asíncrono (HTTP a xAI) pero la API lo lanza en un hilo daemon con
su propio bucle y su propia sesión; el proceso no depende de un servicio
externo. Para producción se puede llamar al CLI ``scripts/organizacion_bucle``
desde cron/systemd.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.mesa_ex10 import Proyecto
from app.models.organizacion_ex20 import OrgBandeja, OrgCiclo, OrgUso
from app.models.user import User
from app.services import chat, mesa
from app.services.ia import catalogo, propuestas
from app.services.ia import ejecutar as ia_ejecutar
from app.services.ia import hechos as ia_hechos
from app.services.ia.hechos.comunes import Opciones
from app.services.ia.prompts import DOCTRINA
from app.services.organizacion import bandeja as bandeja_servicio
from app.services.organizacion import grok, servicio
from app.services.organizacion.departamentos import (
    DEPARTAMENTOS,
    DEPARTAMENTOS_POR_ID,
    INVESTIGACIONES,
    TZ,
    clave,
    clave_ajuste,
    consulta_investigacion,
    contexto_estudio,
    etiqueta_tarea,
    hoy_local,
    menos_dias,
    recorta,
    toca,
)

logger = logging.getLogger(__name__)

LIMITE_HUERFANO = timedelta(minutes=30)
MAX_CICLOS = 60
MAX_ULTIMAS = 500
MAX_TEXTO_TAREA = 8000
MAX_TEXTO_BOLETIN = 20000
MAX_MATERIAL = 30000
MAX_TOKENS_SKILL = 1800
MAX_TOKENS_BOLETIN = 1800
MAX_TOKENS_LEADS = 1500
TEMPERATURA = 0.3

_RUTA_PROMPTS = Path(__file__).resolve().parent / "prompts"
PROMPT_BOLETIN = (_RUTA_PROMPTS / "boletin.txt").read_text(encoding="utf-8").strip()

_HILOS: list[threading.Thread] = []
_HILOS_LOCK = threading.Lock()
_PARAR = threading.Event()


def _momento(valor: datetime | None) -> datetime:
    if valor is None:
        return datetime.now(UTC)
    return valor if valor.tzinfo else valor.replace(tzinfo=UTC)


def _entero_env(nombre: str, defecto: int, minimo: int = 0) -> int:
    crudo = os.environ.get(nombre)
    if crudo is None or not str(crudo).strip():
        return defecto
    try:
        valor = int(str(crudo).strip())
    except (TypeError, ValueError):
        return defecto
    return valor if valor >= minimo else defecto


def _max_llamadas(valor: int | None) -> int:
    return max(0, valor if valor is not None else _entero_env("ORG_MAX_LLAMADAS", 30))


def _max_expedientes(valor: int | None) -> int:
    return max(
        0, valor if valor is not None else _entero_env("ORG_MAX_EXPEDIENTES", 5)
    )


# ---------------------------------------------------------------------------
# Lock y ciclo
# ---------------------------------------------------------------------------


def _recuperar_huerfanos(
    db: Session, asiento_id: uuid.UUID, ahora: datetime
) -> None:
    filas = db.scalars(
        select(OrgCiclo)
        .where(OrgCiclo.asiento_id == asiento_id, OrgCiclo.estado == "en_curso")
        .with_for_update()
    ).all()
    recuperados = False
    for fila in filas:
        latido = _momento(fila.latido)
        if ahora - latido <= LIMITE_HUERFANO:
            continue
        fila.estado = "interrumpido"
        fila.fin = ahora
        fila.latido = ahora
        fila.ok = False
        informe = dict(fila.informe or {})
        informe.setdefault("id", str(fila.id))
        informe["error"] = "INTERRUMPIDO"
        informe["fin"] = ahora.isoformat()
        fila.informe = informe
        recuperados = True
    if recuperados:
        db.commit()


def preparar_ciclo(
    db: Session,
    asiento_id: uuid.UUID,
    usuario: User,
    *,
    forzar: bool = False,
    departamento: str | None = None,
    ahora: datetime | None = None,
) -> uuid.UUID:
    """Crea el ciclo ``en_curso`` o responde 409 si ya hay uno vigente."""
    del usuario, forzar  # el actor se traza en el ledger; el ciclo no lo duplica
    if departamento is not None and departamento not in DEPARTAMENTOS_POR_ID:
        raise ErrorApi(400, "DEPARTAMENTO_INVALIDO")
    momento = _momento(ahora)
    _recuperar_huerfanos(db, asiento_id, momento)
    ciclo = OrgCiclo(
        id=uuid.uuid4(),
        asiento_id=asiento_id,
        estado="en_curso",
        inicio=momento,
        latido=momento,
    )
    db.add(ciclo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ErrorApi(409, "CICLO_EN_CURSO") from None
    return ciclo.id


def cancelar_ciclo(
    db: Session, asiento_id: uuid.UUID, ciclo_id: uuid.UUID | str
) -> None:
    try:
        clave_ciclo = uuid.UUID(str(ciclo_id))
    except (TypeError, ValueError):
        return
    fila = db.get(OrgCiclo, clave_ciclo)
    if fila is None or fila.estado != "en_curso":
        return
    momento = datetime.now(UTC)
    fila.estado = "interrumpido"
    fila.fin = momento
    fila.latido = momento
    fila.ok = False
    db.commit()


def podar_ciclos(db: Session, asiento_id: uuid.UUID, maximo: int = MAX_CICLOS) -> None:
    total = db.scalar(
        select(func.count())
        .select_from(OrgCiclo)
        .where(OrgCiclo.asiento_id == asiento_id)
    ) or 0
    if total <= maximo:
        return
    sobrantes = db.scalars(
        select(OrgCiclo.id)
        .where(OrgCiclo.asiento_id == asiento_id)
        .order_by(OrgCiclo.inicio.desc(), OrgCiclo.id.desc())
        .offset(maximo)
    ).all()
    if sobrantes:
        from sqlalchemy import delete

        db.execute(delete(OrgCiclo).where(OrgCiclo.id.in_(sobrantes)))
        db.commit()


def podar_bandeja(
    db: Session, asiento_id: uuid.UUID, maximo: int = bandeja_servicio.MAX_BANDEJA
) -> None:
    bandeja_servicio.podar(db, asiento_id, maximo)


def _marcar_latido(db: Session, ciclo_id: uuid.UUID) -> None:
    fila = db.get(OrgCiclo, ciclo_id)
    if fila is None or fila.estado != "en_curso":
        return
    fila.latido = datetime.now(UTC)
    db.commit()


# ---------------------------------------------------------------------------
# Referencias por tarea
# ---------------------------------------------------------------------------


def _referencias(
    db: Session,
    asiento_id: uuid.UUID,
    tarea: dict[str, Any],
    datos: dict[str, Any],
    max_expedientes: int,
) -> list[str | None]:
    por = tarea.get("por")
    if por is None:
        return [None]
    if por == "expediente":
        activos = [
            fila
            for fila in datos.get("expedientes") or []
            if str(fila.get("estado") or "").lower()
            not in ("terminado", "archivado")
        ]
        si_hay = tarea.get("si_hay")
        if si_hay:
            existentes = {
                str(fila.get("expediente_id"))
                for fila in datos.get(si_hay) or []
                if fila.get("expediente_id")
            }
            activos = [fila for fila in activos if str(fila.get("id")) in existentes]
        activos.sort(
            key=lambda fila: str(fila.get("creado_en") or ""), reverse=True
        )
        return [str(fila["id"]) for fila in activos[:max_expedientes]]
    if por == "proyecto":
        referencias: list[str | None] = []
        if max_expedientes <= 0:
            return []
        proyectos = db.scalars(
            select(Proyecto)
            .where(Proyecto.asiento_id == asiento_id)
            .order_by(Proyecto.actualizado_en.desc(), Proyecto.id.desc())
        )
        for proyecto in proyectos:
            if len(referencias) >= max_expedientes:
                break
            try:
                leido = mesa.obtener(db, proyecto.id)
            except ErrorApi:
                continue
            if leido.items:
                referencias.append(str(proyecto.id))
        return referencias
    if por == "peritacion":
        abiertas = [
            fila
            for fila in datos.get("peritaciones") or []
            if str(fila.get("estado") or "").lower()
            in ("borrador", "revisión", "revision", "")
        ]
        return [str(fila["id"]) for fila in abiertas[:3]]
    return [None]


def _etiqueta_ref(
    datos: dict[str, Any],
    tarea: dict[str, Any],
    ref_id: str | None,
    proyecto: Any = None,
) -> str | None:
    if ref_id is None:
        return None
    if tarea.get("por") == "expediente":
        fila = next(
            (
                elemento
                for elemento in datos.get("expedientes") or []
                if str(elemento.get("id")) == str(ref_id)
            ),
            None,
        )
        if fila is not None:
            return str(fila.get("ref") or fila.get("titulo") or ref_id)
    if tarea.get("por") == "peritacion":
        fila = next(
            (
                elemento
                for elemento in datos.get("peritaciones") or []
                if str(elemento.get("id")) == str(ref_id)
            ),
            None,
        )
        if fila is not None:
            return str(fila.get("elemento") or fila.get("tipo") or ref_id)
    if tarea.get("por") == "proyecto" and proyecto is not None:
        return str(proyecto.nombre)
    return ref_id


# ---------------------------------------------------------------------------
# Ejecución de una skill y de una investigación
# ---------------------------------------------------------------------------


async def _ejecutar_skill_ciclo(
    db: Session,
    usuario: User,
    asiento_id: uuid.UUID,
    tarea: dict[str, Any],
    ref_id: str | None,
    datos: dict[str, Any],
    momento: datetime,
    motor: str | None,
    config_grok: grok.ConfigGrok | None,
    config_llm: chat.ConfigLLM | None,
) -> dict[str, Any]:
    vista = str(tarea["vista"])
    skill_id = str(tarea["skill"])
    definicion = catalogo.skill_def(vista, skill_id)
    if definicion is None:
        raise ErrorApi(404, "SKILL_INVALIDA")
    opciones = Opciones(
        ref_id=None if vista.startswith("Mesa:") else ref_id,
        interno=usuario.role in catalogo.ROLES_ESTUDIO,
        hoy=momento.astimezone(TZ).date(),
    )
    resultado = ia_hechos.calcular(vista, datos, opciones, definicion.get("ref"))
    base: dict[str, Any] = {
        "hechos": [linea for linea in resultado.get("resumen") or [] if linea],
        "texto": None,
        "llm": False,
        "propuesta": [],
        "descartados": 0,
        "col": definicion.get("col"),
        "aviso": None,
    }
    if vista in catalogo.VISTAS_NO_PORTADAS:
        return {**base, "aviso": catalogo.aviso_no_portada(vista)}
    if motor is None:
        return {**base, "aviso": chat.aviso_sin_llm()}

    sistema = ia_ejecutar.construir_sistema(vista, definicion, resultado, opciones, datos)
    pedido = f"Ejecuta la skill «{definicion['nombre']}»."
    propuesta_llm = definicion.get("salida") == "propuesta"
    if motor == "grok":
        salida = await grok.completar(
            config_grok,
            sistema,
            [{"role": "user", "content": pedido}],
            json=propuesta_llm,
            max_tokens=MAX_TOKENS_SKILL,
            temperatura=TEMPERATURA,
            timeout=grok.TIMEOUT_COMPLETAR,
        )
    else:
        salida = await chat.completar(
            config_llm,
            sistema,
            [{"role": "user", "content": pedido}],
            json=propuesta_llm,
            max_tokens=MAX_TOKENS_SKILL,
            temperatura=TEMPERATURA,
            timeout=config_llm.timeout,
        )

    propuesta: list[dict[str, Any]] = []
    descartados = 0
    texto_salida = salida
    if propuesta_llm:
        objeto = propuestas.extraer_json(salida)
        items = objeto.get("items") if isinstance(objeto, dict) else None
        if definicion.get("col") == "partidas-capitulo":
            ids = [
                str(item.get("id"))
                for item in (datos.get("proyecto") or {}).get("items") or []
                if isinstance(item, dict)
            ]
            propuesta = propuestas.sanear_capitulos(items, ids)
        else:
            propuesta = propuestas.sanear_propuesta(
                definicion.get("col"),
                items,
                datos.get("expedientes") or [],
                opciones.ref_id if definicion.get("ref") == "expedientes" else None,
                opciones.hoy,
            )
        descartados = propuestas.descartados(items, propuesta)
        texto_salida = (
            objeto.get("texto")
            if isinstance(objeto, dict) and isinstance(objeto.get("texto"), str)
            else ("" if propuesta else salida)
        )
    return {
        **base,
        "llm": True,
        "texto": texto_salida,
        "propuesta": propuesta,
        "descartados": descartados,
    }


async def _investigar(
    config_grok: grok.ConfigGrok,
    investigacion_id: str,
    contexto: dict[str, Any],
    momento: datetime,
) -> dict[str, Any]:
    definicion = INVESTIGACIONES[investigacion_id]
    consulta, instr = consulta_investigacion(investigacion_id, contexto, momento)
    sistema = (
        f"{instr}\nEstudio: {contexto.get('nombre') or 'estudio de arquitectura'}. "
        f"Fecha de hoy: {hoy_local(momento)}. Responde en español de España. "
        "Cita fuentes para cada afirmación; no inventes datos ni enlaces."
    )
    desde = (
        menos_dias(int(definicion["desde_dias"]), momento)
        if definicion.get("desde_dias")
        else None
    )
    resultado = await grok.investigar(
        config_grok,
        sistema=sistema,
        consulta=consulta,
        web=bool(definicion.get("web", True)),
        x=bool(definicion.get("x", False)),
        desde=desde,
        timeout=grok.TIMEOUT_INVESTIGACION,
    )
    return {
        "texto": resultado["texto"],
        "fuentes": resultado["fuentes"][:30],
        "sinFuentes": resultado["sinFuentes"],
    }


async def _extraer_leads(
    config_grok: grok.ConfigGrok,
    informe: dict[str, Any],
    datos: dict[str, Any],
    momento: datetime,
) -> list[dict[str, Any]]:
    urls = [fuente["url"] for fuente in informe.get("fuentes") or []]
    sistema = (
        f"{DOCTRINA}\n"
        'Extrae oportunidades del INFORME como objeto JSON {"items":[{"titulo":"…",'
        '"cliente":"órgano convocante","tipo":"concurso|licitación|propuesta comercial|'
        '"encargo directo","fecha":"YYYY-MM-DD","notas":"plazo y URL de la fuente"}]}. '
        "Solo las que figuren en el INFORME con URL. Nada de importes en campos propios.\n\n"
        f"INFORME:\n{recorta(informe.get('texto'), 12000)}\n\n"
        "FUENTES:\n" + "\n".join(urls)
    )
    salida = await grok.completar(
        config_grok,
        sistema,
        [{"role": "user", "content": "Extrae las oportunidades."}],
        json=True,
        max_tokens=MAX_TOKENS_LEADS,
        temperatura=TEMPERATURA,
        timeout=grok.TIMEOUT_COMPLETAR,
    )
    objeto = propuestas.extraer_json(salida) or {}
    items = objeto.get("items") if isinstance(objeto, dict) else []
    con_fuente = [
        item
        for item in items
        if isinstance(item, dict)
        and any(url in str(item.get("notas") or "") for url in urls)
    ]
    return propuestas.sanear_propuesta(
        "encargos",
        con_fuente,
        datos.get("expedientes") or [],
        None,
        momento.astimezone(TZ).date(),
    )


# ---------------------------------------------------------------------------
# Ciclo
# ---------------------------------------------------------------------------


def _resumen_departamento(rep: dict[str, Any]) -> str:
    tareas = rep["tareas"]
    hechas = [tarea for tarea in tareas if tarea.get("ok")]
    if hechas:
        partes: list[str] = []
        for tarea in hechas:
            if tarea["tipo"] == "investigacion":
                detalle = (
                    "sin fuentes verificables"
                    if tarea.get("sinFuentes")
                    else f"{len(tarea.get('fuentes') or [])} fuentes"
                )
            else:
                detalle = (tarea.get("hechos") or ["hecho"])[0]
            partes.append(f"{tarea['etiqueta']}: {detalle}")
        resumen = " · ".join(partes)
        if rep.get("propuestas"):
            resumen += f" · {rep['propuestas']} propuesta(s) a la bandeja"
        return resumen
    errores = [str(tarea.get("error")) for tarea in tareas if tarea.get("error")]
    if tareas:
        return "sin tareas completadas (" + ", ".join(errores) + ")"
    return "nada que hacer en este ciclo"


def _material_boletin(
    informe: dict[str, Any], material_aprendizaje: str
) -> str:
    bloques: list[str] = []
    for departamento in informe["departamentos"]:
        lineas: list[str] = []
        for tarea in departamento["tareas"]:
            if not tarea.get("ok"):
                continue
            lineas.append(f"- {tarea['etiqueta']}")
            for hecho in (tarea.get("hechos") or [])[:12]:
                lineas.append(f"  · {hecho}")
            if tarea.get("texto"):
                lineas.append(recorta(tarea["texto"], 1500))
            if tarea.get("fuentes"):
                lineas.append(
                    "  Fuentes: "
                    + " ".join(
                        fuente["url"] for fuente in tarea["fuentes"][:6]
                    )
                )
        if lineas:
            bloques.append(f"### {departamento['nombre']}\n" + "\n".join(lineas))
    return "\n\n".join(bloques) + material_aprendizaje


def _material_aprendizaje(db: Session, asiento_id: uuid.UUID, ajustes) -> str:
    resultado = servicio.metricas(db, asiento_id, ajustes)
    aprendizajes = [
        aprendizaje
        for aprendizaje in resultado["aprendizajes"]
        if aprendizaje["tipo"] in ("estrella", "ruido", "atasco")
    ]
    if not aprendizajes:
        return ""
    return (
        "\n\n### Lo que la dirección ha decidido hasta ahora\n"
        + "\n".join("- " + aprendizaje["texto"] for aprendizaje in aprendizajes)
        + "\n(menciónalo en una línea del boletín: son patrones de decisiones reales)"
    )


def _acotar_informe(informe: dict[str, Any]) -> None:
    for departamento in informe.get("departamentos") or []:
        for tarea in departamento.get("tareas") or []:
            if tarea.get("texto"):
                tarea["texto"] = str(tarea["texto"])[:MAX_TEXTO_TAREA]
            if tarea.get("hechos"):
                tarea["hechos"] = [
                    str(hecho)[:500] for hecho in tarea["hechos"][:20]
                ]
            if tarea.get("fuentes"):
                tarea["fuentes"] = tarea["fuentes"][:30]
    if informe.get("texto"):
        informe["texto"] = str(informe["texto"])[:MAX_TEXTO_BOLETIN]
    try:
        tamano = len(
            json.dumps(informe, ensure_ascii=False, default=str).encode("utf-8")
        )
    except (TypeError, ValueError):
        tamano = 0
    if tamano <= 900_000:
        return
    for departamento in informe.get("departamentos") or []:
        for tarea in departamento.get("tareas") or []:
            tarea.pop("texto", None)
            tarea["hechos"] = [str(hecho)[:300] for hecho in tarea.get("hechos") or []][:5]
            tarea["fuentes"] = tarea.get("fuentes")[:5]


def _contar_pendientes(db: Session, asiento_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(OrgBandeja)
            .where(
                OrgBandeja.asiento_id == asiento_id,
                OrgBandeja.estado == "pendiente",
            )
        )
        or 0
    )


def _guardar_ultimas(
    db: Session, asiento_id: uuid.UUID, ultimas: dict[str, str]
) -> None:
    if len(ultimas) > MAX_ULTIMAS:
        recortadas = sorted(ultimas.items(), key=lambda par: par[1])[-MAX_ULTIMAS:]
        ultimas = dict(recortadas)
    estado = bandeja_servicio.bloquear_estado(db, asiento_id)
    estado.ultimas = ultimas
    estado.actualizado_en = datetime.now(UTC)
    db.commit()


def _registrar_uso(
    db: Session,
    *,
    asiento_id: uuid.UUID,
    ciclo_id: uuid.UUID,
    motor: str | None,
    llamadas: int,
    propuestas: int,
    errores: int,
    duracion_ms: int,
    ok: bool,
    error: str | None = None,
) -> None:
    try:
        db.add(
            OrgUso(
                asiento_id=asiento_id,
                ciclo_id=ciclo_id,
                motor=motor,
                llamadas=llamadas,
                propuestas=propuestas,
                errores=errores,
                duracion_ms=max(0, duracion_ms),
                ok=ok,
                error=error,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("No se pudo registrar org_uso del ciclo %s", ciclo_id)


def _finalizar(
    db: Session,
    *,
    asiento_id: uuid.UUID,
    ciclo_id: uuid.UUID,
    informe: dict[str, Any],
    estado_final: str,
    motor_modelo: str | None,
    llamadas: int,
    propuestas: int,
    errores: int,
    duracion_ms: int,
    ok: bool,
    error: str | None = None,
    investigacion: bool = False,
) -> dict[str, Any]:
    fila = db.get(OrgCiclo, ciclo_id)
    momento = datetime.now(UTC)
    if fila is not None:
        fila.estado = estado_final
        fila.fin = momento
        fila.latido = momento
        fila.motor = motor_modelo
        fila.investigacion = investigacion
        fila.llamadas = llamadas
        fila.propuestas = propuestas
        fila.errores = errores
        fila.ok = ok
        fila.informe = informe
        db.commit()
    _registrar_uso(
        db,
        asiento_id=asiento_id,
        ciclo_id=ciclo_id,
        motor=motor_modelo,
        llamadas=llamadas,
        propuestas=propuestas,
        errores=errores,
        duracion_ms=duracion_ms,
        ok=ok,
        error=error,
    )
    try:
        podar_ciclos(db, asiento_id)
        podar_bandeja(db, asiento_id)
    except Exception:
        db.rollback()
        logger.exception("No se pudo aplicar la retención de la organización")
    return informe


def _fallar(
    db: Session,
    asiento_id: uuid.UUID,
    ciclo_id: uuid.UUID,
    codigo: str,
    inicio: float,
    informe: dict[str, Any] | None = None,
    llamadas: int = 0,
    propuestas: int = 0,
    errores: int = 0,
) -> None:
    fila = db.get(OrgCiclo, ciclo_id)
    if fila is not None and fila.estado != "en_curso":
        return
    momento = datetime.now(UTC)
    parcial = dict(informe or {})
    parcial.setdefault("id", str(ciclo_id))
    parcial.setdefault("inicio", momento.isoformat())
    parcial["error"] = codigo
    parcial["fin"] = momento.isoformat()
    _finalizar(
        db,
        asiento_id=asiento_id,
        ciclo_id=ciclo_id,
        informe=parcial,
        estado_final="error",
        motor_modelo=None,
        llamadas=llamadas,
        propuestas=propuestas,
        errores=max(1, errores),
        duracion_ms=int((time.monotonic() - inicio) * 1000),
        ok=False,
        error=codigo,
    )


async def ejecutar_ciclo(
    db: Session,
    asiento_id: uuid.UUID,
    ciclo_id: uuid.UUID,
    usuario: User,
    *,
    forzar: bool = False,
    solo_departamento: str | None = None,
    ahora: datetime | None = None,
    max_llamadas: int | None = None,
    max_expedientes: int | None = None,
) -> dict[str, Any]:
    inicio = time.monotonic()
    momento = _momento(ahora)
    limite_llamadas = _max_llamadas(max_llamadas)
    limite_expedientes = _max_expedientes(max_expedientes)
    config_grok = grok.configuracion()
    config_llm = chat.configuracion_llm()
    motor = "grok" if config_grok is not None else ("llm" if config_llm is not None else None)
    motor_modelo = (
        config_grok.modelo
        if config_grok is not None
        else config_llm.modelo
        if config_llm is not None
        else None
    )
    motor_label = (
        {"proveedor": "xai", "modelo": config_grok.modelo}
        if config_grok is not None
        else {"proveedor": config_llm.proveedor, "modelo": config_llm.modelo}
        if config_llm is not None
        else None
    )
    informe: dict[str, Any] = {
        "id": str(ciclo_id),
        "inicio": momento.isoformat(),
        "motor": motor_label,
        "investigacion": config_grok is not None,
        "departamentos": [],
    }
    contador = {"llamadas": 0, "propuestas": 0, "errores": 0}
    ajustes, ultimas, _historial = servicio.leer_estado(db, asiento_id)

    def puede_llamar() -> bool:
        return contador["llamadas"] < limite_llamadas

    def consumir_cuota() -> bool:
        return chat.consumir_cuota(usuario.id)

    datos = ia_ejecutar.cargar_datos(db, usuario, asiento_id)
    contexto = contexto_estudio(datos)

    try:
        for departamento in DEPARTAMENTOS:
            if solo_departamento and departamento["id"] != solo_departamento:
                continue
            rep: dict[str, Any] = {
                "id": departamento["id"],
                "nombre": departamento["nombre"],
                "icono": departamento["icono"],
                "tareas": [],
                "propuestas": 0,
            }
            for tarea in departamento["tareas"]:
                referencias = _referencias(
                    db, asiento_id, tarea, datos, limite_expedientes
                )
                for ref_id in referencias:
                    clave_tarea = clave(departamento["id"], tarea, ref_id)
                    cadencia = (
                        ajustes.get(clave_ajuste(tarea)) or tarea["cadencia"]
                    )
                    if not forzar and not toca(
                        cadencia, ultimas.get(clave_tarea), momento
                    ):
                        continue

                    proyecto = None
                    proyecto_datos = datos
                    if tarea.get("por") == "proyecto":
                        try:
                            proyecto = mesa.obtener(db, ref_id)
                            proyecto_datos = ia_ejecutar.cargar_datos(
                                db, usuario, asiento_id, proyecto
                            )
                        except ErrorApi as error:
                            fila = {
                                "clave": clave_tarea,
                                "tipo": tarea["tipo"],
                                "etiqueta": etiqueta_tarea(tarea),
                                "vista": tarea.get("vista"),
                                "skill": tarea.get("skill"),
                                "refId": ref_id,
                                "ok": False,
                                "error": error.codigo,
                                "omitida": True,
                            }
                            rep["tareas"].append(fila)
                            continue

                    fila = {
                        "clave": clave_tarea,
                        "tipo": tarea["tipo"],
                        "etiqueta": etiqueta_tarea(
                            tarea,
                            ref_id,
                            _etiqueta_ref(datos, tarea, ref_id, proyecto),
                        ),
                        "vista": tarea.get("vista"),
                        "skill": tarea.get("skill"),
                        "refId": ref_id,
                        "ok": False,
                    }
                    try:
                        if tarea["tipo"] == "skill":
                            if motor is not None:
                                if not puede_llamar():
                                    fila["aplazada"] = True
                                    fila["error"] = "PRESUPUESTO_AGOTADO"
                                    rep["tareas"].append(fila)
                                    continue
                                if not consumir_cuota():
                                    fila["aplazada"] = True
                                    fila["error"] = "CUOTA_LLM"
                                    rep["tareas"].append(fila)
                                    continue
                                contador["llamadas"] += 1
                            resultado = await _ejecutar_skill_ciclo(
                                db,
                                usuario,
                                asiento_id,
                                tarea,
                                ref_id,
                                proyecto_datos,
                                momento,
                                motor,
                                config_grok,
                                config_llm,
                            )
                            fila.update(
                                ok=True,
                                hechos=resultado["hechos"],
                                texto=resultado["texto"],
                                llm=resultado["llm"],
                                aviso=resultado.get("aviso"),
                            )
                            if resultado["propuesta"]:
                                anadidas = bandeja_servicio.encolar(
                                    db,
                                    asiento_id,
                                    departamento["id"],
                                    {
                                        "vista": tarea.get("vista"),
                                        "skill": tarea.get("skill"),
                                        "refId": ref_id,
                                        "ciclo": str(ciclo_id),
                                    },
                                    resultado["col"],
                                    resultado["propuesta"],
                                    ciclo_id=ciclo_id,
                                    ahora=momento,
                                )["añadidas"]
                                fila["propuestas"] = anadidas
                                rep["propuestas"] += anadidas
                                contador["propuestas"] += anadidas
                            ultimas[clave_tarea] = momento.isoformat()
                        else:
                            if config_grok is None:
                                fila["omitida"] = True
                                fila["error"] = "SIN_GROK"
                                rep["tareas"].append(fila)
                                continue
                            if not puede_llamar():
                                fila["aplazada"] = True
                                fila["error"] = "PRESUPUESTO_AGOTADO"
                                rep["tareas"].append(fila)
                                continue
                            if not consumir_cuota():
                                fila["aplazada"] = True
                                fila["error"] = "CUOTA_LLM"
                                rep["tareas"].append(fila)
                                continue
                            contador["llamadas"] += 1
                            investigacion = await _investigar(
                                config_grok, tarea["id"], contexto, momento
                            )
                            fila.update(
                                ok=True,
                                texto=investigacion["texto"],
                                fuentes=investigacion["fuentes"],
                                sinFuentes=investigacion["sinFuentes"],
                            )
                            definicion = INVESTIGACIONES[tarea["id"]]
                            if (
                                definicion.get("extraer_leads")
                                and not investigacion["sinFuentes"]
                                and puede_llamar()
                            ):
                                if consumir_cuota():
                                    contador["llamadas"] += 1
                                    leads = await _extraer_leads(
                                        config_grok,
                                        investigacion,
                                        datos,
                                        momento,
                                    )
                                    if leads:
                                        anadidas = bandeja_servicio.encolar(
                                            db,
                                            asiento_id,
                                            departamento["id"],
                                            {
                                                "investigacion": tarea["id"],
                                                "ciclo": str(ciclo_id),
                                            },
                                            "encargos",
                                            leads,
                                            ciclo_id=ciclo_id,
                                            ahora=momento,
                                        )["añadidas"]
                                        fila["propuestas"] = anadidas
                                        rep["propuestas"] += anadidas
                                        contador["propuestas"] += anadidas
                            ultimas[clave_tarea] = momento.isoformat()
                    except ErrorApi as error:
                        contador["errores"] += 1
                        fila["error"] = error.codigo
                        logger.info(
                            "[%s] %s: %s",
                            departamento["id"],
                            clave_tarea,
                            error.codigo,
                        )
                    except Exception:
                        contador["errores"] += 1
                        fila["error"] = "ERROR_INTERNO"
                        logger.exception(
                            "[%s] %s: error interno",
                            departamento["id"],
                            clave_tarea,
                        )
                    rep["tareas"].append(fila)

            rep["resumen"] = _resumen_departamento(rep)
            informe["departamentos"].append(rep)
            _guardar_ultimas(db, asiento_id, ultimas)
            _marcar_latido(db, ciclo_id)
            if _PARAR.is_set():
                break

        _guardar_ultimas(db, asiento_id, ultimas)
        pendientes = _contar_pendientes(db, asiento_id)
        material_aprendizaje = _material_aprendizaje(db, asiento_id, ajustes)
        material = _material_boletin(informe, material_aprendizaje)
        base = [
            f"{departamento['icono']} {departamento['nombre']}: "
            f"{departamento['resumen']}"
            for departamento in informe["departamentos"]
            if departamento["tareas"]
        ]
        informe["texto"] = None
        if motor is not None and base and puede_llamar() and consumir_cuota():
            contador["llamadas"] += 1
            sistema = (
                f"{DOCTRINA}\n{PROMPT_BOLETIN}\n\n"
                f"Fecha: {hoy_local(momento)}. Bandeja: {pendientes} propuestas "
                "pendientes de aprobar."
            )
            try:
                if motor == "grok":
                    informe["texto"] = await grok.completar(
                        config_grok,
                        sistema,
                        [
                            {
                                "role": "user",
                                "content": "MATERIAL DEL CICLO:\n"
                                + recorta(material, MAX_MATERIAL),
                            }
                        ],
                        max_tokens=MAX_TOKENS_BOLETIN,
                        temperatura=TEMPERATURA,
                        timeout=grok.TIMEOUT_COMPLETAR,
                    )
                else:
                    informe["texto"] = await chat.completar(
                        config_llm,
                        sistema,
                        [
                            {
                                "role": "user",
                                "content": "MATERIAL DEL CICLO:\n"
                                + recorta(material, MAX_MATERIAL),
                            }
                        ],
                        max_tokens=MAX_TOKENS_BOLETIN,
                        temperatura=TEMPERATURA,
                        timeout=config_llm.timeout,
                    )
            except Exception:
                contador["errores"] += 1
                logger.info("[secretaria] boletín: error del proveedor")
        if not informe["texto"]:
            informe["texto"] = (
                "- " + "\n- ".join(base) + f"\n- Bandeja: {pendientes} propuestas pendientes de aprobar."
                if base
                else "Sin actividad en este ciclo."
            )
        informe["fin"] = datetime.now(UTC).isoformat()
        informe["llamadas"] = contador["llamadas"]
        informe["propuestas"] = contador["propuestas"]
        informe["errores"] = contador["errores"]
        informe["bandejaPendiente"] = pendientes
        _acotar_informe(informe)
        estado_final = "interrumpido" if _PARAR.is_set() else "ok"
        return _finalizar(
            db,
            asiento_id=asiento_id,
            ciclo_id=ciclo_id,
            informe=informe,
            estado_final=estado_final,
            motor_modelo=motor_modelo,
            llamadas=contador["llamadas"],
            propuestas=contador["propuestas"],
            errores=contador["errores"],
            duracion_ms=int((time.monotonic() - inicio) * 1000),
            ok=estado_final == "ok" and contador["errores"] == 0,
            error="INTERRUMPIDO" if estado_final == "interrumpido" else None,
            investigacion=config_grok is not None,
        )
    except Exception:
        _fallar(
            db,
            asiento_id,
            ciclo_id,
            "ERROR_INTERNO",
            inicio,
            informe=informe,
            llamadas=contador["llamadas"],
            propuestas=contador["propuestas"],
            errores=contador["errores"],
        )
        raise


def ejecutar_ciclo_sincrono(
    db: Session,
    asiento_id: uuid.UUID,
    usuario: User,
    *,
    forzar: bool = False,
    solo_departamento: str | None = None,
    ahora: datetime | None = None,
    max_llamadas: int | None = None,
    max_expedientes: int | None = None,
) -> dict[str, Any]:
    """Ciclo completo en el hilo actual (tests, CLI y trabajos programados)."""
    momento = _momento(ahora)
    ciclo_id = preparar_ciclo(
        db,
        asiento_id,
        usuario,
        forzar=forzar,
        departamento=solo_departamento,
        ahora=momento,
    )
    return asyncio.run(
        ejecutar_ciclo(
            db,
            asiento_id,
            ciclo_id,
            usuario,
            forzar=forzar,
            solo_departamento=solo_departamento,
            ahora=momento,
            max_llamadas=max_llamadas,
            max_expedientes=max_expedientes,
        )
    )


# ---------------------------------------------------------------------------
# Lanzamiento en segundo plano (API) y parada ordenada
# ---------------------------------------------------------------------------


def lanzar_en_hilo(
    asiento_id: uuid.UUID,
    usuario_id: uuid.UUID,
    ciclo_id: uuid.UUID,
    *,
    forzar: bool = False,
    solo_departamento: str | None = None,
    max_llamadas: int | None = None,
    max_expedientes: int | None = None,
) -> None:
    """Ejecuta el ciclo en un hilo daemon con su propia sesión y bucle."""

    def trabajo() -> None:
        from app.database.base import SessionLocal
        from app.database.rls import apply_tenant_context

        db = SessionLocal()
        inicio = time.monotonic()
        try:
            apply_tenant_context(db, asiento_id)
            usuario = db.get(User, usuario_id)
            if usuario is None:
                raise RuntimeError("USUARIO_NO_EXISTE")
            asyncio.run(
                ejecutar_ciclo(
                    db,
                    asiento_id,
                    ciclo_id,
                    usuario,
                    forzar=forzar,
                    solo_departamento=solo_departamento,
                    max_llamadas=max_llamadas,
                    max_expedientes=max_expedientes,
                )
            )
        except Exception:
            logger.exception("ciclo de organización %s falló", ciclo_id)
            try:
                _fallar(db, asiento_id, ciclo_id, "ERROR_INTERNO", inicio)
            except Exception:
                logger.exception("no se pudo marcar el ciclo %s como error", ciclo_id)
        finally:
            db.close()

    hilo = threading.Thread(
        target=trabajo, name=f"organizacion-{asiento_id}", daemon=True
    )
    with _HILOS_LOCK:
        _HILOS[:] = [existente for existente in _HILOS if existente.is_alive()]
        _HILOS.append(hilo)
    hilo.start()


def detener_todos(timeout: float = 5.0) -> None:
    """Para los hilos lanzados (tests y apagado ordenado)."""
    _PARAR.set()
    with _HILOS_LOCK:
        hilos = list(_HILOS)
    for hilo in hilos:
        hilo.join(timeout=timeout)
    with _HILOS_LOCK:
        _HILOS.clear()
    _PARAR.clear()
