"""Redactor grounded de UrbaLex (EX-19).

Reutiliza sin duplicar:

* ``chat.configuracion_llm`` para saber si hay proveedor y cuál;
* ``chat.completar`` como cliente HTTP único (temperatura 0, 900 tokens,
  timeout de 60 s);
* ``chat.consumir_cuota`` con la misma ventana por usuario del asiento;
* ``ia_uso.registrar`` para la transparencia (solo la llamada real al
  redactor, ``vista='UrbaLex'`` y ``skill='redactor'``).

El prompt es **dato de configuración** (``prompts/redactor.txt`` y
``prompts/normalizador.txt``), revisado en el cierre. La regla de oro: si el
modelo no cita al menos una unidad entregada, no se muestra texto; la
abstención y las fuentes extractivas son la respuesta.
"""

from __future__ import annotations

import re
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.services import chat
from app.services.ia import uso as ia_uso
from app.services.urbalex import saneado

MAX_EVIDENCIAS_REDACTOR = 10
MAX_TOKENS_REDACTOR = 900
TEMPERATURA_REDACTOR = 0.0
TIMEOUT_REDACTOR = 60.0
MAX_TOKENS_NORMALIZADOR = 200
TIMEOUT_NORMALIZADOR = 45.0
MAX_HISTORIAL = 3
MAX_Q_HISTORIAL = 400
MAX_A_HISTORIAL = 600

ETIQUETA_CIERRE = "Requiere revisión por el arquitecto responsable."
RE_CITA = re.compile(r"\[([A-Za-z0-9:_-]+)\]")

_RUTA_PROMPTS = Path(__file__).resolve().parent / "prompts"
SISTEMA_REDACTOR = (_RUTA_PROMPTS / "redactor.txt").read_text(
    encoding="utf-8"
).strip()
SISTEMA_NORMALIZADOR = (_RUTA_PROMPTS / "normalizador.txt").read_text(
    encoding="utf-8"
).strip()


def limpiar_evidencias(evidencias: Any) -> list[dict[str, Any]]:
    """Solo fuentes con id y extracto; máximo 10; URLs https."""
    return saneado.sanear_evidencias(evidencias, MAX_EVIDENCIAS_REDACTOR)


def _unidades(evidencias: list[dict[str, Any]]) -> str:
    return "\n\n".join(
        f"[{evidencia['id']}] "
        f"{evidencia.get('titulo') or ''} · "
        f"{evidencia.get('localizador') or ''}\n"
        f"{evidencia['extracto']}"
        for evidencia in evidencias
    )


def _citas(texto: str, evidencias: list[dict[str, Any]]) -> list[str]:
    ids = {evidencia["id"] for evidencia in evidencias}
    vistas: list[str] = []
    for cita in RE_CITA.findall(texto):
        if cita in ids and cita not in vistas:
            vistas.append(cita)
    return vistas


def _cerrar(texto: str) -> str:
    limpio = texto.strip()
    if not limpio.endswith(ETIQUETA_CIERRE):
        limpio = f"{limpio}\n\n{ETIQUETA_CIERRE}"
    return limpio


def _urls(evidencias: list[dict[str, Any]]) -> dict[str, str]:
    return {
        evidencia["id"]: evidencia["url"]
        for evidencia in evidencias
        if evidencia.get("url")
    }


def _registrar(
    db: Session | None,
    asiento_id: uuid.UUID | None,
    usuario_id: uuid.UUID | None,
    config: Any,
    inicio: float,
    *,
    ok: bool,
    error: str | None = None,
    registrar: bool = True,
) -> None:
    if not registrar or db is None or asiento_id is None:
        return
    ia_uso.registrar(
        db,
        asiento_id=asiento_id,
        usuario_id=usuario_id,
        vista=ia_uso.CLAVE_URBALEX,
        skill=ia_uso.SKILL_REDACTOR,
        llm=True,
        proveedor=config.proveedor,
        modelo=config.modelo,
        duracion_ms=int((time.monotonic() - inicio) * 1000),
        ok=ok,
        error=error,
    )


async def redactar(
    q: str,
    evidencias: list[dict[str, Any]],
    *,
    db: Session | None = None,
    asiento_id: uuid.UUID | None = None,
    usuario_id: uuid.UUID | None = None,
    clave_cuota: Any | None = None,
    registrar_ia_uso: bool = True,
) -> dict[str, Any]:
    """Redacta solo sobre las unidades entregadas y valida las citas.

    Sin LLM responde 503 ``RESPUESTA_NO_CONFIGURADA`` (el llamador decide si
    degrada a fuentes + aviso); con la guardia EEE activa y el proveedor
    bloqueado responde 503 ``IA_SOLO_EEE``. Un fallo del proveedor se traduce a
    ``REDACTOR_ERROR``/``REDACTOR_TIMEOUT``. Si no hay ninguna cita válida,
    devuelve 200 con ``citacion_valida=False`` y ``respuesta=null``.
    """
    config = chat.configuracion_llm()
    if config is None:
        if chat.bloqueada_por_eee():
            raise ErrorApi(
                503,
                "IA_SOLO_EEE",
                "La guardia EEE está activa y el redactor no está autorizado. "
                "Se muestran solo las fuentes extractivas.",
            )
        raise ErrorApi(
            503,
            "RESPUESTA_NO_CONFIGURADA",
            "Falta la configuración del redactor. Se muestran solo las fuentes "
            "extractivas.",
        )

    limpias = limpiar_evidencias(evidencias)
    if not limpias:
        raise ErrorApi(
            400,
            "EVIDENCIAS_INVALIDAS",
            "Ninguna evidencia entregada tiene id y extracto utilizables.",
        )

    clave = clave_cuota if clave_cuota is not None else usuario_id
    if not chat.consumir_cuota(clave):
        raise ErrorApi(
            429,
            "CUOTA_LLM",
            "Demasiadas consultas en un minuto. Espera unos segundos.",
        )

    usuario = f"PREGUNTA: {q}\n\nUNIDADES NORMATIVAS:\n{_unidades(limpias)}"
    inicio = time.monotonic()
    try:
        respuesta = await chat.completar(
            config,
            SISTEMA_REDACTOR,
            [{"role": "user", "content": usuario}],
            max_tokens=MAX_TOKENS_REDACTOR,
            temperatura=TEMPERATURA_REDACTOR,
            timeout=TIMEOUT_REDACTOR,
        )
    except ErrorApi as error:
        codigo = (
            "REDACTOR_TIMEOUT"
            if error.codigo == "LLM_TIMEOUT"
            else "REDACTOR_ERROR"
        )
        _registrar(
            db,
            asiento_id,
            usuario_id,
            config,
            inicio,
            ok=False,
            error=codigo,
            registrar=registrar_ia_uso,
        )
        raise ErrorApi(error.status_code, codigo, error.detalle) from None
    except Exception:
        _registrar(
            db,
            asiento_id,
            usuario_id,
            config,
            inicio,
            ok=False,
            error="REDACTOR_ERROR",
            registrar=registrar_ia_uso,
        )
        raise ErrorApi(
            502, "REDACTOR_ERROR", "El redactor no está disponible."
        ) from None

    citas = _citas(respuesta, limpias)
    _registrar(
        db,
        asiento_id,
        usuario_id,
        config,
        inicio,
        ok=True,
        registrar=registrar_ia_uso,
    )

    if not citas:
        return {
            "ok": True,
            "citacion_valida": False,
            "respuesta": None,
            "detalle": (
                "La redacción no citó ninguna unidad recuperada: no se muestra. "
                "Consulta las fuentes extractivas."
            ),
        }

    return {
        "ok": True,
        "citacion_valida": True,
        "respuesta": _cerrar(respuesta),
        "citas": citas,
        "urls": _urls(limpias),
    }


async def normalizar(q: str, historial: Any) -> str:
    """Reescribe la pregunta para el corpus; si falla, usa la original.

    No se traza en ``ia_uso``: la transparencia reserva la fila para la
    llamada real al redactor. La normalización es auxiliar y nunca bloquea la
    consulta ni cambia la abstención.
    """
    config = chat.configuracion_llm()
    if config is None:
        return q
    conversacion = ""
    if isinstance(historial, list) and historial:
        partes = []
        for turno in historial[-MAX_HISTORIAL:]:
            if not isinstance(turno, dict):
                continue
            pregunta = saneado.texto(turno.get("q"), MAX_Q_HISTORIAL)
            respuesta = saneado.texto(turno.get("a"), MAX_A_HISTORIAL)
            if pregunta:
                partes.append(f"P: {pregunta}")
            if respuesta:
                partes.append(f"R: {respuesta}")
        if partes:
            conversacion = (
                "Conversación previa (para resolver pronombres y elipsis):\n"
                + "\n".join(partes)
                + "\n\n"
            )
    try:
        candidata = await chat.completar(
            config,
            SISTEMA_NORMALIZADOR,
            [{"role": "user", "content": conversacion + "PREGUNTA DEL USUARIO: " + q}],
            max_tokens=MAX_TOKENS_NORMALIZADOR,
            temperatura=0.0,
            timeout=TIMEOUT_NORMALIZADOR,
        )
    except Exception:
        return q
    limpia = candidata.strip().strip('"«»').strip()
    if 3 <= len(limpia) <= 1200:
        return limpia
    return q
