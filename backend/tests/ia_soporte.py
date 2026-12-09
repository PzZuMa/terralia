"""Soporte de los tests de EX-17 (copiloto de skills).

Dos asientos con los seis roles de sesión, tokens de acceso y una semilla de
oficina y de mesa creada **por la API autenticada** (nunca insertando filas a
mano): clientes con duplicado, expediente en obra, certificaciones, tarea
vencida, licencia atascada, encargos, órdenes, actas, peritación, propuesta de
honorarios, lección, estudio, economía, horas, diario y proyecto con mediciones
y comprobaciones.

El **servidor LLM falso** es el de ``chat_soporte.LLMFalso``, extendido con un
``respondedor`` determinista:

* si el sistema contiene ``FORMATO DE SALIDA OBLIGATORIO`` devuelve un JSON de
  propuestas con un item válido, uno inválido y basura (y, para
  ``partidas-capitulo``, ids reales del proyecto);
* si no, devuelve texto con ``acción 1`` y el ``expedienteFoco`` del sistema.

Este módulo no importa ``app.services.ia`` al cargarse para que la fase roja
pueda recolectar el resto de la suite.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from chat_soporte import LLMFalso
from identidad_soporte import insertar_platform_admin, token_platform_admin
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.database.base import engine

ASIENTO_A = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee1")
ASIENTO_B = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee2")

ROLES_ASIENTO = ("gestor", "estudio", "socio", "tecnico", "delineante", "operator")
CLAVE = "clave-de-prueba-ex17-123"


@dataclass(frozen=True)
class EscenarioIA:
    tokens: dict[str, str]
    ids: dict[str, str]
    proyecto_id: str
    proyecto_ajeno_id: str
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
            "full_name": f"{role} EX-17",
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
) -> dict[str, Any]:
    respuesta = client.request(metodo, ruta, json=cuerpo, headers=auth(token))
    assert respuesta.status_code == estado, (
        f"{metodo} {ruta} -> {respuesta.status_code}: {respuesta.text}"
    )
    if not respuesta.content:
        return {}
    return respuesta.json()


def _crear(client, token: str, coleccion: str, item: dict[str, Any]) -> dict[str, Any]:
    return _peticion(client, token, "POST", f"/api/oficina/{coleccion}", {"item": item})["item"]


def _sembrar_oficina(client, tokens: dict[str, str]) -> dict[str, str]:
    gestor = tokens["gestor"]
    estudio = tokens["estudio"]
    ids: dict[str, str] = {}

    # Cartera con un duplicado por nombre normalizado y un cliente incompleto.
    cliente = _crear(
        client,
        gestor,
        "clientes",
        {
            "nombre": "Comunidad Mar 3",
            "nif": "H12345678",
            "email": "comunidad@example.es",
            "telefono": "600000000",
        },
    )
    _crear(client, gestor, "clientes", {"nombre": "comunidad mar 3"})
    ids["cliente"] = cliente["id"]

    expediente = _crear(
        client,
        gestor,
        "expedientes",
        {
            "ref": "2026-001",
            "titulo": "Rehabilitación fachada",
            "clienteId": cliente["id"],
            "tipo": "reforma",
            "estado": "en obra",
            "municipio": "Vélez-Málaga",
            "honorarios": 20000,
        },
    )
    ids["expediente"] = expediente["id"]
    _crear(
        client,
        gestor,
        "expedientes",
        {
            "ref": "2025-014",
            "titulo": "Nave industrial",
            "tipo": "obra nueva",
            "estado": "terminado",
            "honorarios": 10000,
        },
    )

    # Exactamente una certificación emitida de 3.000 € (para el hecho sellado).
    _crear(
        client,
        gestor,
        "certificaciones",
        {
            "numero": "1",
            "fecha": "2020-01-01",
            "expedienteId": expediente["id"],
            "importe": 3000,
            "estado": "emitida",
        },
    )
    _crear(
        client,
        gestor,
        "certificaciones",
        {
            "numero": "2",
            "fecha": "2020-02-01",
            "expedienteId": expediente["id"],
            "importe": 5000,
            "estado": "cobrada",
        },
    )

    tarea = _crear(
        client,
        gestor,
        "tareas",
        {
            "titulo": "Revisar cubierta",
            "vence": "2020-01-01",
            "estado": "pendiente",
            "expedienteId": expediente["id"],
        },
    )
    ids["tarea"] = tarea["id"]
    _crear(
        client,
        gestor,
        "tareas",
        {
            "titulo": "Visita próxima",
            "vence": (date.today() + timedelta(days=3)).isoformat(),
            "estado": "pendiente",
            "expedienteId": expediente["id"],
        },
    )
    _crear(
        client,
        gestor,
        "tareas",
        {"titulo": "Sin fecha", "estado": "en_curso"},
    )

    _crear(
        client,
        gestor,
        "licencias",
        {
            "expedienteId": expediente["id"],
            "tramite": "obra mayor",
            "estado": "presentada",
            "fechaSolicitud": "2020-01-01",
        },
    )
    _crear(
        client,
        gestor,
        "licencias",
        {
            "expedienteId": expediente["id"],
            "tramite": "primera ocupación",
            "estado": "concedida",
            "fechaSolicitud": "2020-01-01",
        },
    )

    encargo = _crear(
        client,
        gestor,
        "encargos",
        {
            "titulo": "Concurso escuela",
            "importe": 10000,
            "probabilidad": 30,
            "estado": "lead",
            "cliente": "Ayuntamiento",
        },
    )
    ids["encargo"] = encargo["id"]
    _crear(
        client,
        gestor,
        "encargos",
        {"titulo": "Ganado", "importe": 20000, "estado": "ganado"},
    )
    _crear(
        client,
        gestor,
        "encargos",
        {"titulo": "Perdido", "importe": 5000, "estado": "perdido"},
    )

    _crear(
        client,
        gestor,
        "ordenes",
        {
            "fecha": "2026-01-01",
            "expedienteId": expediente["id"],
            "tipo": "inicio de obra",
            "descripcion": "Comienzo de los trabajos",
        },
    )
    _crear(
        client,
        gestor,
        "ordenes",
        {
            "fecha": "2026-01-05",
            "expedienteId": expediente["id"],
            "tipo": "seguimiento",
            "descripcion": "Revisión de fachada",
        },
    )
    _crear(
        client,
        gestor,
        "actas",
        {
            "fecha": "2026-01-02",
            "expedienteId": expediente["id"],
            "tipo": "seguimiento",
            "resumen": "Acuerdos de la visita",
            "participantes": "Dirección facultativa y constructor",
        },
    )

    peritacion = _crear(
        client,
        gestor,
        "peritaciones",
        {
            "fecha": "2026-01-03",
            "tipo": "patología",
            "cliente": "Comunidad Mar 3",
            "elemento": "forjado",
            "hipotesis": "Humedad",
            "hallazgos": "Fisuras",
            "causa": "Filtración",
        },
    )
    ids["peritacion"] = peritacion["id"]

    honorario = _peticion(
        client,
        gestor,
        "POST",
        "/api/economia/honorarios/propuestas",
        {
            "item": {
                "titulo": "Propuesta A",
                "horas": 100,
                "honorarios": 10000,
                "beneficioBruto": 500,
            }
        },
    )["propuesta"]
    ids["honorario"] = honorario["id"]

    _crear(
        client,
        gestor,
        "lecciones",
        {
            "fecha": "2026-01-04",
            "titulo": "Verificar replanteo",
            "detalle": "Comprobar cotas antes de hormigonar",
            "ambito": "técnica",
            "expedienteId": expediente["id"],
        },
    )

    _peticion(
        client,
        estudio,
        "PUT",
        "/api/oficina/estudio",
        {
            "estudio": {
                "nombre": "Estudio EX-17",
                "cif": "B12345678",
                "direccion": "Calle Mayor 1",
                "telefono": "950000000",
                "email": "estudio@example.es",
                "colegiado": "COA-123",
                "polizaRc": "2030-01-01",
                "iban": "ES0000000000000000000000",
            }
        },
    )

    # Documento económico mínimo: los hechos usan sus grupos A/B/D y el equipo.
    _peticion(
        client,
        gestor,
        "PUT",
        "/api/economia",
        {
            "economia": {
                "anyo": 2026,
                "reglas": {"ssPct": 0.33},
                "equipo": [
                    {
                        "rol": "Socio",
                        "brutoAnual": 30000,
                        "horasAnio": 1800,
                        "bonificacion": 0,
                    }
                ],
                "presupuesto": [
                    {"grupo": "A", "concepto": "Proyectos", "importe": 100000},
                    {"grupo": "B", "concepto": "Coste directo", "importe": 40000},
                    {"grupo": "D", "concepto": "Estructura", "importe": 20000},
                ],
                "tesoreria": {"ingresos": [], "gastos": []},
                "ventas": [],
            }
        },
    )

    _peticion(
        client,
        gestor,
        "POST",
        "/api/horas",
        {
            "expedienteId": expediente["id"],
            "tipo": "directa",
            "minutos": 120,
            "nota": "Medición",
        },
    )
    _peticion(
        client,
        gestor,
        "POST",
        "/api/horas",
        {"tipo": "estructural", "minutos": 60, "nota": "Gestión"},
    )

    _peticion(
        client,
        gestor,
        "POST",
        "/api/oficina/diarioobra",
        {
            "item": {
                "fecha": datetime.now(UTC).isoformat(),
                "tipo": "visita",
                "texto": "Visita de obra con incidencia leve",
                "expedienteId": expediente["id"],
            }
        },
    )

    # La foto del panel de precio se calcula con el plan, las horas y los cobros.
    _peticion(client, gestor, "GET", "/api/panel-precio")

    return ids


def _sembrar_proyecto(client, token: str, nombre: str) -> str:
    proyecto = _peticion(client, token, "POST", "/api/proyectos", {"nombre": nombre})["proyecto"]
    guardado = _peticion(
        client,
        token,
        "PUT",
        f"/api/proyectos/{proyecto['id']}",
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
                            {"x": 0, "y": 5},
                        ],
                        "precio": 0,
                        "desperdicio": 0,
                        "unidad": "m²",
                        "cantidad": 50,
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
                "comprobaciones": [
                    {
                        "id": "cmp-1",
                        "parametro": "huecos sala",
                        "resultado": "FALTAN_DATOS",
                        "evidencia": [],
                    },
                    {
                        "id": "cmp-2",
                        "parametro": "viga madera",
                        "resultado": "CUMPLE",
                        "evidencia": [{"id": "ev-1", "estado": "verificado"}],
                    },
                ],
            }
        },
    )
    assert guardado["ok"] is True
    return proyecto["id"]


@pytest.fixture
def escenario_ia(client) -> EscenarioIA:
    hashed = hash_password(CLAVE)
    tokens: dict[str, str] = {}
    ids_usuarios: dict[str, uuid.UUID] = {}

    with engine.begin() as connection:
        _insertar_asiento(connection, ASIENTO_A, "IA-A", "Asiento IA A")
        _insertar_asiento(connection, ASIENTO_B, "IA-B", "Asiento IA B")
        for indice, rol in enumerate(ROLES_ASIENTO):
            user_id = uuid.UUID(f"eeeeeeee-eeee-4eee-8eee-eeeeeeeeee{indice:02d}")
            ids_usuarios[rol] = user_id
            _insertar_usuario(
                connection,
                user_id,
                f"{rol}-ex17@terralia.es",
                rol,
                ASIENTO_A,
                hashed,
            )
        b_gestor = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeefb1")
        plataforma = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeffc1")
        _insertar_usuario(
            connection, b_gestor, "gestor-ex17-b@terralia.es", "gestor", ASIENTO_B, hashed
        )
        insertar_platform_admin(
            connection,
            plataforma,
            "plataforma-ex17@terralia.es",
            "Plataforma",
            hashed,
        )

    for rol, user_id in ids_usuarios.items():
        tokens[rol] = create_access_token(str(user_id))
    tokens["b_gestor"] = create_access_token(str(b_gestor))
    tokens["plataforma"] = token_platform_admin(plataforma)

    ids = _sembrar_oficina(client, tokens)
    proyecto_id = _sembrar_proyecto(client, tokens["gestor"], "Obra copiloto EX-17")
    proyecto_ajeno_id = _sembrar_proyecto(client, tokens["b_gestor"], "Obra B EX-17")

    return EscenarioIA(
        tokens=tokens,
        ids=ids,
        proyecto_id=proyecto_id,
        proyecto_ajeno_id=proyecto_ajeno_id,
        a_gestor_id=ids_usuarios["gestor"],
        b_gestor_token=tokens["b_gestor"],
        b_gestor_id=b_gestor,
        plataforma_token=tokens["plataforma"],
    )


# ---------------------------------------------------------------------------
# Servidor LLM falso determinista
# ---------------------------------------------------------------------------

FORMATO = "FORMATO DE SALIDA OBLIGATORIO"

ITEM_VALIDO = {
    "titulo": "Pedir licencia",
    "vence": "2030-01-15",
    "estado": "pendiente",
    # Campos fuera de esquema o prohibidos: deben desaparecer.
    "importe": 99999,
    "fecha": "2030-01-10",
    "resumen": "Resumen",
    "descripcion": "Orden",
    "detalle": "Detalle",
    "tramite": "obra menor",
    "expedienteId": "id-inventado",
}
ITEM_INVALIDO = {
    "titulo": "Malo",
    "estado": "estado-inventado",
    "vence": "no-es-fecha",
    "fecha": "ayer",
}


def _sistema(cuerpo: dict[str, Any]) -> str:
    if isinstance(cuerpo.get("system"), str):
        return cuerpo["system"]
    for mensaje in cuerpo.get("messages") or []:
        if isinstance(mensaje, dict) and mensaje.get("role") == "system":
            contenido = mensaje.get("content")
            if isinstance(contenido, str):
                return contenido
    return ""


def responder(cuerpo: dict[str, Any], *, propuestas: list[Any] | None = None) -> str:
    sistema = _sistema(cuerpo)
    if FORMATO in sistema:
        if propuestas is not None:
            items = propuestas
        elif "partidas-capitulo" in sistema:
            coincidencia = re.search(r'"partidas"\s*:\s*\[\s*\{\s*"id"\s*:\s*"([^"]+)"', sistema)
            partida = coincidencia.group(1) if coincidencia else "id-inventado"
            items = [
                {"id": partida, "capitulo": "Estructura"},
                {"id": "id-inventado", "capitulo": "X"},
                "basura",
            ]
        else:
            items = [ITEM_VALIDO, ITEM_INVALIDO, "basura"]
        return json.dumps({"texto": "Propuestas", "items": items}, ensure_ascii=False)
    foco = re.search(r'"expedienteFoco"\s*:\s*\{\s*"ref"\s*:\s*"([^"]+)"', sistema)
    return "**Parte**\n- acción 1 " + (foco.group(1) if foco else "") + "\n- acción 2"


def instalar_respondedor(falso: LLMFalso) -> None:
    falso.respondedor = lambda _ruta, cuerpo: responder(cuerpo)


def instalar_propuestas(falso: LLMFalso, items: list[Any]) -> None:
    falso.respondedor = lambda _ruta, cuerpo: responder(cuerpo, propuestas=items)
