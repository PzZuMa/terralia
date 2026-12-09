"""Soporte de los tests de EX-16 (asistente chat).

Dos asientos con todos los roles que puede tener una sesión de asiento, tokens
de acceso y un **servidor LLM falso** que habla los dos contratos soportados:

* OpenAI-compatible: ``POST /chat/completions`` con ``Authorization: Bearer``.
* Anthropic: ``POST /messages`` con ``x-api-key`` y ``anthropic-version``.

No hay proveedor LLM real en este host y el ``.env`` no tiene claves: el falso
es la única fuente de respuestas. Registra método, ruta, cabeceras y cuerpo de
cada petición, y permite configurar respuesta, error, respuesta vacía y
latencia (para el timeout).

Este módulo **no importa** ``app.services.chat`` al cargarse: en la fase roja
el módulo aún no existe y el resto de la suite debe poder recolectarse.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("ffffffff-ffff-4fff-8fff-fffffffffff1")
ASIENTO_B = uuid.UUID("ffffffff-ffff-4fff-8fff-fffffffffff2")

ROLES_ASIENTO = ("gestor", "estudio", "socio", "tecnico", "delineante", "operator")
CLAVE = "clave-de-prueba-123"

CLAVE_LLM = "clave-llm-de-prueba-no-real"
MODELO_OPENAI = "modelo-openai-prueba"
MODELO_ANTHROPIC = "modelo-anthropic-prueba"
RESPUESTA_TEXTO = "Respuesta sintética del proveedor."


# ---------------------------------------------------------------------------
# Escenario de asientos (mismo patrón que EX-10/EX-12)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EscenarioChat:
    tokens: dict[str, str]
    a_gestor_id: uuid.UUID
    b_gestor_id: uuid.UUID
    b_gestor_token: str
    plataforma_token: str


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _insertar_asiento(connection, asiento_id: uuid.UUID, codigo: str, nombre: str) -> None:
    connection.execute(
        text(
            """
            INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
            VALUES (CAST(:id AS uuid), :codigo, :nombre, true, now(), now())
            """
        ),
        {"id": str(asiento_id), "codigo": codigo, "nombre": nombre},
    )


def _insertar_usuario(
    connection,
    user_id: uuid.UUID,
    email: str,
    role: str,
    asiento_id: uuid.UUID | None,
    hashed_password: str,
) -> None:
    connection.execute(
        text(
            """
            INSERT INTO users (
                id, email, hashed_password, full_name, role, is_active,
                asiento_id, created_at, updated_at
            )
            VALUES (
                CAST(:id AS uuid), :email, :hashed_password, :full_name, :role, true,
                CAST(:asiento_id AS uuid), now(), now()
            )
            """
        ),
        {
            "id": str(user_id),
            "email": email,
            "hashed_password": hashed_password,
            "full_name": f"{role} EX-16",
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


@pytest.fixture
def escenario_chat() -> EscenarioChat:
    hashed = hash_password(CLAVE)
    tokens: dict[str, str] = {}
    ids: dict[str, uuid.UUID] = {}

    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "CHAT-A", "Asiento chat A")
        _insertar_asiento(connection, ASIENTO_B, "CHAT-B", "Asiento chat B")
        for indice, rol in enumerate(ROLES_ASIENTO):
            user_id = uuid.UUID(f"ffffffff-ffff-4fff-8fff-ffffffffff{indice:02d}")
            ids[rol] = user_id
            _insertar_usuario(
                connection,
                user_id,
                f"{rol}-ex16@terralia.es",
                rol,
                ASIENTO_A,
                hashed,
            )
        b_gestor = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffb1")
        plataforma = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffc1")
        _insertar_usuario(
            connection, b_gestor, "gestor-ex16-b@terralia.es", "gestor", ASIENTO_B, hashed
        )
        insertar_platform_admin(
            connection,
            plataforma,
            "plataforma-ex16@terralia.es",
            "Plataforma",
            hashed,
        )

    for rol, user_id in ids.items():
        tokens[rol] = create_access_token(str(user_id))
    tokens["b_gestor"] = create_access_token(str(b_gestor))
    tokens["plataforma"] = token_platform_admin(plataforma)

    return EscenarioChat(
        tokens=tokens,
        a_gestor_id=ids["gestor"],
        b_gestor_id=b_gestor,
        b_gestor_token=tokens["b_gestor"],
        plataforma_token=tokens["plataforma"],
    )


# ---------------------------------------------------------------------------
# Proyecto sembrado por la API de EX-10
# ---------------------------------------------------------------------------

GEOMETRICO = {
    "tipo": "longitud",
    "etiqueta": "Muro sur chat",
    "puntos": [{"x": 0, "y": 0}, {"x": 100, "y": 0}],
    "precio": 10,
    "desperdicio": 10,
    "origen": "manual",
    "pagina": 1,
}

PARTIDA_BC3 = {
    "tipo": "bc3",
    "etiqueta": "Partida BC3 chat",
    "puntos": [],
    "precio": 20,
    "desperdicio": 0,
    "origen": "bc3",
    "ref": "bc3:chat.1",
    "cantidad": 2,
    "unidad": "ud",
    "pagina": 1,
}

COMPROBACIONES = [
    {
        "elemento": "muro",
        "elementoNombre": "Muro fachada chat",
        "detalle": "U = 0,28 W/m²K",
        "resultado": "CUMPLE",
        "tipo": "norma",
        "revision": "revisado",
        "evidencia": {
            "id": "EV-CHAT",
            "ref": "DB-HE1",
            "estado": "VERIFICADO_OFICIAL",
        },
    },
    {
        "elemento": "cubierta",
        "elementoNombre": "Cubierta chat",
        "detalle": "U = 0,55 W/m²K",
        "resultado": "NO_CUMPLE",
        "tipo": "norma",
        "revision": "pendiente",
    },
]


def crear_proyecto_chat(
    client,
    token: str,
    nombre: str = "Obra chat EX-16",
    *,
    escala: float | None = 0.05,
    zona: str = "B3",
    items: list[dict[str, Any]] | None = None,
    comprobaciones: list[dict[str, Any]] | None = None,
) -> str:
    """Crea el proyecto por la API autenticada de EX-10 y devuelve su id."""
    alta = client.post("/api/proyectos", json={"nombre": nombre}, headers=auth(token))
    assert alta.status_code == 200, alta.text
    proyecto_id = alta.json()["proyecto"]["id"]
    guardado = client.put(
        f"/api/proyectos/{proyecto_id}",
        json={
            "proyecto": {
                "escala": escala,
                "zona": zona,
                "items": items if items is not None else [GEOMETRICO, PARTIDA_BC3],
                "comprobaciones": (
                    comprobaciones if comprobaciones is not None else COMPROBACIONES
                ),
            }
        },
        headers=auth(token),
    )
    assert guardado.status_code == 200, guardado.text
    return proyecto_id


# ---------------------------------------------------------------------------
# Servidor LLM falso
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PeticionLLM:
    metodo: str
    ruta: str
    cabeceras: dict[str, str]
    cuerpo: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.cuerpo.decode("utf-8"))


class _ManejadorLLM(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802 (contrato de BaseHTTPRequestHandler)
        falso: LLMFalso = self.server.falso  # type: ignore[attr-defined]
        largo = int(self.headers.get("content-length") or 0)
        cuerpo = self.rfile.read(largo) if largo else b""
        cabeceras = {clave.lower(): valor for clave, valor in self.headers.items()}
        with falso._lock:
            falso.peticiones.append(PeticionLLM("POST", self.path, cabeceras, cuerpo))
            estado = falso.estado
            demora = falso.demora
            texto = falso.texto
            vacio = falso.vacio
            crudo = falso.respuesta_cruda
            respondedor = falso.respondedor

        if demora:
            time.sleep(demora)
        if estado != 200:
            self._responder(estado, json.dumps({"error": {"message": "fallo simulado"}}).encode())
            return
        if crudo is not None:
            self._responder(200, crudo)
            return

        if respondedor is not None:
            try:
                datos_peticion = json.loads(cuerpo.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                datos_peticion = {}
            texto = respondedor(self.path, datos_peticion)

        if self.path.endswith("/messages"):
            contenido = [] if vacio else [{"type": "text", "text": texto}]
            datos = {
                "id": "msg_sintetico",
                "type": "message",
                "role": "assistant",
                "content": contenido,
            }
        else:
            datos = {
                "id": "chatcmpl-sintetico",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "" if vacio else texto,
                        },
                        "finish_reason": "stop",
                    }
                ],
            }
        self._responder(200, json.dumps(datos, ensure_ascii=False).encode("utf-8"))

    def _responder(self, estado: int, cuerpo: bytes) -> None:
        try:
            self.send_response(estado)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
        except (BrokenPipeError, ConnectionResetError):
            # El cliente cerró por timeout: el test ya recibió su 504.
            pass

    def log_message(self, *_args: Any) -> None:
        """Silencia el log del servidor: la salida de pytest queda limpia."""


class LLMFalso:
    """Servidor HTTP mínimo que imita OpenAI y Anthropic y registra peticiones.

    ``respondedor`` permite que EX-17 construya respuestas deterministas a
    partir del cuerpo recibido (p. ej. JSON de propuestas si el sistema lleva
    ``FORMATO DE SALIDA OBLIGATORIO``). Sin él, devuelve ``texto`` tal cual.
    """

    def __init__(self) -> None:
        self.peticiones: list[PeticionLLM] = []
        self.texto = RESPUESTA_TEXTO
        self.estado = 200
        self.demora = 0.0
        self.vacio = False
        self.respuesta_cruda: bytes | None = None
        self.respondedor: Callable[[str, Any], str] | None = None
        self._lock = threading.Lock()
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _ManejadorLLM)
        self.servidor.daemon_threads = True
        self.servidor.falso = self  # type: ignore[attr-defined]
        self._hilo = threading.Thread(
            target=self.servidor.serve_forever, name="llm-falso", daemon=True
        )
        self._hilo.start()

    @property
    def base_url(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}/v1"

    @property
    def ultima(self) -> PeticionLLM:
        with self._lock:
            assert self.peticiones, "el proveedor falso no recibió peticiones"
            return self.peticiones[-1]

    def reiniciar(self) -> None:
        with self._lock:
            self.peticiones.clear()
            self.texto = RESPUESTA_TEXTO
            self.estado = 200
            self.demora = 0.0
            self.vacio = False
            self.respuesta_cruda = None
            self.respondedor = None

    def parar(self) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()
        self._hilo.join(timeout=5)


@dataclass
class ConfiguracionLLM:
    """Acceso al falso y a la reconfiguración de variables de entorno."""

    servidor: LLMFalso
    configurar: Callable[..., None] = field(repr=False)


def _limpiar_cuota() -> None:
    # Import perezoso: en la fase roja ``app.services.chat`` aún no existe y
    # este módulo debe poder importarse para recolectar el resto de la suite.
    from app.services import chat

    chat.limpiar_cuotas()


@pytest.fixture
def llm_falso() -> LLMFalso:
    falso = LLMFalso()
    try:
        yield falso
    finally:
        falso.parar()


@pytest.fixture
def sin_llm(monkeypatch) -> None:
    """Deja el entorno sin configuración LLM y limpia la cuota."""
    for nombre in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "LLM_LIMITE_MIN",
        "LLM_TIMEOUT_SEGUNDOS",
        "LLM_MAX_TOKENS",
    ):
        monkeypatch.delenv(nombre, raising=False)
    _limpiar_cuota()
    yield
    _limpiar_cuota()


@pytest.fixture
def llm_configurado(monkeypatch, llm_falso) -> ConfiguracionLLM:
    """Apunta la aplicación al proveedor falso (OpenAI por defecto)."""

    def configurar(proveedor: str = "openai", **valores: Any) -> None:
        for nombre in (
            "LLM_PROVIDER",
            "LLM_API_KEY",
            "LLM_BASE_URL",
            "LLM_MODEL",
            "LLM_LIMITE_MIN",
            "LLM_TIMEOUT_SEGUNDOS",
            "LLM_MAX_TOKENS",
        ):
            monkeypatch.delenv(nombre, raising=False)
        monkeypatch.setenv("LLM_PROVIDER", proveedor)
        monkeypatch.setenv("LLM_API_KEY", CLAVE_LLM)
        monkeypatch.setenv("LLM_BASE_URL", llm_falso.base_url)
        monkeypatch.setenv(
            "LLM_MODEL",
            MODELO_ANTHROPIC if proveedor == "anthropic" else MODELO_OPENAI,
        )
        monkeypatch.setenv("LLM_LIMITE_MIN", "20")
        monkeypatch.setenv("LLM_TIMEOUT_SEGUNDOS", "5")
        monkeypatch.setenv("LLM_MAX_TOKENS", "1200")
        for nombre, valor in valores.items():
            monkeypatch.setenv(nombre, str(valor))
        _limpiar_cuota()

    configurar()
    try:
        yield ConfiguracionLLM(llm_falso, configurar)
    finally:
        _limpiar_cuota()
