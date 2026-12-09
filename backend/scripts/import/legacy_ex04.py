"""Importación idempotente de clientes, expedientes y encargos (EX-04).

Uso (desde ``backend/``; dry-run por defecto):

    python scripts/import/legacy_ex04.py \
        --origen ../datos/oficina/ESTU-1 --asiento ESTU-1
    python scripts/import/legacy_ex04.py --origen ... --asiento ... --apply

El directorio de origen contiene ``clientes.json``, ``expedientes.json`` y
``encargos.json`` con la forma del sistema anterior (ids UUID, ``creadoEn`` ISO,
``clienteId``). El script no toca ``data/`` ni lee código del sistema viejo:
recibe el directorio como argumento.

Idempotencia: la PK es el id del legacy; si falta o no es UUID se deriva un
UUID5 estable de ``(asiento, colección, id)``. Un segundo pase no duplica ni
reescribe filas sin cambios. Los recuentos y el checksum permiten comparar el
dry-run con la aplicación real; en dry-run los contadores de escritura quedan
a cero (solo se informan leídos, inválidos y el checksum). La importación de
los datos reales del estudio es EX-23.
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

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.database.base import SessionLocal  # noqa: E402
from app.database.rls import apply_tenant_context  # noqa: E402
from app.models.asiento import Asiento, utcnow  # noqa: E402
from app.models.oficina import Cliente, Encargo, Expediente  # noqa: E402

COLECCIONES = ("clientes", "expedientes", "encargos")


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
        # Id estable para identificadores históricos que no eran UUID.
        return uuid.uuid5(
            uuid.NAMESPACE_URL, f"terralia:{codigo}:{coleccion}:{valor}"
        )


def _fecha_hora(valor) -> datetime | None:
    if valor in (None, ""):
        return None
    if not isinstance(valor, str):
        raise _Invalido("creadoEn no es texto")
    try:
        convertida = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _Invalido(f"fecha inválida: {valor!r}") from exc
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
        raise _Invalido("importe booleano")
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError) as exc:
        raise _Invalido(f"importe inválido: {valor!r}") from exc
    if not numero.is_finite():
        raise _Invalido("importe no finito")
    return numero


def _probabilidad(valor) -> int | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, bool):
        raise _Invalido("probabilidad booleana")
    numero = _decimal(valor)
    assert numero is not None
    if numero != numero.to_integral_value() or not 0 <= numero <= 100:
        raise _Invalido("probabilidad fuera de 0-100 o no entera")
    return int(numero)


# ---------------------------------------------------------------------------
# Mapeo JSON -> columnas
# ---------------------------------------------------------------------------


def _mapear_cliente(raw: dict, asiento_id: uuid.UUID, codigo: str) -> dict:
    creado = _fecha_hora(raw.get("creadoEn"))
    actualizado = _fecha_hora(raw.get("actualizadoEn"))
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "clientes"),
        "asiento_id": asiento_id,
        "nombre": _obligatorio(raw.get("nombre"), 200),
        "nif": _texto(raw.get("nif"), 40),
        "contacto": _texto(raw.get("contacto"), 200),
        "telefono": _texto(raw.get("telefono"), 50),
        "email": _texto(raw.get("email"), 254),
        "direccion": _texto(raw.get("direccion")),
        "notas": _texto(raw.get("notas")),
    }
    if creado is not None:
        valores["creado_en"] = creado
    if actualizado is not None:
        valores["actualizado_en"] = actualizado
    return valores


def _cliente_id(raw: dict) -> uuid.UUID | None:
    valor = raw.get("clienteId")
    if valor in (None, ""):
        return None
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError) as exc:
        raise _Invalido(f"clienteId inválido: {valor!r}") from exc


def _mapear_expediente(
    raw: dict,
    asiento_id: uuid.UUID,
    codigo: str,
    clientes_validos: set[uuid.UUID],
) -> dict:
    cliente_id = _cliente_id(raw)
    if cliente_id is not None and cliente_id not in clientes_validos:
        raise _Invalido("clienteId inexistente o de otro asiento")

    creado = _fecha_hora(raw.get("creadoEn"))
    actualizado = _fecha_hora(raw.get("actualizadoEn"))
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "expedientes"),
        "asiento_id": asiento_id,
        "cliente_id": cliente_id,
        "ref": _obligatorio(raw.get("ref"), 100),
        "titulo": _obligatorio(raw.get("titulo"), 300),
        "direccion": _texto(raw.get("direccion")),
        "municipio": _texto(raw.get("municipio"), 150),
        "tipo": _texto(raw.get("tipo"), 50),
        "estado": _texto(raw.get("estado"), 50),
        "honorarios": _decimal(raw.get("honorarios")),
        "notas": _texto(raw.get("notas")),
    }
    if creado is not None:
        valores["creado_en"] = creado
    if actualizado is not None:
        valores["actualizado_en"] = actualizado
    return valores


def _mapear_encargo(raw: dict, asiento_id: uuid.UUID, codigo: str) -> dict:
    creado = _fecha_hora(raw.get("creadoEn"))
    actualizado = _fecha_hora(raw.get("actualizadoEn"))
    valores = {
        "id": _id_legacy(raw.get("id"), codigo, "encargos"),
        "asiento_id": asiento_id,
        "titulo": _obligatorio(raw.get("titulo"), 300),
        "cliente": _texto(raw.get("cliente"), 200),
        "tipo": _texto(raw.get("tipo"), 50),
        "importe": _decimal(raw.get("importe")),
        "probabilidad": _probabilidad(raw.get("probabilidad")),
        "fecha": _dia(raw.get("fecha")),
        "estado": _texto(raw.get("estado"), 50),
        "notas": _texto(raw.get("notas")),
    }
    if creado is not None:
        valores["creado_en"] = creado
    if actualizado is not None:
        valores["actualizado_en"] = actualizado
    return valores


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


def _checksum(por_coleccion: dict[str, dict]) -> str:
    payload = {
        coleccion: {
            "leidos": datos["leidos"],
            "ids": sorted(str(identificador) for identificador in datos["ids"]),
        }
        for coleccion, datos in por_coleccion.items()
    }
    return hashlib.sha256(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()


def _existente(db, modelo, registro_id: uuid.UUID, asiento_id: uuid.UUID):
    return db.scalar(
        select(modelo).where(
            modelo.id == registro_id, modelo.asiento_id == asiento_id
        )
    )


def _volcar(db, modelo, registros: list[dict], asiento_id: uuid.UUID, aplicar: bool):
    stats = {"insertados": 0, "actualizados": 0, "sin_cambios": 0}
    for registro in registros:
        existente = _existente(db, modelo, registro["id"], asiento_id)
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
            existente.actualizado_en = utcnow()
            db.flush()
            stats["actualizados"] += 1
        else:
            stats["sin_cambios"] += 1
    return stats


def importar(
    origen: str | Path, asiento_codigo: str, aplicar: bool = False
) -> dict[str, object]:
    """Importa las tres colecciones. Sin ``aplicar=True`` no escribe nada."""
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")

    crudos = {coleccion: _leer(origen, coleccion) for coleccion in COLECCIONES}

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == asiento_codigo))
        if asiento is None:
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")

        clientes: list[dict] = []
        for raw in crudos["clientes"]:
            try:
                clientes.append(_mapear_cliente(raw, asiento.id, asiento_codigo))
            except _Invalido:
                pass

        existentes = set(
            db.scalars(
                select(Cliente.id).where(Cliente.asiento_id == asiento.id)
            )
        )
        clientes_validos = {registro["id"] for registro in clientes} | existentes

        expedientes: list[dict] = []
        for raw in crudos["expedientes"]:
            try:
                expedientes.append(
                    _mapear_expediente(
                        raw, asiento.id, asiento_codigo, clientes_validos
                    )
                )
            except _Invalido:
                pass

        encargos: list[dict] = []
        for raw in crudos["encargos"]:
            try:
                encargos.append(_mapear_encargo(raw, asiento.id, asiento_codigo))
            except _Invalido:
                pass

        por_coleccion = {
            "clientes": {"leidos": len(crudos["clientes"]), "ids": [r["id"] for r in clientes]},
            "expedientes": {
                "leidos": len(crudos["expedientes"]),
                "ids": [r["id"] for r in expedientes],
            },
            "encargos": {
                "leidos": len(crudos["encargos"]),
                "ids": [r["id"] for r in encargos],
            },
        }
        checksum = _checksum(por_coleccion)

        if aplicar:
            apply_tenant_context(db, asiento.id)

        resultado: dict[str, object] = {}
        for coleccion, modelo, registros in (
            ("clientes", Cliente, clientes),
            ("expedientes", Expediente, expedientes),
            ("encargos", Encargo, encargos),
        ):
            stats = _volcar(db, modelo, registros, asiento.id, aplicar)
            resultado[coleccion] = {
                "leidos": por_coleccion[coleccion]["leidos"],
                **stats,
                "invalidos": por_coleccion[coleccion]["leidos"] - len(registros),
            }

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

    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
