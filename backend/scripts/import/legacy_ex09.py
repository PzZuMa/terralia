"""Importación idempotente de estudio, formularios y accesos (EX-09).

Uso (desde ``backend/``; dry-run por defecto):

    python scripts/import/legacy_ex09.py --origen ../datos --asiento ESTU-1
    python scripts/import/legacy_ex09.py --origen ../datos --asiento ESTU-1 --apply

``--origen`` es la raíz de datos del sistema anterior:

    <origen>/oficina/<asiento>/estudio.json
    <origen>/codigos-diagnostico.json
    <origen>/codigos-formulario2.json
    <origen>/diagnostico/<codigo>.json
    <origen>/diagnostico/archivo/<codigo>.respuestas-<fecha>.json
    <origen>/formulario2/<codigo>.json
    <origen>/diagnostico-accesos.jsonl
    <origen>/formulario2-accesos.jsonl

Decisiones de adaptación:

* ``oficina/trazas.jsonl`` **no** se importa: el ledger de EX-02 lo sustituye.
* Los accesos históricos se importan con ``origen='importado'`` y conservan su
  marca de tiempo, para no mezclarlos con los nuevos (``origen='api'``).
  ``--no-accesos`` los deja para EX-23 si se prefiere.
* Las rondas archivadas del diagnóstico se numeran (``ronda``) por orden de
  fichero; la ronda vigente es ``archivada=false`` y ``ronda=0``.
* El asiento debe existir (EX-04 importado antes); no se inventan asientos.
* Dry-run por defecto, checksum estable de recuentos e identificadores y
  upsert idempotente: el segundo pase no inserta ni reescribe.

La importación real de los datos del estudio es EX-23: este script solo deja el
mecanismo probado, sin tocar ``data/`` ni ``.env``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database.base import SessionLocal  # noqa: E402
from app.models.asiento import Asiento, utcnow  # noqa: E402
from app.models.estudio_ex09 import (  # noqa: E402
    DiagnosticoCodigo,
    DiagnosticoRespuesta,
    EstudioDatos,
    Formulario2Codigo,
    Formulario2Respuesta,
    FormularioAcceso,
)

CAMPOS_ESTUDIO = (
    "nombre",
    "cif",
    "direccion",
    "telefono",
    "email",
    "colegiado",
    "poliza_rc",
    "iban",
)
FORMULARIOS_ACCESOS = ("diagnostico", "formulario2")
ORIGEN_IMPORTADO = "importado"


def _stats() -> dict[str, int]:
    return {
        "leidos": 0,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------


def _leer_json(ruta: Path) -> Any | None:
    if not ruta.exists():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "INVALIDO"


def _leer_jsonl(ruta: Path) -> list[Any]:
    if not ruta.exists():
        return []
    salida: list[Any] = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea:
            continue
        try:
            salida.append(json.loads(linea))
        except json.JSONDecodeError:
            salida.append("INVALIDO")
    return salida


def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor)


def _fecha(valor: Any) -> datetime | None:
    if not isinstance(valor, str) or not valor.strip():
        return None
    try:
        convertida = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return None
    return convertida if convertida.tzinfo else convertida.replace(tzinfo=UTC)


# ---------------------------------------------------------------------------
# Upsert
# ---------------------------------------------------------------------------


def _upsert(
    db: Session,
    modelo,
    filtros: dict[str, Any],
    valores: dict[str, Any],
    stats: dict[str, int],
    aplicar: bool,
    actualizar_marca: bool = True,
) -> None:
    existente = db.scalar(select(modelo).filter_by(**filtros))
    if existente is None:
        if aplicar:
            db.add(modelo(**{**filtros, **valores}))
            db.flush()
            stats["insertados"] += 1
        return
    if not aplicar:
        return

    cambios = {
        clave: valor
        for clave, valor in valores.items()
        if getattr(existente, clave) != valor
    }
    if cambios:
        for clave, valor in cambios.items():
            setattr(existente, clave, valor)
        if actualizar_marca and hasattr(existente, "actualizado_en"):
            existente.actualizado_en = utcnow()
        db.flush()
        stats["actualizados"] += 1
    else:
        stats["sin_cambios"] += 1


# ---------------------------------------------------------------------------
# Estudio
# ---------------------------------------------------------------------------


def _ruta_estudio(origen: Path, asiento_codigo: str) -> Path:
    directa = origen / "oficina" / asiento_codigo / "estudio.json"
    if directa.exists():
        return directa
    return origen / "estudio.json"


def _importar_estudio(
    db: Session,
    origen: Path,
    asiento: Asiento,
    stats: dict[str, int],
    aplicar: bool,
) -> list[str]:
    ruta = _ruta_estudio(origen, asiento.codigo)
    if not ruta.exists():
        return []
    stats["leidos"] += 1
    crudo = _leer_json(ruta)
    if not isinstance(crudo, dict):
        stats["invalidos"] += 1
        return []

    nombre = _texto(crudo.get("nombre")).strip()
    if not nombre:
        stats["invalidos"] += 1
        return []

    valores = {"nombre": nombre}
    for campo in CAMPOS_ESTUDIO[1:]:
        # El contrato del formulario usa ``polizaRc``; se acepta también el
        # nombre de columna por si el volcado viene normalizado.
        clave = "polizaRc" if campo == "poliza_rc" else campo
        if clave not in crudo and campo in crudo:
            clave = campo
        valores[campo] = _texto(crudo.get(clave))
    _upsert(
        db,
        EstudioDatos,
        {"asiento_id": asiento.id},
        valores,
        stats,
        aplicar,
    )
    return [asiento.codigo]


# ---------------------------------------------------------------------------
# Códigos
# ---------------------------------------------------------------------------


def _entradas_codigos(crudo: Any) -> list[Any]:
    if isinstance(crudo, dict):
        return crudo.get("codigos") or []
    if isinstance(crudo, list):
        return crudo
    return []


def _importar_codigos(
    db: Session,
    origen: Path,
    nombre_fichero: str,
    modelo,
    stats: dict[str, int],
    aplicar: bool,
) -> list[str]:
    ruta = origen / nombre_fichero
    if not ruta.exists():
        return []
    crudo = _leer_json(ruta)
    if crudo == "INVALIDO":
        stats["invalidos"] += 1
        return []
    codigos: list[str] = []
    for entrada in _entradas_codigos(crudo):
        stats["leidos"] += 1
        if not isinstance(entrada, dict):
            stats["invalidos"] += 1
            continue
        codigo = _texto(entrada.get("codigo")).strip().upper()
        if not codigo:
            stats["invalidos"] += 1
            continue
        empresa = _texto(entrada.get("empresa")) or codigo
        rol = _texto(entrada.get("rol")) or "empresa"
        _upsert(
            db,
            modelo,
            {"codigo": codigo},
            {"empresa": empresa, "rol": rol},
            stats,
            aplicar,
        )
        codigos.append(codigo)
    return codigos


# ---------------------------------------------------------------------------
# Respuestas
# ---------------------------------------------------------------------------


def _ficheros_json(directorio: Path) -> list[Path]:
    if not directorio.is_dir():
        return []
    return sorted(
        ruta for ruta in directorio.iterdir() if ruta.is_file() and ruta.suffix == ".json"
    )


def _importar_diagnostico(
    db: Session,
    origen: Path,
    stats: dict[str, int],
    aplicar: bool,
) -> tuple[list[str], int, int]:
    directorio = origen / "diagnostico"
    identificadores: list[str] = []
    vigentes = 0
    archivadas = 0

    for ruta in _ficheros_json(directorio):
        stats["leidos"] += 1
        crudo = _leer_json(ruta)
        if not isinstance(crudo, dict):
            stats["invalidos"] += 1
            continue
        codigo = ruta.stem.strip().upper()
        if not codigo:
            stats["invalidos"] += 1
            continue
        _upsert(
            db,
            DiagnosticoRespuesta,
            {"codigo": codigo, "archivada": False},
            {"datos": crudo, "ronda": 0},
            stats,
            aplicar,
        )
        vigentes += 1
        identificadores.append(f"{codigo}:0:0")

    archivo = directorio / "archivo"
    por_codigo: dict[str, int] = {}
    for ruta in _ficheros_json(archivo):
        stats["leidos"] += 1
        if ".respuestas-" not in ruta.stem:
            stats["invalidos"] += 1
            continue
        crudo = _leer_json(ruta)
        if not isinstance(crudo, dict):
            stats["invalidos"] += 1
            continue
        codigo = ruta.stem.split(".respuestas-", 1)[0].strip().upper()
        if not codigo:
            stats["invalidos"] += 1
            continue
        por_codigo[codigo] = por_codigo.get(codigo, 0) + 1
        ronda = por_codigo[codigo]
        _upsert(
            db,
            DiagnosticoRespuesta,
            {"codigo": codigo, "archivada": True, "ronda": ronda},
            {"datos": crudo},
            stats,
            aplicar,
        )
        archivadas += 1
        identificadores.append(f"{codigo}:{ronda}:1")

    return identificadores, vigentes, archivadas


def _importar_formulario2(
    db: Session,
    origen: Path,
    stats: dict[str, int],
    aplicar: bool,
) -> list[str]:
    identificadores: list[str] = []
    for ruta in _ficheros_json(origen / "formulario2"):
        stats["leidos"] += 1
        crudo = _leer_json(ruta)
        if not isinstance(crudo, dict):
            stats["invalidos"] += 1
            continue
        codigo = ruta.stem.strip().upper()
        if not codigo:
            stats["invalidos"] += 1
            continue
        _upsert(
            db,
            Formulario2Respuesta,
            {"codigo": codigo},
            {"datos": crudo},
            stats,
            aplicar,
        )
        identificadores.append(codigo)
    return identificadores


# ---------------------------------------------------------------------------
# Accesos
# ---------------------------------------------------------------------------


def _importar_accesos(
    db: Session,
    origen: Path,
    stats: dict[str, int],
    aplicar: bool,
) -> tuple[dict[str, int], list[str]]:
    por_formulario = {formulario: 0 for formulario in FORMULARIOS_ACCESOS}
    identificadores: list[str] = []
    for formulario in FORMULARIOS_ACCESOS:
        for entrada in _leer_jsonl(origen / f"{formulario}-accesos.jsonl"):
            stats["leidos"] += 1
            if not isinstance(entrada, dict):
                stats["invalidos"] += 1
                continue
            codigo = _texto(entrada.get("codigo")).strip().upper()
            t = _fecha(entrada.get("t"))
            if not codigo or t is None:
                stats["invalidos"] += 1
                continue
            ok = bool(entrada.get("ok"))
            empresa = entrada.get("empresa")
            empresa = _texto(empresa) if empresa not in (None, "") else None
            _upsert(
                db,
                FormularioAcceso,
                {
                    "formulario": formulario,
                    "codigo": codigo,
                    "ok": ok,
                    "empresa": empresa,
                    "t": t,
                },
                {"origen": ORIGEN_IMPORTADO},
                stats,
                aplicar,
                actualizar_marca=False,
            )
            por_formulario[formulario] += 1
            identificadores.append(
                f"{formulario}:{codigo}:{int(ok)}:{t.isoformat()}:{empresa or ''}"
            )
    return por_formulario, identificadores


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------


def _checksum(
    asiento_codigo: str,
    recuentos: dict[str, dict[str, int]],
    identificadores: dict[str, list[str]],
) -> str:
    """Checksum estable: recuentos leídos e identificadores, no el resultado
    del upsert (insertar y un segundo pase deben dar el mismo valor)."""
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
    con_accesos: bool = True,
) -> dict[str, object]:
    """Importa estudio, códigos, respuestas y accesos. Sin ``aplicar`` no escribe."""
    origen = Path(origen)
    if not origen.is_dir():
        raise FileNotFoundError(f"directorio de origen inexistente: {origen}")

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == asiento_codigo))
        if asiento is None:
            raise ValueError(f"asiento no encontrado: {asiento_codigo}")

        stats_estudio = _stats()
        stats_codigos_diag = _stats()
        stats_codigos_f2 = _stats()
        stats_diagnostico = _stats()
        stats_formulario2 = _stats()
        stats_accesos = _stats()

        ids_estudio = _importar_estudio(
            db, origen, asiento, stats_estudio, aplicar
        )
        ids_codigos_diag = _importar_codigos(
            db,
            origen,
            "codigos-diagnostico.json",
            DiagnosticoCodigo,
            stats_codigos_diag,
            aplicar,
        )
        ids_codigos_f2 = _importar_codigos(
            db,
            origen,
            "codigos-formulario2.json",
            Formulario2Codigo,
            stats_codigos_f2,
            aplicar,
        )
        ids_diagnostico, vigentes, archivadas = _importar_diagnostico(
            db, origen, stats_diagnostico, aplicar
        )
        ids_formulario2 = _importar_formulario2(
            db, origen, stats_formulario2, aplicar
        )
        if con_accesos:
            por_formulario, ids_accesos = _importar_accesos(
                db, origen, stats_accesos, aplicar
            )
        else:
            por_formulario = {formulario: 0 for formulario in FORMULARIOS_ACCESOS}
            ids_accesos = []

        if aplicar:
            db.commit()

    colecciones = {
        "estudio": dict(stats_estudio),
        "codigos_diagnostico": dict(stats_codigos_diag),
        "codigos_formulario2": dict(stats_codigos_f2),
        "diagnostico": {
            **stats_diagnostico,
            "vigentes": vigentes,
            "archivadas": archivadas,
        },
        "formulario2": dict(stats_formulario2),
        "accesos": {
            **stats_accesos,
            "diagnostico": por_formulario["diagnostico"],
            "formulario2": por_formulario["formulario2"],
        },
    }
    totales = {
        clave: sum(datos[clave] for datos in colecciones.values())
        for clave in ("leidos", "insertados", "actualizados", "sin_cambios", "invalidos")
    }
    identificadores = {
        "estudio": ids_estudio,
        "codigos_diagnostico": ids_codigos_diag,
        "codigos_formulario2": ids_codigos_f2,
        "diagnostico": ids_diagnostico,
        "formulario2": ids_formulario2,
        "accesos": ids_accesos,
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
                "estudio": {"leidos": stats_estudio["leidos"]},
                "codigos_diagnostico": {
                    "leidos": stats_codigos_diag["leidos"]
                },
                "codigos_formulario2": {
                    "leidos": stats_codigos_f2["leidos"]
                },
                "diagnostico": {
                    "leidos": stats_diagnostico["leidos"],
                    "vigentes": vigentes,
                    "archivadas": archivadas,
                },
                "formulario2": {"leidos": stats_formulario2["leidos"]},
                "accesos": {
                    "leidos": stats_accesos["leidos"],
                    "diagnostico": por_formulario["diagnostico"],
                    "formulario2": por_formulario["formulario2"],
                },
            },
            identificadores,
        ),
    }


def main(argv: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(
        description="Importa estudio, formularios y accesos del sistema anterior."
    )
    analizador.add_argument("--origen", required=True)
    analizador.add_argument("--asiento", required=True)
    analizador.add_argument(
        "--apply",
        action="store_true",
        help="escribe de verdad (por defecto solo simula)",
    )
    analizador.add_argument(
        "--no-accesos",
        action="store_true",
        help="no importa los JSONL de accesos (se dejan para EX-23)",
    )
    argumentos = analizador.parse_args(argv)

    resultado = importar(
        argumentos.origen,
        argumentos.asiento,
        aplicar=argumentos.apply,
        con_accesos=not argumentos.no_accesos,
    )
    print(json.dumps(resultado, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
