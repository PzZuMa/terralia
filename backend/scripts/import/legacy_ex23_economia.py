"""Importación de economía del asiento: plan, honorarios y política (EX-23).

Fuentes del sistema anterior:

* ``oficina/<asiento>/economia.json`` → ``economia.documento`` (JSONB);
* ``oficina/<asiento>/honorarios.json`` → ``honorarios`` (propuestas);
* ``politica-precio/<asiento>/politica-precio.json`` →
  ``politica_precio.documento``.

``panel_precio`` **no se importa**: en el legacy no se persistía, se calculaba
en cada ``GET /api/panel-precio``. No hay fuente que volcar y no se inventa
una foto histórica.

Idempotencia: ``economia`` y ``politica_precio`` tienen PK por asiento; las
propuestas conservan el id legacy (o ``uuid5`` estable si no era UUID). El
segundo pase no inserta ni reescribe filas sin cambios. Las filas inválidas se
cuentan y se saltan.
"""

from __future__ import annotations

import sys
import uuid
from decimal import Decimal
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
    decimal,
    fecha_hora,
    id_legacy,
    leer_json,
    obligatorio,
    stats,
    texto,
)
from sqlalchemy import select  # noqa: E402

from app.database.base import SessionLocal  # noqa: E402
from app.database.rls import apply_tenant_context  # noqa: E402
from app.models.asiento import Asiento, utcnow  # noqa: E402
from app.models.economia_ex13 import (  # noqa: E402
    Economia,
    PoliticaPrecio,
    PropuestaHonorarios,
)

ESTADOS = ("borrador", "presentada", "aceptada", "rechazada")
MAX_TITULO = 300
CAMPOS_DECIMAL = (
    ("horas", "horas"),
    ("costeDirecto", "coste_directo"),
    ("honorarios", "honorarios"),
    ("costeEstructural", "coste_estructural"),
    ("beneficioBruto", "beneficio_bruto"),
    ("sueloNegociacion", "suelo_negociacion"),
)


def _mapear_honorario(
    raw: dict[str, Any], asiento_id: uuid.UUID, codigo: str, indice: int
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise Invalido("la propuesta no es un objeto")
    titulo = obligatorio(raw.get("titulo"), MAX_TITULO)
    estado = raw.get("estado", "borrador")
    if estado not in ESTADOS:
        raise Invalido("estado de propuesta inválido")

    valores: dict[str, Any] = {
        "id": id_legacy(
            raw.get("id"), codigo, "honorarios", indice=indice
        ),
        "asiento_id": asiento_id,
        "titulo": titulo,
        "estado": estado,
    }
    for clave_json, clave_bd in CAMPOS_DECIMAL:
        valor = decimal(raw.get(clave_json, raw.get(clave_bd)))
        if clave_bd == "horas" and valor is not None and valor < 0:
            raise Invalido("horas negativas")
        valores[clave_bd] = valor if valor is not None else Decimal("0")

    creado = fecha_hora(raw.get("creadoEn"))
    actualizado = fecha_hora(raw.get("actualizadoEn"))
    if creado is not None:
        valores["creado_en"] = creado
    if actualizado is not None:
        valores["actualizado_en"] = actualizado
    return valores


def _volcar_honorarios(
    db,
    registros: list[dict[str, Any]],
    asiento_id: uuid.UUID,
    aplicar: bool,
) -> dict[str, int]:
    resultado = {"insertados": 0, "actualizados": 0, "sin_cambios": 0}
    for registro in registros:
        existente = db.scalar(
            select(PropuestaHonorarios).where(
                PropuestaHonorarios.id == registro["id"],
                PropuestaHonorarios.asiento_id == asiento_id,
            )
        )
        if existente is None:
            if aplicar:
                db.add(PropuestaHonorarios(**registro))
                db.flush()
                resultado["insertados"] += 1
            continue
        if not aplicar:
            continue
        cambios = {
            clave: valor
            for clave, valor in registro.items()
            if clave not in ("id", "asiento_id")
            and getattr(existente, clave) != valor
        }
        if cambios:
            for clave, valor in cambios.items():
                setattr(existente, clave, valor)
            existente.actualizado_en = utcnow()
            db.flush()
            resultado["actualizados"] += 1
        else:
            resultado["sin_cambios"] += 1
    return resultado


def _upsert_documento(
    db,
    modelo,
    asiento_id: uuid.UUID,
    documento: dict[str, Any],
    aplicar: bool,
    *,
    aprobada_por: str | None = None,
) -> dict[str, int]:
    existente = db.get(modelo, asiento_id)
    if existente is None:
        if aplicar:
            valores = {"asiento_id": asiento_id, "documento": documento}
            if aprobada_por is not None:
                valores["aprobada_por"] = aprobada_por
            db.add(modelo(**valores))
            db.flush()
            return {"insertados": 1, "actualizados": 0, "sin_cambios": 0}
        return {"insertados": 0, "actualizados": 0, "sin_cambios": 0}
    if not aplicar:
        return {"insertados": 0, "actualizados": 0, "sin_cambios": 0}
    cambios = {}
    if existente.documento != documento:
        cambios["documento"] = documento
    if aprobada_por is not None and existente.aprobada_por != aprobada_por:
        cambios["aprobada_por"] = aprobada_por
    if not cambios:
        return {"insertados": 0, "actualizados": 0, "sin_cambios": 1}
    for clave, valor in cambios.items():
        setattr(existente, clave, valor)
    if hasattr(existente, "actualizado_en"):
        existente.actualizado_en = utcnow()
    db.flush()
    return {"insertados": 0, "actualizados": 1, "sin_cambios": 0}


def _leer_lista(ruta: Path, nombre: str) -> list[Any]:
    crudo = leer_json(ruta)
    if crudo is None:
        return []
    if crudo == "INVALIDO":
        raise ValueError(f"{nombre} no es JSON válido")
    if not isinstance(crudo, list):
        raise ValueError(f"{nombre} debe contener una lista")
    return [fila for fila in crudo if isinstance(fila, dict)]


def importar_economia(
    origen: str | Path, asiento_codigo: str, aplicar: bool = False
) -> dict[str, Any]:
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")

    base = origen / "oficina" / asiento_codigo
    ruta_economia = base / "economia.json"
    ruta_honorarios = base / "honorarios.json"
    ruta_politica = origen / "politica-precio" / asiento_codigo / "politica-precio.json"

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == asiento_codigo))
        if asiento is None:
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")

        stats_economia = stats()
        stats_honorarios = stats()
        stats_politica = stats()
        ids_honorarios: list[str] = []

        crudo_economia = leer_json(ruta_economia)
        documento_economia = None
        if crudo_economia is None:
            pass
        elif crudo_economia == "INVALIDO" or not isinstance(crudo_economia, dict):
            stats_economia["leidos"] = 1
            stats_economia["invalidos"] = 1
        else:
            stats_economia["leidos"] = 1
            documento_economia = crudo_economia

        crudos_honorarios = _leer_lista(ruta_honorarios, "honorarios.json")
        honorarios: list[dict[str, Any]] = []
        for indice, raw in enumerate(crudos_honorarios):
            try:
                honorarios.append(
                    _mapear_honorario(raw, asiento.id, asiento_codigo, indice)
                )
            except Invalido:
                pass

        crudo_politica = leer_json(ruta_politica)
        documento_politica = None
        aprobada_por = None
        if crudo_politica is None:
            pass
        elif crudo_politica == "INVALIDO" or not isinstance(crudo_politica, dict):
            stats_politica["leidos"] = 1
            stats_politica["invalidos"] = 1
        else:
            stats_politica["leidos"] = 1
            documento_politica = crudo_politica
            aprobada_por = texto(crudo_politica.get("aprobadaPor"), 200) or ""

        if aplicar:
            apply_tenant_context(db, asiento.id)

        if documento_economia is not None:
            volcado = _upsert_documento(
                db,
                Economia,
                asiento.id,
                documento_economia,
                aplicar,
            )
            stats_economia.update(volcado)
            stats_economia["invalidos"] = 0

        volcado_honorarios = _volcar_honorarios(
            db, honorarios, asiento.id, aplicar
        )
        stats_honorarios.update(volcado_honorarios)
        stats_honorarios["leidos"] = len(crudos_honorarios)
        stats_honorarios["invalidos"] = len(crudos_honorarios) - len(honorarios)
        ids_honorarios = [str(registro["id"]) for registro in honorarios]

        if documento_politica is not None:
            volcado_politica = _upsert_documento(
                db,
                PoliticaPrecio,
                asiento.id,
                documento_politica,
                aplicar,
                aprobada_por=aprobada_por or "",
            )
            stats_politica.update(volcado_politica)

        if aplicar:
            db.commit()

    colecciones = {
        "economia": stats_economia,
        "honorarios": stats_honorarios,
        "politica_precio": stats_politica,
    }
    totales = {
        clave: sum(datos[clave] for datos in colecciones.values())
        for clave in ("leidos", "insertados", "actualizados", "sin_cambios", "invalidos")
    }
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
                "honorarios": sorted(ids_honorarios),
                "economia": documento_economia is not None,
                "politica": documento_politica is not None,
            }
        ),
    }
