"""Cliente del sidecar UrbaLex (EX-19).

Re-deriva el proxy del sistema anterior con las adaptaciones del plan:

* **Allowlist explícita**: las rutas que se pueden pedir al sidecar son un
  conjunto cerrado; cualquier otra cosa responde 404 ``RUTA_URBALEX_INVALIDA``
  sin llamar al servicio. No hay proxy genérico ni construcción de URL con
  entrada del cliente.
* **Transporte**: ``httpx2``, sin redirecciones, solo ``http``/``https``, sin
  credenciales en la URL base (``user:pass@``), y como máximo 4 MB de
  respuesta. La URL y la clave nunca se registran ni se devuelven.
* **Timeouts por ruta**: constantes de módulo (no variables de entorno) para
  que el contrato sea determinista y testeable: salud 15 s, consulta 30 s,
  vigencia 45 s, certificado 60 s y descarga de certificado 30 s.
* **Concurrencia**: 2 llamadas activas y cola de 20; la 23.ª responde 503
  ``URBALEX_SATURADO`` sin tocar el sidecar. El control es por proceso
  (``UVICORN_WORKERS=1``), igual que la cuota de IA.
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx2 as httpx

from app.core.errores import ErrorApi

TIMEOUT_SALUD = 15.0
TIMEOUT_CONSULTA = 30.0
TIMEOUT_VIGENCIA = 45.0
TIMEOUT_CERTIFICADO = 60.0
TIMEOUT_DESCARGA_CERTIFICADO = 30.0

MAXIMO_ACTIVOS = 2
COLA_MAXIMA = 20
MAX_RESPUESTA_BYTES = 4 * 1024 * 1024

# Allowlist de rutas (sin query). Las rutas con identificador se validan antes
# de llamar; aquí se fija el prefijo exacto que puede llegar al sidecar.
RUTAS_EXACTAS = frozenset(
    {
        "/health",
        "/sentinel/status",
        "/official/norms",
        "/chat_decide",
        "/official/certificates",
    }
)
PREFIJOS = ("/official/verify/", "/official/certificates/")


@dataclass(frozen=True)
class ConfigUrbaLex:
    base: str


@dataclass(frozen=True)
class RespuestaSidecar:
    estado: int
    tipo: str
    texto: str

    @property
    def es_exito(self) -> bool:
        return 200 <= self.estado < 300

    def json(self) -> Any:
        import json

        return json.loads(self.texto)


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------


def configuracion() -> ConfigUrbaLex | None:
    """URL del túnel privado, o ``None`` si no está configurado o no es válida.

    Se lee el entorno en cada llamada (tests y redespliegue sin reiniciar).
    Se rechaza cualquier esquema que no sea ``http``/``https``, las URLs sin
    host y las que llevan credenciales embebidas: una URL ``file://`` o
    ``http://user:pass@host`` deja el módulo sin configurar en vez de
    convertirse en una petición local o filtrar la clave en logs.
    """
    import os

    crudo = (os.environ.get("URBALEX_BASE_URL") or "").strip()
    if not crudo:
        return None
    partes = urlparse(crudo)
    if partes.scheme not in {"http", "https"} or not partes.netloc:
        return None
    if partes.username or partes.password:
        return None
    if partes.query or partes.fragment:
        return None
    return ConfigUrbaLex(base=crudo.rstrip("/"))


def esta_configurado() -> bool:
    return configuracion() is not None


def _ruta_permitida(ruta: str) -> bool:
    camino = ruta.split("?", 1)[0]
    if camino in RUTAS_EXACTAS:
        return True
    return any(camino.startswith(prefijo) for prefijo in PREFIJOS)


# ---------------------------------------------------------------------------
# Concurrencia 2 + cola 20
# ---------------------------------------------------------------------------


class ControlConcurrencia:
    """Semáforo con cola acotada que no depende de un único event loop.

    Los dos primeros huecos se conceden directamente. Los siguientes esperan
    en un ``asyncio.Semaphore`` propio del loop (los tests crean loops nuevos)
    y, al liberarse un hueco, se lo cede al primero de la cola sin volver a
    contar el activo.
    """

    def __init__(self, maximo: int = MAXIMO_ACTIVOS, cola: int = COLA_MAXIMA) -> None:
        self.maximo = maximo
        self.cola = cola
        self._lock = threading.Lock()
        self._activos = 0
        self._esperando = 0
        self._semaforos: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}

    def _semaforo(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        with self._lock:
            semaforo = self._semaforos.get(loop)
            if semaforo is None:
                semaforo = asyncio.Semaphore(0)
                self._semaforos[loop] = semaforo
            return semaforo

    async def adquirir(self) -> None:
        with self._lock:
            if self._activos < self.maximo:
                self._activos += 1
                return
            if self._esperando >= self.cola:
                raise ErrorApi(
                    503,
                    "URBALEX_SATURADO",
                    "Hay demasiadas consultas en curso. Reintenta en unos segundos.",
                )
            self._esperando += 1

        try:
            await self._semaforo().acquire()
        except BaseException:
            with self._lock:
                self._esperando -= 1
            raise
        with self._lock:
            self._esperando -= 1

    def liberar(self) -> None:
        with self._lock:
            if self._esperando > 0:
                transferir = True
            else:
                self._activos -= 1
                transferir = False
        if transferir:
            self._semaforo().release()

    def reiniciar(self) -> None:
        with self._lock:
            self._activos = 0
            self._esperando = 0
            self._semaforos.clear()


control = ControlConcurrencia()


def reiniciar_estado() -> None:
    """Reinicia el control de concurrencia (tests y arranques controlados)."""
    control.reiniciar()


# ---------------------------------------------------------------------------
# Llamada
# ---------------------------------------------------------------------------


async def llamar(
    metodo: str,
    ruta: str,
    *,
    cuerpo: dict[str, Any] | None = None,
    timeout: float,
) -> RespuestaSidecar:
    """Petición allowlisted al sidecar; traduce fallos a códigos estables."""
    config = configuracion()
    if config is None:
        raise ErrorApi(
            503,
            "URBALEX_NO_CONFIGURADO",
            "Falta URBALEX_BASE_URL en el servidor (túnel privado a UrbaLex). "
            "Se muestra este estado; no se sustituye por otra fuente.",
        )
    if not _ruta_permitida(ruta):
        raise ErrorApi(404, "RUTA_URBALEX_INVALIDA")
    if not ruta.startswith("/"):
        raise ErrorApi(404, "RUTA_URBALEX_INVALIDA")

    await control.adquirir()
    try:
        cabeceras = {"content-type": "application/json"} if cuerpo is not None else {}
        try:
            async with httpx.AsyncClient(
                timeout=timeout, follow_redirects=False
            ) as cliente:
                respuesta = await cliente.request(
                    metodo,
                    config.base + ruta,
                    headers=cabeceras,
                    json=cuerpo,
                )
        except httpx.TimeoutException:
            raise ErrorApi(
                504,
                "URBALEX_TIMEOUT",
                "El servicio de normativa no respondió a tiempo.",
            ) from None
        except httpx.HTTPError:
            raise ErrorApi(
                502,
                "URBALEX_NO_DISPONIBLE",
                "El servicio de normativa no está disponible.",
            ) from None

        contenido = respuesta.content
        if len(contenido) > MAX_RESPUESTA_BYTES:
            raise ErrorApi(
                502,
                "URBALEX_ERROR",
                "El servicio de normativa devolvió una respuesta demasiado grande.",
            )
        if respuesta.status_code >= 300:
            raise ErrorApi(
                502,
                "URBALEX_ERROR",
                f"El servicio de normativa respondió {respuesta.status_code}.",
            )
        return RespuestaSidecar(
            estado=respuesta.status_code,
            tipo=respuesta.headers.get("content-type", ""),
            texto=contenido.decode("utf-8", errors="replace"),
        )
    finally:
        control.liberar()
