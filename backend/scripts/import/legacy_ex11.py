"""Importación idempotente de DXF y vínculo al proyecto (EX-11).

Uso (desde ``backend/``; dry-run por defecto):

    python scripts/import/legacy_ex11.py --origen ../datos --asiento ESTU-1
    python scripts/import/legacy_ex11.py --origen ../datos --asiento ESTU-1 --apply

``--origen`` es la raíz de datos del sistema anterior:

    <origen>/proyectos/<id>.json
    <origen>/planos/<archivo>.dxf
    <origen>/planos/<archivo>.dxf.meta.json

Decisiones de adaptación:

* solo se leen DXF referenciados por proyectos **del asiento**;
* el meta (``asiento``, ``original``, ``unidadesIndicadas``, ``dwg``) manda:
  un DXF de otro asiento se ignora y uno inválido se informa;
* el binario se registra en ``planos`` con nombre UUID **estable** derivado del
  sha256 (segundo pase sin copias nuevas) y se parsea a ``cad_dxf`` con las
  unidades forzadas del meta o ``$INSUNITS``;
* el proyecto ya importado por EX-10 se localiza por su id del legacy o
  ``uuid5`` y se le remapea el ``plano``; si no existe se informa en
  ``sin_importar``;
* no se importan huérfanos, ``data/audit`` (EX-23) ni snapshots. La importación
  real de ``data/`` sigue siendo EX-23.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import settings  # noqa: E402
from app.database.base import SessionLocal  # noqa: E402
from app.models.asiento import Asiento  # noqa: E402
from app.models.cad_ex11 import CadDxf  # noqa: E402
from app.models.mesa_ex10 import Plano, Proyecto  # noqa: E402
from app.services.cad_dxf import (  # noqa: E402
    FACTORES,
    ErrorDxf,
    parsear_dxf,
)

NAMESPACE = uuid.NAMESPACE_URL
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


def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor)


def _uuid_legacy(valor: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        return None


def _uuid_estable(*partes: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, "terralia:ex10:" + ":".join(partes))


def _uuid_plano(codigo: str, sha256: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"terralia:ex11:plano:{codigo}:{sha256}")


def _leer_json(ruta: Path) -> Any:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _meta(ruta_dxf: Path) -> dict[str, Any] | None:
    datos = _leer_json(ruta_dxf.with_name(ruta_dxf.name + ".meta.json"))
    return datos if isinstance(datos, dict) else None


def _proyecto_de(
    db: Session, bruto: dict[str, Any], asiento: Asiento
) -> Proyecto | None:
    legacy_id = bruto.get("id")
    nombre = _texto(bruto.get("nombre")).strip() or "Proyecto sin nombre"
    proyecto_id = _uuid_legacy(legacy_id) or _uuid_estable(
        "proyecto", asiento.codigo, str(legacy_id or nombre)
    )
    proyecto = db.get(Proyecto, proyecto_id)
    if proyecto is None or proyecto.asiento_id != asiento.id:
        return None
    return proyecto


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


def _leer_referencias(
    origen: Path, asiento_codigo: str
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    proyectos: list[dict[str, Any]] = []
    referencias: dict[str, list[dict[str, Any]]] = {}
    directorio = origen / "proyectos"
    if not directorio.is_dir():
        return proyectos, referencias
    for ruta in sorted(directorio.glob("*.json")):
        bruto = _leer_json(ruta)
        if not isinstance(bruto, dict):
            continue
        if _texto(bruto.get("asiento")).strip() not in ("", asiento_codigo):
            continue
        proyectos.append(bruto)
        referencia = bruto.get("plano")
        if not isinstance(referencia, dict):
            continue
        archivo = Path(_texto(referencia.get("archivo"))).name
        if not archivo.lower().endswith(".dxf"):
            continue
        referencias.setdefault(archivo, []).append(bruto)
    return proyectos, referencias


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

    stats_proyectos = _stats(("sin_importar",))
    stats_planos = _stats(("ignorados",))
    identificadores: dict[str, list[str]] = {
        "proyectos": [],
        "planos": [],
        "sha256": [],
    }

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == asiento_codigo))
        if asiento is None:
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")

        proyectos, referencias = _leer_referencias(origen, asiento_codigo)
        stats_proyectos["leidos"] = len(proyectos)

        for archivo, vinculados in referencias.items():
            stats_planos["leidos"] += 1
            ruta_dxf = origen / "planos" / archivo
            meta = _meta(ruta_dxf)
            if meta is None:
                stats_planos["invalidos"] += 1
                continue
            if _texto(meta.get("asiento")).strip() != asiento_codigo:
                stats_planos["ignorados"] += 1
                continue
            if meta.get("dwg"):
                stats_planos["invalidos"] += 1
                continue
            if not ruta_dxf.is_file():
                stats_planos["invalidos"] += 1
                continue
            contenido = ruta_dxf.read_bytes()
            indicadas = _texto(meta.get("unidadesIndicadas")).strip() or None
            unidades = indicadas if indicadas in FACTORES else None
            try:
                documento = parsear_dxf(contenido, unidades)
            except ErrorDxf:
                stats_planos["invalidos"] += 1
                continue

            sha256 = hashlib.sha256(contenido).hexdigest()
            identificadores["sha256"].append(sha256)
            plano_id = _uuid_plano(asiento_codigo, sha256)
            archivo_nuevo = f"{plano_id}.dxf"
            plano = db.get(Plano, plano_id)
            if plano is None:
                plano = db.scalar(
                    select(Plano).where(Plano.archivo == archivo_nuevo)
                )
            if plano is None:
                if aplicar:
                    raiz_planos.mkdir(parents=True, exist_ok=True)
                    (raiz_planos / archivo_nuevo).write_bytes(contenido)
                    plano = Plano(
                        id=plano_id,
                        asiento_id=asiento.id,
                        archivo=archivo_nuevo,
                        tipo="application/dxf",
                        original=_texto(meta.get("original") or archivo)[
                            :LONGITUD_ORIGINAL
                        ]
                        or None,
                        bytes=len(contenido),
                        sha256=sha256,
                    )
                    db.add(plano)
                    db.flush()
                    db.add(
                        CadDxf(
                            plano_id=plano.id,
                            asiento_id=asiento.id,
                            unidades=documento["unidades"],
                            geometria={
                                clave: documento[clave]
                                for clave in (
                                    "version",
                                    "extents",
                                    "capas",
                                    "geometria",
                                    "textos",
                                    "recintos",
                                    "bloques",
                                    "motor",
                                )
                            },
                            resumen=documento["resumen"],
                            avisos=documento["avisos"],
                            unidades_indicadas=unidades,
                        )
                    )
                    stats_planos["insertados"] += 1
            else:
                cad = db.get(CadDxf, plano.id)
                if cad is None:
                    if aplicar:
                        db.add(
                            CadDxf(
                                plano_id=plano.id,
                                asiento_id=asiento.id,
                                unidades=documento["unidades"],
                                geometria={
                                    clave: documento[clave]
                                    for clave in (
                                        "version",
                                        "extents",
                                        "capas",
                                        "geometria",
                                        "textos",
                                        "recintos",
                                        "bloques",
                                        "motor",
                                    )
                                },
                                resumen=documento["resumen"],
                                avisos=documento["avisos"],
                                unidades_indicadas=unidades,
                            )
                        )
                        stats_planos["insertados"] += 1
                else:
                    stats_planos["sin_cambios"] += 1

            if plano is not None:
                identificadores["planos"].append(str(plano.id))

            for bruto in vinculados:
                proyecto = _proyecto_de(db, bruto, asiento)
                if proyecto is None:
                    stats_proyectos["sin_importar"] += 1
                    continue
                if plano is not None and proyecto.plano_id != plano.id:
                    if aplicar:
                        proyecto.plano_id = plano.id
                    stats_proyectos["actualizados"] += 1
                else:
                    stats_proyectos["sin_cambios"] += 1
                identificadores["proyectos"].append(str(proyecto.id))

        # Proyectos del asiento sin DXF referenciado: solo se cuentan.
        for bruto in proyectos:
            referencia = bruto.get("plano")
            if not isinstance(referencia, dict):
                continue
            archivo = Path(_texto(referencia.get("archivo"))).name
            if not archivo.lower().endswith(".dxf"):
                continue
            if archivo in referencias:
                continue
            proyecto = _proyecto_de(db, bruto, asiento)
            if proyecto is None:
                stats_proyectos["sin_importar"] += 1

        # Huérfanos: no se importan.
        directorio_planos = origen / "planos"
        if directorio_planos.is_dir():
            for fichero in sorted(directorio_planos.glob("*.dxf")):
                if fichero.name not in referencias:
                    stats_planos["ignorados"] += 1

        if aplicar:
            db.commit()

    colecciones = {
        "proyectos": dict(stats_proyectos),
        "planos": dict(stats_planos),
    }
    return {
        "aplicar": aplicar,
        "asiento": asiento_codigo,
        "origen": str(origen),
        "colecciones": colecciones,
        "totales": {
            clave: sum(datos[clave] for datos in colecciones.values())
            for clave in (
                "leidos",
                "insertados",
                "actualizados",
                "sin_cambios",
                "invalidos",
            )
        },
        "checksum": _checksum(
            asiento_codigo,
            {
                "proyectos": {"leidos": stats_proyectos["leidos"]},
                "planos": {"leidos": stats_planos["leidos"]},
            },
            identificadores,
        ),
    }


def main(argv: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(
        description="Importa DXF del sistema anterior y los vincula a proyectos."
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
    sys.exit(main())
