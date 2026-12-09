"""Re-encadenado del ``audit.jsonl`` legacy al ledger de Postgres (EX-23).

El formato de la fuente se re-deriva del verificador ``audit.js`` del sistema
anterior:

* cada línea es un objeto JSON; el hash es
  ``sha256(prev_hash || JSON.stringify(obj, Object.keys(obj).sort()))`` con
  ``GENESIS`` como cabeza;
* la verificación completa exige que la primera línea encadene con
  ``GENESIS`` (el verificador legacy arranca del ``prev_hash`` de la primera
  línea; aquí se añade esa comprobación para no importar una cola truncada);
* la escritura es append-only y fail-visible.

Decisiones de importación:

* se verifica **todo** el fichero antes de escribir; una cadena rota aborta
  con ``roto_en`` y el orquestador no importa ninguna otra colección;
* solo se importan eventos ``intent``/``result`` con método auditable
  (POST/PUT/PATCH/DELETE) y ruta no vacía. El resto se excluye con recuento y
  motivo, sin ampliar el contrato del ledger;
* ``ts`` se conserva; ``asiento`` se resuelve a UUID y ``usuario`` a
  ``actor_id``. Si no se resuelven, el valor original queda en ``payload``;
* el resto de campos se conserva en ``payload`` con ``origen``,
  ``seq_legacy`` y ``hash_legacy``;
* la cadena nueva se encadena desde el head actual con el advisory lock y un
  ``request_id`` determinista (``uuid5`` del hash legacy): un segundo pase no
  duplica.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = Path(__file__).resolve().parents[2]
for _directorio in (SCRIPT_DIR, BACKEND_DIR):
    if str(_directorio) not in sys.path:
        sys.path.insert(0, str(_directorio))

from legacy_ex23_comun import CadenaLegacyRota, checksum  # noqa: E402,F401
from sqlalchemy import select  # noqa: E402

from app.core import auditoria  # noqa: E402
from app.database.base import SessionLocal  # noqa: E402
from app.models.asiento import Asiento  # noqa: E402
from app.models.user import User  # noqa: E402

GENESIS = "GENESIS"
EVENTOS_AUDITABLES = frozenset({"intent", "result"})
METODOS_AUDITABLES = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CAMPOS_CONOCIDOS = frozenset(
    {
        "ts",
        "evento",
        "metodo",
        "ruta",
        "estado",
        "asiento",
        "usuario",
        "modulo",
        "prev_hash",
        "event_hash",
    }
)
MAX_PAYLOAD = 65536
NAMESPACE = uuid.NAMESPACE_URL
PREFIJO = "terralia:ex23:audit"


# ---------------------------------------------------------------------------
# Canonicalización legacy (equivalente a JSON.stringify con replacer de claves)
# ---------------------------------------------------------------------------


def _numero_js(valor: float) -> str:
    if not math.isfinite(valor):
        raise ValueError("número no finito en el histórico")
    if valor == 0:
        return "0"
    if valor == int(valor) and abs(valor) < 1e21:
        return str(int(valor))
    # El histórico real solo contiene enteros; para un float no entero se usa
    # la representación más corta de Python (suficiente para detectar un
    # desajuste y abortar de forma segura).
    return repr(valor)


def _serializar(valor: Any) -> str:
    if valor is None:
        return "null"
    if valor is True:
        return "true"
    if valor is False:
        return "false"
    if isinstance(valor, str):
        return json.dumps(valor, ensure_ascii=False)
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        return _numero_js(valor)
    if isinstance(valor, list):
        return "[" + ",".join(_serializar(item) for item in valor) + "]"
    if isinstance(valor, dict):
        return (
            "{"
            + ",".join(
                json.dumps(str(clave), ensure_ascii=False) + ":" + _serializar(item)
                for clave, item in valor.items()
            )
            + "}"
        )
    raise TypeError(f"tipo no serializable en el histórico: {type(valor)!r}")


def _replacer(valor: Any, claves: list[str]) -> Any:
    """Aplica el replacer-array de JS también a los objetos anidados."""
    if isinstance(valor, dict):
        return {
            clave: _replacer(valor[clave], claves)
            for clave in claves
            if clave in valor
        }
    if isinstance(valor, list):
        return [_replacer(item, claves) for item in valor]
    return valor


def canonico_legacy(obj: dict[str, Any]) -> str:
    """``JSON.stringify(obj, Object.keys(obj).sort())`` sin espacios."""
    claves = sorted(obj.keys())
    return _serializar(_replacer(obj, claves))


def _hash_legacy(prev_hash: str, registro: dict[str, Any]) -> str:
    return hashlib.sha256(
        (prev_hash + canonico_legacy(registro)).encode("utf-8")
    ).hexdigest()


# ---------------------------------------------------------------------------
# Lectura y verificación
# ---------------------------------------------------------------------------


def cargar_lineas(ruta: str | Path) -> list[str]:
    fichero = Path(ruta)
    if not fichero.is_file():
        raise FileNotFoundError(f"no existe el histórico de auditoría: {fichero}")
    return [
        linea.strip()
        for linea in fichero.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]


def verificar_cadena_legacy(lineas: list[str]) -> dict[str, Any]:
    prev = GENESIS
    for posicion, linea in enumerate(lineas, start=1):
        try:
            evento = json.loads(linea)
        except json.JSONDecodeError:
            return {"ok": False, "roto_en": posicion, "motivo": "json_invalido"}
        if not isinstance(evento, dict):
            return {"ok": False, "roto_en": posicion, "motivo": "evento_no_objeto"}
        base = {
            clave: valor
            for clave, valor in evento.items()
            if clave not in ("prev_hash", "event_hash")
        }
        if evento.get("prev_hash") != prev:
            return {
                "ok": False,
                "roto_en": posicion,
                "motivo": "prev_hash_no_encadena",
            }
        try:
            esperado = _hash_legacy(prev, base)
        except (TypeError, ValueError):
            return {
                "ok": False,
                "roto_en": posicion,
                "motivo": "contenido_no_canonico",
            }
        if evento.get("event_hash") != esperado:
            return {"ok": False, "roto_en": posicion, "motivo": "hash_no_coincide"}
        prev = evento["event_hash"]
    return {"ok": True, "eventos": len(lineas)}


# ---------------------------------------------------------------------------
# Mapeo al contrato del ledger
# ---------------------------------------------------------------------------


def _ts(valor: Any) -> datetime | None:
    if not isinstance(valor, str) or not valor.strip():
        return None
    try:
        convertida = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return None
    return convertida if convertida.tzinfo else convertida.replace(tzinfo=UTC)


def _mapear(
    eventos: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    with SessionLocal() as db:
        asientos = {
            codigo: identificador
            for codigo, identificador in db.execute(
                select(Asiento.codigo, Asiento.id)
            )
        }
        usuarios = {
            email.lower(): identificador
            for email, identificador in db.execute(select(User.email, User.id))
        }

    mapeados: list[dict[str, Any]] = []
    excluidos: Counter[str] = Counter()

    for indice, evento in enumerate(eventos, start=1):
        tipo = evento.get("evento")
        metodo = evento.get("metodo")
        ruta = evento.get("ruta")
        if tipo not in EVENTOS_AUDITABLES:
            excluidos["evento_no_auditable"] += 1
            continue
        if metodo not in METODOS_AUDITABLES:
            excluidos["metodo_no_auditable"] += 1
            continue
        if not isinstance(ruta, str) or not ruta.strip():
            excluidos["ruta_invalida"] += 1
            continue
        ts = _ts(evento.get("ts"))
        if ts is None:
            excluidos["ts_invalida"] += 1
            continue
        estado = evento.get("estado")
        if estado is not None and (
            isinstance(estado, bool)
            or not isinstance(estado, int)
            or not 100 <= estado <= 599
        ):
            excluidos["estado_invalido"] += 1
            continue
        modulo = evento.get("modulo")
        if modulo is not None and (
            not isinstance(modulo, str) or len(modulo) > 64
        ):
            excluidos["modulo_invalido"] += 1
            continue
        hash_legacy = evento.get("event_hash")
        if not isinstance(hash_legacy, str) or not hash_legacy:
            excluidos["sin_hash_legacy"] += 1
            continue

        asiento_legacy = evento.get("asiento")
        asiento_id = None
        if asiento_legacy not in (None, ""):
            asiento_id = asientos.get(str(asiento_legacy))
        usuario = evento.get("usuario")
        actor_id = None
        if usuario not in (None, ""):
            actor_id = usuarios.get(str(usuario).lower())

        payload: dict[str, Any] = {
            clave: valor
            for clave, valor in evento.items()
            if clave not in CAMPOS_CONOCIDOS
        }
        payload["origen"] = auditoria.EVENTO_ORIGEN_HISTORICO
        payload["seq_legacy"] = indice
        payload["hash_legacy"] = hash_legacy
        if asiento_legacy not in (None, "") and asiento_id is None:
            payload["asiento_legacy"] = str(asiento_legacy)[:24]
        if usuario not in (None, "") and actor_id is None:
            payload["usuario"] = str(usuario)[:320]
        try:
            serializado = json.dumps(
                payload, ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError):
            excluidos["payload_no_serializable"] += 1
            continue
        if len(serializado) > MAX_PAYLOAD:
            excluidos["payload_demasiado_grande"] += 1
            continue

        mapeados.append(
            {
                "ts": ts,
                "request_id": uuid.uuid5(NAMESPACE, f"{PREFIJO}:{hash_legacy}"),
                "evento": tipo,
                "metodo": metodo,
                "ruta": ruta,
                "estado": estado,
                "asiento_id": asiento_id,
                "actor_id": actor_id,
                "modulo": modulo,
                "payload": payload,
            }
        )

    return mapeados, dict(sorted(excluidos.items()))


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------


def importar_auditoria(
    origen: str | Path,
    asiento_codigo: str | None = None,
    aplicar: bool = False,
    fichero: str | Path | None = None,
) -> dict[str, Any]:
    """Verifica y re-encadena el histórico. Sin ``aplicar`` no escribe."""
    origen = Path(origen)
    ruta = Path(fichero) if fichero is not None else origen / "audit" / "audit.jsonl"
    try:
        relativa = ruta.relative_to(origen).as_posix()
    except ValueError:
        relativa = ruta.name

    lineas = cargar_lineas(ruta)
    verificacion = verificar_cadena_legacy(lineas)
    if not verificacion["ok"]:
        raise CadenaLegacyRota(
            verificacion["roto_en"],
            verificacion.get("motivo", "desconocido"),
            relativa,
        )

    if asiento_codigo is not None:
        with SessionLocal() as db:
            if (
                db.scalar(select(Asiento.id).where(Asiento.codigo == asiento_codigo))
                is None
            ):
                raise ValueError(f"asiento no encontrado: {asiento_codigo}")

    eventos = [json.loads(linea) for linea in lineas]
    mapeados, excluidos = _mapear(eventos)
    resultado_append = auditoria.append_eventos_historicos(
        mapeados, aplicar=aplicar
    )

    resultado: dict[str, Any] = {
        "ok": True,
        "aplicar": aplicar,
        "fichero": relativa,
        "leidos": len(lineas),
        "cadena_legacy": verificacion,
        "mapeables": len(mapeados),
        "excluidos": excluidos,
        "checksum": checksum(
            {
                "fichero": relativa,
                "leidos": len(lineas),
                "mapeables": len(mapeados),
                "excluidos": excluidos,
                "hashes": sorted(
                    evento["payload"]["hash_legacy"] for evento in mapeados
                ),
            }
        ),
        **resultado_append,
    }
    if aplicar:
        resultado["cadena"] = auditoria.verificar_cadena()
    return resultado
