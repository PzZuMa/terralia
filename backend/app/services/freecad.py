"""Worker FreeCAD: un trabajo a la vez, proceso aparte y artefactos en disco.

Se re-deriva la disciplina del puente de la fuente: ``freecadcmd`` se invoca
en un subproceso con las rutas por variables de entorno (``OBRA_FC_ENTRADA``,
``OBRA_FC_SALIDA`` y ``OBRA_FC_PARAM``), un trabajo simultáneo como máximo,
timeout de 90 s y el límite de memoria dentro del propio guion. La API nunca
enlaza FreeCAD ni sirve su binario: solo devuelve el informe y descargas
autenticadas.

Si ``FREECAD_CMD``/``freecadcmd`` no existe, ``POST /api/freecad/modelo``
responde **501** ``FREECAD_NO_DISPONIBLE`` (el plan manda 501; el B0 legacy
usaba 503). La fase DXF funciona sin FreeCAD.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import threading
import unicodedata
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import settings
from app.core.errores import ErrorApi
from app.models.cad_ex11 import FreecadModelo

MOTOR = "FreeCAD + ifcopenshell (proceso de servidor, LGPL)"
TIMEOUT_SEGUNDOS = 90
MAX_ITEMS = 500
FICHEROS = {
    "modelo.ifc": "application/x-step",
    "modelo.FCStd": "application/octet-stream",
    "informe.json": "application/json",
}

# (clave de entrada, clave del worker, defecto, mínimo, máximo)
PARAMETROS = (
    ("grosorMuro", "grosor_muro_m", 0.30, 0.02, 2.0),
    ("alturaMuro", "altura_muro_m", 3.00, 0.1, 30.0),
    ("cantoLosa", "canto_losa_m", 0.30, 0.02, 2.0),
)

_LOCK = threading.Lock()


def directorio_freecad() -> Path:
    """Lee el ajuste en cada llamada para que los tests lo redirijan."""
    return Path(os.environ.get("FREECAD_DIR") or settings.FREECAD_DIR)


def _comando() -> str | None:
    return (
        os.environ.get("FREECAD_CMD")
        or settings.FREECAD_CMD
        or shutil.which("freecadcmd")
    )


def _guion() -> Path:
    return Path(__file__).with_name("freecad_generar.py")


def disponible() -> bool:
    comando = _comando()
    if not comando:
        return False
    ruta = Path(comando)
    return ruta.is_file() and os.access(ruta, os.X_OK) and _guion().is_file()


def estado() -> dict[str, Any]:
    return {"disponible": disponible(), "motor": MOTOR}


def _escala(valor: Any) -> float:
    if isinstance(valor, bool):
        raise ErrorApi(400, "ESCALA_NO_CALIBRADA")
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        raise ErrorApi(400, "ESCALA_NO_CALIBRADA") from None
    if not math.isfinite(numero) or numero <= 0:
        raise ErrorApi(400, "ESCALA_NO_CALIBRADA")
    return numero


def _parametros(datos: Any) -> dict[str, float]:
    if datos is None:
        datos = {}
    if not isinstance(datos, dict):
        raise ErrorApi(400, "PARAMETROS_INVALIDOS")
    resultado: dict[str, float] = {}
    for clave, clave_worker, defecto, minimo, maximo in PARAMETROS:
        valor = datos.get(clave, defecto)
        if valor is None or valor == "":
            valor = defecto
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            raise ErrorApi(400, "PARAMETROS_INVALIDOS") from None
        if not math.isfinite(numero) or numero < minimo or numero > maximo:
            raise ErrorApi(400, "PARAMETROS_INVALIDOS")
        resultado[clave_worker] = numero
    return resultado


def _nombre_seguro(nombre: str, respaldo: str) -> str:
    base = (nombre or "").replace("\\", "/").split("/")[-1]
    normalizado = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    limpio = re.sub(r"[^A-Za-z0-9 ._()\-]", "_", normalizado).strip(" .")
    return (limpio or respaldo)[:120]


def generar_modelo(
    db: Session, asiento_id: uuid.UUID, datos: Any
) -> tuple[uuid.UUID, dict[str, Any]]:
    """Encola y ejecuta el modelo; devuelve ``(id, informe)``."""
    escala = _escala(getattr(datos, "escala", None))
    items = getattr(datos, "items", None) or []
    if not items:
        raise ErrorApi(400, "SIN_PARTIDAS")
    items = list(items)[:MAX_ITEMS]
    parametros = _parametros(getattr(datos, "parametros", None))
    if not disponible():
        raise ErrorApi(
            501,
            "FREECAD_NO_DISPONIBLE",
            "freecadcmd no está instalado en el servidor",
        )

    nombre = (str(getattr(datos, "nombre", None) or "Terral.IA").strip() or "Terral.IA")[:120]
    identificador = uuid.uuid4()
    raiz = directorio_freecad()
    raiz.mkdir(parents=True, exist_ok=True)
    directorio = raiz / str(identificador)
    directorio.mkdir(parents=True, exist_ok=True)
    entrada = directorio / "entrada.json"
    entrada.write_text(
        json.dumps(
            {
                "nombre": nombre,
                "escala": escala,
                "items": items,
                "parametros": parametros,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    entorno = {
        **os.environ,
        "OBRA_FC_ENTRADA": str(entrada),
        "OBRA_FC_SALIDA": str(directorio),
        "OBRA_FC_PARAM": json.dumps(parametros),
    }
    comando = _comando()
    assert comando is not None
    try:
        try:
            with _LOCK:
                proceso = subprocess.run(
                    [comando, str(_guion())],
                    capture_output=True,
                    text=True,
                    timeout=TIMEOUT_SEGUNDOS,
                    env=entorno,
                    check=False,
                )
        except subprocess.TimeoutExpired:
            raise ErrorApi(
                422,
                "FREECAD_FALLO",
                f"FreeCAD agotó el tiempo ({TIMEOUT_SEGUNDOS} s)",
            ) from None

        informe: dict[str, Any] | None = None
        try:
            informe = json.loads(
                (directorio / "informe.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            informe = None

        if proceso.returncode != 0 or not informe or not informe.get("ok"):
            detalle = None
            if isinstance(informe, dict) and informe.get("error"):
                detalle = str(informe["error"])[:300]
            elif proceso.stderr or proceso.stdout:
                detalle = (proceso.stderr or proceso.stdout).strip()[-300:]
            raise ErrorApi(
                422, "FREECAD_FALLO", detalle or "FreeCAD terminó sin informe"
            )

        for fichero in ("modelo.ifc", "modelo.FCStd", "informe.json"):
            if not (directorio / fichero).is_file():
                raise ErrorApi(
                    422, "FREECAD_FALLO", f"FreeCAD no escribió {fichero}"
                )

        modelo = FreecadModelo(
            id=identificador,
            asiento_id=asiento_id,
            nombre=nombre,
            informe=informe,
        )
        db.add(modelo)
        db.commit()
        db.refresh(modelo)
        return identificador, informe
    except Exception:
        db.rollback()
        shutil.rmtree(directorio, ignore_errors=True)
        raise
    finally:
        entrada.unlink(missing_ok=True)


def obtener_modelo(db: Session, modelo_id: str) -> FreecadModelo:
    try:
        identificador = uuid.UUID(str(modelo_id))
    except (TypeError, ValueError):
        raise ErrorApi(404, "MODELO_NO_ENCONTRADO") from None
    modelo = db.get(FreecadModelo, identificador)
    if modelo is None:
        raise ErrorApi(404, "MODELO_NO_ENCONTRADO")
    return modelo


def obtener_descarga(
    db: Session, modelo_id: str, fichero: str
) -> tuple[FreecadModelo, Path]:
    if fichero not in FICHEROS:
        raise ErrorApi(404, "MODELO_NO_ENCONTRADO")
    modelo = obtener_modelo(db, modelo_id)
    raiz = directorio_freecad().resolve()
    directorio = (raiz / str(modelo.id)).resolve()
    ruta = (directorio / fichero).resolve()
    if ruta.parent != directorio or not ruta.is_file():
        raise ErrorApi(404, "MODELO_NO_ENCONTRADO")
    return modelo, ruta


def cabecera_disposicion(modelo: FreecadModelo, fichero: str) -> str:
    base = _nombre_seguro(modelo.nombre, "terralia")
    return f'attachment; filename="{base}_{fichero}"'
