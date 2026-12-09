"""Servicio del estudio y de ``/api/estudio-datos`` (EX-09).

El estudio es un documento por asiento: el PUT **reemplaza** el documento
entero (como el ``fs.writeFileSync`` del legacy) y el GET devuelve siempre los
ocho campos de ``ESTUDIO_CAMPOS``, con cadenas vacías si no hay documento.

``/api/estudio-datos`` devuelve las respuestas identificadas de los
formularios: todas las rondas archivadas del diagnóstico, la ronda vigente y
el Formulario 2. La ronda vigente se elige así: si algún código tiene rondas
archivadas (el diagnóstico del estudio), se toma su ronda vigente más
reciente; si no, la vigente más reciente de cualquier código. El Formulario 2
es la respuesta más reciente. No se inventa economía (EX-13) ni se hardcodea
ningún código.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.estudio_ex09 import (
    DiagnosticoRespuesta,
    EstudioDatos,
    Formulario2Respuesta,
)
from app.schemas.estudio import EstudioEntrada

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

# Nombres del contrato JSON (el formulario usa ``polizaRc``).
CLAVES_JSON = {
    "nombre": "nombre",
    "cif": "cif",
    "direccion": "direccion",
    "telefono": "telefono",
    "email": "email",
    "colegiado": "colegiado",
    "poliza_rc": "polizaRc",
    "iban": "iban",
}


def _iso(valor: datetime | None) -> str | None:
    if valor is None:
        return None
    return (
        valor.astimezone(UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _meta(datos: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(datos, dict):
        return {}
    meta = datos.get("_meta")
    return meta if isinstance(meta, dict) else {}


def _documento_vacio() -> dict[str, str]:
    return {clave: "" for clave in CLAVES_JSON.values()}


def leer_estudio(db: Session, asiento_id: uuid.UUID) -> dict[str, str]:
    fila = db.get(EstudioDatos, asiento_id)
    if fila is None:
        return _documento_vacio()
    return {
        "nombre": fila.nombre,
        "cif": fila.cif,
        "direccion": fila.direccion,
        "telefono": fila.telefono,
        "email": fila.email,
        "colegiado": fila.colegiado,
        "polizaRc": fila.poliza_rc,
        "iban": fila.iban,
    }


def guardar_estudio(
    db: Session, asiento_id: uuid.UUID, estudio: EstudioEntrada
) -> dict[str, str]:
    campos = estudio.model_dump()
    fila = db.get(EstudioDatos, asiento_id)
    if fila is None:
        fila = EstudioDatos(
            asiento_id=asiento_id,
            nombre=campos["nombre"],
            cif=campos["cif"],
            direccion=campos["direccion"],
            telefono=campos["telefono"],
            email=campos["email"],
            colegiado=campos["colegiado"],
            poliza_rc=campos["polizaRc"],
            iban=campos["iban"],
        )
        db.add(fila)
    else:
        fila.nombre = campos["nombre"]
        fila.cif = campos["cif"]
        fila.direccion = campos["direccion"]
        fila.telefono = campos["telefono"]
        fila.email = campos["email"]
        fila.colegiado = campos["colegiado"]
        fila.poliza_rc = campos["polizaRc"]
        fila.iban = campos["iban"]
        fila.actualizado_en = datetime.now(UTC)
    db.commit()
    db.refresh(fila)
    return leer_estudio(db, asiento_id)


def cargar_estudio_datos(db: Session) -> dict[str, Any]:
    """Respuestas identificadas: archivo, ronda vigente y Formulario 2."""
    archivadas = list(
        db.scalars(
            select(DiagnosticoRespuesta)
            .where(DiagnosticoRespuesta.archivada.is_(True))
            .order_by(
                DiagnosticoRespuesta.actualizado_en.desc(),
                DiagnosticoRespuesta.codigo,
                DiagnosticoRespuesta.ronda,
            )
        )
    )
    vigentes = list(
        db.scalars(
            select(DiagnosticoRespuesta)
            .where(DiagnosticoRespuesta.archivada.is_(False))
            .order_by(
                DiagnosticoRespuesta.actualizado_en.desc(),
                DiagnosticoRespuesta.codigo,
            )
        )
    )
    codigos_con_archivo = {fila.codigo for fila in archivadas}
    actual = next(
        (fila for fila in vigentes if fila.codigo in codigos_con_archivo),
        vigentes[0] if vigentes else None,
    )
    formulario2 = db.scalar(
        select(Formulario2Respuesta).order_by(
            Formulario2Respuesta.actualizado_en.desc(),
            Formulario2Respuesta.codigo,
        )
    )

    return {
        "diagnostico": {
            "archivo": [
                {
                    "ronda": fila.ronda,
                    "actualizadoEn": _meta(fila.datos).get("actualizadoEn")
                    or _iso(fila.actualizado_en),
                    "datos": fila.datos or {},
                }
                for fila in archivadas
            ],
            "actual": (actual.datos or {}) if actual is not None else None,
        },
        "formulario2": (formulario2.datos or {}) if formulario2 is not None else None,
    }
