"""Importación idempotente de órdenes, certificaciones, actas y licencias.

Uso (desde ``backend/``; dry-run por defecto):

    python scripts/import/legacy_ex05.py \
        --origen ../datos/oficina/ESTU-1 --asiento ESTU-1
    python scripts/import/legacy_ex05.py --origen ... --asiento ... --apply

El directorio de origen contiene ``ordenes.json``, ``certificaciones.json``,
``actas.json`` y ``licencias.json`` con la forma del sistema anterior, más el
documento opcional ``acta-evaluacion.json`` (consultas + pronunciamiento). Las
referencias ``expedienteId`` se validan contra los expedientes ya importados en
el asiento (EX-04 debe ejecutarse antes); una referencia desconocida descarta
la fila y se informa como inválida.

Idempotencia: la PK es el id del legacy; si falta o no es UUID se deriva un
UUID5 estable de ``(asiento, colección, id)``. Un segundo pase no duplica ni
reescribe filas sin cambios. Los recuentos y el checksum permiten comparar el
dry-run con la aplicación real; en dry-run los contadores de escritura quedan a
cero. La importación de los datos reales del estudio es EX-23.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.database.base import SessionLocal  # noqa: E402
from app.database.rls import apply_tenant_context  # noqa: E402
from app.models.asiento import Asiento, utcnow  # noqa: E402
from app.models.oficina import Expediente  # noqa: E402
from app.models.oficina_ex05 import (  # noqa: E402
    Acta,
    ActaEvaluacion,
    ActaEvaluacionPronunciamiento,
    Certificacion,
    Licencia,
    Orden,
)

COLECCIONES = ("ordenes", "certificaciones", "actas", "licencias")
DECISIONES = ("GO", "GO CON AJUSTES", "NO-GO")
MAX_PREGUNTA = 2000
MAX_RESPUESTA = 5000
MAX_FUENTES = 10


class _Invalido(Exception):
    """Fila descartada: se cuenta y se informa, no tumba la importación."""


# ---------------------------------------------------------------------------
# Conversión de valores
# ---------------------------------------------------------------------------


def _texto(valor, maximo: int | None = None) -> str | None:
    if valor is None:
        return None
    texto = str(valor)
    if maximo is not None and len(texto) > maximo:
        raise _Invalido(f"texto de {len(texto)} caracteres; máximo {maximo}")
    return texto


def _obligatorio(valor, maximo: int | None = None) -> str:
    texto = _texto(valor, maximo)
    if texto is None or not texto.strip():
        raise _Invalido("campo obligatorio vacío")
    return texto.strip()


def _id_legacy(valor, codigo: str, coleccion: str) -> uuid.UUID:
    if valor in (None, ""):
        raise _Invalido("falta el id")
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        return uuid.uuid5(uuid.NAMESPACE_URL, f"terralia:{codigo}:{coleccion}:{valor}")


def _uuid_estable(codigo: str, coleccion: str, indice: int) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"terralia:{codigo}:{coleccion}:{indice}")


def _fecha_hora(valor) -> datetime | None:
    if valor in (None, ""):
        return None
    if not isinstance(valor, str):
        raise _Invalido("fecha/hora no es texto")
    try:
        convertida = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _Invalido(f"fecha/hora inválida: {valor!r}") from exc
    return convertida if convertida.tzinfo else convertida.replace(tzinfo=UTC)


def _dia(valor) -> date | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError as exc:
        raise _Invalido(f"fecha inválida: {valor!r}") from exc


def _decimal(valor) -> Decimal | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, bool):
        raise _Invalido("valor booleano")
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError) as exc:
        raise _Invalido(f"número inválido: {valor!r}") from exc
    if not numero.is_finite():
        raise _Invalido("número no finito")
    return numero


def _expedientes_del_origen(origen: Path) -> set[uuid.UUID]:
    """Ids de ``expedientes.json`` para que el dry-run valide referencias.

    En ``--apply`` los expedientes ya están en la base (EX-04 se ejecuta
    antes); en dry-run no se escribe y sin esta unión todas las referencias
    se contarían como inválidas.
    """
    fichero = origen / "expedientes.json"
    if not fichero.is_file():
        return set()
    try:
        datos = json.loads(fichero.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(datos, list):
        return set()
    identificadores: set[uuid.UUID] = set()
    for fila in datos:
        if not isinstance(fila, dict):
            continue
        try:
            identificadores.add(uuid.UUID(str(fila.get("id"))))
        except (TypeError, ValueError):
            continue
    return identificadores


def _expediente(raw: dict, validos: set[uuid.UUID]) -> uuid.UUID:
    valor = raw.get("expedienteId")
    if valor in (None, ""):
        raise _Invalido("falta expedienteId")
    try:
        expediente_id = uuid.UUID(str(valor))
    except (TypeError, ValueError) as exc:
        raise _Invalido(f"expedienteId inválido: {valor!r}") from exc
    if expediente_id not in validos:
        raise _Invalido("expedienteId inexistente o de otro asiento")
    return expediente_id


# ---------------------------------------------------------------------------
# Mapeo JSON -> columnas
# ---------------------------------------------------------------------------


def _timestamps(raw: dict, valores: dict) -> dict:
    creado = _fecha_hora(raw.get("creadoEn"))
    actualizado = _fecha_hora(raw.get("actualizadoEn"))
    if creado is not None:
        valores["creado_en"] = creado
    if actualizado is not None:
        valores["actualizado_en"] = actualizado
    return valores


def _mapear_orden(
    raw: dict, asiento_id: uuid.UUID, codigo: str, validos: set[uuid.UUID]
) -> dict:
    fecha = _dia(raw.get("fecha"))
    if fecha is None:
        raise _Invalido("falta fecha")
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "ordenes"),
        "asiento_id": asiento_id,
        "expediente_id": _expediente(raw, validos),
        "fecha": fecha,
        "tipo": _texto(raw.get("tipo"), 50),
        "descripcion": _obligatorio(raw.get("descripcion")),
    }
    return _timestamps(raw, valores)


def _mapear_certificacion(
    raw: dict, asiento_id: uuid.UUID, codigo: str, validos: set[uuid.UUID]
) -> dict:
    fecha = _dia(raw.get("fecha"))
    if fecha is None:
        raise _Invalido("falta fecha")
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "certificaciones"),
        "asiento_id": asiento_id,
        "expediente_id": _expediente(raw, validos),
        "numero": _obligatorio(raw.get("numero"), 100),
        "fecha": fecha,
        "importe": _decimal(raw.get("importe")),
        "estado": _texto(raw.get("estado"), 50),
        "concepto": _texto(raw.get("concepto")),
        "fecha_emision": _dia(raw.get("fechaEmision")),
        "fecha_cobro": _dia(raw.get("fechaCobro")),
    }
    return _timestamps(raw, valores)


def _mapear_acta(
    raw: dict, asiento_id: uuid.UUID, codigo: str, validos: set[uuid.UUID]
) -> dict:
    fecha = _dia(raw.get("fecha"))
    if fecha is None:
        raise _Invalido("falta fecha")
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "actas"),
        "asiento_id": asiento_id,
        "expediente_id": _expediente(raw, validos),
        "fecha": fecha,
        "tipo": _texto(raw.get("tipo"), 50),
        "participantes": _texto(raw.get("participantes"), 300),
        "resumen": _obligatorio(raw.get("resumen")),
    }
    return _timestamps(raw, valores)


def _mapear_licencia(
    raw: dict, asiento_id: uuid.UUID, codigo: str, validos: set[uuid.UUID]
) -> dict:
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "licencias"),
        "asiento_id": asiento_id,
        "expediente_id": _expediente(raw, validos),
        "tramite": _obligatorio(raw.get("tramite"), 200),
        "organismo": _texto(raw.get("organismo"), 200),
        "fecha_solicitud": _dia(raw.get("fechaSolicitud")),
        "ref_expediente": _texto(raw.get("refExpediente"), 200),
        "estado": _texto(raw.get("estado"), 50),
        "notas": _texto(raw.get("notas")),
    }
    return _timestamps(raw, valores)


# ---------------------------------------------------------------------------
# Acta de evaluación
# ---------------------------------------------------------------------------


def _leer_acta(ruta: Path) -> dict | None:
    fichero = Path(ruta)
    if not fichero.exists():
        return None
    try:
        documento = json.loads(fichero.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{fichero.name} no es JSON válido: {exc}") from exc
    if not isinstance(documento, dict):
        raise ValueError(f"{fichero.name} debe contener un objeto")
    return documento


def _mapear_consulta(
    raw: Any, asiento_id: uuid.UUID, codigo: str, indice: int
) -> dict:
    if not isinstance(raw, dict):
        raise _Invalido("consulta no es un objeto")
    identificador = raw.get("id")
    if identificador in (None, ""):
        consulta_id = _uuid_estable(codigo, "acta_evaluacion", indice)
    else:
        consulta_id = _id_legacy(identificador, codigo, "acta_evaluacion")
    fuentes = raw.get("fuentes")
    return {
        "id": consulta_id,
        "asiento_id": asiento_id,
        "t": _fecha_hora(raw.get("t")) or utcnow(),
        "usuario": _texto(raw.get("usuario"), 200) or "",
        "pregunta": str(raw.get("pregunta") or "")[:MAX_PREGUNTA],
        "respuesta": str(raw.get("respuesta") or "")[:MAX_RESPUESTA],
        "fuentes": list(fuentes[:MAX_FUENTES]) if isinstance(fuentes, list) else [],
        "valoracion": _decimal(raw.get("valoracion")),
        "minutos_ahorrados": _decimal(raw.get("minutosAhorrados")),
    }


def _mapear_pronunciamiento(
    raw: Any, asiento_id: uuid.UUID
) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("decision") not in DECISIONES:
        raise _Invalido("pronunciamiento inválido")
    return {
        "asiento_id": asiento_id,
        "decision": raw["decision"],
        "fecha": _fecha_hora(raw.get("fecha")) or utcnow(),
        "por": _texto(raw.get("por"), 200) or "",
    }


def _importar_acta(
    db,
    asiento_id: uuid.UUID,
    consultas: list[dict],
    pronunciamiento: dict | None,
    leidos: int,
    invalidos: int,
    estado_inicial: str,
    aplicar: bool,
) -> dict:
    stats = _volcar(db, ActaEvaluacion, consultas, asiento_id, aplicar)
    estado_pronunciamiento = estado_inicial

    if pronunciamiento is not None:
        existente = db.get(ActaEvaluacionPronunciamiento, asiento_id)
        if existente is None:
            estado_pronunciamiento = "pendiente" if not aplicar else "insertado"
            if aplicar:
                db.add(ActaEvaluacionPronunciamiento(**pronunciamiento))
                db.flush()
        else:
            cambios = {
                clave: valor
                for clave, valor in pronunciamiento.items()
                if clave != "asiento_id" and getattr(existente, clave) != valor
            }
            if not cambios:
                estado_pronunciamiento = "sin_cambios"
            elif aplicar:
                for clave, valor in cambios.items():
                    setattr(existente, clave, valor)
                db.flush()
                estado_pronunciamiento = "actualizado"
            else:
                estado_pronunciamiento = "pendiente"

    return {
        "leidos": leidos,
        "insertados": stats["insertados"],
        "actualizados": stats["actualizados"],
        "sin_cambios": stats["sin_cambios"],
        "invalidos": invalidos,
        "pronunciamiento": estado_pronunciamiento,
    }


# ---------------------------------------------------------------------------
# Lectura, checksum y escritura
# ---------------------------------------------------------------------------


def _leer(origen: Path, coleccion: str) -> list[dict]:
    fichero = origen / f"{coleccion}.json"
    if not fichero.exists():
        return []
    try:
        datos = json.loads(fichero.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{fichero.name} no es JSON válido: {exc}") from exc
    if not isinstance(datos, list):
        raise ValueError(f"{fichero.name} debe contener una lista")
    return [fila for fila in datos if isinstance(fila, dict)]


def _checksum(por_coleccion: dict[str, dict], acta: dict) -> str:
    payload = {
        coleccion: {
            "leidos": datos["leidos"],
            "ids": sorted(str(identificador) for identificador in datos["ids"]),
        }
        for coleccion, datos in por_coleccion.items()
    }
    payload["acta_evaluacion"] = acta
    return hashlib.sha256(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()


def _volcar(
    db,
    modelo,
    registros: list[dict],
    asiento_id: uuid.UUID,
    aplicar: bool,
) -> dict[str, int]:
    stats = {"insertados": 0, "actualizados": 0, "sin_cambios": 0}
    for registro in registros:
        existente = db.scalar(
            select(modelo).where(
                modelo.id == registro["id"], modelo.asiento_id == asiento_id
            )
        )
        if existente is None:
            if aplicar:
                db.add(modelo(**registro))
                db.flush()
                stats["insertados"] += 1
            continue
        if not aplicar:
            continue

        cambios = {
            clave: valor
            for clave, valor in registro.items()
            if clave not in ("id", "asiento_id") and getattr(existente, clave) != valor
        }
        if cambios:
            for clave, valor in cambios.items():
                setattr(existente, clave, valor)
            if hasattr(existente, "actualizado_en"):
                existente.actualizado_en = utcnow()
            db.flush()
            stats["actualizados"] += 1
        else:
            stats["sin_cambios"] += 1
    return stats


MODELOS = {
    "ordenes": Orden,
    "certificaciones": Certificacion,
    "actas": Acta,
    "licencias": Licencia,
}


def importar(
    origen: str | Path,
    asiento_codigo: str,
    aplicar: bool = False,
    *,
    acta_origen: str | Path | None = None,
) -> dict[str, object]:
    """Importa las colecciones y el acta. Sin ``aplicar=True`` no escribe.

    ``acta_origen`` permite leer el acta de evaluación de su ruta real
    (``acta-evaluacion/<asiento>/acta-evaluacion.json``) sin duplicar el
    documento dentro del directorio de colecciones. Sin él se conserva el
    comportamiento anterior (``<origen>/acta-evaluacion.json``).
    """
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")
    ruta_acta = (
        Path(acta_origen)
        if acta_origen is not None
        else origen / "acta-evaluacion.json"
    )

    crudos = {coleccion: _leer(origen, coleccion) for coleccion in COLECCIONES}

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == asiento_codigo))
        if asiento is None:
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")

        validos = set(
            db.scalars(
                select(Expediente.id).where(Expediente.asiento_id == asiento.id)
            )
        )
        if not aplicar:
            validos |= _expedientes_del_origen(origen)

        mapeadores = {
            "ordenes": _mapear_orden,
            "certificaciones": _mapear_certificacion,
            "actas": _mapear_acta,
            "licencias": _mapear_licencia,
        }
        mapeados: dict[str, list[dict]] = {}
        for coleccion in COLECCIONES:
            registros = []
            for raw in crudos[coleccion]:
                try:
                    registros.append(
                        mapeadores[coleccion](
                            raw, asiento.id, asiento_codigo, validos
                        )
                    )
                except _Invalido:
                    pass
            mapeados[coleccion] = registros

        if aplicar:
            apply_tenant_context(db, asiento.id)

        resultado: dict[str, object] = {}
        for coleccion in COLECCIONES:
            stats = _volcar(
                db, MODELOS[coleccion], mapeados[coleccion], asiento.id, aplicar
            )
            resultado[coleccion] = {
                "leidos": len(crudos[coleccion]),
                **stats,
                "invalidos": len(crudos[coleccion]) - len(mapeados[coleccion]),
            }

        documento = _leer_acta(ruta_acta)
        consultas_acta: list[dict] = []
        pronunciamiento_acta: dict | None = None
        estado_pronunciamiento = "sin_documento"
        leidos_acta = 0
        invalidos_acta = 0
        if documento is not None:
            crudas = documento.get("consultas") or []
            if not isinstance(crudas, list):
                raise ValueError(
                    "acta-evaluacion.json: 'consultas' debe ser una lista"
                )
            leidos_acta = len(crudas)
            for indice, raw in enumerate(crudas):
                try:
                    consultas_acta.append(
                        _mapear_consulta(raw, asiento.id, asiento_codigo, indice)
                    )
                except _Invalido:
                    pass
            invalidos_acta = leidos_acta - len(consultas_acta)

            estado_pronunciamiento = "sin_pronunciamiento"
            try:
                pronunciamiento_acta = _mapear_pronunciamiento(
                    documento.get("pronunciamiento"), asiento.id
                )
            except _Invalido:
                estado_pronunciamiento = "invalido"

        acta = _importar_acta(
            db,
            asiento.id,
            consultas_acta,
            pronunciamiento_acta,
            leidos_acta,
            invalidos_acta,
            estado_pronunciamiento,
            aplicar,
        )

        checksum = _checksum(
            {
                coleccion: {
                    "leidos": len(crudos[coleccion]),
                    "ids": [registro["id"] for registro in mapeados[coleccion]],
                }
                for coleccion in COLECCIONES
            },
            {
                "consultas": sorted(
                    str(consulta["id"]) for consulta in consultas_acta
                ),
                "pronunciamiento": (
                    None
                    if pronunciamiento_acta is None
                    else {
                        "decision": pronunciamiento_acta["decision"],
                        "fecha": pronunciamiento_acta["fecha"].isoformat(),
                        "por": pronunciamiento_acta["por"],
                    }
                ),
            },
        )

        if aplicar:
            db.commit()

    totales = {
        "leidos": sum(datos["leidos"] for datos in resultado.values()),
        "insertados": sum(datos["insertados"] for datos in resultado.values()),
        "actualizados": sum(datos["actualizados"] for datos in resultado.values()),
        "sin_cambios": sum(datos["sin_cambios"] for datos in resultado.values()),
        "invalidos": sum(datos["invalidos"] for datos in resultado.values()),
    }
    return {
        "asiento": asiento_codigo,
        "origen": str(origen),
        "aplicar": aplicar,
        "colecciones": resultado,
        "totales": totales,
        "acta_evaluacion": acta,
        "checksum": checksum,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origen", required=True, type=Path)
    parser.add_argument("--asiento", required=True)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="escribe en la base; sin esta opción solo simula (dry-run)",
    )
    args = parser.parse_args(argv)

    try:
        resultado = importar(args.origen, args.asiento, aplicar=args.apply)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(resultado, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
