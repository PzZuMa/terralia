"""Importación de la organización virtual del asiento (EX-23).

Fuentes del sistema anterior:

* ``organizacion/<asiento>/estado.json`` → ``org_estado`` (ajustes de
  cadencia y últimas ejecuciones; el legacy no guardaba historial, se deja
  ``[]``);
* ``organizacion/<asiento>/ciclos/*.json`` → ``org_ciclos`` (informe
  completo en JSONB, estado ``ok`` o ``interrumpido``);
* ``organizacion/<asiento>/boletin.json`` → la misma fila del ciclo si su id
  coincide; si no hay fichero de ciclo, se crea una fila con el boletín;
* ``organizacion/<asiento>/bandeja.json`` → ``org_bandeja`` (propuestas con
  su origen, estado y decisión).

``estado.enCurso`` se importa como un ciclo ``interrumpido`` (el backup pudo
pillar un ciclo a medias y un ``en_curso`` bloquearía los ciclos nuevos).
``estado.ultimoCiclo`` solo se materializa si no existe ya la fila del ciclo.

Idempotencia: ids legacy UUID o ``uuid5`` estable; el segundo pase no
duplica. Las propuestas pendientes respetan el índice único parcial por
``(asiento_id, clave_dedupe)``: un duplicado se cuenta y se salta.
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from legacy_ex23_comun import (  # noqa: E402
    Invalido,
    checksum,
    entero,
    fecha_hora,
    id_legacy,
    json_canonico,
    leer_json,
    obligatorio,
    stats,
    texto,
    uuid_estable,
    uuid_o_none,
)
from sqlalchemy import select  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from app.database.base import SessionLocal  # noqa: E402
from app.database.rls import apply_tenant_context  # noqa: E402
from app.models.asiento import Asiento, utcnow  # noqa: E402
from app.models.organizacion_ex20 import (  # noqa: E402
    COLECCIONES_PROPUESTA,
    ESTADOS_PROPUESTA,
    OrgBandeja,
    OrgCiclo,
    OrgEstado,
)
from app.services.organizacion.bandeja import clave_item  # noqa: E402

MAX_INFORME = 1048576
MAX_AJUSTES = 8192
MAX_ULTIMAS = 131072
MAX_ITEM = 65536
MAX_ORIGEN = 16384
MAX_DEPARTAMENTO = 80


def _motor(valor: Any) -> str | None:
    if isinstance(valor, dict):
        proveedor = texto(valor.get("proveedor"), 80)
        modelo = texto(valor.get("modelo"), 120)
        if proveedor and modelo:
            return f"{proveedor}:{modelo}"[:200]
        return (modelo or proveedor or None)
    if isinstance(valor, str) and valor.strip():
        return valor.strip()[:200]
    return None


def _documento_pequeno(valor: Any, maximo: int, nombre: str) -> Any:
    try:
        serializado = json.dumps(
            valor, ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise Invalido(f"{nombre} no serializable") from exc
    if len(serializado) > maximo:
        raise Invalido(f"{nombre} supera {maximo} bytes")
    return valor


def _limpiar_origen(valor: Any) -> dict[str, Any]:
    if not isinstance(valor, dict):
        return {}
    limpio: dict[str, Any] = {}
    for clave, item in list(valor.items())[:8]:
        nombre = str(clave)[:40]
        if isinstance(item, (str, int, float, bool)):
            limpio[nombre] = item if isinstance(item, (int, float, bool)) else str(item)[:200]
    _documento_pequeno(limpio, MAX_ORIGEN, "origen")
    return limpio


def _mapear_ciclo(
    raw: dict[str, Any],
    asiento_id: uuid.UUID,
    codigo: str,
    identificador: str,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise Invalido("el ciclo no es un objeto")
    informe = _documento_pequeno(raw, MAX_INFORME, "informe")
    inicio = fecha_hora(raw.get("inicio")) or utcnow()
    fin = fecha_hora(raw.get("fin"))
    estado = "ok" if fin is not None else "interrumpido"
    llamadas = entero(raw.get("llamadas"), 0) or 0
    propuestas = entero(raw.get("propuestas"), 0) or 0
    errores = entero(raw.get("errores"), 0) or 0
    if min(llamadas, propuestas, errores) < 0:
        raise Invalido("contadores negativos")
    return {
        "id": uuid_estable(codigo, "ciclo", identificador),
        "asiento_id": asiento_id,
        "estado": estado,
        "inicio": inicio,
        "fin": fin,
        "latido": fin or inicio,
        "motor": _motor(raw.get("motor")),
        "investigacion": bool(raw.get("investigacion")),
        "llamadas": llamadas,
        "propuestas": propuestas,
        "errores": errores,
        "ok": estado == "ok" and errores == 0,
        "informe": informe,
        "creado_en": inicio,
    }


def _mapear_estado(raw: dict[str, Any], asiento_id: uuid.UUID) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise Invalido("estado.json debe contener un objeto")
    ajustes = raw.get("ajustes") or {}
    ultimas = raw.get("ultimas") or {}
    if not isinstance(ajustes, dict) or not isinstance(ultimas, dict):
        raise Invalido("ajustes/ultimas deben ser objetos")
    _documento_pequeno(ajustes, MAX_AJUSTES, "ajustes")
    _documento_pequeno(ultimas, MAX_ULTIMAS, "ultimas")
    return {
        "asiento_id": asiento_id,
        "ajustes": {str(clave)[:80]: str(valor)[:40] for clave, valor in ajustes.items()},
        "ultimas": {
            str(clave)[:200]: str(valor)[:40]
            for clave, valor in ultimas.items()
            if isinstance(valor, str)
        },
        # El legacy no tenía historial de cadencia: solo ajustes y últimas.
        "historial_cadencia": [],
    }


def _mapear_bandeja(
    raw: dict[str, Any],
    asiento_id: uuid.UUID,
    codigo: str,
    indice: int,
    ciclos: set[uuid.UUID],
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise Invalido("la propuesta no es un objeto")
    departamento = obligatorio(raw.get("departamento"), MAX_DEPARTAMENTO)
    col = raw.get("col")
    if col not in COLECCIONES_PROPUESTA:
        raise Invalido("colección de propuesta inválida")
    estado = raw.get("estado", "pendiente")
    if estado not in ESTADOS_PROPUESTA:
        raise Invalido("estado de propuesta inválido")
    item = raw.get("item")
    if not isinstance(item, dict):
        raise Invalido("item no es un objeto")
    _documento_pequeno(item, MAX_ITEM, "item")
    origen = _limpiar_origen(raw.get("origen"))

    ciclo_id = None
    referencia_ciclo = origen.get("ciclo")
    if isinstance(referencia_ciclo, str) and referencia_ciclo:
        candidato = uuid_estable(codigo, "ciclo", referencia_ciclo)
        if candidato in ciclos:
            ciclo_id = candidato

    return {
        "id": id_legacy(
            raw.get("id"), codigo, "bandeja", indice=indice
        ),
        "asiento_id": asiento_id,
        "ciclo_id": ciclo_id,
        "departamento": departamento,
        "origen": origen,
        "col": col,
        "item": item,
        "clave_dedupe": clave_item(col, item),
        "estado": estado,
        "registro_id": uuid_o_none(raw.get("registroId")),
        "decidido_en": fecha_hora(raw.get("decididoEn")),
        "decidido_por": texto(raw.get("decididoPor"), 200),
        "creado_en": fecha_hora(raw.get("creadoEn")) or utcnow(),
    }


def _upsert_ciclo(db, registro: dict[str, Any], aplicar: bool) -> str:
    existente = db.get(OrgCiclo, registro["id"])
    if existente is None:
        if aplicar:
            db.add(OrgCiclo(**registro))
            db.flush()
            return "insertados"
        return "pendiente"
    if not aplicar:
        return "pendiente"
    cambios = {
        clave: valor
        for clave, valor in registro.items()
        if clave not in ("id", "asiento_id", "creado_en")
        and getattr(existente, clave) != valor
    }
    if not cambios:
        return "sin_cambios"
    for clave, valor in cambios.items():
        setattr(existente, clave, valor)
    db.flush()
    return "actualizados"


def _upsert_bandeja(db, registro: dict[str, Any], aplicar: bool) -> str:
    existente = db.get(OrgBandeja, registro["id"])
    if existente is None:
        if not aplicar:
            return "pendiente"
        if registro["estado"] == "pendiente":
            choque = db.scalar(
                select(OrgBandeja.id).where(
                    OrgBandeja.asiento_id == registro["asiento_id"],
                    OrgBandeja.clave_dedupe == registro["clave_dedupe"],
                    OrgBandeja.estado == "pendiente",
                )
            )
            if choque is not None:
                return "duplicados"
        punto = db.begin_nested()
        try:
            db.add(OrgBandeja(**registro))
            punto.commit()
        except IntegrityError:
            punto.rollback()
            return "duplicados"
        return "insertados"

    if not aplicar:
        return "pendiente"
    if registro["estado"] == "pendiente":
        choque = db.scalar(
            select(OrgBandeja.id).where(
                OrgBandeja.asiento_id == registro["asiento_id"],
                OrgBandeja.clave_dedupe == registro["clave_dedupe"],
                OrgBandeja.estado == "pendiente",
                OrgBandeja.id != registro["id"],
            )
        )
        if choque is not None:
            return "duplicados"
    cambios = {
        clave: valor
        for clave, valor in registro.items()
        if clave not in ("id", "asiento_id", "creado_en")
        and getattr(existente, clave) != valor
    }
    if not cambios:
        return "sin_cambios"
    for clave, valor in cambios.items():
        setattr(existente, clave, valor)
    db.flush()
    return "actualizados"


def importar_organizacion(
    origen: str | Path, asiento_codigo: str, aplicar: bool = False
) -> dict[str, Any]:
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")

    base = origen / "organizacion" / asiento_codigo
    stats_estado = stats()
    stats_ciclos = stats()
    stats_boletin = stats()
    stats_bandeja = stats(("duplicados",))
    ids_ciclos: list[str] = []
    ids_bandeja: list[str] = []

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == asiento_codigo))
        if asiento is None:
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")

        if aplicar:
            apply_tenant_context(db, asiento.id)

        crudo_estado = leer_json(base / "estado.json")
        estado_mapeado = None
        if crudo_estado is None:
            pass
        elif crudo_estado == "INVALIDO":
            stats_estado["leidos"] = 1
            stats_estado["invalidos"] = 1
        else:
            stats_estado["leidos"] = 1
            try:
                estado_mapeado = _mapear_estado(crudo_estado, asiento.id)
            except Invalido:
                stats_estado["invalidos"] = 1

        ciclos: list[dict[str, Any]] = []
        directorio_ciclos = base / "ciclos"
        if directorio_ciclos.is_dir():
            for ruta in sorted(directorio_ciclos.glob("*.json")):
                stats_ciclos["leidos"] += 1
                crudo = leer_json(ruta)
                if not isinstance(crudo, dict):
                    stats_ciclos["invalidos"] += 1
                    continue
                identificador = str(crudo.get("id") or ruta.stem)
                try:
                    ciclos.append(
                        _mapear_ciclo(crudo, asiento.id, asiento_codigo, identificador)
                    )
                except Invalido:
                    stats_ciclos["invalidos"] += 1

        boletin_mapeado = None
        crudo_boletin = leer_json(base / "boletin.json")
        if crudo_boletin is None:
            pass
        elif crudo_boletin == "INVALIDO" or not isinstance(crudo_boletin, dict):
            stats_boletin["leidos"] = 1
            stats_boletin["invalidos"] = 1
        else:
            stats_boletin["leidos"] = 1
            identificador = str(crudo_boletin.get("id") or "boletin")
            try:
                boletin_mapeado = _mapear_ciclo(
                    crudo_boletin, asiento.id, asiento_codigo, identificador
                )
            except Invalido:
                stats_boletin["invalidos"] = 1

        # Los ciclos del fichero mandan; el boletín solo rellena si falta.
        ciclos_por_id = {registro["id"]: registro for registro in ciclos}
        if boletin_mapeado is not None and boletin_mapeado["id"] not in ciclos_por_id:
            ciclos.append(boletin_mapeado)
            ciclos_por_id[boletin_mapeado["id"]] = boletin_mapeado

        # Punteros del estado: un en_curso se convierte en interrumpido.
        if isinstance(crudo_estado, dict):
            for clave, estado_ciclo in (
                ("enCurso", "interrumpido"),
                ("ultimoCiclo", "ok"),
            ):
                puntero = crudo_estado.get(clave)
                if not isinstance(puntero, dict) or not puntero.get("id"):
                    continue
                identificador = str(puntero["id"])
                ciclo_id = uuid_estable(asiento_codigo, "ciclo", identificador)
                if ciclo_id in ciclos_por_id:
                    continue
                try:
                    registro = _mapear_ciclo(
                        {
                            **puntero,
                            "id": identificador,
                            "fin": puntero.get("fin") if clave == "ultimoCiclo" else None,
                            "estado": estado_ciclo,
                        },
                        asiento.id,
                        asiento_codigo,
                        identificador,
                    )
                    registro["estado"] = estado_ciclo
                    if estado_ciclo == "interrumpido":
                        registro["fin"] = None
                        registro["latido"] = registro["inicio"]
                    ciclos.append(registro)
                    ciclos_por_id[ciclo_id] = registro
                except Invalido:
                    continue

        for registro in ciclos:
            resultado = _upsert_ciclo(db, registro, aplicar)
            if resultado != "pendiente":
                stats_ciclos[resultado] += 1
            ids_ciclos.append(str(registro["id"]))

        if estado_mapeado is not None:
            existente = db.get(OrgEstado, asiento.id)
            if existente is None:
                if aplicar:
                    db.add(OrgEstado(**estado_mapeado))
                    db.flush()
                    stats_estado["insertados"] = 1
            else:
                cambios = {
                    clave: valor
                    for clave, valor in estado_mapeado.items()
                    if clave != "asiento_id" and getattr(existente, clave) != valor
                }
                if aplicar:
                    if cambios:
                        for clave, valor in cambios.items():
                            setattr(existente, clave, valor)
                        existente.actualizado_en = utcnow()
                        db.flush()
                        stats_estado["actualizados"] = 1
                    else:
                        stats_estado["sin_cambios"] = 1

        bandeja: list[dict[str, Any]] = []
        crudo_bandeja = leer_json(base / "bandeja.json")
        if crudo_bandeja is None:
            crudos_bandeja: list[Any] = []
        elif crudo_bandeja == "INVALIDO":
            raise ValueError("bandeja.json no es JSON válido")
        elif not isinstance(crudo_bandeja, list):
            raise ValueError("bandeja.json debe contener una lista")
        else:
            crudos_bandeja = crudo_bandeja
        for indice, raw in enumerate(crudos_bandeja):
            stats_bandeja["leidos"] += 1
            try:
                bandeja.append(
                    _mapear_bandeja(
                        raw,
                        asiento.id,
                        asiento_codigo,
                        indice,
                        set(ciclos_por_id),
                    )
                )
            except Invalido:
                stats_bandeja["invalidos"] += 1

        for registro in bandeja:
            resultado = _upsert_bandeja(db, registro, aplicar)
            if resultado != "pendiente":
                stats_bandeja[resultado] += 1
            ids_bandeja.append(str(registro["id"]))

        if aplicar:
            db.commit()

    colecciones = {
        "org_estado": stats_estado,
        "org_ciclos": stats_ciclos,
        "org_boletin": stats_boletin,
        "org_bandeja": stats_bandeja,
    }
    totales = {
        clave: sum(datos[clave] for datos in colecciones.values())
        for clave in ("leidos", "insertados", "actualizados", "sin_cambios", "invalidos")
    }
    totales["duplicados"] = stats_bandeja["duplicados"]
    return {
        "aplicar": aplicar,
        "asiento": asiento_codigo,
        "colecciones": colecciones,
        "totales": totales,
        "checksum": checksum(
            {
                "asiento": asiento_codigo,
                "recuentos": {
                    nombre: {"leidos": datos["leidos"]}
                    for nombre, datos in colecciones.items()
                },
                "ciclos": sorted(ids_ciclos),
                "bandeja": sorted(ids_bandeja),
                "estado": json_canonico(estado_mapeado) if estado_mapeado else None,
            }
        ),
    }
