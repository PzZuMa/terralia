"""Soporte de los tests de EX-19 (UrbaLex, evidencias y geo).

Dos asientos con los seis roles, tokens de acceso y una semilla creada **por la
API autenticada**: expediente, proyecto de la mesa enlazado como obra del
expediente, y expediente/proyecto ajenos en el asiento B.

Tres servidores HTTP falsos, deterministas y sin red externa:

* **UrbaLex**: ``/health``, ``/sentinel/status`` (generaciones g1/g2),
  ``/official/norms``, ``/chat_decide`` (evidencia y abstención),
  ``/official/verify/{norma}`` (vigente/derogada), ``/official/certificates``,
  ``/official/certificates/{id}.{html|json}``, ``/consulta`` y ``/respuesta``.
  Además atiende ``/api/geo/consulta`` para el proxy Terral. Permite fijar
  error HTTP, timeout (demora), JSON ilegible, generación, abstención,
  derogación y datos de geo. Registra método, ruta, cabeceras y cuerpo.
* **Paperless**: etiquetas y ``post_document``.
* **Gotenberg**: conversión HTML → PDF.

No hay sidecar real, Paperless, Gotenberg ni Terral en este host: los falsos son
la única fuente. Este módulo no importa ``app.services.urbalex`` al cargarse
para que la fase roja pueda recolectar el resto de la suite.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("abababab-abab-4bab-8bab-ababababab01")
ASIENTO_B = uuid.UUID("abababab-abab-4bab-8bab-ababababab02")

ROLES_ASIENTO = ("gestor", "estudio", "socio", "tecnico", "delineante", "operator")
CLAVE = "clave-de-prueba-ex19-123"

# Secretos de prueba: nunca deben aparecer en respuestas, cabeceras, logs,
# ledger, evidencias ni paquetes.
SECRETO_URL = "https://urbalex.interno.example/app?clave=SECRETO-URBALEX-EX19"
SECRETO_TUNEL = "SECRETO-TUNEL-EX19"
SECRETO_LLM = "clave-llm-de-prueba-no-real"
SECRETO_TERRAL = "SECRETO-TERRAL-EX19"
SECRETO_PAPERLESS = "SECRETO-PAPERLESS-EX19"

GENERACION = "g1"
GENERACION_NUEVA = "g2"

NORMA = "BOE-A-2021-20916"
NORMA_DEROGADA = "BOE-A-2003-811"
ARTICULO = "72"

EVIDENCIA_ID = "BOE-A-2021-20916:art-72"
EVIDENCIA_TEXTO = (
    "Las actuaciones en suelo rústico requieren título habilitante urbanístico "
    "propio del municipio competente."
)
CERTIFICADO_ID = "0123456789abcdef0123456789abcdef"

RESPUESTA_LLM = (
    "Las actuaciones en suelo rústico requieren título habilitante "
    f"[{EVIDENCIA_ID}].\n\nRequiere revisión por el arquitecto responsable."
)
ETIQUETA_CIERRE = "Requiere revisión por el arquitecto responsable."


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def confirmar(headers: dict[str, str] | None = None) -> dict[str, str]:
    return {**(headers or {}), "X-Confirmar": "SI"}


# ---------------------------------------------------------------------------
# Asientos, usuarios y semilla por API
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EscenarioUrbaLex:
    tokens: dict[str, str]
    expediente_id: str
    proyecto_id: str
    expediente_ajeno_id: str
    proyecto_ajeno_id: str
    a_gestor_id: uuid.UUID
    b_gestor_token: str
    b_gestor_id: uuid.UUID
    plataforma_token: str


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
            "full_name": f"{role} EX-19",
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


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


def crear_expediente(
    client,
    token: str,
    ref: str = "EXP-19-1",
    titulo: str = "Expediente UrbaLex",
) -> str:
    return _peticion(
        client,
        token,
        "POST",
        "/api/oficina/expedientes",
        {"item": {"ref": ref, "titulo": titulo}},
    )["item"]["id"]


def crear_proyecto(client, token: str, nombre: str = "Obra UrbaLex") -> str:
    return _peticion(client, token, "POST", "/api/proyectos", {"nombre": nombre})["proyecto"]["id"]


def enlazar_obra(client, token: str, expediente_id: str, proyecto_id: str) -> None:
    _peticion(
        client,
        token,
        "PUT",
        f"/api/oficina/expedientes/{expediente_id}",
        {"item": {"obraId": proyecto_id}},
    )


@pytest.fixture
def escenario_urbalex(client) -> EscenarioUrbaLex:
    hashed = hash_password(CLAVE)
    tokens: dict[str, str] = {}
    ids: dict[str, uuid.UUID] = {}

    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "UL-A", "Asiento UrbaLex A")
        _insertar_asiento(connection, ASIENTO_B, "UL-B", "Asiento UrbaLex B")
        for indice, rol in enumerate(ROLES_ASIENTO):
            user_id = uuid.UUID(f"abababab-abab-4bab-8bab-ababababab{indice:02d}")
            ids[rol] = user_id
            _insertar_usuario(
                connection,
                user_id,
                f"{rol}-ex19@terralia.es",
                rol,
                ASIENTO_A,
                hashed,
            )
        b_gestor = uuid.UUID("abababab-abab-4bab-8bab-ababababab91")
        plataforma = uuid.UUID("abababab-abab-4bab-8bab-ababababab92")
        _insertar_usuario(
            connection, b_gestor, "gestor-ex19-b@terralia.es", "gestor", ASIENTO_B, hashed
        )
        insertar_platform_admin(
            connection,
            plataforma,
            "plataforma-ex19@terralia.es",
            "Plataforma",
            hashed,
        )

    for rol, user_id in ids.items():
        tokens[rol] = create_access_token(str(user_id))
    tokens["b_gestor"] = create_access_token(str(b_gestor))
    tokens["plataforma"] = token_platform_admin(plataforma)

    gestor = tokens["gestor"]
    expediente_id = crear_expediente(client, gestor)
    proyecto_id = crear_proyecto(client, gestor)
    enlazar_obra(client, gestor, expediente_id, proyecto_id)

    expediente_ajeno_id = crear_expediente(
        client, tokens["b_gestor"], ref="EXP-19-B", titulo="Expediente B"
    )
    proyecto_ajeno_id = crear_proyecto(client, tokens["b_gestor"], nombre="Obra B UrbaLex")
    enlazar_obra(client, tokens["b_gestor"], expediente_ajeno_id, proyecto_ajeno_id)

    return EscenarioUrbaLex(
        tokens=tokens,
        expediente_id=expediente_id,
        proyecto_id=proyecto_id,
        expediente_ajeno_id=expediente_ajeno_id,
        proyecto_ajeno_id=proyecto_ajeno_id,
        a_gestor_id=ids["gestor"],
        b_gestor_token=tokens["b_gestor"],
        b_gestor_id=b_gestor,
        plataforma_token=tokens["plataforma"],
    )


# ---------------------------------------------------------------------------
# Servidor UrbaLex / Terral falso
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PeticionSidecar:
    metodo: str
    ruta: str
    cabeceras: dict[str, str]
    cuerpo: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.cuerpo.decode("utf-8") or "{}")


def _json_bytes(datos: Any) -> bytes:
    return json.dumps(datos, ensure_ascii=False).encode("utf-8")


class _ManejadorSidecar(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 (contrato de BaseHTTPRequestHandler)
        self._atender()

    def _atender(self) -> None:
        falso: UrbaLexFalso = self.server.falso  # type: ignore[attr-defined]
        largo = int(self.headers.get("content-length") or 0)
        cuerpo = self.rfile.read(largo) if largo else b""
        cabeceras = {clave.lower(): valor for clave, valor in self.headers.items()}
        with falso._lock:
            falso.peticiones.append(PeticionSidecar(self.command, self.path, cabeceras, cuerpo))
            estado = falso.estado
            demora = falso.demora
            ilegible = falso.json_ilegible
            generacion = falso.generacion
            abstener = falso.abstener
            derogada = falso.derogada
            geo = falso.geo
            certificado_html = falso.certificado_html

        if demora:
            time.sleep(demora)
        if estado != 200:
            self._responder(
                estado, _json_bytes({"ok": False, "error": "FALLO_SIMULADO"}), "application/json"
            )
            return
        if ilegible:
            self._responder(200, b"{esto no es json", "application/json")
            return

        partes = urlparse(self.path)
        ruta = partes.path
        consulta = parse_qs(partes.query)

        if ruta == "/health":
            self._json(
                {
                    "ok": True,
                    "version": "1.4.2",
                    "release": "2026.10",
                    "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                }
            )
            return
        if ruta == "/sentinel/status":
            self._json(
                {
                    "ok": True,
                    "generation": generacion,
                    "status": "ready",
                    "updated_at": "2026-10-20T08:00:00Z",
                    "active_nodes": 42,
                    "catalogs": [
                        {
                            "id": "lista",
                            "status": "activo",
                            "checked_at": "2026-10-20T08:00:00Z",
                        }
                    ],
                    "changes": [],
                    "errors": [],
                    "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                }
            )
            return
        if ruta == "/official/norms":
            self._json(
                {
                    "ok": True,
                    "norms": [
                        {
                            "id": NORMA,
                            "name": "Ley 7/2021, de impulso para la sostenibilidad del territorio",
                            "status": "vigente",
                            "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                        },
                        {"id": NORMA_DEROGADA, "name": "Ley 7/2002 (LOUA)"},
                    ],
                }
            )
            return
        if ruta == "/chat_decide":
            q = (consulta.get("q") or [""])[0]
            limit = int((consulta.get("limit") or ["5"])[0])
            if abstener:
                self._json(
                    {
                        "ok": True,
                        "status": "abstained",
                        "result_type": "abstained",
                        "answer": "No hay evidencia suficiente en el corpus.",
                        "confidence": 0.0,
                        "primary_evidence": [],
                        "warnings": ["sin_evidencia"],
                        "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                    }
                )
                return
            self._json(
                {
                    "ok": True,
                    "status": "ok",
                    "result_type": "norma",
                    "confidence": 0.91,
                    "answer": "Consulta recuperada de forma extractiva.",
                    "verification": {"estado": "VERIFICADO_OFICIAL"},
                    "warnings": [],
                    "guardrails": ["corpus_verificado"],
                    "primary_evidence": [
                        {
                            "evidence_id": EVIDENCIA_ID,
                            "title": "Ley 7/2021, art. 72",
                            "document": "LISTA",
                            "locator": "art. 72",
                            "excerpt": EVIDENCIA_TEXTO,
                            "source_url": "https://www.boe.es/buscar/act.php?id=BOE-A-2021-20916",
                            "norm_id": NORMA,
                            "article": ARTICULO,
                            "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                        }
                    ][: max(1, min(limit, 10))],
                    "q": q,
                    "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                }
            )
            return
        if ruta.startswith("/official/verify/"):
            norma = ruta.removeprefix("/official/verify/")
            articulo = (consulta.get("article") or [None])[0]
            self._json(
                {
                    "ok": True,
                    "title": "Ley 7/2022 de prueba" if derogada else "Ley 7/2021 de prueba",
                    "verification": ("official_norm_derogated" if derogada else "official_norm"),
                    "status_": "derogada" if derogada else "vigente",
                    "checked_at": "2026-10-21T09:30:00Z",
                    "metadata": {
                        "titulo": norma,
                        "fecha_actualizacion": "2026-10-01",
                        "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                    },
                    "affectations": ["Disposición derogatoria única"],
                    "article_text": ("Texto del artículo " + (articulo or "—")),
                    "warnings": [],
                    "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                }
            )
            return
        if ruta.startswith("/official/certificates/"):
            nombre = ruta.removeprefix("/official/certificates/")
            if nombre.endswith(".html"):
                self._responder(
                    200,
                    certificado_html.encode("utf-8"),
                    "text/html; charset=utf-8",
                )
                return
            self._json(
                {
                    "ok": True,
                    "certificate_id": nombre.removesuffix(".json"),
                    "norm_id": NORMA,
                    "status": "vigente",
                    "verification": "official_norm",
                    "hashes": {"xml": "a" * 64},
                    "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                }
            )
            return
        if ruta == "/api/geo/consulta":
            self._json({"ok": True, "datos": geo})
            return
        self._json({"ok": False, "error": "RUTA_FALSA"}, estado=404)

    def do_POST(self) -> None:  # noqa: N802
        falso: UrbaLexFalso = self.server.falso  # type: ignore[attr-defined]
        largo = int(self.headers.get("content-length") or 0)
        cuerpo = self.rfile.read(largo) if largo else b""
        cabeceras = {clave.lower(): valor for clave, valor in self.headers.items()}
        with falso._lock:
            falso.peticiones.append(PeticionSidecar("POST", self.path, cabeceras, cuerpo))
            estado = falso.estado
            demora = falso.demora
            ilegible = falso.json_ilegible
        if demora:
            time.sleep(demora)
        if estado != 200:
            self._responder(
                estado, _json_bytes({"ok": False, "error": "FALLO_SIMULADO"}), "application/json"
            )
            return
        if ilegible:
            self._responder(200, b"{esto no es json", "application/json")
            return

        ruta = urlparse(self.path).path
        if ruta == "/official/certificates":
            self._json(
                {
                    "ok": True,
                    "certificate_id": CERTIFICADO_ID,
                    "status": "vigente",
                    "verification": "official_norm",
                    "checked_at": "2026-10-21T09:31:00Z",
                    "warnings": [],
                    "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                }
            )
            return
        if ruta == "/respuesta":
            datos = json.loads(cuerpo or b"{}")
            self._json(
                {
                    "ok": True,
                    "redaccion": "respuesta del sidecar (no se usa)",
                    "q": datos.get("q"),
                    "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                }
            )
            return
        if ruta == "/consulta":
            self._json(
                {
                    "ok": True,
                    "primary_evidence": [],
                    "status": "abstained",
                    "internal": "http://10.0.0.5:9000/SECRETO-INTERNO",
                }
            )
            return
        if ruta == "/api/geo/consulta":
            self._json({"ok": True, "datos": falso.geo})
            return
        self._json({"ok": False, "error": "RUTA_FALSA"}, estado=404)

    def _json(self, datos: Any, estado: int = 200) -> None:
        self._responder(estado, _json_bytes(datos), "application/json; charset=utf-8")

    def _responder(self, estado: int, cuerpo: bytes, tipo: str) -> None:
        try:
            self.send_response(estado)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_args: Any) -> None:
        """Silencia el log del servidor: la salida de pytest queda limpia."""


class UrbaLexFalso:
    """Sidecar determinista con estado configurable y registro de peticiones."""

    def __init__(self) -> None:
        self.peticiones: list[PeticionSidecar] = []
        self.estado = 200
        self.demora = 0.0
        self.json_ilegible = False
        self.generacion = GENERACION
        self.abstener = False
        self.derogada = False
        self.geo: dict[str, Any] = {
            "municipio": "Vélez-Málaga",
            "clasificacion": "suelo urbano",
        }
        self.certificado_html = (
            "<html><body><h1>Certificado documental</h1>"
            f'<a href="/official/certificates/{CERTIFICADO_ID}.json">JSON</a>'
            f'<a href="/api/urbanal/official/certificates/{CERTIFICADO_ID}.html">HTML</a>'
            "<script>alert('no debe ejecutarse')</script>"
            "</body></html>"
        )
        self._lock = threading.Lock()
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _ManejadorSidecar)
        self.servidor.daemon_threads = True
        self.servidor.falso = self  # type: ignore[attr-defined]
        self._hilo = threading.Thread(
            target=self.servidor.serve_forever, name="urbalex-falso", daemon=True
        )
        self._hilo.start()

    @property
    def base_url(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}"

    @property
    def ultima(self) -> PeticionSidecar:
        with self._lock:
            assert self.peticiones, "el sidecar falso no recibió peticiones"
            return self.peticiones[-1]

    def rutas(self) -> list[str]:
        with self._lock:
            return [peticion.ruta for peticion in self.peticiones]

    def reiniciar(self) -> None:
        with self._lock:
            self.peticiones.clear()
            self.estado = 200
            self.demora = 0.0
            self.json_ilegible = False
            self.generacion = GENERACION
            self.abstener = False
            self.derogada = False

    def parar(self) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()
        self._hilo.join(timeout=5)


class _ManejadorArchivo(BaseHTTPRequestHandler):
    """Paperless (etiquetas/documentos) y Gotenberg (HTML→PDF) en un servidor."""

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802
        falso: ArchivoFalso = self.server.falso  # type: ignore[attr-defined]
        with falso._lock:
            falso.peticiones.append(PeticionSidecar("GET", self.path, {}, b""))
        ruta = urlparse(self.path).path
        if ruta == "/api/tags/":
            self._json({"results": [{"id": 7, "name": "urbalex"}]})
            return
        self._json({"ok": False}, estado=404)

    def do_POST(self) -> None:  # noqa: N802
        falso: ArchivoFalso = self.server.falso  # type: ignore[attr-defined]
        largo = int(self.headers.get("content-length") or 0)
        cuerpo = self.rfile.read(largo) if largo else b""
        with falso._lock:
            falso.peticiones.append(
                PeticionSidecar(
                    "POST",
                    self.path,
                    {k.lower(): v for k, v in self.headers.items()},
                    cuerpo,
                )
            )
        ruta = urlparse(self.path).path
        if ruta == "/forms/chromium/convert/html":
            self._responder(200, b"%PDF-1.4\ncertificado falso\n%%EOF\n", "application/pdf")
            return
        if ruta == "/api/tags/":
            self._json({"id": 8, "name": "certificado-vigencia"})
            return
        if ruta == "/api/documents/post_document/":
            self._responder(200, b"42", "text/plain")
            return
        self._json({"ok": False}, estado=404)

    def _json(self, datos: Any, estado: int = 200) -> None:
        self._responder(estado, _json_bytes(datos), "application/json")

    def _responder(self, estado: int, cuerpo: bytes, tipo: str) -> None:
        try:
            self.send_response(estado)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_args: Any) -> None:
        """Silencio."""


class ArchivoFalso:
    """Paperless + Gotenberg falsos en un único puerto."""

    def __init__(self) -> None:
        self.peticiones: list[PeticionSidecar] = []
        self._lock = threading.Lock()
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _ManejadorArchivo)
        self.servidor.daemon_threads = True
        self.servidor.falso = self  # type: ignore[attr-defined]
        self._hilo = threading.Thread(
            target=self.servidor.serve_forever, name="archivo-falso", daemon=True
        )
        self._hilo.start()

    @property
    def base_url(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}"

    def documentos(self) -> int:
        with self._lock:
            return sum(
                1
                for peticion in self.peticiones
                if peticion.ruta.startswith("/api/documents/post_document")
            )

    def parar(self) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()
        self._hilo.join(timeout=5)


# ---------------------------------------------------------------------------
# Redactor LLM determinista sobre el falso de EX-16
# ---------------------------------------------------------------------------


def configurar_redactor(
    llm_falso,
    *,
    texto: str = RESPUESTA_LLM,
    normalizada: str = "¿Qué actuaciones se permiten en suelo rústico?",
) -> None:
    """Distingue la normalización (system de corrección) de la redacción."""

    def responder(_ruta: str, cuerpo: Any) -> str:
        mensajes = cuerpo.get("messages") or []
        sistema = ""
        if mensajes and isinstance(mensajes[0], dict):
            sistema = str(mensajes[0].get("content") or "")
        if "Corriges preguntas" in sistema:
            return normalizada
        return texto

    llm_falso.respondedor = responder


# ---------------------------------------------------------------------------
# Limpieza de estado del servicio
# ---------------------------------------------------------------------------


def _limpiar_estado() -> None:
    try:
        from app.services.urbalex import cliente

        cliente.reiniciar_estado()
    except Exception:  # noqa: BLE001 - en la fase roja el servicio aún no existe
        pass
    try:
        from app.services.urbalex import evidencias as servicio_evidencias

        servicio_evidencias.limpiar_cache()
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture
def urbalex_falso() -> UrbaLexFalso:
    falso = UrbaLexFalso()
    _limpiar_estado()
    try:
        yield falso
    finally:
        falso.parar()
        _limpiar_estado()


@pytest.fixture
def sin_urbalex(monkeypatch) -> None:
    """Sin sidecar, sin enlace, sin Terral, sin Paperless/Gotenberg."""
    for nombre in (
        "URBALEX_BASE_URL",
        "OBRA_URBALEX_COMPLETO_URL",
        "TERRAL_BASE_URL",
        "TERRAL_CODIGO",
        "PAPERLESS_URL",
        "PAPERLESS_TOKEN",
        "GOTENBERG_URL",
    ):
        monkeypatch.delenv(nombre, raising=False)
    _limpiar_estado()
    yield
    _limpiar_estado()


@dataclass
class ConfiguracionUrbaLex:
    servidor: UrbaLexFalso
    configurar: Any = field(repr=False)


@pytest.fixture
def urbalex_configurado(monkeypatch, urbalex_falso) -> ConfiguracionUrbaLex:
    """Apunta la aplicación al sidecar falso (y al enlace con clave)."""

    def configurar(**valores: Any) -> None:
        for nombre in (
            "URBALEX_BASE_URL",
            "OBRA_URBALEX_COMPLETO_URL",
            "TERRAL_BASE_URL",
            "TERRAL_CODIGO",
        ):
            monkeypatch.delenv(nombre, raising=False)
        monkeypatch.setenv("URBALEX_BASE_URL", urbalex_falso.base_url)
        monkeypatch.setenv("OBRA_URBALEX_COMPLETO_URL", SECRETO_URL)
        for nombre, valor in valores.items():
            monkeypatch.setenv(nombre, str(valor))
        _limpiar_estado()

    configurar()
    try:
        yield ConfiguracionUrbaLex(urbalex_falso, configurar)
    finally:
        _limpiar_estado()


@dataclass
class ConfiguracionTerral:
    servidor: UrbaLexFalso
    configurar: Any = field(repr=False)


@pytest.fixture
def terral_configurado(monkeypatch, urbalex_falso) -> ConfiguracionTerral:
    def configurar(**valores: Any) -> None:
        monkeypatch.delenv("TERRAL_BASE_URL", raising=False)
        monkeypatch.delenv("TERRAL_CODIGO", raising=False)
        monkeypatch.setenv("TERRAL_BASE_URL", urbalex_falso.base_url)
        monkeypatch.setenv("TERRAL_CODIGO", SECRETO_TERRAL)
        for nombre, valor in valores.items():
            monkeypatch.setenv(nombre, str(valor))
        _limpiar_estado()

    configurar()
    try:
        yield ConfiguracionTerral(urbalex_falso, configurar)
    finally:
        _limpiar_estado()


@pytest.fixture
def archivo_falso(monkeypatch) -> ArchivoFalso:
    falso = ArchivoFalso()
    monkeypatch.setenv("PAPERLESS_URL", falso.base_url)
    monkeypatch.setenv("PAPERLESS_TOKEN", SECRETO_PAPERLESS)
    monkeypatch.setenv("GOTENBERG_URL", falso.base_url)
    try:
        yield falso
    finally:
        falso.parar()
