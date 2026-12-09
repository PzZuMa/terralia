"""Contexto de agente para las rutas ``/api/agentes/*`` (EX-21).

El token ``obra_ag_…`` **no** es un JWT ni una sesión de usuario: se verifica
con el rol propietario (la fila tiene RLS y el token no tiene asiento hasta
resolverse), se aplica la cuota por token y solo entonces se activa la RLS del
asiento en la sesión de la petición. Ni el token ni el hash/sal se guardan en
``request.state`` ni se registran.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.database.base import get_db
from app.database.rls import apply_tenant_context
from app.services.agentes import tokens

CABECERAS_401 = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True)
class AgenteContext:
    agente: tokens.AgenteVerificado
    db: Session
    asiento_id: uuid.UUID


def get_agente_context(
    request: Request, db: Session = Depends(get_db)
) -> AgenteContext:
    autorizacion = request.headers.get("authorization", "")
    if not autorizacion.lower().startswith("bearer "):
        raise ErrorApi(
            401,
            "TOKEN_INVALIDO",
            "Credencial de agente no válida (Authorization: Bearer obra_ag_…).",
            cabeceras=CABECERAS_401,
        )

    agente = tokens.verificar(autorizacion[7:].strip())
    if agente is None:
        raise ErrorApi(
            401,
            "TOKEN_INVALIDO",
            "Credencial de agente no válida (Bearer obra_ag_…).",
            cabeceras=CABECERAS_401,
        )

    # La traza de uso se escribe aunque la cuota corte la petición.
    request.state.agente = agente
    request.state.agente_uso = {}

    if not tokens.consumir_cuota(agente.id):
        raise ErrorApi(
            429,
            "CUOTA_AGENTE",
            "Límite de 30 llamadas por minuto por token.",
        )

    apply_tenant_context(db, agente.asiento_id)
    return AgenteContext(agente=agente, db=db, asiento_id=agente.asiento_id)
