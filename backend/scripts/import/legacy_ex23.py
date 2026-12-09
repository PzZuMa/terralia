"""Orquestador de importación de datos reales del estudio (EX-23).

Uso (desde ``backend/``; dry-run por defecto):

    python scripts/import/legacy_ex23.py \
        --origen /ruta/al/data --asiento ESTU-XXXX
    python scripts/import/legacy_ex23.py --origen ... --asiento ... --apply
    python scripts/import/legacy_ex23.py --origen ... --asiento ... --audit --apply
    python scripts/import/legacy_ex23.py --origen ... --asiento ... --solo organizacion

Decisiones del paquete:

* dry-run por defecto y sin escrituras; ``--apply`` explícito (no hay
  ``--confirmar`` adicional: el backup previo es obligatorio en README-OPS y la
  bandera ya es una confirmación no interactiva);
* una transacción por importador/colección; las filas inválidas se cuentan y
  se saltan, y un error estructural aborta sin dejar escrituras parciales de
  ese importador (los importadores ya cerrados conservan lo que escribieron,
  exactamente como los paquetes EX-04…EX-11);
* el manifiesto es determinista, sin timestamps ni rutas absolutas: rutas
  relativas, bytes, sha256 de los ficheros importables, recuentos y
  exclusiones justificadas. No vuelca contenido;
* inventario completo de ``--origen``: lo no inventariado se excluye con
  motivo (no se importa por accidente);
* ``--audit`` verifica **todo** el histórico con el algoritmo legacy antes de
  importar cualquier colección; una cadena rota aborta el paquete entero;
* sin rutas HTTP, endpoint, worker, Arq/Redis ni servicio nuevo: es un CLI.

La importación real se ejecuta en el host que tiene el ``data/`` del estudio,
con la aplicación parada y un backup verificado. Aquí se prueba con fixtures.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = Path(__file__).resolve().parents[2]
for _directorio in (SCRIPT_DIR, BACKEND_DIR):
    if str(_directorio) not in sys.path:
        sys.path.insert(0, str(_directorio))

import legacy_ex23_audit as auditoria_legacy  # noqa: E402
import legacy_ex23_economia as economia_legacy  # noqa: E402
import legacy_ex23_freecad as freecad_legacy  # noqa: E402
import legacy_ex23_organizacion as organizacion_legacy  # noqa: E402
from legacy_ex23_comun import (  # noqa: E402
    CadenaLegacyRota,
    checksum,
)
from sqlalchemy import select  # noqa: E402

from app.database.base import SessionLocal  # noqa: E402
from app.models.asiento import Asiento  # noqa: E402


def _cargar(nombre: str):
    ruta = SCRIPT_DIR / f"{nombre}.py"
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


legacy_ex04 = _cargar("legacy_ex04")
legacy_ex05 = _cargar("legacy_ex05")
legacy_ex06 = _cargar("legacy_ex06")
legacy_ex07 = _cargar("legacy_ex07")
legacy_ex09 = _cargar("legacy_ex09")
legacy_ex10 = _cargar("legacy_ex10")
legacy_ex11 = _cargar("legacy_ex11")

UNIDADES = ("oficina", "economia", "estudio", "mesa", "cad", "freecad", "organizacion")
ORDEN_UNIDADES = {nombre: posicion for posicion, nombre in enumerate(UNIDADES)}

COLECCIONES_OFICINA = (
    "clientes",
    "expedientes",
    "ordenes",
    "certificaciones",
    "tareas",
    "actas",
    "licencias",
    "encargos",
    "apuntes",
    "peritaciones",
    "lecciones",
    "horas",
    "diarioobra",
)

FICHEROS_FREECAD = ("modelo.ifc", "modelo.FCStd", "informe.json", "propietario.json")

EXCLUIDOS_FICHERO = {
    "usuarios.json": (
        "secreto: credenciales no portables (PIN/hash/sal); los usuarios se "
        "recrean con seed_admin"
    ),
    "agentes.json": (
        "secreto: tokens/hashes de agentes no portables; se recrean con "
        "scripts.agentes_cli"
    ),
    "codigos.json": (
        "códigos de acceso y alta de asientos; el asiento destino debe existir "
        "(EX-01/seed)"
    ),
    "port.json": "estado efímero del proceso, no es dato de negocio",
    "sesiones.json": "secreto: sesiones y tokens de sesión",
    "modelos-bcf.json": "registro del sidecar BCF externo; no es dato de negocio",
    "politica-precio.json": (
        "política global antigua; se importa la de cada asiento desde "
        "politica-precio/<asiento>/"
    ),
    "maestro.json": "documento global antiguo migrado a maestro/<asiento>/",
    "sla.json": "documento global antiguo migrado a sla/<asiento>/",
    "backlog.json": "documento global antiguo migrado a backlog/<asiento>/",
    "acta-evaluacion.json": (
        "documento global antiguo migrado a acta-evaluacion/<asiento>/"
    ),
    "metricas-ahorro.json": "documento global antiguo sin tabla destino",
    "datos-completos.json": "volcado de exportación duplicado",
    "oficina/trazas.jsonl": "trazas propias sustituidas por el ledger de EX-02",
}

TRAZAS_USO = frozenset(
    {
        "ia-uso.jsonl",
        "chat-uso.jsonl",
        "ia-skills-uso.jsonl",
        "organizacion-uso.jsonl",
        "urbalex-uso.jsonl",
        "bcf-uso.jsonl",
        "freecad-uso.jsonl",
        "terral-uso.jsonl",
        "cad-uso.jsonl",
        "exportaciones.jsonl",
    }
)

DIRS_AGREGADOS = {
    "papelera": "datos borrados: no se resucitan",
    "certificados": "certificados de supresión: evidencia de borrado, no se reimportan",
    "documentos": "adjuntos documentales sin tabla destino en este paquete",
    "audit_roto": "copia de prueba de cadena rota; no forma parte de los datos reales",
}

SIN_DESTINO = (
    "maestro/",
    "sla/",
    "metricas-ahorro/",
    "indicadores-exito/",
)


class ErrorImportacion(Exception):
    """Fallo de una unidad de importación; el CLI lo devuelve como JSON."""

    def __init__(self, unidad: str, detalle: str) -> None:
        self.unidad = unidad
        self.detalle = detalle
        super().__init__(f"{unidad}: {detalle}")


# ---------------------------------------------------------------------------
# Ficheros y utilidades
# ---------------------------------------------------------------------------


def _sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _leer_json(ruta: Path) -> Any:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _lineas_jsonl(ruta: Path) -> int:
    try:
        return sum(1 for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip())
    except OSError:
        return 0


def _referencias_proyectos(
    origen: Path, asiento_codigo: str
) -> tuple[set[str], dict[str, tuple[str, str | None]]]:
    """Planos referenciados y clasificación de cada ``proyectos/*.json``."""
    referencias: set[str] = set()
    info: dict[str, tuple[str, str | None]] = {}
    directorio = origen / "proyectos"
    if not directorio.is_dir():
        return referencias, info
    for ruta in sorted(directorio.glob("*.json")):
        rel = ruta.relative_to(origen).as_posix()
        datos = _leer_json(ruta)
        if datos is None:
            info[rel] = ("invalido", "JSON ilegible")
            continue
        if not isinstance(datos, dict):
            info[rel] = ("invalido", "el proyecto no es un objeto")
            continue
        asiento_legacy = str(datos.get("asiento") or "").strip()
        if asiento_legacy and asiento_legacy != asiento_codigo:
            info[rel] = ("ignorado", "proyecto de otro asiento")
            continue
        info[rel] = ("incluido", None)
        plano = datos.get("plano")
        if isinstance(plano, dict) and plano.get("archivo"):
            referencias.add(Path(str(plano["archivo"])).name)
    return referencias, info


def _propietarios_freecad(origen: Path) -> dict[str, str | None]:
    propietarios: dict[str, str | None] = {}
    directorio = origen / "freecad"
    if not directorio.is_dir():
        return propietarios
    for ruta in sorted(directorio.iterdir()):
        if not ruta.is_dir():
            continue
        datos = _leer_json(ruta / "propietario.json")
        propietarios[ruta.name] = (
            str(datos.get("asiento")) if isinstance(datos, dict) and datos.get("asiento") else None
        )
    return propietarios


# ---------------------------------------------------------------------------
# Clasificación del inventario
# ---------------------------------------------------------------------------


def _clasificar(
    rel: str,
    asiento_codigo: str,
    con_auditoria: bool,
    referencias: set[str],
    info_proyectos: dict[str, tuple[str, str | None]],
    propietarios: dict[str, str | None],
) -> tuple[str, str | None, str | None, str | None]:
    partes = rel.split("/")

    if rel in EXCLUIDOS_FICHERO:
        return ("excluido", None, None, EXCLUIDOS_FICHERO[rel])
    if rel in TRAZAS_USO:
        return (
            "excluido",
            None,
            None,
            "traza operativa de uso; las tablas nuevas empiezan vacías",
        )
    for prefijo, motivo in DIRS_AGREGADOS.items():
        if rel.startswith(prefijo + "/"):
            return ("excluido", None, None, motivo)

    if rel == "audit/audit.jsonl":
        if con_auditoria:
            return ("incluido", "audit", "auditoria", None)
        return (
            "no_solicitado",
            "audit",
            "auditoria",
            "histórico no solicitado (--audit)",
        )
    if rel.startswith("audit/"):
        return ("excluido", None, None, "solo se importa audit/audit.jsonl")

    if rel.startswith("oficina/"):
        if rel == "oficina/trazas.jsonl":
            return ("excluido", None, None, EXCLUIDOS_FICHERO[rel])
        if len(partes) >= 2 and partes[1] != asiento_codigo:
            return ("ignorado", "oficina", None, "colección de otro asiento")
        if len(partes) == 3 and partes[2].endswith(".json"):
            base = partes[2][:-5]
            if base in COLECCIONES_OFICINA:
                return ("incluido", "oficina", base, None)
            if base == "estudio":
                return ("incluido", "estudio", "estudio", None)
            if base == "economia":
                return ("incluido", "economia", "economia", None)
            if base == "honorarios":
                return ("incluido", "economia", "honorarios", None)
        return ("excluido", None, None, "fuente de oficina no inventariada")

    if rel.startswith("organizacion/"):
        if len(partes) >= 2 and partes[1] != asiento_codigo:
            return ("ignorado", "organizacion", None, "organización de otro asiento")
        if len(partes) == 3:
            destinos = {
                "estado.json": "org_estado",
                "boletin.json": "org_boletin",
                "bandeja.json": "org_bandeja",
            }
            if partes[2] in destinos:
                return ("incluido", "organizacion", destinos[partes[2]], None)
        if (
            len(partes) == 4
            and partes[2] == "ciclos"
            and partes[3].endswith(".json")
        ):
            return ("incluido", "organizacion", "org_ciclos", None)
        return ("excluido", None, None, "fuente de organización no inventariada")

    if rel.startswith("acta-evaluacion/"):
        if len(partes) >= 2 and partes[1] != asiento_codigo:
            return ("ignorado", "oficina", None, "acta de otro asiento")
        if rel.endswith("/acta-evaluacion.json"):
            return ("incluido", "oficina", "acta_evaluacion", None)
        return ("excluido", None, None, "fuente de acta no inventariada")

    if rel.startswith("backlog/"):
        if len(partes) >= 2 and partes[1] != asiento_codigo:
            return ("ignorado", "oficina", None, "backlog de otro asiento")
        if rel.endswith("/backlog.json"):
            return ("incluido", "oficina", "backlog", None)
        return ("excluido", None, None, "fuente de backlog no inventariada")

    if rel == "calendario.json":
        return ("incluido", "oficina", "calendario", None)

    if rel.startswith("proyectos/"):
        if rel in info_proyectos:
            estado, motivo = info_proyectos[rel]
            if estado == "incluido":
                return ("incluido", "mesa", "proyectos", None)
            return (estado, "mesa", None, motivo)
        return ("excluido", None, None, "fichero de proyectos no inventariado")

    if rel.startswith("planos/"):
        nombre = partes[-1]
        if nombre.endswith(".meta.json"):
            dxf = nombre[: -len(".meta.json")]
            if dxf in referencias:
                return ("incluido", "cad", "planos", None)
            return ("ignorado", "cad", None, "metadatos de un DXF no referenciado")
        if nombre in referencias:
            unidad = "cad" if nombre.lower().endswith(".dxf") else "mesa"
            return ("incluido", unidad, "planos", None)
        return ("ignorado", "mesa", None, "plano huérfano (ningún proyecto lo referencia)")

    if rel.startswith("freecad/") and len(partes) >= 3:
        directorio = partes[1]
        fichero = partes[2]
        propietario = propietarios.get(directorio)
        if propietario is None:
            return ("invalido", "freecad", None, "propietario.json ausente o inválido")
        if propietario != asiento_codigo:
            return ("ignorado", "freecad", None, "modelo de otro asiento")
        if fichero in FICHEROS_FREECAD:
            return ("incluido", "freecad", "freecad_modelos", None)
        return ("excluido", "freecad", None, "fichero fuera del contrato de descargas")

    if rel.startswith("politica-precio/"):
        if len(partes) >= 2 and partes[1] != asiento_codigo:
            return ("ignorado", "economia", None, "política de otro asiento")
        if rel.endswith("/politica-precio.json"):
            return ("incluido", "economia", "politica_precio", None)
        return ("excluido", None, None, "fuente de política no inventariada")

    if rel == "codigos-diagnostico.json":
        return ("incluido", "estudio", "codigos_diagnostico", None)
    if rel == "codigos-formulario2.json":
        return ("incluido", "estudio", "codigos_formulario2", None)
    if rel in ("diagnostico-accesos.jsonl", "formulario2-accesos.jsonl"):
        return ("incluido", "estudio", "accesos", None)
    if rel.startswith("diagnostico/") and rel.endswith(".json"):
        return ("incluido", "estudio", "diagnostico", None)
    if rel.startswith("formulario2/") and rel.endswith(".json"):
        return ("incluido", "estudio", "formulario2", None)

    if rel.startswith(SIN_DESTINO):
        return ("excluido", None, None, "sin tabla destino en este paquete")
    if rel.startswith("export-") and rel.endswith(".zip"):
        return ("excluido", None, None, "paquete de exportación efímero")

    return ("excluido", None, None, "fuente no inventariada")


def _inventariar(
    origen: Path, asiento_codigo: str, con_auditoria: bool
) -> dict[str, Any]:
    referencias, info_proyectos = _referencias_proyectos(origen, asiento_codigo)
    propietarios = _propietarios_freecad(origen)

    exclusiones: list[dict[str, Any]] = []
    for nombre, motivo in DIRS_AGREGADOS.items():
        directorio = origen / nombre
        if not directorio.is_dir():
            continue
        ficheros = [ruta for ruta in directorio.rglob("*") if ruta.is_file()]
        exclusiones.append(
            {
                "ruta": nombre + "/",
                "ficheros": len(ficheros),
                "bytes": sum(ruta.stat().st_size for ruta in ficheros),
                "motivo": motivo,
            }
        )

    fichas: list[dict[str, Any]] = []
    for ruta in sorted(origen.rglob("*")):
        if not ruta.is_file():
            continue
        rel = ruta.relative_to(origen).as_posix()
        estado, unidad, destino, motivo = _clasificar(
            rel,
            asiento_codigo,
            con_auditoria,
            referencias,
            info_proyectos,
            propietarios,
        )
        ficha: dict[str, Any] = {
            "ruta": rel,
            "bytes": ruta.stat().st_size,
            "sha256": None,
            "unidad": unidad,
            "destino": destino,
            "estado": estado,
            "motivo": motivo,
            "leidos": None,
            "validos": None,
            "invalidos": None,
        }
        if estado in ("incluido", "no_solicitado"):
            ficha["sha256"] = _sha256(ruta)
            if ruta.suffix == ".json":
                datos = _leer_json(ruta)
                if isinstance(datos, list):
                    ficha["leidos"] = len(datos)
                elif isinstance(datos, dict):
                    ficha["leidos"] = 1
                if destino in ("proyectos", "diagnostico", "formulario2", "org_ciclos"):
                    if datos is None:
                        ficha["validos"] = 0
                        ficha["invalidos"] = 1
                    else:
                        ficha["validos"] = 1
                        ficha["invalidos"] = 0
            elif ruta.suffix == ".jsonl":
                ficha["leidos"] = _lineas_jsonl(ruta)
        if estado in ("excluido", "invalido", "ignorado"):
            if not any(rel.startswith(nombre + "/") for nombre in DIRS_AGREGADOS):
                exclusiones.append(
                    {
                        "ruta": rel,
                        "ficheros": 1,
                        "bytes": ficha["bytes"],
                        "motivo": motivo or estado,
                    }
                )
        fichas.append(ficha)

    fichas.sort(key=lambda ficha: ficha["ruta"])
    exclusiones.sort(key=lambda entrada: entrada["ruta"])
    total = checksum(
        {
            "asiento": asiento_codigo,
            "ficheros": [
                {
                    "ruta": ficha["ruta"],
                    "bytes": ficha["bytes"],
                    "sha256": ficha["sha256"],
                    "estado": ficha["estado"],
                    "destino": ficha["destino"],
                }
                for ficha in fichas
            ],
            "exclusiones": exclusiones,
        }
    )
    return {"ficheros": fichas, "exclusiones": exclusiones, "checksum": total}


# ---------------------------------------------------------------------------
# Ejecución de unidades
# ---------------------------------------------------------------------------


def _validar_asiento(asiento_codigo: str) -> None:
    with SessionLocal() as db:
        if (
            db.scalar(select(Asiento.id).where(Asiento.codigo == asiento_codigo))
            is None
        ):
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")


def _ejecutar_oficina(
    origen: Path, asiento_codigo: str, aplicar: bool
) -> dict[str, Any]:
    base = origen / "oficina" / asiento_codigo
    if not base.is_dir():
        return {
            "colecciones": {},
            "checksum": checksum({"oficina": "ausente"}),
        }
    r04 = legacy_ex04.importar(base, asiento_codigo, aplicar)
    r05 = legacy_ex05.importar(
        base,
        asiento_codigo,
        aplicar,
        acta_origen=(
            origen / "acta-evaluacion" / asiento_codigo / "acta-evaluacion.json"
        ),
    )
    r06 = legacy_ex06.importar(
        base,
        asiento_codigo,
        aplicar,
        backlog_origen=origen / "backlog" / asiento_codigo / "backlog.json",
        calendario_origen=origen / "calendario.json",
    )
    r07 = legacy_ex07.importar(base, asiento_codigo, aplicar)
    colecciones = {
        **r04["colecciones"],
        **r05["colecciones"],
        "acta_evaluacion": r05["acta_evaluacion"],
        **r06["colecciones"],
        "backlog": r06["backlog"],
        "calendario": r06["calendario"],
        **r07["colecciones"],
    }
    return {
        "colecciones": colecciones,
        "checksum": checksum(
            {
                "ex04": r04["checksum"],
                "ex05": r05["checksum"],
                "ex06": r06["checksum"],
                "ex07": r07["checksum"],
            }
        ),
    }


def _ejecutar_unidad(
    unidad: str,
    origen: Path,
    asiento_codigo: str,
    aplicar: bool,
) -> dict[str, Any]:
    if unidad == "oficina":
        return _ejecutar_oficina(origen, asiento_codigo, aplicar)
    if unidad == "economia":
        return economia_legacy.importar_economia(origen, asiento_codigo, aplicar)
    if unidad == "estudio":
        resultado = legacy_ex09.importar(origen, asiento_codigo, aplicar)
        return {
            "colecciones": resultado["colecciones"],
            "checksum": resultado["checksum"],
        }
    if unidad == "mesa":
        resultado = legacy_ex10.importar(origen, asiento_codigo, aplicar)
        return {
            "colecciones": resultado["colecciones"],
            "checksum": resultado["checksum"],
        }
    if unidad == "cad":
        resultado = legacy_ex11.importar(origen, asiento_codigo, aplicar)
        return {
            "colecciones": resultado["colecciones"],
            "checksum": resultado["checksum"],
        }
    if unidad == "freecad":
        resultado = freecad_legacy.importar_freecad(
            origen, asiento_codigo, aplicar
        )
        return {
            "colecciones": resultado["colecciones"],
            "checksum": resultado["checksum"],
        }
    if unidad == "organizacion":
        resultado = organizacion_legacy.importar_organizacion(
            origen, asiento_codigo, aplicar
        )
        return {
            "colecciones": resultado["colecciones"],
            "checksum": resultado["checksum"],
        }
    raise ValueError(f"unidad desconocida: {unidad}")


# ---------------------------------------------------------------------------
# Manifiesto
# ---------------------------------------------------------------------------


def _sumar(colecciones: dict[str, Any]) -> dict[str, int]:
    claves = (
        "leidos",
        "insertados",
        "actualizados",
        "sin_cambios",
        "invalidos",
        "adjuntos",
        "adjuntos_invalidos",
        "duplicados",
        "ignorados",
        "ficheros",
        "ficheros_copiados",
        "ficheros_excluidos",
    )
    totales = {clave: 0 for clave in claves}
    for datos in colecciones.values():
        if not isinstance(datos, dict):
            continue
        for estadisticas in datos.values():
            if not isinstance(estadisticas, dict):
                continue
            for clave in claves:
                valor = estadisticas.get(clave)
                if isinstance(valor, int) and not isinstance(valor, bool):
                    totales[clave] += valor
    return totales


def _anotar(
    fichas: list[dict[str, Any]], colecciones: dict[str, Any]
) -> None:
    for ficha in fichas:
        if ficha["estado"] != "incluido":
            continue
        unidad = ficha["unidad"]
        destino = ficha["destino"]
        datos = colecciones.get(unidad) or {}
        estadisticas = datos.get(destino) if isinstance(datos, dict) else None
        if not isinstance(estadisticas, dict):
            continue
        if destino in (
            "proyectos",
            "diagnostico",
            "formulario2",
            "org_ciclos",
            "planos",
            "freecad_modelos",
            "accesos",
        ):
            # Varios ficheros por colección: el detalle exacto queda en el
            # agregado de ``colecciones``; el fichero conserva sus recuentos
            # básicos de inventario.
            continue
        ficha["leidos"] = estadisticas.get("leidos")
        invalidos = estadisticas.get("invalidos") or 0
        ficha["invalidos"] = invalidos
        if ficha["leidos"] is not None:
            ficha["validos"] = max(0, ficha["leidos"] - invalidos)


def _marcar_no_solicitado(
    fichas: list[dict[str, Any]],
    seleccionadas: list[str],
    audit_solicitada: bool,
) -> None:
    """Marca como ``no_solicitado`` lo que ``--solo`` deja fuera.

    El checksum total ya se calculó sobre la clasificación de la fuente, así
    que esta marca de ejecución no lo altera.
    """
    pedidas = set(seleccionadas)
    for ficha in fichas:
        if ficha["estado"] not in ("incluido", "no_solicitado"):
            continue
        if ficha["unidad"] == "audit":
            if not audit_solicitada:
                ficha["estado"] = "no_solicitado"
                ficha["motivo"] = "histórico no solicitado (--audit)"
            continue
        if ficha["unidad"] not in pedidas:
            ficha["estado"] = "no_solicitado"
            ficha["motivo"] = "unidad no solicitada (--solo)"


@contextmanager
def _entorno_directorios(
    planos_dir: str | Path | None,
    freecad_dir: str | Path | None,
    diario_dir: str | Path | None,
):
    claves = {
        "PLANOS_DIR": planos_dir,
        "FREECAD_DIR": freecad_dir,
        "DIARIO_ADJUNTOS_DIR": diario_dir,
    }
    previos = {clave: os.environ.get(clave) for clave in claves}
    try:
        for clave, valor in claves.items():
            if valor is not None:
                os.environ[clave] = str(valor)
        yield
    finally:
        for clave, valor in previos.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor


def _normalizar_unidades(
    unidades: Any, con_auditoria: bool
) -> tuple[list[str], bool]:
    if unidades is None:
        seleccionadas = list(UNIDADES)
    elif isinstance(unidades, str):
        seleccionadas = [parte.strip() for parte in unidades.split(",") if parte.strip()]
    else:
        seleccionadas = [str(parte).strip() for parte in unidades if str(parte).strip()]

    audit = con_auditoria
    limpias: list[str] = []
    for unidad in seleccionadas:
        if unidad == "audit":
            audit = True
            continue
        if unidad not in UNIDADES:
            raise ValueError(
                f"unidad desconocida: {unidad}; válidas: {', '.join(UNIDADES)}, audit"
            )
        if unidad not in limpias:
            limpias.append(unidad)
    limpias.sort(key=lambda nombre: ORDEN_UNIDADES[nombre])
    return limpias, audit


def importar(
    origen: str | Path,
    asiento_codigo: str,
    aplicar: bool = False,
    unidades: Any = None,
    con_auditoria: bool = False,
    planos_dir: str | Path | None = None,
    freecad_dir: str | Path | None = None,
    diario_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Importa el ``data/`` del asiento. Sin ``aplicar=True`` no escribe."""
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")
    seleccionadas, audit_solicitada = _normalizar_unidades(
        unidades, con_auditoria
    )
    _validar_asiento(asiento_codigo)

    if audit_solicitada:
        ruta_audit = origen / "audit" / "audit.jsonl"
        if not ruta_audit.is_file():
            raise FileNotFoundError(
                "no existe audit/audit.jsonl (se pidió --audit)"
            )
        verificacion = auditoria_legacy.verificar_cadena_legacy(
            auditoria_legacy.cargar_lineas(ruta_audit)
        )
        if not verificacion["ok"]:
            raise CadenaLegacyRota(
                verificacion["roto_en"],
                verificacion.get("motivo", "desconocido"),
                "audit/audit.jsonl",
            )

    inventario = _inventariar(origen, asiento_codigo, audit_solicitada)
    _marcar_no_solicitado(
        inventario["ficheros"], seleccionadas, audit_solicitada
    )

    colecciones: dict[str, Any] = {}
    checksums: dict[str, str] = {}
    auditoria_resultado = None

    with _entorno_directorios(planos_dir, freecad_dir, diario_dir):
        for unidad in seleccionadas:
            try:
                resultado = _ejecutar_unidad(
                    unidad, origen, asiento_codigo, aplicar
                )
            except CadenaLegacyRota:
                raise
            except Exception as exc:
                raise ErrorImportacion(unidad, str(exc)) from exc
            if resultado.get("colecciones"):
                colecciones[unidad] = resultado["colecciones"]
            checksums[unidad] = resultado["checksum"]

        if audit_solicitada:
            try:
                auditoria_resultado = auditoria_legacy.importar_auditoria(
                    origen, asiento_codigo, aplicar=aplicar
                )
            except CadenaLegacyRota:
                raise
            except Exception as exc:
                raise ErrorImportacion("audit", str(exc)) from exc
            checksums["audit"] = auditoria_resultado["checksum"]

    _anotar(inventario["ficheros"], colecciones)

    totales = _sumar(colecciones)
    totales["ficheros"] = len(inventario["ficheros"])
    totales["bytes"] = sum(ficha["bytes"] for ficha in inventario["ficheros"])
    totales["excluidos"] = sum(
        entrada["ficheros"] for entrada in inventario["exclusiones"]
    )
    if auditoria_resultado is not None:
        for clave in (
            "leidos",
            "insertados",
            "actualizados",
            "sin_cambios",
            "invalidos",
        ):
            valor = auditoria_resultado.get(clave)
            if isinstance(valor, int) and not isinstance(valor, bool):
                totales[clave] = totales.get(clave, 0) + valor

    return {
        "ok": True,
        "paquete": "EX-23",
        "version": 1,
        "asiento": asiento_codigo,
        "aplicar": aplicar,
        "unidades": seleccionadas,
        "con_auditoria": audit_solicitada,
        "origen": ".",
        "ficheros": inventario["ficheros"],
        "exclusiones": inventario["exclusiones"],
        "colecciones": colecciones,
        "checksums": {
            "por_unidad": checksums,
            "total": inventario["checksum"],
        },
        "auditoria": auditoria_resultado,
        "totales": totales,
        "errores": [],
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _escribir_manifiesto(ruta: str | Path, manifiesto: dict[str, Any]) -> None:
    destino = Path(ruta)
    texto = json.dumps(
        manifiesto, ensure_ascii=False, sort_keys=True, indent=2
    ) + "\n"
    destino.write_text(texto, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(
        description="Importa los datos reales del estudio (EX-23), por asiento."
    )
    analizador.add_argument("--origen", required=True, type=Path)
    analizador.add_argument("--asiento", required=True)
    analizador.add_argument(
        "--apply",
        action="store_true",
        help="escribe de verdad; sin esta opción solo simula (dry-run)",
    )
    analizador.add_argument(
        "--solo",
        default=None,
        help=(
            "unidades separadas por comas: "
            + ", ".join(UNIDADES)
            + ", audit (por defecto todas)"
        ),
    )
    analizador.add_argument(
        "--audit",
        action="store_true",
        help="re-encadena audit/audit.jsonl al ledger (verifica antes)",
    )
    analizador.add_argument("--planos-dir", default=None)
    analizador.add_argument("--freecad-dir", default=None)
    analizador.add_argument("--diario-dir", default=None)
    analizador.add_argument(
        "--manifiesto",
        default=None,
        help="escribe además el manifiesto JSON en esta ruta (fuera de --origen)",
    )
    argumentos = analizador.parse_args(argv)

    if argumentos.manifiesto is not None:
        destino = Path(argumentos.manifiesto).resolve()
        try:
            destino.relative_to(argumentos.origen.resolve())
        except ValueError:
            pass
        else:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": {
                            "codigo": "MANIFIESTO_EN_ORIGEN",
                            "detalle": "el manifiesto no puede escribirse dentro de --origen",
                        },
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
            return 2

    try:
        manifiesto = importar(
            argumentos.origen,
            argumentos.asiento,
            aplicar=argumentos.apply,
            unidades=argumentos.solo,
            con_auditoria=argumentos.audit,
            planos_dir=argumentos.planos_dir,
            freecad_dir=argumentos.freecad_dir,
            diario_dir=argumentos.diario_dir,
        )
    except CadenaLegacyRota as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": {
                        "codigo": "CADENA_LEGACY_ROTA",
                        "detalle": exc.motivo,
                    },
                    "roto_en": exc.roto_en,
                    "fichero": exc.fichero,
                },
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
        )
        return 2
    except ErrorImportacion as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": {
                        "codigo": "IMPORTACION_FALLIDA",
                        "unidad": exc.unidad,
                        "detalle": exc.detalle,
                    },
                },
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
        )
        return 2
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": {
                        "codigo": "ENTRADA_INVALIDA",
                        "detalle": str(exc),
                    },
                },
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
        )
        return 2
    except Exception as exc:  # noqa: BLE001 - el CLI no debe volcar trazas
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": {
                        "codigo": "ERROR_INTERNO",
                        "detalle": type(exc).__name__,
                    },
                },
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
        )
        return 1

    if argumentos.manifiesto is not None:
        try:
            _escribir_manifiesto(argumentos.manifiesto, manifiesto)
        except OSError as exc:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": {
                            "codigo": "MANIFIESTO_NO_ESCRIBIBLE",
                            "detalle": type(exc).__name__,
                        },
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
            return 2

    print(json.dumps(manifiesto, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
