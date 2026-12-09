"""Importación idempotente de horas y diario de obra (EX-07).

Uso (desde ``backend/``; dry-run por defecto):

    python scripts/import/legacy_ex07.py \
        --origen ../datos/oficina/ESTU-1 --asiento ESTU-1
    python scripts/import/legacy_ex07.py --origen ... --asiento ... --apply

El directorio de origen contiene ``horas.json`` y ``diarioobra.json`` con la
forma del sistema anterior.

Decisiones de adaptación:

* las filas históricas conservan ``usuario`` y dejan ``usuario_id`` nulo: no
  se inventan usuarios nuevos ni se mapea el ``usuarioId`` viejo;
* ``expedienteId`` se valida contra los expedientes ya importados en el
  asiento (EX-04 debe ejecutarse antes); una referencia desconocida descarta
  la fila y se informa;
* las fotos dataURL se extraen a disco con el mismo servicio que usa la API y
  se registran en ``diario_adjuntos``; una foto inválida se omite y se informa,
  sin perder la entrada (se conservan como máximo las 3 primeras válidas);
* normalización de horas equivalente a la del API (fase/nota recortadas,
  minutos 1..1440, tipo ``estructural`` solo literal);
* dry-run no escribe ni binarios ni filas. El checksum de recuentos e ids es
  estable entre ejecuciones y el segundo pase no duplica ni reescribe.

La importación real de los datos del estudio es EX-23: este script solo deja el
mecanismo probado, sin tocar ``data/`` ni ``.env``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.database.base import SessionLocal  # noqa: E402
from app.database.rls import apply_tenant_context  # noqa: E402
from app.models.asiento import Asiento, utcnow  # noqa: E402
from app.models.oficina import Expediente  # noqa: E402
from app.models.oficina_ex07 import DiarioObra, Hora  # noqa: E402
from app.services.adjuntos import (  # noqa: E402
    MAX_FOTOS,
    FotoInvalida,
    escribir_fotos,
    preparar_foto,
)

COLECCIONES = ("horas", "diarioobra")
FASE_MAX = 60
NOTA_MAX = 500
MINUTOS_MIN = 1
MINUTOS_MAX = 1440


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
    return texto


def _id_legacy(valor, codigo: str, coleccion: str, indice: int) -> uuid.UUID:
    if valor in (None, ""):
        return _uuid_estable(codigo, coleccion, indice)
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


def _minutos(valor) -> int:
    if isinstance(valor, bool):
        raise _Invalido("minutos booleanos")
    if valor in (None, ""):
        return MINUTOS_MIN
    try:
        numero = int(valor)
    except (TypeError, ValueError) as exc:
        raise _Invalido(f"minutos inválidos: {valor!r}") from exc
    return max(MINUTOS_MIN, min(MINUTOS_MAX, numero))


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


def _mapear_hora(
    raw: dict, asiento_id: uuid.UUID, codigo: str, indice: int, validos: set
) -> dict:
    if not isinstance(raw, dict):
        raise _Invalido("la hora no es un objeto")
    return {
        "id": _id_legacy(raw.get("id"), codigo, "horas", indice),
        "asiento_id": asiento_id,
        # Nunca se mapea el usuarioId viejo a un usuario nuevo.
        "usuario_id": None,
        "usuario": _texto(raw.get("usuario")),
        "expediente_id": _expediente(raw, validos),
        "fase": str(raw.get("fase") or "general")[:FASE_MAX],
        "tipo": "estructural" if raw.get("tipo") == "estructural" else "directa",
        "minutos": _minutos(raw.get("minutos")),
        "nota": str(raw.get("nota") or "")[:NOTA_MAX],
        "t": _fecha_hora(raw.get("t") or raw.get("creadoEn")) or utcnow(),
    }


def _preparar_fotos(raw: dict) -> tuple[list, int]:
    """Devuelve (fotos válidas hasta el máximo, número de inválidas)."""
    fotos = raw.get("fotos")
    if fotos in (None, ""):
        return [], 0
    if not isinstance(fotos, list):
        raise _Invalido("fotos no es una lista")

    preparadas = []
    invalidas = max(0, len(fotos) - MAX_FOTOS)
    for foto in fotos[:MAX_FOTOS]:
        if not isinstance(foto, dict):
            invalidas += 1
            continue
        try:
            preparadas.append(
                preparar_foto(
                    SimpleNamespace(
                        nombre=foto.get("nombre"), datos=foto.get("datos")
                    )
                )
            )
        except FotoInvalida:
            invalidas += 1
    return preparadas, invalidas


def _mapear_diario(
    raw: dict, asiento_id: uuid.UUID, codigo: str, indice: int, validos: set
) -> tuple[dict, list, int]:
    if not isinstance(raw, dict):
        raise _Invalido("la entrada no es un objeto")
    texto = _obligatorio(raw.get("texto"))
    fotos, fotos_invalidas = _preparar_fotos(raw)

    fecha = _fecha_hora(raw.get("fecha") or raw.get("creadoEn")) or utcnow()
    creado = _fecha_hora(raw.get("creadoEn")) or fecha
    actualizado = _fecha_hora(raw.get("actualizadoEn")) or creado
    entrada_id = _id_legacy(raw.get("id"), codigo, "diarioobra", indice)
    return (
        {
            "id": entrada_id,
            "asiento_id": asiento_id,
            "usuario_id": None,
            "usuario": _texto(raw.get("usuario")),
            "fecha": fecha,
            "tipo": _texto(raw.get("tipo")),
            "texto": texto,
            "expediente_id": _expediente(raw, validos),
            "origen": _texto(raw.get("origen")),
            "creado_en": creado,
            "actualizado_en": actualizado,
        },
        fotos,
        fotos_invalidas,
    )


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
        raise ValueError(f"{coleccion}.json debe contener una lista")
    return [fila for fila in datos if isinstance(fila, dict)]


def _checksum(
    por_coleccion: dict[str, dict], adjuntos: int, adjuntos_invalidos: int
) -> str:
    payload = {
        coleccion: {
            "leidos": datos["leidos"],
            "ids": sorted(str(identificador) for identificador in datos["ids"]),
        }
        for coleccion, datos in por_coleccion.items()
    }
    payload["adjuntos"] = {
        "validos": adjuntos,
        "invalidos": adjuntos_invalidos,
    }
    return hashlib.sha256(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()


def _volcar(
    db, modelo, registros: list[dict], asiento_id: uuid.UUID, aplicar: bool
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
            if clave not in ("id", "asiento_id")
            and getattr(existente, clave) != valor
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


def _volcar_diario(
    db,
    registros: list[dict],
    fotos_por_id: dict[uuid.UUID, list],
    asiento_id: uuid.UUID,
    aplicar: bool,
) -> dict[str, int]:
    stats = {"insertados": 0, "actualizados": 0, "sin_cambios": 0}
    for registro in registros:
        existente = db.scalar(
            select(DiarioObra).where(
                DiarioObra.id == registro["id"],
                DiarioObra.asiento_id == asiento_id,
            )
        )
        if existente is None:
            if aplicar:
                entrada = DiarioObra(**registro)
                db.add(entrada)
                db.flush()
                escribir_fotos(
                    db,
                    asiento_id,
                    entrada.id,
                    fotos_por_id.get(entrada.id, []),
                )
                stats["insertados"] += 1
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
            stats["actualizados"] += 1
        else:
            stats["sin_cambios"] += 1
    return stats


def importar(
    origen: str | Path, asiento_codigo: str, aplicar: bool = False
) -> dict[str, object]:
    """Importa horas y diario. Sin ``aplicar=True`` no escribe nada."""
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")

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

        horas: list[dict] = []
        for indice, raw in enumerate(crudos["horas"]):
            try:
                horas.append(
                    _mapear_hora(raw, asiento.id, asiento_codigo, indice, validos)
                )
            except _Invalido:
                pass

        diario: list[dict] = []
        fotos_por_id: dict[uuid.UUID, list] = {}
        adjuntos = 0
        adjuntos_invalidos = 0
        for indice, raw in enumerate(crudos["diarioobra"]):
            try:
                registro, fotos, invalidas = _mapear_diario(
                    raw, asiento.id, asiento_codigo, indice, validos
                )
            except _Invalido:
                continue
            diario.append(registro)
            fotos_por_id[registro["id"]] = fotos
            adjuntos += len(fotos)
            adjuntos_invalidos += invalidas

        if aplicar:
            apply_tenant_context(db, asiento.id)

        stats_horas = _volcar(db, Hora, horas, asiento.id, aplicar)
        stats_diario = _volcar_diario(
            db, diario, fotos_por_id, asiento.id, aplicar
        )

        if aplicar:
            db.commit()

    resultado_por_coleccion = {
        "horas": {
            "leidos": len(crudos["horas"]),
            **stats_horas,
            "invalidos": len(crudos["horas"]) - len(horas),
        },
        "diarioobra": {
            "leidos": len(crudos["diarioobra"]),
            **stats_diario,
            "invalidos": len(crudos["diarioobra"]) - len(diario),
            "adjuntos": adjuntos,
            "adjuntos_invalidos": adjuntos_invalidos,
        },
    }
    totales = {
        "leidos": sum(datos["leidos"] for datos in resultado_por_coleccion.values()),
        "insertados": sum(
            datos["insertados"] for datos in resultado_por_coleccion.values()
        ),
        "actualizados": sum(
            datos["actualizados"] for datos in resultado_por_coleccion.values()
        ),
        "sin_cambios": sum(
            datos["sin_cambios"] for datos in resultado_por_coleccion.values()
        ),
        "invalidos": sum(
            datos["invalidos"] for datos in resultado_por_coleccion.values()
        ),
        "adjuntos": adjuntos,
        "adjuntos_invalidos": adjuntos_invalidos,
    }
    checksum = _checksum(
        {
            "horas": {
                "leidos": len(crudos["horas"]),
                "ids": [registro["id"] for registro in horas],
            },
            "diarioobra": {
                "leidos": len(crudos["diarioobra"]),
                "ids": [registro["id"] for registro in diario],
            },
        },
        adjuntos,
        adjuntos_invalidos,
    )

    return {
        "asiento": asiento_codigo,
        "origen": str(origen),
        "aplicar": aplicar,
        "colecciones": resultado_por_coleccion,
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
        help="escribe en la base y en disco; sin esta opción solo simula (dry-run)",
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
