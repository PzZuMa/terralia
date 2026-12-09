"""Cliente dedicado de xAI/Grok para la organización (EX-20).

Se crea un cliente propio, no se amplía ``chat.completar``: la organización
necesita la **Responses API** con ``web_search``/``x_search`` y anotaciones
``url_citation``, un contrato distinto del chat compatible con OpenAI. Se
reutiliza ``httpx2`` (mismo transporte y política de redirecciones) y la cuota
del chat la consume el runner antes de cada llamada; aquí no se duplica ninguna
de las dos cosas.

* Solo ``http``/``https``, sin credenciales embebidas, sin query ni fragmento
  en la URL base ni redirecciones. La URL y la clave nunca se registran ni se
  devuelven.
* ``XAI_BASE_URL`` por defecto ``https://api.x.ai/v1``; ``XAI_MODEL`` por
  defecto ``grok-4.7``.
* Timeouts de módulo (no variables de entorno) para que el contrato sea
  determinista: 60 s para redactar, 120 s para investigar.
* Un fallo del proveedor se traduce a ``XAI_NO_DISPONIBLE`` (502),
  ``XAI_TIMEOUT`` (504) o ``XAI_ERROR`` (502). El runner los cuenta como error
  de tarea y el ciclo sigue.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx2 as httpx

from app.core.errores import ErrorApi
from app.services.ia import eee

BASE_POR_DEFECTO = "https://api.x.ai/v1"
MODELO_POR_DEFECTO = "grok-4.7"

TIMEOUT_COMPLETAR = 60.0
TIMEOUT_INVESTIGACION = 120.0
MAX_RESPUESTA_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class ConfigGrok:
    clave: str
    base: str
    modelo: str

    @property
    def etiqueta(self) -> str:
        return f"xai:{self.modelo}"


def _configuracion_sin_guardia() -> ConfigGrok | None:
    clave = (os.environ.get("XAI_API_KEY") or "").strip()
    if not clave:
        return None
    base = (os.environ.get("XAI_BASE_URL") or BASE_POR_DEFECTO).strip().rstrip("/")
    partes = urlparse(base)
    if (
        partes.scheme not in {"http", "https"}
        or not partes.netloc
        or partes.username
        or partes.password
        or partes.query
        or partes.fragment
    ):
        return None
    modelo = (os.environ.get("XAI_MODEL") or MODELO_POR_DEFECTO).strip()
    return ConfigGrok(
        clave=clave,
        base=base,
        modelo=modelo or MODELO_POR_DEFECTO,
    )


def configuracion() -> ConfigGrok | None:
    """Config efectiva, o ``None`` si no hay clave, la URL no es válida o la
    guardia EEE bloquea el proveedor xAI."""
    config = _configuracion_sin_guardia()
    if config is None:
        return None
    if not eee.proveedor_permitido("xai"):
        return None
    return config


def esta_configurado() -> bool:
    return configuracion() is not None


# ---------------------------------------------------------------------------
# Transporte y parseo
# ---------------------------------------------------------------------------


async def _llamar(
    config: ConfigGrok, cuerpo: dict[str, Any], timeout: float
) -> dict[str, Any]:
    cabeceras = {
        "content-type": "application/json",
        "authorization": f"Bearer {config.clave}",
    }
    try:
        async with httpx.AsyncClient(
            timeout=timeout, follow_redirects=False
        ) as cliente:
            respuesta = await cliente.post(
                f"{config.base}/responses", headers=cabeceras, json=cuerpo
            )
    except httpx.TimeoutException:
        raise ErrorApi(
            504, "XAI_TIMEOUT", "El proveedor de investigación no respondió a tiempo."
        ) from None
    except httpx.HTTPError:
        # No se incluye la URL: podría llevar credenciales en el userinfo.
        raise ErrorApi(
            502,
            "XAI_NO_DISPONIBLE",
            "El proveedor de investigación no está disponible.",
        ) from None

    if len(respuesta.content) > MAX_RESPUESTA_BYTES:
        raise ErrorApi(
            502, "XAI_ERROR", "El proveedor devolvió una respuesta demasiado grande."
        )
    if not respuesta.is_success:
        raise ErrorApi(
            502,
            "XAI_NO_DISPONIBLE",
            f"El proveedor de investigación respondió {respuesta.status_code}.",
        )
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorApi(
            502, "XAI_ERROR", "El proveedor devolvió JSON ilegible."
        ) from None
    if not isinstance(datos, dict):
        raise ErrorApi(
            502, "XAI_ERROR", "El proveedor devolvió una estructura inesperada."
        )
    return datos


def _titulo(anotacion: dict[str, Any]) -> str | None:
    titulo = anotacion.get("title")
    if not isinstance(titulo, str) or not titulo.strip() or titulo.strip().isdigit():
        return None
    return titulo.strip()[:300]


def _fuente(url: Any, titulo: Any, citada: bool) -> dict[str, Any] | None:
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return None
    limpio = url[:2000]
    return {
        "url": limpio,
        "titulo": titulo if isinstance(titulo, str) and titulo else None,
        "citada": citada,
    }


def leer_respuesta(datos: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Texto y fuentes de una respuesta Responses (anotaciones + citations)."""
    texto = datos.get("output_text")
    if not isinstance(texto, str):
        texto = ""
    fuentes: dict[str, dict[str, Any]] = {}
    for salida in datos.get("output") or []:
        if not isinstance(salida, dict) or salida.get("type") != "message":
            continue
        for contenido in salida.get("content") or []:
            if not isinstance(contenido, dict):
                continue
            if contenido.get("type") == "output_text":
                fragmento = contenido.get("text")
                if not datos.get("output_text") and isinstance(fragmento, str):
                    texto += fragmento
            for anotacion in contenido.get("annotations") or []:
                if not isinstance(anotacion, dict) or anotacion.get("type") != "url_citation":
                    continue
                fuente = _fuente(
                    anotacion.get("url"), _titulo(anotacion), citada=True
                )
                if fuente is not None:
                    fuentes.setdefault(fuente["url"], fuente)
    for cita in datos.get("citations") or []:
        if isinstance(cita, str):
            fuente = _fuente(cita, None, citada=False)
        elif isinstance(cita, dict):
            fuente = _fuente(cita.get("url"), _titulo(cita), citada=False)
        else:
            fuente = None
        if fuente is not None:
            fuentes.setdefault(fuente["url"], fuente)
    return texto, list(fuentes.values())


def _sin_texto(datos: dict[str, Any]) -> bool:
    texto, _fuentes = leer_respuesta(datos)
    return not texto.strip()


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


async def completar(
    config: ConfigGrok,
    sistema: str,
    mensajes: list[dict[str, str]],
    *,
    json: bool = False,
    max_tokens: int = 1800,
    temperatura: float = 0.3,
    timeout: float | None = None,
) -> str:
    instruccion = sistema
    if json:
        instruccion += "\nResponde SOLO con un objeto JSON válido, sin texto fuera del JSON."
    cuerpo = {
        "model": config.modelo,
        "input": [{"role": "system", "content": instruccion}, *mensajes],
        "max_output_tokens": max_tokens,
        "temperature": temperatura,
        "stream": False,
    }
    datos = await _llamar(config, cuerpo, timeout or TIMEOUT_COMPLETAR)
    texto, _fuentes = leer_respuesta(datos)
    if _sin_texto(datos):
        raise ErrorApi(502, "XAI_ERROR", "El proveedor devolvió una respuesta vacía.")
    return texto


async def investigar(
    config: ConfigGrok,
    *,
    sistema: str,
    consulta: str,
    web: bool = True,
    x: bool = False,
    dominios: list[str] | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    herramientas: list[dict[str, Any]] = []
    if web:
        herramienta: dict[str, Any] = {"type": "web_search"}
        if dominios:
            herramienta["filters"] = {"allowed_domains": dominios[:5]}
        herramientas.append(herramienta)
    if x:
        herramienta_x: dict[str, Any] = {"type": "x_search"}
        if desde:
            herramienta_x["from_date"] = desde
        if hasta:
            herramienta_x["to_date"] = hasta
        herramientas.append(herramienta_x)
    cuerpo = {
        "model": config.modelo,
        "input": [
            {"role": "system", "content": sistema},
            {"role": "user", "content": consulta},
        ],
        "tools": herramientas,
        "max_turns": 6,
        "stream": False,
    }
    datos = await _llamar(config, cuerpo, timeout or TIMEOUT_INVESTIGACION)
    texto, fuentes = leer_respuesta(datos)
    return {
        "texto": texto,
        "fuentes": fuentes,
        "sinFuentes": len(fuentes) == 0,
    }
