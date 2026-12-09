"""Importación idempotente de proyectos, mediciones y planos (EX-10).

Uso (desde ``backend/``; dry-run por defecto):

    python scripts/import/legacy_ex10.py --origen ../datos --asiento ESTU-1
    python scripts/import/legacy_ex10.py --origen ../datos --asiento ESTU-1 --apply

``--origen`` es la raíz de datos del sistema anterior:

    <origen>/proyectos/<id>.json
    <origen>/planos/<archivo>

Decisiones de adaptación:

* solo se importan proyectos del asiento indicado; los de otros asientos se
  cuentan como ignorados;
* los ids legacy se conservan si son UUID; si faltan, se derivan con ``uuid5``
  estable (proyecto, medición y plano), de modo que el segundo pase no duplica;
* solo se copian los planos **referenciados** por proyectos del asiento. Un
  plano huérfano no se importa; uno inválido o ausente se informa y el proyecto
  se importa sin plano;
* el binario se copia a ``PLANOS_DIR`` con nombre nuevo (UUID + extensión real)
  y validación de magic bytes; el registro guarda el sha256 y el original;
* no se importa ``data/audit`` (EX-23) ni snapshots;
* dry-run por defecto y checksum estable de recuentos, ids y sha256.

La importación real de ``data/`` sigue siendo EX-23: este script solo deja el
mecanismo probado y nunca toca ``.env``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import settings  # noqa: E402
from app.database.base import SessionLocal  # noqa: E402
from app.models.asiento import Asiento, utcnow  # noqa: E402
from app.models.mesa_ex10 import Medicion, Plano, Proyecto  # noqa: E402
from app.services.mesa import (  # noqa: E402
    NOMBRE_DEFECTO,
    TIPOS_PLANO,
    MedicionInvalida,
    normalizar_medicion,
    tipo_plano_real,
)

NAMESPACE = uuid.NAMESPACE_URL
LONGITUD_NOMBRE = 120
LONGITUD_ORIGINAL = 160


def _stats(extra: tuple[str, ...] = ()) -> dict[str, int]:
    base = {
        "leidos": 0,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    for clave in extra:
        base[clave] = 0
    return base


def _uuid_legacy(valor: Any) -> uuid.UUID | None:
    if valor is None:
        return None
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        return None


def _uuid_estable(*partes: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, "terralia:ex10:" + ":".join(partes))


def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor)


def _lista(valor: Any) -> list:
    return valor if isinstance(valor, list) else []


def _fecha(valor: Any, defecto: datetime) -> datetime:
    if not isinstance(valor, str) or not valor.strip():
        return defecto
    try:
        fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return defecto
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=UTC)


def _escala(valor: Any) -> float | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) and numero > 0 else None


def _pagina(valor: Any) -> int:
    if isinstance(valor, bool):
        return 1
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return 1
    return numero if numero >= 1 else 1


def _leer_proyectos(directorio: Path) -> list[tuple[Path, Any]]:
    if not directorio.is_dir():
        return []
    salida: list[tuple[Path, Any]] = []
    for ruta in sorted(directorio.glob("*.json")):
        try:
            salida.append((ruta, json.loads(ruta.read_text(encoding="utf-8"))))
        except (OSError, json.JSONDecodeError):
            salida.append((ruta, "INVALIDO"))
    return salida


# ---------------------------------------------------------------------------
# Planos
# ---------------------------------------------------------------------------


def _importar_plano(
    db: Session,
    origen: Path,
    asiento: Asiento,
    archivo_legacy: Any,
    referencia: dict,
    estadisticas: dict[str, int],
    aplicar: bool,
    raiz_planos: Path,
    identificadores: list[str],
) -> Plano | None:
    estadisticas["leidos"] += 1
    nombre = Path(_texto(archivo_legacy)).name
    if not nombre:
        estadisticas["invalidos"] += 1
        return None

    fichero = origen / "planos" / nombre
    if not fichero.is_file():
        estadisticas["invalidos"] += 1
        return None
    contenido = fichero.read_bytes()
    tipo = tipo_plano_real(contenido)
    if tipo is None:
        estadisticas["invalidos"] += 1
        return None

    plano_id = _uuid_estable("plano", asiento.codigo, nombre)
    existente = db.get(Plano, plano_id)
    if existente is not None:
        if aplicar:
            estadisticas["sin_cambios"] += 1
        # El checksum no incluye el nombre de almacenamiento (uuid4 en la
        # primera aplicación): es un detalle de disco, no de la fuente.
        identificadores.append(f"{plano_id}:{existente.sha256}")
        return existente

    sha256 = hashlib.sha256(contenido).hexdigest()
    extension = TIPOS_PLANO[tipo]
    archivo_nuevo = f"{uuid.uuid4()}.{extension}"
    original = _texto(referencia.get("original")).strip()[:LONGITUD_ORIGINAL]
    plano = Plano(
        id=plano_id,
        asiento_id=asiento.id,
        archivo=archivo_nuevo,
        tipo=tipo,
        original=original or None,
        bytes=len(contenido),
        sha256=sha256,
    )
    if aplicar:
        raiz_planos.mkdir(parents=True, exist_ok=True)
        (raiz_planos / archivo_nuevo).write_bytes(contenido)
        db.add(plano)
        db.flush()
        estadisticas["insertados"] += 1
    identificadores.append(f"{plano_id}:{sha256}")
    return plano


# ---------------------------------------------------------------------------
# Proyectos y mediciones
# ---------------------------------------------------------------------------


def _importar_mediciones(
    db: Session,
    proyecto: Proyecto,
    items: list[Any],
    estadisticas: dict[str, int],
    aplicar: bool,
    identificadores: list[str],
    clave_legacy: str,
) -> None:
    conservados: set[uuid.UUID] = set()
    for orden, item in enumerate(items):
        estadisticas["leidos"] += 1
        try:
            valores = normalizar_medicion(item, orden)
        except MedicionInvalida:
            estadisticas["invalidos"] += 1
            continue

        bruto = item if isinstance(item, dict) else {}
        medicion_id = _uuid_legacy(bruto.get("id"))
        if medicion_id is None:
            medicion_id = _uuid_estable(
                "medicion", clave_legacy, str(bruto.get("id") or orden)
            )
        existente = db.get(Medicion, medicion_id)
        if existente is not None and existente.proyecto_id != proyecto.id:
            medicion_id = _uuid_estable(
                "medicion-alt", clave_legacy, str(medicion_id)
            )
            existente = db.get(Medicion, medicion_id)

        if existente is None:
            if aplicar:
                db.add(
                    Medicion(
                        id=medicion_id,
                        asiento_id=proyecto.asiento_id,
                        proyecto_id=proyecto.id,
                        **valores,
                    )
                )
                estadisticas["insertados"] += 1
            conservados.add(medicion_id)
        else:
            conservados.add(medicion_id)
            cambios = {
                clave: valor
                for clave, valor in valores.items()
                if getattr(existente, clave) != valor
            }
            if aplicar:
                if cambios:
                    for clave, valor in cambios.items():
                        setattr(existente, clave, valor)
                    estadisticas["actualizados"] += 1
                else:
                    estadisticas["sin_cambios"] += 1
        identificadores.append(f"{proyecto.id}:{medicion_id}")

    if aplicar:
        for medicion in db.scalars(
            select(Medicion).where(Medicion.proyecto_id == proyecto.id)
        ):
            if medicion.id not in conservados:
                db.delete(medicion)
        db.flush()


def _importar_proyecto(
    db: Session,
    asiento: Asiento,
    bruto: Any,
    estadisticas: dict[str, int],
    estadisticas_mediciones: dict[str, int],
    aplicar: bool,
    plano: Plano | None,
    origen: Path,
    identificadores: dict[str, list[str]],
) -> None:
    estadisticas["leidos"] += 1
    if not isinstance(bruto, dict):
        estadisticas["invalidos"] += 1
        return

    asiento_legacy = _texto(bruto.get("asiento")).strip()
    if asiento_legacy and asiento_legacy != asiento.codigo:
        estadisticas["ignorados"] += 1
        return

    nombre = _texto(bruto.get("nombre")).strip() or NOMBRE_DEFECTO
    nombre = nombre[:LONGITUD_NOMBRE]
    legacy_id = bruto.get("id")
    proyecto_id = _uuid_legacy(legacy_id) or _uuid_estable(
        "proyecto", asiento.codigo, str(legacy_id or nombre)
    )
    proyecto = db.get(Proyecto, proyecto_id)
    if proyecto is not None and proyecto.asiento_id != asiento.id:
        estadisticas["ignorados"] += 1
        return

    creado = _fecha(bruto.get("creadoEn"), utcnow())
    actualizado = _fecha(bruto.get("actualizadoEn"), creado)
    valores = {
        "nombre": nombre,
        "escala": _escala(bruto.get("escala")),
        "sistema": "ft" if bruto.get("sistema") == "ft" else "m",
        "pagina": _pagina(bruto.get("pagina")),
        "zona": _texto(bruto.get("zona")),
        "plano_id": plano.id if plano is not None else None,
        "comprobaciones": _lista(bruto.get("comprobaciones")),
        "conversacion": _lista(bruto.get("conversacion"))[-60:],
        "coordinaciones": _lista(bruto.get("coordinaciones"))[-30:],
    }
    # Las fechas solo se reescriben si el volcado las trae: sin ellas, el
    # segundo pase no debe convertir cada ejecución en un «actualizado».
    if bruto.get("creadoEn"):
        valores["creado_en"] = creado
    if bruto.get("actualizadoEn"):
        valores["actualizado_en"] = actualizado

    if proyecto is None:
        if aplicar:
            valores.setdefault("creado_en", creado)
            valores.setdefault("actualizado_en", creado)
            proyecto = Proyecto(
                id=proyecto_id, asiento_id=asiento.id, **valores
            )
            db.add(proyecto)
            db.flush()
            estadisticas["insertados"] += 1
    else:
        cambios = {
            clave: valor
            for clave, valor in valores.items()
            if getattr(proyecto, clave) != valor
        }
        if aplicar:
            if cambios:
                for clave, valor in cambios.items():
                    setattr(proyecto, clave, valor)
                estadisticas["actualizados"] += 1
            else:
                estadisticas["sin_cambios"] += 1

    identificadores["proyectos"].append(str(proyecto_id))
    clave_legacy = (
        f"{asiento.codigo}:{_texto(legacy_id or nombre)}"
    )
    _importar_mediciones(
        db,
        proyecto if proyecto is not None else _ProyectoReferencia(
            proyecto_id, asiento.id
        ),
        _lista(bruto.get("items")),
        estadisticas_mediciones,
        aplicar,
        identificadores["mediciones"],
        clave_legacy,
    )


class _ProyectoReferencia:
    """Proyecto mínimo para contar mediciones en dry-run sin escribirlo."""

    def __init__(self, proyecto_id: uuid.UUID, asiento_id: uuid.UUID) -> None:
        self.id = proyecto_id
        self.asiento_id = asiento_id


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------


def _checksum(
    asiento_codigo: str,
    recuentos: dict[str, dict[str, int]],
    identificadores: dict[str, list[str]],
) -> str:
    payload = {
        "asiento": asiento_codigo,
        "recuentos": recuentos,
        "identificadores": {
            nombre: sorted(valores)
            for nombre, valores in identificadores.items()
        },
    }
    return hashlib.sha256(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()


def importar(
    origen: str | Path,
    asiento_codigo: str,
    aplicar: bool = False,
    planos_dir: str | Path | None = None,
) -> dict[str, object]:
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")
    raiz_planos = Path(
        planos_dir or os.environ.get("PLANOS_DIR") or settings.PLANOS_DIR
    )

    stats_proyectos = _stats(("ignorados",))
    stats_mediciones = _stats()
    stats_planos = _stats(("ignorados",))
    identificadores: dict[str, list[str]] = {
        "proyectos": [],
        "mediciones": [],
        "planos": [],
    }

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == asiento_codigo))
        if asiento is None:
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")

        entradas = _leer_proyectos(origen / "proyectos")
        referenciados: set[str] = set()
        for _ruta, bruto in entradas:
            if not isinstance(bruto, dict):
                stats_proyectos["leidos"] += 1
                stats_proyectos["invalidos"] += 1
                continue
            if _texto(bruto.get("asiento")).strip() not in ("", asiento.codigo):
                # Se cuenta una sola vez, en el pase de proyectos.
                continue
            referencia = bruto.get("plano")
            if not isinstance(referencia, dict) or not referencia.get("archivo"):
                continue
            referenciados.add(Path(_texto(referencia.get("archivo"))).name)
            plano = _importar_plano(
                db,
                origen,
                asiento,
                referencia.get("archivo"),
                referencia,
                stats_planos,
                aplicar,
                raiz_planos,
                identificadores["planos"],
            )
            bruto["_plano_importado"] = plano

        # Planos huérfanos (o de otros asientos): se informan y no se copian.
        directorio_planos_origen = origen / "planos"
        if directorio_planos_origen.is_dir():
            for fichero in sorted(directorio_planos_origen.iterdir()):
                if fichero.is_file() and fichero.name not in referenciados:
                    stats_planos["ignorados"] += 1

        for _ruta, bruto in entradas:
            plano = bruto.get("_plano_importado") if isinstance(bruto, dict) else None
            _importar_proyecto(
                db,
                asiento,
                bruto,
                stats_proyectos,
                stats_mediciones,
                aplicar,
                plano,
                origen,
                identificadores,
            )

        if aplicar:
            db.commit()

    colecciones = {
        "proyectos": dict(stats_proyectos),
        "mediciones": dict(stats_mediciones),
        "planos": dict(stats_planos),
    }
    totales = {
        clave: sum(datos[clave] for datos in colecciones.values())
        for clave in ("leidos", "insertados", "actualizados", "sin_cambios", "invalidos")
    }
    return {
        "aplicar": aplicar,
        "asiento": asiento_codigo,
        "origen": str(origen),
        "colecciones": colecciones,
        "totales": totales,
        "checksum": _checksum(
            asiento_codigo,
            {
                "proyectos": {"leidos": stats_proyectos["leidos"]},
                "mediciones": {"leidos": stats_mediciones["leidos"]},
                "planos": {"leidos": stats_planos["leidos"]},
            },
            identificadores,
        ),
    }


def main(argv: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(
        description="Importa proyectos, mediciones y planos del sistema anterior."
    )
    analizador.add_argument("--origen", required=True)
    analizador.add_argument("--asiento", required=True)
    analizador.add_argument(
        "--apply",
        action="store_true",
        help="escribe de verdad (por defecto solo simula)",
    )
    analizador.add_argument(
        "--planos-dir",
        default=None,
        help="directorio destino de los binarios (por defecto PLANOS_DIR)",
    )
    argumentos = analizador.parse_args(argv)

    resultado = importar(
        argumentos.origen,
        argumentos.asiento,
        aplicar=argumentos.apply,
        planos_dir=argumentos.planos_dir,
    )
    print(json.dumps(resultado, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
