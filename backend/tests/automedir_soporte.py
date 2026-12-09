"""Soporte de los tests de EX-18 (automedición por visión).

Dos asientos con los seis roles, tokens y una semilla creada **por la API
autenticada**: proyectos con plano PNG, JPEG y WebP (magic bytes válidos en
``PLANOS_DIR``), un proyecto sin plano, otro con PDF, otro con DXF y otro cuyo
fichero raster se borra del disco (404 ``PLANO_NO_EXISTE``). El proyecto ajeno
vive en el asiento B.

El **servidor de visión falso** habla los dos contratos soportados y registra
la petición completa:

* OpenAI-compatible/OpenRouter: ``POST /v1/chat/completions`` con
  ``messages[].content`` y un bloque ``image_url``.
* Gemini directo: ``POST /v1beta/models/<modelo>:generateContent`` con
  ``contents[].parts[].inline_data``.

Permite fijar respuesta válida, inválida, JSON ilegible, respuesta vacía, error
HTTP y latencia. Este módulo **no importa** ``app.services.ia.vision`` al
cargarse: la fase roja debe poder recolectar el resto de la suite.
"""

from __future__ import annotations

import base64
import json
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddddd1")
ASIENTO_B = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddddd2")

ROLES_ASIENTO = ("gestor", "estudio", "socio", "tecnico", "delineante", "operator")
CLAVE = "clave-de-prueba-ex18-123"

CLAVE_VISION = "clave-vision-de-prueba-no-real"
MODELO_OPENAI = "modelo-vision-openai-prueba"
MODELO_OPENROUTER = "openrouter/vision-prueba"
MODELO_GEMINI = "gemini-vision-prueba"

# Rasters mínimos con los magic bytes que valida el servidor. No se decodifican:
# la ruta solo lee el binario y lo envía al proveedor falso.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA"
    "60e6kgAAAABJRU5ErkJggg=="
)
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
WEBP = b"RIFF\x1a\x00\x00\x00WEBPVP8 " + b"\x00" * 18
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"

RASTERS = {
    "png": ("image/png", PNG),
    "jpeg": ("image/jpeg", JPEG),
    "webp": ("image/webp", WEBP),
}

RESPUESTA_VALIDA = {
    "elementos": [
        {
            "tipo": "area",
            "etiqueta": "Salón",
            "poligono": [[100, 100], [500, 100], [500, 400], [100, 400]],
            "confianza": 0.82,
        },
        {
            "tipo": "longitud",
            "etiqueta": "Muro fachada",
            "poligono": [[0, 500], [1000, 500]],
            "confianza": 0.7,
        },
        {
            "tipo": "recuento",
            "etiqueta": "Puerta",
            "poligono": [[250, 250]],
            "confianza": 0.9,
        },
    ]
}


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Asientos y usuarios
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EscenarioAutomedir:
    tokens: dict[str, str]
    proyecto_id: str
    proyectos_raster: dict[str, dict[str, str]]
    proyecto_sin_plano_id: str
    proyecto_pdf_id: str
    proyecto_dxf_id: str
    proyecto_huerfano_id: str
    proyecto_ajeno_id: str
    a_gestor_id: uuid.UUID
    b_gestor_token: str
    plataforma_token: str
    planos: Path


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
            "full_name": f"{role} EX-18",
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


# ---------------------------------------------------------------------------
# Semilla por API
# ---------------------------------------------------------------------------


def _peticion(
    client,
    token: str,
    metodo: str,
    ruta: str,
    cuerpo: Any = None,
    estado: int = 200,
    **extra: Any,
) -> dict[str, Any]:
    respuesta = client.request(metodo, ruta, json=cuerpo, headers=auth(token), **extra)
    assert respuesta.status_code == estado, (
        f"{metodo} {ruta} -> {respuesta.status_code}: {respuesta.text}"
    )
    if not respuesta.content:
        return {}
    return respuesta.json()


def subir_plano(client, token: str, contenido: bytes, tipo: str, nombre: str) -> str:
    respuesta = client.post(
        "/api/planos",
        content=contenido,
        headers={
            **auth(token),
            "X-Tipo": tipo,
            "X-Nombre": nombre,
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["archivo"]


def crear_proyecto_con_plano(
    client,
    token: str,
    nombre: str,
    contenido: bytes,
    tipo: str,
    archivo_nombre: str,
) -> tuple[str, str]:
    archivo = subir_plano(client, token, contenido, tipo, archivo_nombre)
    proyecto = _peticion(
        client,
        token,
        "POST",
        "/api/proyectos",
        {"nombre": nombre, "plano": {"archivo": archivo}},
    )["proyecto"]
    return proyecto["id"], archivo


def crear_proyecto(client, token: str, nombre: str) -> str:
    return _peticion(client, token, "POST", "/api/proyectos", {"nombre": nombre})["proyecto"]["id"]


def _crear_proyecto_dxf(client, token: str, nombre: str, directorio: Path) -> tuple[str, str]:
    from cad_soporte import escribir_sin_unidades

    destino = directorio / "dxf-seed"
    destino.mkdir(parents=True, exist_ok=True)
    contenido = escribir_sin_unidades(destino).read_bytes()
    respuesta = client.post(
        "/api/cad/dxf",
        content=contenido,
        headers={**auth(token), "X-Nombre": "plano.dxf"},
    )
    assert respuesta.status_code == 200, respuesta.text
    archivo = respuesta.json()["archivo"]
    proyecto = _peticion(
        client,
        token,
        "POST",
        "/api/proyectos",
        {"nombre": nombre, "plano": {"archivo": archivo}},
    )["proyecto"]
    return proyecto["id"], archivo


@pytest.fixture
def escenario_automedir(client, planos_dir) -> EscenarioAutomedir:
    hashed = hash_password(CLAVE)
    tokens: dict[str, str] = {}
    ids_usuarios: dict[str, uuid.UUID] = {}

    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "AUTO-A", "Asiento automedición A")
        _insertar_asiento(connection, ASIENTO_B, "AUTO-B", "Asiento automedición B")
        for indice, rol in enumerate(ROLES_ASIENTO):
            user_id = uuid.UUID(f"dddddddd-dddd-4ddd-8ddd-dddddddddd{indice:02d}")
            ids_usuarios[rol] = user_id
            _insertar_usuario(
                connection,
                user_id,
                f"{rol}-ex18@terralia.es",
                rol,
                ASIENTO_A,
                hashed,
            )
        b_gestor = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddd0b1")
        plataforma = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddd0c1")
        _insertar_usuario(
            connection, b_gestor, "gestor-ex18-b@terralia.es", "gestor", ASIENTO_B, hashed
        )
        insertar_platform_admin(
            connection,
            plataforma,
            "plataforma-ex18@terralia.es",
            "Plataforma",
            hashed,
        )

    for rol, user_id in ids_usuarios.items():
        tokens[rol] = create_access_token(str(user_id))
    tokens["b_gestor"] = create_access_token(str(b_gestor))
    tokens["plataforma"] = token_platform_admin(plataforma)

    proyectos_raster: dict[str, dict[str, str]] = {}
    for clave_raster, (mime, contenido) in RASTERS.items():
        proyecto_id, archivo = crear_proyecto_con_plano(
            client,
            tokens["gestor"],
            f"Obra automedir {clave_raster} EX-18",
            contenido,
            mime,
            f"plano-{clave_raster}." + ("jpg" if clave_raster == "jpeg" else clave_raster),
        )
        proyectos_raster[clave_raster] = {
            "proyecto_id": proyecto_id,
            "archivo": archivo,
            "mime": mime,
        }

    proyecto_sin_plano_id = crear_proyecto(client, tokens["gestor"], "Obra sin plano EX-18")
    proyecto_pdf_id, _ = crear_proyecto_con_plano(
        client,
        tokens["gestor"],
        "Obra con PDF EX-18",
        PDF,
        "application/pdf",
        "plano.pdf",
    )
    proyecto_dxf_id, _ = _crear_proyecto_dxf(
        client, tokens["gestor"], "Obra con DXF EX-18", planos_dir.parent
    )
    proyecto_huerfano_id, archivo_huerfano = crear_proyecto_con_plano(
        client,
        tokens["gestor"],
        "Obra con raster borrado EX-18",
        PNG,
        "image/png",
        "huerfano.png",
    )
    (planos_dir / archivo_huerfano).unlink()

    proyecto_ajeno_id, _ = crear_proyecto_con_plano(
        client,
        tokens["b_gestor"],
        "Obra B automedir EX-18",
        PNG,
        "image/png",
        "ajeno.png",
    )

    return EscenarioAutomedir(
        tokens=tokens,
        proyecto_id=proyectos_raster["png"]["proyecto_id"],
        proyectos_raster=proyectos_raster,
        proyecto_sin_plano_id=proyecto_sin_plano_id,
        proyecto_pdf_id=proyecto_pdf_id,
        proyecto_dxf_id=proyecto_dxf_id,
        proyecto_huerfano_id=proyecto_huerfano_id,
        proyecto_ajeno_id=proyecto_ajeno_id,
        a_gestor_id=ids_usuarios["gestor"],
        b_gestor_token=tokens["b_gestor"],
        plataforma_token=tokens["plataforma"],
        planos=planos_dir,
    )


# ---------------------------------------------------------------------------
# Servidor de visión falso
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PeticionVision:
    metodo: str
    ruta: str
    cabeceras: dict[str, str]
    cuerpo: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.cuerpo.decode("utf-8"))


class _ManejadorVision(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802 (contrato de BaseHTTPRequestHandler)
        falso: VisionFalso = self.server.falso  # type: ignore[attr-defined]
        largo = int(self.headers.get("content-length") or 0)
        cuerpo = self.rfile.read(largo) if largo else b""
        cabeceras = {clave.lower(): valor for clave, valor in self.headers.items()}
        with falso._lock:
            falso.peticiones.append(PeticionVision("POST", self.path, cabeceras, cuerpo))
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

        if ":generateContent" in self.path:
            partes = [] if vacio else [{"text": texto}]
            datos = {"candidates": [{"content": {"role": "model", "parts": partes}}]}
        else:
            datos = {
                "id": "chatcmpl-vision-sintetico",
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
            pass

    def log_message(self, *_args: Any) -> None:
        """Silencia el log del servidor: la salida de pytest queda limpia."""


class VisionFalso:
    """Servidor HTTP mínimo que imita OpenAI-compatible y Gemini."""

    def __init__(self) -> None:
        self.peticiones: list[PeticionVision] = []
        self.texto = json.dumps(RESPUESTA_VALIDA, ensure_ascii=False)
        self.estado = 200
        self.demora = 0.0
        self.vacio = False
        self.respuesta_cruda: bytes | None = None
        self.respondedor: Callable[[str, Any], str] | None = None
        self._lock = threading.Lock()
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _ManejadorVision)
        self.servidor.daemon_threads = True
        self.servidor.falso = self  # type: ignore[attr-defined]
        self._hilo = threading.Thread(
            target=self.servidor.serve_forever, name="vision-falso", daemon=True
        )
        self._hilo.start()

    @property
    def host_puerto(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}"

    @property
    def base_openai(self) -> str:
        return f"{self.host_puerto}/v1"

    @property
    def base_gemini(self) -> str:
        return f"{self.host_puerto}/v1beta"

    @property
    def ultima(self) -> PeticionVision:
        with self._lock:
            assert self.peticiones, "el proveedor de visión falso no recibió peticiones"
            return self.peticiones[-1]

    def reiniciar(self) -> None:
        with self._lock:
            self.peticiones.clear()
            self.texto = json.dumps(RESPUESTA_VALIDA, ensure_ascii=False)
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
class ConfiguracionVision:
    servidor: VisionFalso
    configurar: Callable[..., None] = field(repr=False)


def _limpiar_cuota() -> None:
    # Import perezoso: en la fase roja el servicio aún no existe.
    from app.services import chat

    chat.limpiar_cuotas()


@pytest.fixture
def vision_falso() -> VisionFalso:
    falso = VisionFalso()
    try:
        yield falso
    finally:
        falso.parar()


@pytest.fixture
def sin_vision(monkeypatch) -> None:
    """Deja el entorno sin configuración de visión y limpia la cuota."""
    for nombre in (
        "VISION_PROVIDER",
        "VISION_API_KEY",
        "VISION_BASE_URL",
        "VISION_MODEL",
        "VISION_TIMEOUT_SEGUNDOS",
        "VISION_MAX_TOKENS",
        "VISION_LIMITE_MIN",
    ):
        monkeypatch.delenv(nombre, raising=False)
    _limpiar_cuota()
    yield
    _limpiar_cuota()


@pytest.fixture
def vision_configurada(monkeypatch, vision_falso) -> ConfiguracionVision:
    """Apunta la aplicación al proveedor de visión falso (OpenAI por defecto)."""

    def configurar(proveedor: str = "openai", **valores: Any) -> None:
        for nombre in (
            "VISION_PROVIDER",
            "VISION_API_KEY",
            "VISION_BASE_URL",
            "VISION_MODEL",
            "VISION_TIMEOUT_SEGUNDOS",
            "VISION_MAX_TOKENS",
        ):
            monkeypatch.delenv(nombre, raising=False)
        base = vision_falso.base_gemini if proveedor == "gemini" else vision_falso.base_openai
        modelo = {
            "openai": MODELO_OPENAI,
            "openrouter": MODELO_OPENROUTER,
            "gemini": MODELO_GEMINI,
        }.get(proveedor, MODELO_OPENAI)
        monkeypatch.setenv("VISION_PROVIDER", proveedor)
        monkeypatch.setenv("VISION_API_KEY", CLAVE_VISION)
        monkeypatch.setenv("VISION_BASE_URL", base)
        monkeypatch.setenv("VISION_MODEL", modelo)
        monkeypatch.setenv("VISION_TIMEOUT_SEGUNDOS", "5")
        monkeypatch.setenv("VISION_MAX_TOKENS", "2400")
        for nombre, valor in valores.items():
            monkeypatch.setenv(nombre, str(valor))
        _limpiar_cuota()

    configurar()
    try:
        yield ConfiguracionVision(vision_falso, configurar)
    finally:
        _limpiar_cuota()
