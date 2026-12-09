"""Soporte de los tests de EX-20 (organización Grok).

Dos asientos con los seis roles de sesión, tokens de acceso y una semilla de
oficina y mesa creada **por la API autenticada** (nunca insertando filas a
mano): clientes con persona jurídica y particular, expedientes activo y
archivado, acta, tarea duplicable, certificación, licencia, peritación y una
obra con mesa (partidas con y sin precio).

El **servidor xAI falso** habla ``POST /v1/responses`` con ``web_search`` y
``x_search``: devuelve ``output_text``, ``output[].content[].annotations`` y
``citations``, y permite error, timeout, JSON ilegible, respuesta sin fuentes y
latencia. También responde al contrato JSON de propuestas y al boletín.

No hay proveedor Grok real en este host y el ``.env`` no tiene ``XAI_*``: el
falso es la única fuente de respuestas. Este módulo no importa
``app.services.organizacion`` al cargarse para que la fase roja pueda recolectar
el resto de la suite.
"""

from __future__ import annotations

import json
import re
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

ASIENTO_A = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddddd1")
ASIENTO_B = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddddd2")

ROLES_ASIENTO = ("gestor", "estudio", "socio", "tecnico", "delineante", "operator")
CLAVE = "clave-de-prueba-ex20-123"

CLAVE_XAI = "clave-xai-de-prueba-no-real"
MODELO_XAI = "grok-test"


@dataclass(frozen=True)
class EscenarioOrganizacion:
    tokens: dict[str, str]
    ids: dict[str, str]
    proyecto_id: str
    a_gestor_id: uuid.UUID
    b_gestor_token: str
    b_gestor_id: uuid.UUID
    plataforma_token: str


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Asientos y usuarios
# ---------------------------------------------------------------------------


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
            "full_name": f"{role} EX-20",
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


# ---------------------------------------------------------------------------
# Semilla por API
# ---------------------------------------------------------------------------


def peticion(
    client,
    token: str,
    metodo: str,
    ruta: str,
    cuerpo: Any = None,
    estado: int = 200,
    cabeceras: dict[str, str] | None = None,
) -> dict[str, Any]:
    respuesta = client.request(
        metodo, ruta, json=cuerpo, headers={**auth(token), **(cabeceras or {})}
    )
    assert respuesta.status_code == estado, (
        f"{metodo} {ruta} -> {respuesta.status_code}: {respuesta.text}"
    )
    if not respuesta.content:
        return {}
    return respuesta.json()


def crear(client, token: str, coleccion: str, item: dict[str, Any]) -> dict[str, Any]:
    return peticion(client, token, "POST", f"/api/oficina/{coleccion}", {"item": item})["item"]


def _sembrar(client, tokens: dict[str, str]) -> dict[str, str]:
    gestor = tokens["gestor"]
    estudio = tokens["estudio"]
    ids: dict[str, str] = {}

    empresa = crear(
        client,
        gestor,
        "clientes",
        {"nombre": "Promociones Sur SL", "nif": "B12345678"},
    )
    crear(client, gestor, "clientes", {"nombre": "Juan Particular", "nif": "12345678Z"})
    ids["cliente"] = empresa["id"]

    activo = crear(
        client,
        gestor,
        "expedientes",
        {
            "ref": "2026-001",
            "titulo": "Rehabilitación fachada",
            "clienteId": empresa["id"],
            "tipo": "reforma",
            "estado": "en obra",
            "municipio": "Vélez-Málaga",
            "honorarios": 20000,
        },
    )
    ids["expediente"] = activo["id"]
    crear(
        client,
        gestor,
        "expedientes",
        {
            "ref": "2026-002",
            "titulo": "Archivado",
            "tipo": "obra nueva",
            "estado": "archivado",
            "municipio": "Nerja",
        },
    )

    crear(
        client,
        gestor,
        "actas",
        {
            "fecha": "2026-09-01",
            "expedienteId": activo["id"],
            "tipo": "seguimiento",
            "resumen": "Acuerdos de la visita",
        },
    )
    tarea = crear(
        client,
        gestor,
        "tareas",
        {
            "titulo": "Llamar a la propiedad",
            "estado": "pendiente",
            "expedienteId": activo["id"],
        },
    )
    ids["tarea"] = tarea["id"]
    crear(
        client,
        gestor,
        "certificaciones",
        {
            "numero": "1",
            "fecha": "2026-01-01",
            "expedienteId": activo["id"],
            "importe": 1200,
            "estado": "emitida",
        },
    )
    crear(
        client,
        gestor,
        "licencias",
        {
            "expedienteId": activo["id"],
            "tramite": "obra mayor",
            "estado": "presentada",
            "fechaSolicitud": "2020-01-01",
        },
    )
    peritacion = crear(
        client,
        gestor,
        "peritaciones",
        {
            "fecha": "2026-09-01",
            "tipo": "patología",
            "elemento": "forjado",
            "estado": "borrador",
        },
    )
    ids["peritacion"] = peritacion["id"]

    peticion(
        client,
        estudio,
        "PUT",
        "/api/oficina/estudio",
        {"estudio": {"nombre": "Estudio EX-20", "cif": "B12345678"}},
    )
    return ids


def sembrar_proyecto(client, token: str, nombre: str) -> str:
    proyecto = peticion(client, token, "POST", "/api/proyectos", {"nombre": nombre})["proyecto"]
    proyecto_id = proyecto["id"]
    guardado = peticion(
        client,
        token,
        "PUT",
        f"/api/proyectos/{proyecto_id}",
        {
            "proyecto": {
                "escala": 0.01,
                "zona": "B3",
                "items": [
                    {
                        "tipo": "area",
                        "etiqueta": "Muro fachada",
                        "puntos": [
                            {"x": 0, "y": 0},
                            {"x": 10, "y": 0},
                            {"x": 10, "y": 5},
                        ],
                        "precio": 0,
                        "desperdicio": 0,
                        "unidad": "m²",
                    },
                    {
                        "tipo": "recuento",
                        "etiqueta": "Puerta",
                        "puntos": [{"x": 1, "y": 1}],
                        "precio": 0,
                        "desperdicio": 0,
                    },
                    {
                        "tipo": "bc3",
                        "etiqueta": "Hormigón losa",
                        "puntos": [],
                        "cantidad": 18,
                        "unidad": "m³",
                        "precio": 120,
                        "desperdicio": 5,
                    },
                ],
            }
        },
    )
    assert guardado["ok"] is True
    return proyecto_id


@pytest.fixture
def escenario_org(client) -> EscenarioOrganizacion:
    hashed = hash_password(CLAVE)
    tokens: dict[str, str] = {}
    ids_usuarios: dict[str, uuid.UUID] = {}

    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "ORG-A", "Asiento organización A")
        _insertar_asiento(connection, ASIENTO_B, "ORG-B", "Asiento organización B")
        for indice, rol in enumerate(ROLES_ASIENTO):
            user_id = uuid.UUID(f"dddddddd-dddd-4ddd-8ddd-dddddddddd{indice:02d}")
            ids_usuarios[rol] = user_id
            _insertar_usuario(
                connection,
                user_id,
                f"{rol}-ex20@terralia.es",
                rol,
                ASIENTO_A,
                hashed,
            )
        b_gestor = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddefb1")
        plataforma = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddeff1")
        _insertar_usuario(
            connection, b_gestor, "gestor-ex20-b@terralia.es", "gestor", ASIENTO_B, hashed
        )
        insertar_platform_admin(
            connection,
            plataforma,
            "plataforma-ex20@terralia.es",
            "Plataforma",
            hashed,
        )

    for rol, user_id in ids_usuarios.items():
        tokens[rol] = create_access_token(str(user_id))
    tokens["b_gestor"] = create_access_token(str(b_gestor))
    tokens["plataforma"] = token_platform_admin(plataforma)

    ids = _sembrar(client, tokens)
    proyecto_id = sembrar_proyecto(client, tokens["gestor"], "Obra organización EX-20")

    return EscenarioOrganizacion(
        tokens=tokens,
        ids=ids,
        proyecto_id=proyecto_id,
        a_gestor_id=ids_usuarios["gestor"],
        b_gestor_token=tokens["b_gestor"],
        b_gestor_id=b_gestor,
        plataforma_token=tokens["plataforma"],
    )


# ---------------------------------------------------------------------------
# Servidor xAI falso (Responses API)
# ---------------------------------------------------------------------------

URL_LICITACION = "https://contrataciondelestado.es/lic/123"
URL_PRENSA = "https://diariosur.es/n/1"
URL_INVENTADA = "https://inventado.es/x"


def _sistema(cuerpo: dict[str, Any]) -> str:
    if isinstance(cuerpo.get("system"), str):
        return cuerpo["system"]
    for mensaje in cuerpo.get("input") or []:
        if isinstance(mensaje, dict) and mensaje.get("role") == "system":
            contenido = mensaje.get("content")
            if isinstance(contenido, str):
                return contenido
    return ""


def _usuario(cuerpo: dict[str, Any]) -> str:
    for mensaje in cuerpo.get("input") or []:
        if isinstance(mensaje, dict) and mensaje.get("role") == "user":
            contenido = mensaje.get("content")
            if isinstance(contenido, str):
                return contenido
    return ""


def _expediente_del_sistema(sistema: str) -> str | None:
    coincidencia = re.search(
        r'"expedientes"\s*:\s*\[\s*\{[^}]*?"id"\s*:\s*"([0-9a-f-]{36})"', sistema
    )
    return coincidencia.group(1) if coincidencia else None


def _item_propuesta(sistema: str) -> dict[str, Any]:
    vista = re.search(r"PESTAÑA:\s*([^·\n]+?)\s*·", sistema)
    skill = re.search(r"SKILL:\s*([^\n]+)", sistema)
    etiqueta = "/".join(
        parte.strip()
        for parte in (vista.group(1) if vista else "", skill.group(1) if skill else "")
        if parte.strip()
    )
    expediente = _expediente_del_sistema(sistema)
    item = {
        "titulo": f"Tarea de {etiqueta or 'organización'}",
        "vence": "2030-01-15",
        "estado": "pendiente",
        "fecha": "2030-01-10",
        "descripcion": "Descripción propuesta",
        "resumen": "Resumen propuesta",
        "detalle": "Detalle propuesta",
        "notas": "Notas propuesta",
        "importe": 99999,
    }
    if expediente:
        item["expedienteId"] = expediente
    return item


def respuesta_xai(cuerpo: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    sistema = _sistema(cuerpo)
    usuario = _usuario(cuerpo)
    herramientas = cuerpo.get("tools") or []

    if herramientas:
        if "licitaciones" in usuario.lower():
            texto = (
                f"- Concurso de redacción de escuela, Ayto. Vélez-Málaga, plazo "
                f"2026-11-01 [[1]]({URL_LICITACION})\n"
                "- Licitación inventada sin fuente"
            )
            anotaciones = [
                {
                    "type": "url_citation",
                    "url": URL_LICITACION,
                    "start_index": 0,
                    "end_index": 10,
                    "title": "1",
                }
            ]
            return texto, anotaciones
        if "noticias" in usuario.lower() and any(
            herramienta.get("type") == "x_search" for herramienta in herramientas
        ):
            return (
                "Sin menciones al estudio. Noticia de urbanismo en Vélez-Málaga "
                f"[[1]]({URL_PRENSA})",
                [
                    {
                        "type": "url_citation",
                        "url": URL_PRENSA,
                        "start_index": 0,
                        "end_index": 5,
                        "title": "1",
                    }
                ],
            )
        if "avances" in usuario.lower():
            return "No hay hallazgos verificables.", []
        return (
            "Dato oficial [[1]](https://www.ine.es/x)",
            [
                {
                    "type": "url_citation",
                    "url": "https://www.ine.es/x",
                    "start_index": 0,
                    "end_index": 5,
                    "title": "1",
                }
            ],
        )

    if "Extrae oportunidades" in sistema:
        return (
            json.dumps(
                {
                    "items": [
                        {
                            "titulo": "Concurso escuela Vélez",
                            "cliente": "Ayto. Vélez-Málaga",
                            "tipo": "concurso",
                            "fecha": "2026-11-01",
                            "notas": f"plazo 1-nov · {URL_LICITACION}",
                            "importe": 50000,
                        },
                        {
                            "titulo": "Lead sin fuente",
                            "tipo": "licitación",
                            "notas": f"{URL_INVENTADA}",
                        },
                    ]
                },
                ensure_ascii=False,
            ),
            [],
        )
    if "FORMATO DE SALIDA OBLIGATORIO" in sistema:
        item = _item_propuesta(sistema)
        duplicado = {
            "titulo": "Llamar a la propiedad",
            "vence": "2030-01-10",
            "estado": "pendiente",
        }
        return (
            json.dumps(
                {"texto": "Propuestas", "items": [item, duplicado, "basura"]},
                ensure_ascii=False,
            ),
            [],
        )
    if "BOLETÍN DE DIRECCIÓN" in sistema:
        return "## Titulares\n- Boletín simulado", []
    return "- análisis simulado", []


@dataclass(frozen=True)
class PeticionXAI:
    metodo: str
    ruta: str
    cabeceras: dict[str, str]
    cuerpo: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.cuerpo.decode("utf-8"))


class _ManejadorXAI(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802
        falso: XAIFalso = self.server.falso  # type: ignore[attr-defined]
        largo = int(self.headers.get("content-length") or 0)
        cuerpo = self.rfile.read(largo) if largo else b""
        cabeceras = {clave.lower(): valor for clave, valor in self.headers.items()}
        with falso._lock:
            falso.peticiones.append(PeticionXAI("POST", self.path, cabeceras, cuerpo))
            estado = falso.estado
            demora = falso.demora
            crudo = falso.respuesta_cruda
            respondedor = falso.respondedor

        if demora:
            time.sleep(demora)
        if estado != 200:
            self._responder(estado, b'{"error":{"message":"fallo simulado"}}')
            return
        if crudo is not None:
            self._responder(200, crudo)
            return

        try:
            datos_peticion = json.loads(cuerpo.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            datos_peticion = {}
        if respondedor is not None:
            texto, anotaciones = respondedor(datos_peticion)
        else:
            texto, anotaciones = respuesta_xai(datos_peticion)
        datos = {
            "object": "response",
            "model": datos_peticion.get("model"),
            "output_text": texto,
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "output_text",
                            "text": texto,
                            "annotations": anotaciones,
                        }
                    ],
                }
            ],
            "citations": [anotacion["url"] for anotacion in anotaciones],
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
        """Silencia el log del servidor."""


class XAIFalso:
    """Servidor HTTP mínimo que imita la Responses API de xAI."""

    def __init__(self) -> None:
        self.peticiones: list[PeticionXAI] = []
        self.estado = 200
        self.demora = 0.0
        self.respuesta_cruda: bytes | None = None
        self.respondedor: Callable[[dict[str, Any]], tuple[str, list[dict[str, Any]]]] | None = None
        self._lock = threading.Lock()
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _ManejadorXAI)
        self.servidor.daemon_threads = True
        self.servidor.falso = self  # type: ignore[attr-defined]
        self._hilo = threading.Thread(
            target=self.servidor.serve_forever, name="xai-falso", daemon=True
        )
        self._hilo.start()

    @property
    def base_url(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}/v1"

    @property
    def ultima(self) -> PeticionXAI:
        with self._lock:
            assert self.peticiones, "el proveedor falso no recibió peticiones"
            return self.peticiones[-1]

    def reiniciar(self) -> None:
        with self._lock:
            self.peticiones.clear()
            self.estado = 200
            self.demora = 0.0
            self.respuesta_cruda = None
            self.respondedor = None

    def parar(self) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()
        self._hilo.join(timeout=5)


@dataclass
class ConfiguracionXAI:
    servidor: XAIFalso
    configurar: Callable[..., None] = field(repr=False)


def _limpiar_cuota() -> None:
    try:
        from app.services import chat

        chat.limpiar_cuotas()
    except ImportError:  # fase roja
        pass


VARIABLES_LLM = (
    "LLM_PROVIDER",
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_LIMITE_MIN",
    "LLM_TIMEOUT_SEGUNDOS",
    "LLM_MAX_TOKENS",
)

VARIABLES_XAI = ("XAI_API_KEY", "XAI_BASE_URL", "XAI_MODEL")

VARIABLES_ORG = (
    "ORG_MAX_LLAMADAS",
    "ORG_MAX_EXPEDIENTES",
    "ORG_PERMITIR_PILOTOS",
    "ORG_ASIENTOS",
    "ORG_HORARIO",
)


@pytest.fixture
def xai_falso() -> XAIFalso:
    falso = XAIFalso()
    try:
        yield falso
    finally:
        falso.parar()


@pytest.fixture
def sin_grok(monkeypatch) -> None:
    """Sin Grok y sin LLM: solo hechos deterministas."""
    for nombre in (*VARIABLES_XAI, *VARIABLES_LLM):
        monkeypatch.delenv(nombre, raising=False)
    _limpiar_cuota()
    yield
    _limpiar_cuota()


@pytest.fixture
def grok_configurado(monkeypatch, xai_falso) -> ConfiguracionXAI:
    """Apunta la organización al servidor xAI falso y sin LLM de respaldo."""
    for nombre in (*VARIABLES_LLM, *VARIABLES_ORG, *VARIABLES_XAI):
        monkeypatch.delenv(nombre, raising=False)
    monkeypatch.setenv("XAI_API_KEY", CLAVE_XAI)
    monkeypatch.setenv("XAI_BASE_URL", xai_falso.base_url)
    monkeypatch.setenv("XAI_MODEL", MODELO_XAI)
    monkeypatch.setenv("LLM_LIMITE_MIN", "200")
    monkeypatch.setenv("ORG_MAX_LLAMADAS", "100")
    monkeypatch.setenv("ORG_MAX_EXPEDIENTES", "5")
    _limpiar_cuota()

    def configurar(**valores: Any) -> None:
        for nombre in (*VARIABLES_ORG, *VARIABLES_XAI):
            monkeypatch.delenv(nombre, raising=False)
        monkeypatch.setenv("XAI_API_KEY", CLAVE_XAI)
        monkeypatch.setenv("XAI_BASE_URL", xai_falso.base_url)
        monkeypatch.setenv("XAI_MODEL", MODELO_XAI)
        monkeypatch.setenv("LLM_LIMITE_MIN", "200")
        for nombre, valor in valores.items():
            monkeypatch.setenv(nombre, str(valor))
        _limpiar_cuota()

    try:
        yield ConfiguracionXAI(xai_falso, configurar)
    finally:
        _limpiar_cuota()


@pytest.fixture
def entorno_org(monkeypatch) -> None:
    """Variables de la organización aisladas de las del host."""
    for nombre in VARIABLES_ORG:
        monkeypatch.delenv(nombre, raising=False)
    monkeypatch.setenv("ORG_MAX_LLAMADAS", "100")
    monkeypatch.setenv("ORG_MAX_EXPEDIENTES", "5")
    _limpiar_cuota()
    yield
    _limpiar_cuota()


@pytest.fixture(autouse=True)
def detener_runner_org():
    """Ningún hilo del runner sobrevive al test (la base se trunca después)."""
    yield
    try:
        from app.services.organizacion import runner

        runner.detener_todos()
    except ImportError:  # fase roja
        pass
