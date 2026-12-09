"""Importación idempotente de tareas, lecciones, peritaciones y apuntes.

Uso (desde ``backend/``; dry-run por defecto):

    python scripts/import/legacy_ex06.py \
        --origen ../datos/oficina/ESTU-1 --asiento ESTU-1
    python scripts/import/legacy_ex06.py --origen ... --asiento ... --apply

El directorio de origen contiene ``tareas.json``, ``lecciones.json``,
``peritaciones.json`` y ``apuntes.json`` con la forma del sistema anterior, más
dos documentos opcionales:

* ``backlog.json`` — documento **del asiento**
  (``{items: [{id, t, titulo, prioridad, estado, pedidoPor}]}``); el legacy lo
  guardaba en ``data/backlog/<asiento>/``;
* ``calendario.json`` — documento **global**
  (``{codigoAsiento: {clave, revocada}}``); se importa solo la entrada del
  asiento pedido.

Las referencias ``expedienteId`` se validan contra los expedientes ya
importados en el asiento (EX-04 debe ejecutarse antes); una referencia
desconocida descarta la fila y se informa como inválida.

``tareas`` preserva el dato crudo: una tarea con ``hecha: true`` y sin
``estado`` se guarda exactamente así y es la lectura del API la que la
normaliza a la columna «hecha». Idempotencia: la PK es el id del legacy; si
falta o no es UUID se deriva un UUID5 estable. Un segundo pase no duplica ni
reescribe filas sin cambios. La importación de los datos reales es EX-23.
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
from app.models.oficina_ex06 import (  # noqa: E402
    Apunte,
    BacklogItem,
    CalendarioClave,
    Leccion,
    Peritacion,
    Tarea,
)

COLECCIONES = ("tareas", "lecciones", "peritaciones", "apuntes")
PRIORIDADES = ("alta", "media", "baja")
TITULO_BACKLOG_MAX = 200


class _Invalido(Exception):
    """Fila descartada: se cuenta y se informa, no tumba la importación."""


# ---------------------------------------------------------------------------
# Conversión de valores
# ---------------------------------------------------------------------------


def _texto(valor) -> str | None:
    if valor is None:
        return None
    return str(valor)


def _obligatorio(valor) -> str:
    texto = _texto(valor)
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


def _booleano(valor) -> bool:
    if valor is None:
        return False
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, str):
        limpio = valor.strip().lower()
        if limpio in ("true", "1", "si", "sí"):
            return True
        if limpio in ("false", "0", ""):
            return False
    raise _Invalido(f"booleano inválido: {valor!r}")


def _expedientes_del_origen(origen: Path) -> set[uuid.UUID]:
    """Ids de ``expedientes.json`` para que el dry-run valide referencias."""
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


def _expediente(raw: dict, validos: set[uuid.UUID]) -> uuid.UUID | None:
    """Referencia lógica opcional; si viene, debe existir en el asiento."""
    valor = raw.get("expedienteId")
    if valor in (None, ""):
        return None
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


def _mapear_tarea(
    raw: dict, asiento_id: uuid.UUID, codigo: str, validos: set[uuid.UUID]
) -> dict:
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "tareas"),
        "asiento_id": asiento_id,
        "titulo": _obligatorio(raw.get("titulo")),
        "vence": _dia(raw.get("vence")),
        "expediente_id": _expediente(raw, validos),
        "estado": _texto(raw.get("estado")),
        "notas": _texto(raw.get("notas")),
        "hecha": _booleano(raw.get("hecha")),
    }
    return _timestamps(raw, valores)


def _mapear_leccion(
    raw: dict, asiento_id: uuid.UUID, codigo: str, validos: set[uuid.UUID]
) -> dict:
    fecha = _dia(raw.get("fecha"))
    if fecha is None:
        raise _Invalido("falta fecha")
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "lecciones"),
        "asiento_id": asiento_id,
        "fecha": fecha,
        "ambito": _texto(raw.get("ambito")),
        "titulo": _obligatorio(raw.get("titulo")),
        "detalle": _obligatorio(raw.get("detalle")),
        "expediente_id": _expediente(raw, validos),
        "aplicada": _booleano(raw.get("aplicada")),
    }
    return _timestamps(raw, valores)


def _mapear_peritacion(
    raw: dict, asiento_id: uuid.UUID, codigo: str, validos: set[uuid.UUID]
) -> dict:
    fecha = _dia(raw.get("fecha"))
    if fecha is None:
        raise _Invalido("falta fecha")
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "peritaciones"),
        "asiento_id": asiento_id,
        "fecha": fecha,
        "tipo": _texto(raw.get("tipo")),
        "cliente": _texto(raw.get("cliente")),
        "expediente_id": _expediente(raw, validos),
        "elemento": _texto(raw.get("elemento")),
        "hipotesis": _texto(raw.get("hipotesis")),
        "hallazgos": _texto(raw.get("hallazgos")),
        "causa": _texto(raw.get("causa")),
        "estado": _texto(raw.get("estado")),
    }
    return _timestamps(raw, valores)


def _mapear_apunte(
    raw: dict, asiento_id: uuid.UUID, codigo: str, validos: set[uuid.UUID]
) -> dict:
    fecha = _dia(raw.get("fecha"))
    if fecha is None:
        raise _Invalido("falta fecha")
    importe = _decimal(raw.get("importe"))
    if importe is None:
        raise _Invalido("falta importe")
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "apuntes"),
        "asiento_id": asiento_id,
        "fecha": fecha,
        "tipo": _obligatorio(raw.get("tipo")),
        "categoria": _texto(raw.get("categoria")),
        "concepto": _obligatorio(raw.get("concepto")),
        "importe": importe,
        "expediente_id": _expediente(raw, validos),
    }
    return _timestamps(raw, valores)


# ---------------------------------------------------------------------------
# Backlog y calendario
# ---------------------------------------------------------------------------


def _leer_documento(origen: Path, nombre: str) -> Any:
    return _leer_ruta(origen / nombre)


def _leer_ruta(fichero: Path) -> Any:
    if not fichero.exists():
        return None
    try:
        return json.loads(fichero.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{fichero.name} no es JSON válido: {exc}") from exc


def _mapear_backlog_item(
    raw: Any, asiento_id: uuid.UUID, codigo: str, indice: int
) -> dict:
    if not isinstance(raw, dict):
        raise _Invalido("ítem de backlog no es un objeto")
    identificador = raw.get("id")
    if identificador in (None, ""):
        item_id = _uuid_estable(codigo, "backlog", indice)
    else:
        item_id = _id_legacy(identificador, codigo, "backlog")
    prioridad = raw.get("prioridad")
    return {
        "id": item_id,
        "asiento_id": asiento_id,
        "titulo": str(raw.get("titulo") or "")[:TITULO_BACKLOG_MAX],
        "prioridad": prioridad if prioridad in PRIORIDADES else "media",
        "estado": _texto(raw.get("estado")) or "pendiente",
        "pedido_por": _texto(raw.get("pedidoPor")),
        "t": _fecha_hora(raw.get("t")) or utcnow(),
    }


def _mapear_clave_calendario(
    documento: Any, asiento_id: uuid.UUID, codigo: str
) -> tuple[dict | None, str]:
    if documento is None:
        return None, "sin_documento"
    if not isinstance(documento, dict):
        raise ValueError("calendario.json debe contener un objeto")
    entrada = documento.get(codigo)
    if not isinstance(entrada, dict):
        return None, "sin_clave"
    clave = entrada.get("clave")
    if not isinstance(clave, str) or not clave.strip():
        return None, "invalido"
    return (
        {
            "id": _uuid_estable(codigo, "calendario", 0),
            "asiento_id": asiento_id,
            "clave": clave.strip(),
            "revocada": _booleano(entrada.get("revocada")),
            "creado_en": _fecha_hora(entrada.get("creadoEn")) or utcnow(),
            "actualizado_en": _fecha_hora(entrada.get("actualizadoEn")) or utcnow(),
        },
        "ok",
    )


# ---------------------------------------------------------------------------
# Lectura, checksum y escritura
# ---------------------------------------------------------------------------


def _leer(origen: Path, coleccion: str) -> list[dict]:
    datos = _leer_documento(origen, f"{coleccion}.json")
    if datos is None:
        return []
    if not isinstance(datos, list):
        raise ValueError(f"{coleccion}.json debe contener una lista")
    return [fila for fila in datos if isinstance(fila, dict)]


def _checksum(
    por_coleccion: dict[str, dict],
    backlog: dict[str, object],
    calendario: dict[str, object],
) -> str:
    payload = {
        coleccion: {
            "leidos": datos["leidos"],
            "ids": sorted(str(identificador) for identificador in datos["ids"]),
        }
        for coleccion, datos in por_coleccion.items()
    }
    payload["backlog"] = backlog
    payload["calendario"] = calendario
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


def _volcar_backlog(
    db, registros: list[dict], asiento_id: uuid.UUID, aplicar: bool
) -> dict[str, int]:
    stats = {"insertados": 0, "actualizados": 0, "sin_cambios": 0}
    for registro in registros:
        existente = db.scalar(
            select(BacklogItem).where(
                BacklogItem.id == registro["id"],
                BacklogItem.asiento_id == asiento_id,
            )
        )
        if existente is None:
            if aplicar:
                db.add(BacklogItem(**registro))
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
            db.flush()
            stats["actualizados"] += 1
        else:
            stats["sin_cambios"] += 1
    return stats


def _volcar_calendario(
    db, registro: dict | None, estado: str, asiento_id: uuid.UUID, aplicar: bool
) -> dict[str, object]:
    stats: dict[str, object] = {
        "leidos": 0 if registro is None else 1,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 1 if estado == "invalido" else 0,
        "estado": estado,
    }
    if registro is None:
        return stats

    existente = db.scalar(
        select(CalendarioClave).where(CalendarioClave.clave == registro["clave"])
    )
    if existente is None:
        if aplicar:
            db.add(CalendarioClave(**registro))
            db.flush()
            stats["insertados"] = 1
        return stats

    if existente.asiento_id != asiento_id:
        # La clave es única global; reasignarla en silencio ocultaría un choque.
        stats["leidos"] = 0
        stats["invalidos"] = 1
        stats["estado"] = "clave_de_otro_asiento"
        return stats

    if not aplicar:
        return stats
    if existente.revocada != registro["revocada"]:
        existente.revocada = registro["revocada"]
        existente.actualizado_en = utcnow()
        db.flush()
        stats["actualizados"] = 1
    else:
        stats["sin_cambios"] = 1
    return stats


MODELOS = {
    "tareas": Tarea,
    "lecciones": Leccion,
    "peritaciones": Peritacion,
    "apuntes": Apunte,
}


def importar(
    origen: str | Path,
    asiento_codigo: str,
    aplicar: bool = False,
    *,
    backlog_origen: str | Path | None = None,
    calendario_origen: str | Path | None = None,
) -> dict[str, object]:
    """Importa las colecciones y los documentos. Sin ``aplicar=True`` no escribe.

    ``backlog_origen`` y ``calendario_origen`` permiten leer los documentos de
    sus rutas reales (``backlog/<asiento>/backlog.json`` y
    ``calendario.json`` global) sin copiarlos al directorio de colecciones.
    Sin ellos se conserva el comportamiento anterior.
    """
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")
    ruta_backlog = (
        Path(backlog_origen)
        if backlog_origen is not None
        else origen / "backlog.json"
    )
    ruta_calendario = (
        Path(calendario_origen)
        if calendario_origen is not None
        else origen / "calendario.json"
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
            "tareas": _mapear_tarea,
            "lecciones": _mapear_leccion,
            "peritaciones": _mapear_peritacion,
            "apuntes": _mapear_apunte,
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

        # Backlog: documento del asiento con ítems.
        documento_backlog = _leer_ruta(ruta_backlog)
        items_backlog_crudos: list[Any] = []
        if documento_backlog is not None:
            if not isinstance(documento_backlog, dict):
                raise ValueError("backlog.json debe contener un objeto")
            items = documento_backlog.get("items") or []
            if not isinstance(items, list):
                raise ValueError("backlog.json: 'items' debe ser una lista")
            items_backlog_crudos = items

        backlog_mapeado: list[dict] = []
        for indice, raw in enumerate(items_backlog_crudos):
            try:
                backlog_mapeado.append(
                    _mapear_backlog_item(raw, asiento.id, asiento_codigo, indice)
                )
            except _Invalido:
                pass

        documento_calendario = _leer_ruta(ruta_calendario)
        clave_mapeada, estado_calendario = _mapear_clave_calendario(
            documento_calendario, asiento.id, asiento_codigo
        )

        # ``calendario`` es global y el rol de ejecución solo tiene SELECT: la
        # clave se escribe con el rol propietario, antes de activar RLS.
        calendario = _volcar_calendario(
            db, clave_mapeada, estado_calendario, asiento.id, aplicar
        )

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

        backlog = {
            "leidos": len(items_backlog_crudos),
            **_volcar_backlog(db, backlog_mapeado, asiento.id, aplicar),
            "invalidos": len(items_backlog_crudos) - len(backlog_mapeado),
        }

        checksum = _checksum(
            {
                coleccion: {
                    "leidos": len(crudos[coleccion]),
                    "ids": [registro["id"] for registro in mapeados[coleccion]],
                }
                for coleccion in COLECCIONES
            },
            {
                "leidos": len(items_backlog_crudos),
                "ids": [str(registro["id"]) for registro in backlog_mapeado],
            },
            {
                "clave": None if clave_mapeada is None else clave_mapeada["clave"],
                "revocada": None if clave_mapeada is None else clave_mapeada["revocada"],
                "estado": estado_calendario,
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
        "backlog": backlog,
        "calendario": calendario,
        "totales": totales,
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
