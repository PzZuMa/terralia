"""Soporte de los tests de EX-22 (servidor MCP stdio).

Tres piezas:

* ``ApiFalsa``: servidor HTTP local que imita ``/api/agentes/*``. Registra
  método, ruta, cabeceras y cuerpo, y permite forzar los estados que el
  servidor MCP debe mapear (401, 403, 429, 404, 501 y 503).
* ``ClienteMcp``: lanza ``python -m scripts.mcp_servidor`` por stdio y casa
  respuestas JSON-RPC por ``id``. Captura stdout y stderr para comprobar que
  el token no se filtra.
* ``api_real``: uvicorn de verdad sobre la base de test, para demostrar que el
  servidor MCP no es un mock de la lógica (auth, ámbitos, RLS y traza).

El token que usan los tests falsos es un literal de prueba: nunca es un token
válido ni se imprime. La API real usa los tokens creados por
``escenario_agentes``.
"""

from __future__ import annotations

import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]

MODELO_ID = "11111111-1111-4111-8111-111111111111"
PROYECTO_ID = "22222222-2222-4222-8222-222222222222"
TOKEN_FALSO = "obra_ag_token_de_prueba_no_real"

_FIN = object()

# Proveedores que se retiran del entorno del uvicorn de test: el objetivo es
# ejercitar la API real con hechos deterministas, sin llamar a ningún externo.
VARIABLES_PROVEEDOR = (
    "LLM_PROVIDER",
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_LIMITE_MIN",
    "LLM_TIMEOUT_SEGUNDOS",
    "LLM_MAX_TOKENS",
    "VISION_PROVIDER",
    "VISION_API_KEY",
    "VISION_BASE_URL",
    "VISION_MODEL",
    "VISION_TIMEOUT_SEGUNDOS",
    "VISION_MAX_TOKENS",
    "XAI_API_KEY",
    "XAI_BASE_URL",
    "XAI_MODEL",
    "IA_SOLO_EEE",
    "OBRA_IA_SOLO_EEE",
    "SUBENCARGADOS_PATH",
    "URBALEX_BASE_URL",
    "OBRA_URBALEX_COMPLETO_URL",
    "TERRAL_BASE_URL",
    "TERRAL_CODIGO",
    "BCF_CORE_URL",
    "BCF_CORE_KEY",
)


# ---------------------------------------------------------------------------
# API falsa
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PeticionApi:
    metodo: str
    ruta: str
    cabeceras: dict[str, str]
    cuerpo: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.cuerpo.decode("utf-8") or "{}")


def respuesta_por_defecto(
    metodo: str, ruta: str, cuerpo: dict[str, Any]
) -> tuple[int, dict[str, Any]]:
    """Respuestas realistas de la API de agente para cada herramienta."""
    if metodo == "GET" and ruta == "/api/agentes/skills":
        return 200, {
            "ok": True,
            "llm": False,
            "skills": {
                "Panel": [
                    {
                        "id": "parte-dia",
                        "nombre": "Parte del día",
                        "desc": "Prioriza lo urgente de hoy.",
                        "ref": None,
                        "refObligatoria": False,
                        "entrada": None,
                        "salida": "propuesta",
                        "col": "tareas",
                    }
                ]
            },
            "ambitos": ["Panel"],
            "rol": "operator",
        }
    if metodo == "POST" and ruta == "/api/agentes/skill":
        vista = str(cuerpo.get("vista") or "Panel")
        skill = str(cuerpo.get("skill") or "parte-dia")
        return 200, {
            "ok": True,
            "vista": vista,
            "skill": skill,
            "nombre": "Parte del día",
            "salida": "propuesta",
            "col": "tareas",
            "hechos": ["Hay 1 tarea pendiente", f"Skill {skill} ejecutada"],
            "fecha": "2026-10-23",
            "llm": False,
            "texto": None,
            "propuesta": [],
            "aBandeja": 0,
            "aviso": None,
        }
    if metodo == "GET" and ruta == "/api/agentes/organizacion":
        return 200, {
            "ok": True,
            "ultimoCiclo": {"id": "ciclo-1", "inicio": "2026-10-23T08:00:00+00:00"},
            "boletin": {"texto": "Boletín de prueba", "fin": None},
            "bandejaPendiente": 2,
        }
    if metodo == "GET" and ruta == "/api/agentes/cad":
        return 200, {
            "ok": True,
            "dxf": {"disponible": True, "motor": "ezdxf"},
            "freecad": {"disponible": False, "motor": "freecad"},
            "modelos": [
                {
                    "id": MODELO_ID,
                    "creadoEn": None,
                    "segmentos": 3,
                    "losas": 1,
                    "volumenMurosM3": 12.5,
                }
            ],
        }
    if metodo == "GET" and ruta == "/api/agentes/proyectos":
        return 200, {
            "ok": True,
            "proyectos": [
                {
                    "id": PROYECTO_ID,
                    "nombre": "Obra de prueba",
                    "expedienteId": None,
                    "partidas": 3,
                    "escala": 0.01,
                    "conPlano": False,
                    "actualizadoEn": None,
                }
            ],
        }
    if metodo == "POST" and ruta == "/api/agentes/skill-mesa":
        return 200, {
            "ok": True,
            "vista": str(cuerpo.get("vista") or "Mesa:Med"),
            "skill": str(cuerpo.get("skill") or "revisar-partidas"),
            "nombre": "Revisar partidas",
            "salida": "texto",
            "col": None,
            "hechos": ["3 partidas en el proyecto"],
            "fecha": "2026-10-23",
            "llm": False,
            "texto": None,
            "propuesta": [],
            "aBandeja": 0,
            "aviso": None,
        }
    if metodo == "POST" and ruta == "/api/agentes/freecad":
        return 200, {
            "ok": True,
            "id": MODELO_ID,
            "informe": {
                "ok": True,
                "volumen_muros_m3": 12.5,
                "losas_detalle": [{"area": 50.0}],
                "ml_muros": 30.0,
            },
        }
    if metodo == "GET" and ruta.startswith("/api/agentes/freecad/"):
        modelo = ruta.rsplit("/", 1)[-1]
        return 200, {
            "ok": True,
            "id": modelo,
            "informe": {
                "ok": True,
                "volumen_muros_m3": 12.5,
                "losas_detalle": [{"area": 50.0}],
                "ml_muros": 30.0,
            },
        }
    if metodo == "POST" and ruta == "/api/agentes/normativa":
        return 200, {
            "ok": True,
            "abstencion": False,
            "fuentes": [{"id": "cte-db-sua", "titulo": "DB-SUA 1"}],
            "respuesta": {
                "citacion_valida": True,
                "texto": "La altura mínima es 1,00 m.",
                "citas": [],
                "urls": {},
            },
            "aviso": None,
            "llm": False,
        }
    return 404, {"ok": False, "error": "RUTA_AGENTE_INVALIDA"}


class _ManejadorApi(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802
        self._atender("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._atender("POST")

    def _atender(self, metodo: str) -> None:
        falso: ApiFalsa = self.server.falso  # type: ignore[attr-defined]
        largo = int(self.headers.get("content-length") or 0)
        cuerpo = self.rfile.read(largo) if largo else b""
        cabeceras = {clave.lower(): valor for clave, valor in self.headers.items()}
        peticion = PeticionApi(metodo, self.path, cabeceras, cuerpo)
        with falso.candado:
            falso.peticiones.append(peticion)
            fallo = falso.fallo_actual
            respuesta = falso.respuestas.get((metodo, self.path))
        if fallo is not None:
            estado, codigo, detalle, ruta_exacta = fallo
            if ruta_exacta is None or self.path == ruta_exacta:
                self._responder(
                    estado, {"ok": False, "error": codigo, "detalle": detalle}
                )
                return
        if respuesta is not None:
            estado, datos = respuesta
            self._responder(estado, datos)
            return
        try:
            datos_json = json.loads(cuerpo.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            datos_json = {}
        if not isinstance(datos_json, dict):
            datos_json = {}
        estado, datos = respuesta_por_defecto(metodo, self.path, datos_json)
        self._responder(estado, datos)

    def _responder(self, estado: int, datos: Any) -> None:
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(estado)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_args: Any) -> None:
        """Silencia el log del servidor."""


class ApiFalsa:
    """Servidor HTTP mínimo que imita la API de agente."""

    def __init__(self) -> None:
        self.peticiones: list[PeticionApi] = []
        self.fallo_actual: tuple[int, str, str | None, str | None] | None = None
        self.respuestas: dict[tuple[str, str], tuple[int, Any]] = {}
        self.candado = threading.Lock()
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _ManejadorApi)
        self.servidor.daemon_threads = True
        self.servidor.falso = self  # type: ignore[attr-defined]
        self._hilo = threading.Thread(
            target=self.servidor.serve_forever, name="api-falsa-mcp", daemon=True
        )
        self._hilo.start()

    @property
    def base_url(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}"

    @property
    def ultima(self) -> PeticionApi:
        with self.candado:
            assert self.peticiones, "la API falsa no recibió peticiones"
            return self.peticiones[-1]

    def peticiones_copia(self) -> list[PeticionApi]:
        with self.candado:
            return list(self.peticiones)

    def fallar(
        self,
        estado: int,
        codigo: str,
        detalle: str | None = None,
        ruta: str | None = None,
    ) -> None:
        with self.candado:
            self.fallo_actual = (estado, codigo, detalle, ruta)

    def limpiar_fallo(self) -> None:
        with self.candado:
            self.fallo_actual = None

    def responder(self, metodo: str, ruta: str, datos: Any, estado: int = 200) -> None:
        with self.candado:
            self.respuestas[(metodo, ruta)] = (estado, datos)

    def reiniciar(self) -> None:
        with self.candado:
            self.peticiones.clear()
            self.fallo_actual = None
            self.respuestas.clear()

    def parar(self) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()
        self._hilo.join(timeout=5)


@pytest.fixture
def api_falsa() -> ApiFalsa:
    falso = ApiFalsa()
    try:
        yield falso
    finally:
        falso.parar()


# ---------------------------------------------------------------------------
# Cliente stdio
# ---------------------------------------------------------------------------


class ClienteMcp:
    """Lanza el servidor MCP por stdio y habla JSON-RPC con él."""

    def __init__(
        self,
        base_url: str | None,
        token: str | None = None,
        *,
        env_extra: dict[str, str] | None = None,
    ) -> None:
        self.token = token
        self._cola: queue.Queue[Any] = queue.Queue()
        self._stdout: list[str] = []
        self._stderr: list[str] = []
        self._pendientes: list[dict[str, Any]] = []
        self._candado = threading.Lock()
        self._contador = 0

        entorno = os.environ.copy()
        entorno["PYTHONPATH"] = os.pathsep.join(
            [str(BACKEND_DIR), entorno.get("PYTHONPATH", "")]
        ).strip(os.pathsep)
        entorno["PYTHONUNBUFFERED"] = "1"
        entorno.pop("TERRALIA_URL", None)
        entorno.pop("TERRALIA_TOKEN", None)
        if base_url is not None:
            entorno["TERRALIA_URL"] = base_url
        if token is not None:
            entorno["TERRALIA_TOKEN"] = token
        if env_extra:
            entorno.update(env_extra)

        self._proceso = subprocess.Popen(
            [sys.executable, "-m", "scripts.mcp_servidor"],
            cwd=str(BACKEND_DIR),
            env=entorno,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self._hilo_out = threading.Thread(target=self._leer_stdout, daemon=True)
        self._hilo_err = threading.Thread(target=self._leer_stderr, daemon=True)
        self._hilo_out.start()
        self._hilo_err.start()

    # -- lectura ---------------------------------------------------------

    def _leer_stdout(self) -> None:
        assert self._proceso.stdout is not None
        for linea in self._proceso.stdout:
            with self._candado:
                self._stdout.append(linea)
            texto = linea.strip()
            if not texto:
                continue
            try:
                self._cola.put(json.loads(texto))
            except json.JSONDecodeError:
                self._cola.put(texto)
        self._cola.put(_FIN)

    def _leer_stderr(self) -> None:
        assert self._proceso.stderr is not None
        for linea in self._proceso.stderr:
            with self._candado:
                self._stderr.append(linea)

    @property
    def stdout_completo(self) -> str:
        with self._candado:
            return "".join(self._stdout)

    @property
    def stderr_completo(self) -> str:
        with self._candado:
            return "".join(self._stderr)

    @property
    def pendientes(self) -> list[dict[str, Any]]:
        with self._candado:
            return list(self._pendientes)

    @property
    def codigo_salida(self) -> int | None:
        return self._proceso.returncode

    # -- escritura -------------------------------------------------------

    def _escribir(self, mensaje: dict[str, Any]) -> None:
        assert self._proceso.stdin is not None
        try:
            self._proceso.stdin.write(
                json.dumps(mensaje, ensure_ascii=False, separators=(",", ":")) + "\n"
            )
            self._proceso.stdin.flush()
        except (BrokenPipeError, ValueError) as exc:
            raise AssertionError(
                "El servidor MCP cerró stdin: "
                f"{exc}. stderr: {self.stderr_completo[-500:]}"
            ) from exc

    def enviar(
        self,
        metodo: str,
        params: Any = None,
        *,
        id: Any = None,
        notificacion: bool = False,
    ) -> Any:
        mensaje: dict[str, Any] = {"jsonrpc": "2.0", "method": metodo}
        if params is not None:
            mensaje["params"] = params
        if not notificacion:
            if id is None:
                self._contador += 1
                id = self._contador
            mensaje["id"] = id
        self._escribir(mensaje)
        return mensaje.get("id")

    def enviar_crudo(self, linea: str) -> None:
        assert self._proceso.stdin is not None
        try:
            self._proceso.stdin.write(linea + "\n")
            self._proceso.stdin.flush()
        except (BrokenPipeError, ValueError) as exc:
            raise AssertionError(
                f"El servidor MCP cerró stdin: {exc}"
            ) from exc

    # -- mensajes --------------------------------------------------------

    def siguiente_mensaje(self, timeout: float = 20.0) -> dict[str, Any]:
        try:
            elemento = self._cola.get(timeout=timeout)
        except queue.Empty:
            raise AssertionError(
                "El servidor MCP no respondió. stderr: "
                + self.stderr_completo[-500:]
            ) from None
        if elemento is _FIN:
            raise AssertionError(
                "El servidor MCP terminó antes de responder (código "
                f"{self.codigo_salida}). stderr: {self.stderr_completo[-500:]}"
            )
        if isinstance(elemento, str):
            raise AssertionError(
                f"El servidor MCP escribió algo que no es JSON: {elemento!r}"
            )
        if not isinstance(elemento, dict):
            raise AssertionError(f"Mensaje MCP inesperado: {elemento!r}")
        return elemento

    def peticion(
        self,
        metodo: str,
        params: Any = None,
        *,
        timeout: float = 20.0,
        id: Any = None,
    ) -> dict[str, Any]:
        identificador = self.enviar(metodo, params, id=id)
        limite = time.monotonic() + timeout
        while True:
            restante = max(0.1, limite - time.monotonic())
            mensaje = self.siguiente_mensaje(restante)
            if mensaje.get("id") == identificador:
                return mensaje
            with self._candado:
                self._pendientes.append(mensaje)

    # -- atajos ----------------------------------------------------------

    def initialize(self) -> dict[str, Any]:
        return self.peticion("initialize", {})

    def notificar_inicializado(self) -> None:
        self.enviar("notifications/initialized", notificacion=True)

    def tools_list(self) -> dict[str, Any]:
        return self.peticion("tools/list", {})

    def llamar(
        self,
        nombre: str,
        argumentos: dict[str, Any] | None = None,
        *,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        return self.peticion(
            "tools/call",
            {"name": nombre, "arguments": argumentos or {}},
            timeout=timeout,
        )

    @staticmethod
    def texto(respuesta: dict[str, Any]) -> str:
        resultado = respuesta.get("result") or {}
        contenido = resultado.get("content") or []
        assert contenido, f"respuesta MCP sin content: {respuesta}"
        return str(contenido[0].get("text", ""))

    @staticmethod
    def json_contenido(respuesta: dict[str, Any]) -> Any:
        return json.loads(ClienteMcp.texto(respuesta))

    @staticmethod
    def es_error(respuesta: dict[str, Any]) -> bool:
        return bool((respuesta.get("result") or {}).get("isError"))

    # -- cierre ----------------------------------------------------------

    def cerrar(self) -> None:
        if self._proceso.poll() is None:
            try:
                if self._proceso.stdin is not None:
                    self._proceso.stdin.close()
            except OSError:
                pass
            try:
                self._proceso.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proceso.terminate()
                try:
                    self._proceso.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._proceso.kill()
                    self._proceso.wait(timeout=3)
        self._hilo_out.join(timeout=2)
        self._hilo_err.join(timeout=2)
        for flujo in (self._proceso.stdout, self._proceso.stderr):
            if flujo is not None:
                try:
                    flujo.close()
                except OSError:
                    pass

    def __enter__(self) -> ClienteMcp:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.cerrar()


# ---------------------------------------------------------------------------
# API real (uvicorn sobre la base de test)
# ---------------------------------------------------------------------------


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def entorno_backend(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Entorno del backend sin proveedores externos ni secretos de IA."""
    entorno = os.environ.copy()
    entorno["PYTHONPATH"] = os.pathsep.join(
        [str(BACKEND_DIR), entorno.get("PYTHONPATH", "")]
    ).strip(os.pathsep)
    entorno["PYTHONUNBUFFERED"] = "1"
    for nombre in VARIABLES_PROVEEDOR:
        entorno.pop(nombre, None)
    if extra:
        entorno.update(extra)
    return entorno


def _drenar(flujo: Any) -> None:
    for _linea in flujo:
        pass


@pytest.fixture
def api_real(client) -> str:
    """Uvicorn real sobre ``terralia_test``; no es un mock de la lógica."""
    del client  # asegura que las migraciones y la app de test están listas
    puerto = _puerto_libre()
    entorno = entorno_backend(
        {
            "APP_ENV": "test",
            "COOKIE_SECURE": "false",
            "UVICORN_WORKERS": "1",
        }
    )
    proceso = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(puerto),
            "--log-level",
            "warning",
            "--no-access-log",
        ],
        cwd=str(BACKEND_DIR),
        env=entorno,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    assert proceso.stderr is not None
    hilo = threading.Thread(
        target=_drenar,
        args=(proceso.stderr,),
        name="uvicorn-api-real",
        daemon=True,
    )
    hilo.start()

    base_url = f"http://127.0.0.1:{puerto}"
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    limite = time.monotonic() + 40
    while time.monotonic() < limite:
        if proceso.poll() is not None:
            break
        try:
            with abridor.open(
                base_url + "/api/health", timeout=1
            ) as respuesta:
                if respuesta.status == 200:
                    break
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)
    else:
        proceso.kill()
        raise AssertionError("El uvicorn de test no arrancó en 40 s")
    if proceso.poll() is not None:
        raise AssertionError(
            f"El uvicorn de test terminó con código {proceso.returncode}"
        )

    try:
        yield base_url
    finally:
        proceso.terminate()
        try:
            proceso.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proceso.kill()
            proceso.wait(timeout=5)
        hilo.join(timeout=2)


def esperar(
    condicion: Callable[[], bool], timeout: float = 8.0, intervalo: float = 0.1
) -> None:
    """Espera activa a que la traza (o el estado) esté disponible."""
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        if condicion():
            return
        time.sleep(intervalo)
    raise AssertionError("condición no cumplida a tiempo")
