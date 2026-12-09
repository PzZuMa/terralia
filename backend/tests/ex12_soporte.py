"""Soporte de los tests de EX-12 (IFC y BCF).

Crea dos asientos con todos los roles que puede tener una sesión de asiento y
expone tokens de acceso. Las tablas de negocio se insertan con SQL textual para
que la fase roja pueda ejecutarse aunque ``bcf_modelos`` todavía no exista.

El sidecar BCF de los tests es un **HTTP falso**: no hay ``obra-bcf-core`` en
este host. Habla el mismo contrato de rutas que el proxy y registra cada
petición (método, ruta, cabeceras y cuerpo) para comprobar la clave y el
reenvío. No se presenta como validación de un sidecar real.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

import pytest
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee1")
ASIENTO_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee2")

ROLES_ASIENTO = ("gestor", "estudio", "socio", "tecnico", "delineante", "operator")
CLAVE = "clave-de-prueba-123"
MODELO_PROPIO = "model-123"
MODELO_AJENO = "model-ajeno"
PROYECTO_A = uuid.UUID("11111111-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
PROYECTO_B = uuid.UUID("11111111-bbbb-4bbb-8bbb-bbbbbbbbbbb2")


@dataclass(frozen=True)
class EscenarioEx12:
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
            "full_name": f"{role} EX-12",
            "role": role,
            "asiento_id": str(asiento_id) if asiento_id else None,
        },
    )


@pytest.fixture
def escenario_ex12() -> EscenarioEx12:
    hashed = hash_password(CLAVE)
    tokens: dict[str, str] = {}
    ids: dict[str, uuid.UUID] = {}

    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "IFC-A", "Asiento IFC A")
        _insertar_asiento(connection, ASIENTO_B, "IFC-B", "Asiento IFC B")
        for indice, rol in enumerate(ROLES_ASIENTO):
            user_id = uuid.UUID(f"eeeeeeee-eeee-4eee-8eee-eeeeeeeeaa{indice:02d}")
            ids[rol] = user_id
            _insertar_usuario(
                connection,
                user_id,
                f"{rol}-ex12@terralia.es",
                rol,
                ASIENTO_A,
                hashed,
            )
        b_gestor = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeee01")
        plataforma = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeee02")
        _insertar_usuario(
            connection, b_gestor, "gestor-ex12-b@terralia.es", "gestor", ASIENTO_B, hashed
        )
        insertar_platform_admin(
            connection,
            plataforma,
            "plataforma-ex12@terralia.es",
            "Plataforma",
            hashed,
        )

    for rol, user_id in ids.items():
        tokens[rol] = create_access_token(str(user_id))
    tokens["b_gestor"] = create_access_token(str(b_gestor))
    tokens["plataforma"] = token_platform_admin(plataforma)

    return EscenarioEx12(
        tokens=tokens,
        a_gestor_id=ids["gestor"],
        b_gestor_id=b_gestor,
        b_gestor_token=tokens["b_gestor"],
        plataforma_token=tokens["plataforma"],
    )


def crear_proyecto(
    asiento_id: uuid.UUID,
    nombre: str,
    proyecto_id: uuid.UUID | None = None,
) -> uuid.UUID:
    identificador = proyecto_id or uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO proyectos (
                    id, asiento_id, nombre, sistema, pagina, zona,
                    comprobaciones, conversacion, coordinaciones,
                    creado_en, actualizado_en
                )
                VALUES (
                    CAST(:id AS uuid), CAST(:asiento AS uuid), :nombre, 'm', 1, '',
                    '[]'::jsonb, '[]'::jsonb, '[]'::jsonb, now(), now()
                )
                """
            ),
            {
                "id": str(identificador),
                "asiento": str(asiento_id),
                "nombre": nombre,
            },
        )
    return identificador


def registrar_modelo(
    model_id: str,
    asiento_id: uuid.UUID,
    nombre: str = "Modelo E2E",
    schema: str = "IFC4",
    element_count: int = 5,
) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO bcf_modelos (
                    model_id, asiento_id, nombre, schema, element_count, creado_en
                )
                VALUES (:model_id, CAST(:asiento AS uuid), :nombre, :schema,
                        :element_count, now())
                """
            ),
            {
                "model_id": model_id,
                "asiento": str(asiento_id),
                "nombre": nombre,
                "schema": schema,
                "element_count": element_count,
            },
        )


@dataclass(frozen=True)
class PeticionSidecar:
    metodo: str
    ruta: str
    cabeceras: dict[str, str]
    cuerpo: bytes


@dataclass
class SidecarFalso:
    """Servidor HTTP mínimo que imita el contrato del sidecar BCF."""

    servidor: ThreadingHTTPServer
    peticiones: list[PeticionSidecar] = field(default_factory=list)
    clave: str = "clave-sidecar-secreta"
    demora: float = 0.0
    # Modo con estado: guarda los topics creados y los devuelve en el GET.
    # Por defecto está apagado para no alterar los tests de EX-12, que fijan
    # la respuesta estática del contrato del proxy.
    guardar_topics: bool = False
    topics: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    # Permite fijar una respuesta concreta por (método, ruta).
    respuestas: dict[tuple[str, str], tuple[int, str, bytes]] = field(default_factory=dict)

    @property
    def base_url(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}"

    def responder(
        self,
        metodo: str,
        ruta: str,
        ruta_completa: str,
        cuerpo: bytes,
    ) -> tuple[int, str, bytes]:
        fijada = self.respuestas.get((metodo, ruta))
        if fijada is not None:
            return fijada

        def json_respuesta(datos: Any, estado: int = 200) -> tuple[int, str, bytes]:
            return (
                estado,
                "application/json; charset=utf-8",
                json.dumps(datos, ensure_ascii=False).encode("utf-8"),
            )

        if ruta == "/api/health":
            return json_respuesta({"status": "ok", "app": "obra-bcf-core", "topics": 2})
        if ruta == "/ifc/models" and metodo == "GET":
            return json_respuesta(
                [
                    {
                        "model_id": MODELO_PROPIO,
                        "schema": "IFC4",
                        "element_count": 5,
                        "name": "Puente",
                        "version": 1,
                        "project_name": "Obra A",
                    },
                    {
                        "model_id": MODELO_AJENO,
                        "schema": "IFC4",
                        "element_count": 9,
                        "name": "Ajeno",
                        "version": 1,
                        "project_name": "Obra B",
                    },
                ]
            )
        if ruta == "/ifc/models" and metodo == "POST":
            return json_respuesta(
                {
                    "model_id": MODELO_PROPIO,
                    "schema": "IFC4",
                    "element_count": 5,
                    "name": "Puente",
                    "project_name": "Obra A",
                },
                201,
            )

        modelo = _modelo_de_ruta(ruta)
        if modelo and ruta.endswith("/qto") and metodo == "GET":
            return json_respuesta(
                {
                    "model_id": modelo,
                    "unit_scale": 1,
                    "rows": [
                        {
                            "ifc_class": "IfcWall",
                            "name": "Muro fachada",
                            "guid": "1kTVXnbbzCWw8lcMd1dR4o",
                            "quantities": {"NetLength": 6.2},
                            "source": "pset",
                        },
                        {
                            "ifc_class": "IfcSlab",
                            "name": "Losa sanitaria",
                            "guid": "0tCUEBadbAQeqzl4BOfZpy",
                            "quantities": {"NetArea": 20.0},
                            "source": "pset",
                        },
                        {
                            "ifc_class": "IfcDoor",
                            "name": "Puerta",
                            "guid": "1rZ8hcTs5DRwc8U3qEDv1o",
                            "quantities": {},
                            "source": None,
                        },
                    ],
                }
            )
        if modelo and ruta.endswith("/psets") and metodo == "GET":
            return json_respuesta(
                {
                    "model_id": modelo,
                    "psets": [
                        {
                            "guid": "1kTVXnbbzCWw8lcMd1dR4o",
                            "ifc_class": "IfcWall",
                            "psets": {"BaseQuantities": {"NetLength": 6.2}},
                        }
                    ],
                }
            )
        if modelo and ruta.endswith("/geometry") and metodo == "GET":
            return json_respuesta(
                {
                    "model_id": modelo,
                    "schema": "IFC4",
                    "elementos": 2,
                    "triangulos": 2,
                    "elements": [
                        {
                            "ifc_class": "IfcWall",
                            "name": "Muro fachada",
                            "guid": "1kTVXnbbzCWw8lcMd1dR4o",
                            "verts": [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 1.0, 0.0],
                            "idx": [0, 1, 2],
                        },
                        {
                            "ifc_class": "IfcSlab",
                            "name": "Losa sanitaria",
                            "guid": "0tCUEBadbAQeqzl4BOfZpy",
                            "verts": [0.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0, 1.0],
                            "idx": [0, 1, 2],
                        },
                    ],
                }
            )
        if modelo and ruta.endswith("/qto/diff") and metodo == "GET":
            return json_respuesta(
                {
                    "model_id": modelo,
                    "filas": [
                        {
                            "ifc_class": "IfcWall",
                            "base": 6.2,
                            "contra": 5.8,
                            "delta": 0.4,
                            "unidades": "m",
                            "elementos_base": 2,
                            "elementos_contra": 2,
                        }
                    ],
                }
            )
        if ruta == "/ifc/clash" and metodo == "POST":
            return json_respuesta(
                {
                    "count": 1,
                    "clashes": [
                        {
                            "type": "collision",
                            "a_name": "Muro",
                            "b_name": "Losa",
                            "a_ifc_class": "IfcWall",
                            "b_ifc_class": "IfcSlab",
                            "distance": 0.0,
                        }
                    ],
                    "topics_created": ["topic-choque"],
                    "engines": ["ifcopenshell"],
                }
            )

        analizada = _ruta_bcf(ruta)
        if analizada is not None:
            _, resto = analizada
            if resto == "/projects" and metodo == "GET":
                return json_respuesta(
                    [
                        {
                            "project_id": str(PROYECTO_A),
                            "name": "Obra A",
                        }
                    ]
                )
            if resto == "/projects" and metodo == "POST":
                datos = _json(cuerpo)
                return json_respuesta(
                    {
                        "project_id": datos.get("project_id", str(PROYECTO_A)),
                        "name": datos.get("name", "Obra"),
                    },
                    201,
                )
            if resto == "/topics" and metodo == "GET":
                if self.guardar_topics:
                    return json_respuesta(self.topics.get(analizada[0], []))
                return json_respuesta(
                    [{"guid": "topic-1", "title": "Revisión", "topic_status": "Open"}]
                )
            if resto == "/topics" and metodo == "POST":
                datos = _json(cuerpo)
                if self.guardar_topics:
                    self.topics.setdefault(analizada[0], []).append(
                        {
                            "guid": f"topic-{len(self.topics[analizada[0]]) + 1}",
                            **datos,
                        }
                    )
                return json_respuesta({"guid": "topic-nuevo", "title": datos.get("title", "")}, 201)
            if resto.endswith("/comments") and metodo == "GET":
                return json_respuesta([{"guid": "c1", "author": "e2e", "comment": "hola"}])
            if resto.endswith("/comments") and metodo == "POST":
                datos = _json(cuerpo)
                return json_respuesta(
                    {
                        "guid": "c2",
                        "author": datos.get("author", ""),
                        "comment": datos.get("comment", ""),
                    },
                    201,
                )
            if resto.endswith("/viewpoints") and metodo == "GET":
                return json_respuesta([{"guid": "vp1"}])
            if resto.endswith("/viewpoints") and metodo == "POST":
                return json_respuesta({"guid": "vp2"}, 201)

        return json_respuesta({"ok": False, "error": "NO_ENCONTRADO"}, 404)


def _json(cuerpo: bytes) -> dict[str, Any]:
    try:
        datos = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _modelo_de_ruta(ruta: str) -> str | None:
    partes = [parte for parte in ruta.split("/") if parte]
    # ifc/models/{id}/...
    if len(partes) >= 3 and partes[:2] == ["ifc", "models"]:
        return partes[2]
    return None


def _ruta_bcf(ruta: str) -> tuple[str, str] | None:
    if ruta == "/bcf/3.0/projects":
        return "", "/projects"
    prefijo = "/bcf/3.0/projects/"
    if not ruta.startswith(prefijo):
        return None
    resto = ruta[len(prefijo) :]
    proyecto, _, resto = resto.partition("/")
    return proyecto, "/" + resto


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args) -> None:  # noqa: D401 - silencio de tests
        return

    def _atender(self) -> None:
        sidecar: SidecarFalso = self.server.sidecar  # type: ignore[attr-defined]
        longitud = int(self.headers.get("Content-Length") or 0)
        cuerpo = self.rfile.read(longitud) if longitud > 0 else b""
        ruta_completa = self.path
        ruta = urlparse(ruta_completa).path
        sidecar.peticiones.append(
            PeticionSidecar(
                metodo=self.command,
                ruta=ruta_completa,
                cabeceras={clave.lower(): valor for clave, valor in self.headers.items()},
                cuerpo=cuerpo,
            )
        )
        if sidecar.demora:
            time.sleep(sidecar.demora)
        estado, tipo, respuesta = sidecar.responder(self.command, ruta, ruta_completa, cuerpo)
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(respuesta)))
        self.end_headers()
        try:
            self.wfile.write(respuesta)
        except OSError:
            # El cliente puede haber cortado por timeout: es el caso esperado.
            pass

    do_GET = _atender
    do_POST = _atender
    do_PUT = _atender
    do_DELETE = _atender


@pytest.fixture
def sidecar_falso(monkeypatch) -> SidecarFalso:
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    sidecar = SidecarFalso(servidor=servidor)
    servidor.sidecar = sidecar  # type: ignore[attr-defined]
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    monkeypatch.setenv("BCF_CORE_URL", sidecar.base_url)
    monkeypatch.setenv("BCF_CORE_KEY", sidecar.clave)
    try:
        yield sidecar
    finally:
        servidor.shutdown()
        servidor.server_close()
        hilo.join(timeout=5)


@pytest.fixture
def sin_sidecar(monkeypatch) -> None:
    from app.config import settings

    monkeypatch.delenv("BCF_CORE_URL", raising=False)
    monkeypatch.delenv("BCF_CORE_KEY", raising=False)
    monkeypatch.setattr(settings, "BCF_CORE_URL", None, raising=False)
    monkeypatch.setattr(settings, "BCF_CORE_KEY", None, raising=False)
