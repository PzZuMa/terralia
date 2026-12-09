"""Consulta normativa de UrbaLex compartida por la ruta de usuario y los agentes.

Extrae el flujo de ``POST /api/urbalex/consulta`` para que EX-21 lo reutilice
sin duplicar el cliente, la allowlist, el saneado ni el redactor. No es un
proxy crudo: solo se llama a ``/chat_decide`` con la consulta y el límite, y la
respuesta se sanea antes de devolverla.

La guardia EEE se aplica dentro de ``chat.configuracion_llm`` y del redactor;
si bloquea, se devuelven las fuentes extractivas con un aviso, sin llamar al
proveedor.
"""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.services import chat
from app.services.ia import eee
from app.services.urbalex import cliente, redactor, saneado

AVISO_SIN_REDACTOR = (
    "El redactor no está configurado: se muestran solo las fuentes "
    "extractivas. Cada fragmento conserva su documento y localizador."
)


def _json_sidecar(respuesta: cliente.RespuestaSidecar) -> dict[str, Any]:
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorApi(
            502, "URBALEX_ERROR", "El servicio de normativa devolvió JSON ilegible."
        ) from None
    if not isinstance(datos, dict):
        raise ErrorApi(
            502, "URBALEX_ERROR", "El servicio de normativa devolvió una estructura inesperada."
        )
    return datos


def historial_saneado(historial: Any) -> list[dict[str, str]]:
    return [
        {
            "q": str(turno.get("q") or "")[:400],
            "a": str(turno.get("a") or "")[:600],
        }
        for turno in (historial or [])[-3:]
        if isinstance(turno, dict)
    ]


async def consultar(
    db: Session,
    asiento_id: uuid.UUID,
    usuario_id: uuid.UUID | None,
    q: str,
    *,
    limit: int = 5,
    historial: Any = None,
    clave_cuota: Any | None = None,
    registrar_ia_uso: bool = True,
) -> dict[str, Any]:
    """Consulta + abstención + redacción grounded, con RLS del asiento."""
    if cliente.configuracion() is None:
        raise ErrorApi(
            503,
            "URBALEX_NO_CONFIGURADO",
            "Falta URBALEX_BASE_URL en el servidor (túnel privado a UrbaLex). "
            "Se muestra este estado; no se sustituye por otra fuente.",
        )

    llm_disponible = chat.configuracion_llm() is not None
    q_usada = q
    if llm_disponible:
        q_usada = await redactor.normalizar(q, historial_saneado(historial))

    respuesta = await cliente.llamar(
        "GET",
        f"/chat_decide?q={quote(q_usada, safe='')}&limit={limit}",
        timeout=cliente.TIMEOUT_CONSULTA,
    )
    resultado = saneado.sanear_resultado(_json_sidecar(respuesta))

    redaccion: dict[str, Any] | None = None
    aviso: str | None = None
    abstencion = bool(resultado["abstencion"])
    if abstencion:
        aviso = None
    elif llm_disponible:
        try:
            redaccion = await redactor.redactar(
                q_usada,
                resultado["primary_evidence"],
                db=db,
                asiento_id=asiento_id,
                usuario_id=usuario_id,
                clave_cuota=clave_cuota,
                registrar_ia_uso=registrar_ia_uso,
            )
        except ErrorApi as error:
            aviso = (
                f"No se pudo redactar ({error.codigo}): se muestran solo las "
                "fuentes extractivas."
            )
    else:
        aviso = (
            eee.AVISO_EEE_FUENTES
            if chat.bloqueada_por_eee()
            else AVISO_SIN_REDACTOR
        )

    return {
        "pregunta_original": q,
        "pregunta_usada": q_usada,
        "normalizada": q_usada != q,
        "abstencion": abstencion,
        "resultado": resultado,
        "redaccion": redaccion,
        "aviso": aviso,
        "llm": llm_disponible,
    }
