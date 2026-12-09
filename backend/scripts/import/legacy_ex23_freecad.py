"""Importación de modelos FreeCAD del asiento (EX-23).

Fuente del sistema anterior: ``freecad/<id>/`` con ``modelo.ifc``,
``modelo.FCStd``, ``informe.json`` y ``propietario.json``. Solo se importan
los modelos cuyo ``propietario.asiento`` coincide con el asiento pedido.

* ``informe.json`` -> ``freecad_modelos.informe`` (JSONB);
* los tres ficheros del contrato se copian a ``FREECAD_DIR/<id>/`` con
  validación de firma (``ISO-10303-21`` para IFC y ``PK`` para FCStd);
* ``planta.svg`` y cualquier otro fichero no se copian (el contrato de
  descargas solo sirve los tres primeros);
* un modelo sin propietario, sin informe válido o con artefactos rotos se
  cuenta como inválido; no se crea una fila a medias;
* ids legacy UUID conservados y ``uuid5`` estable si el directorio no era un
  UUID. El segundo pase no duplica ni reescribe sin cambios.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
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
    id_legacy,
    leer_json,
    stats,
    texto,
)
from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.database.base import SessionLocal  # noqa: E402
from app.database.rls import apply_tenant_context  # noqa: E402
from app.models.asiento import Asiento  # noqa: E402
from app.models.cad_ex11 import FreecadModelo  # noqa: E402

FICHEROS = ("modelo.ifc", "modelo.FCStd", "informe.json")
MAX_NOMBRE = 120
MAX_INFORME = 1048576


def _directorio_destino(explícito: str | Path | None) -> Path:
    import os

    return Path(
        explícito
        or os.environ.get("FREECAD_DIR")
        or settings.FREECAD_DIR
    )


def _sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _leer_modelo(directorio: Path, asiento_codigo: str) -> dict[str, Any] | None:
    propietario = leer_json(directorio / "propietario.json")
    if not isinstance(propietario, dict):
        raise Invalido("propietario.json ausente o inválido")
    if texto(propietario.get("asiento")) != asiento_codigo:
        return None

    informe = leer_json(directorio / "informe.json")
    if not isinstance(informe, dict) or informe.get("ok") is not True:
        raise Invalido("informe.json ausente, inválido o sin ok")

    rutas = {}
    for nombre in FICHEROS:
        ruta = directorio / nombre
        if not ruta.is_file():
            raise Invalido(f"falta {nombre}")
        contenido = ruta.read_bytes()
        if nombre == "modelo.ifc" and not contenido.startswith(b"ISO-10303-21"):
            raise Invalido("modelo.ifc sin firma ISO-10303-21")
        if nombre == "modelo.FCStd" and not contenido.startswith(b"PK"):
            raise Invalido("modelo.FCStd sin firma ZIP")
        rutas[nombre] = ruta

    identificador = id_legacy(
        directorio.name, asiento_codigo, "freecad", indice=None
    )
    nombre = (
        texto(informe.get("nombre"), MAX_NOMBRE)
        or texto(propietario.get("nombre"), MAX_NOMBRE)
        or f"Modelo FreeCAD {identificador}"
    )
    nombre = nombre.strip()[:MAX_NOMBRE]
    if not nombre:
        raise Invalido("nombre vacío")
    return {
        "id": identificador,
        "nombre": nombre,
        "informe": informe,
        "rutas": rutas,
    }


def _copiar_modelo(
    registro: dict[str, Any], raiz: Path, existente: bool
) -> tuple[int, bool]:
    """Copia los tres ficheros; devuelve (copiados, hubo_cambios)."""
    destino = raiz / str(registro["id"])
    creado = not destino.exists()
    try:
        if creado:
            destino.mkdir(parents=True, exist_ok=True)
        copiados = 0
        cambios = False
        for nombre, origen in registro["rutas"].items():
            objetivo = destino / nombre
            if objetivo.is_file() and objetivo.resolve() == origen.resolve():
                continue
            if (
                objetivo.is_file()
                and objetivo.stat().st_size == origen.stat().st_size
                and existente
            ):
                continue
            shutil.copyfile(origen, objetivo)
            copiados += 1
            cambios = True
        return copiados, cambios
    except Exception:
        if creado:
            shutil.rmtree(destino, ignore_errors=True)
        raise


def importar_freecad(
    origen: str | Path,
    asiento_codigo: str,
    aplicar: bool = False,
    freecad_dir: str | Path | None = None,
) -> dict[str, Any]:
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")
    raiz = _directorio_destino(freecad_dir)
    directorio_origen = origen / "freecad"

    stats_modelos = stats(("ignorados", "ficheros", "ficheros_copiados", "ficheros_excluidos"))
    identificadores: list[str] = []
    hashes: list[str] = []

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == asiento_codigo))
        if asiento is None:
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")

        if aplicar:
            apply_tenant_context(db, asiento.id)

        entradas = []
        if directorio_origen.is_dir():
            for directorio in sorted(
                ruta for ruta in directorio_origen.iterdir() if ruta.is_dir()
            ):
                stats_modelos["leidos"] += 1
                try:
                    registro = _leer_modelo(directorio, asiento_codigo)
                except Invalido:
                    stats_modelos["invalidos"] += 1
                    continue
                if registro is None:
                    stats_modelos["ignorados"] += 1
                    continue
                entradas.append((directorio, registro))
                for nombre in FICHEROS:
                    stats_modelos["ficheros"] += 1
                    hashes.append(f"{registro['id']}:{nombre}:{_sha256(registro['rutas'][nombre])}")
                for fichero in directorio.iterdir():
                    if fichero.is_file() and fichero.name not in FICHEROS:
                        stats_modelos["ficheros_excluidos"] += 1

        for _directorio, registro in entradas:
            existente = db.get(FreecadModelo, registro["id"])
            if existente is not None and existente.asiento_id != asiento.id:
                stats_modelos["ignorados"] += 1
                continue

            if existente is None:
                if aplicar:
                    modelo = FreecadModelo(
                        id=registro["id"],
                        asiento_id=asiento.id,
                        nombre=registro["nombre"],
                        informe=registro["informe"],
                    )
                    db.add(modelo)
                    db.flush()
                    _copiar_modelo(registro, raiz, existente=False)
                    stats_modelos["insertados"] += 1
            else:
                cambios = {
                    "nombre": registro["nombre"],
                    "informe": registro["informe"],
                }
                cambios = {
                    clave: valor
                    for clave, valor in cambios.items()
                    if getattr(existente, clave) != valor
                }
                if aplicar:
                    for clave, valor in cambios.items():
                        setattr(existente, clave, valor)
                    copiados, ficheros_cambiados = _copiar_modelo(
                        registro, raiz, existente=True
                    )
                    stats_modelos["ficheros_copiados"] += copiados
                    if cambios or ficheros_cambiados:
                        db.flush()
                        stats_modelos["actualizados"] += 1
                    else:
                        stats_modelos["sin_cambios"] += 1
            identificadores.append(str(registro["id"]))

        if aplicar:
            db.commit()

    return {
        "aplicar": aplicar,
        "asiento": asiento_codigo,
        "colecciones": {"freecad_modelos": stats_modelos},
        "totales": {
            clave: stats_modelos[clave]
            for clave in (
                "leidos",
                "insertados",
                "actualizados",
                "sin_cambios",
                "invalidos",
                "ignorados",
            )
        },
        "checksum": checksum(
            {
                "asiento": asiento_codigo,
                "modelos": sorted(identificadores),
                "ficheros": sorted(hashes),
            }
        ),
    }
