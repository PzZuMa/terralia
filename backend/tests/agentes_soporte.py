"""Soporte de los tests de EX-21 (agentes y guardia EEE).

Dos asientos con los seis roles de sesión, tokens de usuario y **tokens de
agente** creados por el servicio (nunca insertando filas a mano). Reutiliza la
semilla de oficina y mesa de EX-20 y el ``freecadcmd`` falso de EX-11.

El módulo **no importa** ``app.services.agentes`` al cargarse: en la fase roja
el paquete aún no existe y el resto de la suite debe poder recolectarse. La
importación se hace dentro de la fixture.

Agentes de la semilla:

* ``panel``: preset ``Panel`` (una vista).
* ``obra``: ``Mesa:*``, ``Clientes``, ``Organizacion`` y ``Normativa``.
* ``b``: el mismo conjunto en el asiento B (aislamiento).
* ``revocado``: creado y revocado (401 inmediato).
* ``trazas``: ámbito explícito ``Trazas`` (no está en ningún preset).
* ``datos``: ámbito explícito ``DatosEstudio`` (el rol efectivo no lo amplía).
* ``economia``: ámbito explícito ``Economia`` (el rol efectivo no lo amplía).
* ``captar``: ``Clientes`` sin mesa (403 en rutas de mesa).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

import pytest
from cad_soporte import crear_freecad_falso
from ia_soporte import instalar_respondedor
from organizacion_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    auth,
    crear,
    peticion,
    sembrar_proyecto,
)

__all__ = [
    "ASIENTO_A",
    "ASIENTO_B",
    "AgenteSembrado",
    "EscenarioAgentes",
    "auth",
    "escenario_agentes",
    "llm_agentes",
]


@dataclass(frozen=True)
class AgenteSembrado:
    id: uuid.UUID
    token: str
    nombre: str
    ambitos: tuple[str, ...]


@dataclass(frozen=True)
class EscenarioAgentes:
    tokens: dict[str, str]
    ids: dict[str, str]
    proyecto_a: str
    proyecto_b: str
    modelo_a: str
    panel: AgenteSembrado
    obra: AgenteSembrado
    b: AgenteSembrado
    revocado: AgenteSembrado
    trazas: AgenteSembrado
    datos: AgenteSembrado
    vigilancia: AgenteSembrado
    economia: AgenteSembrado
    captar: AgenteSembrado
    extra: dict[str, Any] = field(default_factory=dict)


def _agente(agente, token: str) -> AgenteSembrado:
    return AgenteSembrado(
        id=agente.id,
        token=token,
        nombre=agente.nombre,
        ambitos=tuple(agente.ambitos),
    )


@pytest.fixture
def escenario_agentes(
    client,
    escenario_org,
    freecad_dir,
    tmp_path,
    monkeypatch,
) -> EscenarioAgentes:
    """Semilla de agentes sobre el escenario de EX-20."""
    from app.database.base import SessionLocal
    from app.services import chat
    from app.services.agentes import tokens as agentes_tokens

    agentes_tokens.limpiar_cuotas()
    chat.limpiar_cuotas()

    # ``escenario_org`` ya creó el proyecto A y la oficina A. El asiento B
    # necesita su propia obra para probar el aislamiento.
    proyecto_b = sembrar_proyecto(client, escenario_org.b_gestor_token, "Obra B EX-21")
    crear(
        client,
        escenario_org.b_gestor_token,
        "tareas",
        {"titulo": "Tarea del asiento B", "estado": "pendiente"},
    )

    with SessionLocal() as db:
        panel, token_panel = agentes_tokens.crear(
            db,
            nombre="Panel de Terralia",
            asiento_id=ASIENTO_A,
            seccion="Panel",
        )
        obra, token_obra = agentes_tokens.crear(
            db,
            nombre="Obra del estudio",
            asiento_id=ASIENTO_A,
            ambitos=["Mesa:*", "Clientes", "Organizacion", "Normativa"],
        )
        b, token_b = agentes_tokens.crear(
            db,
            nombre="Obra del asiento B",
            asiento_id=ASIENTO_B,
            ambitos=["Mesa:*", "Organizacion"],
        )
        revocado, token_revocado = agentes_tokens.crear(
            db,
            nombre="Agente revocado",
            asiento_id=ASIENTO_A,
            seccion="Panel",
        )
        agentes_tokens.revocar(db, revocado.id)
        trazas, token_trazas = agentes_tokens.crear(
            db,
            nombre="Trazas explícitas",
            asiento_id=ASIENTO_A,
            ambitos=["Trazas"],
        )
        datos, token_datos = agentes_tokens.crear(
            db,
            nombre="Datos del estudio",
            asiento_id=ASIENTO_A,
            ambitos=["DatosEstudio"],
        )
        vigilancia, token_vigilancia = agentes_tokens.crear(
            db,
            nombre="Vigilancia explícita",
            asiento_id=ASIENTO_A,
            ambitos=["Vigilancia"],
        )
        economia, token_economia = agentes_tokens.crear(
            db,
            nombre="Economía del estudio",
            asiento_id=ASIENTO_A,
            ambitos=["Economia"],
        )
        captar, token_captar = agentes_tokens.crear(
            db,
            nombre="Captar trabajo",
            asiento_id=ASIENTO_A,
            ambitos=["Clientes"],
        )

    # Un modelo FreeCAD real (con el binario falso) propiedad del asiento A.
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    modelo = peticion(
        client,
        escenario_org.tokens["gestor"],
        "POST",
        "/api/freecad/modelo",
        {
            "nombre": "Modelo A EX-21",
            "escala": 0.01,
            "items": [
                {
                    "tipo": "area",
                    "etiqueta": "Losa",
                    "puntos": [
                        {"x": 0, "y": 0},
                        {"x": 10, "y": 0},
                        {"x": 10, "y": 5},
                    ],
                }
            ],
        },
    )

    return EscenarioAgentes(
        tokens=escenario_org.tokens,
        ids=escenario_org.ids,
        proyecto_a=escenario_org.proyecto_id,
        proyecto_b=proyecto_b,
        modelo_a=modelo["id"],
        panel=_agente(panel, token_panel),
        obra=_agente(obra, token_obra),
        b=_agente(b, token_b),
        revocado=_agente(revocado, token_revocado),
        trazas=_agente(trazas, token_trazas),
        datos=_agente(datos, token_datos),
        vigilancia=_agente(vigilancia, token_vigilancia),
        economia=_agente(economia, token_economia),
        captar=_agente(captar, token_captar),
    )


@pytest.fixture
def llm_agentes(llm_falso, monkeypatch) -> Any:
    """Proveedor LLM falso con propuestas deterministas y cuota holgada."""
    from app.services import chat

    for nombre in (
        "IA_SOLO_EEE",
        "OBRA_IA_SOLO_EEE",
        "SUBENCARGADOS_PATH",
        "XAI_API_KEY",
        "XAI_BASE_URL",
        "XAI_MODEL",
    ):
        monkeypatch.delenv(nombre, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "clave-llm-ex21-no-real")
    monkeypatch.setenv("LLM_BASE_URL", llm_falso.base_url)
    monkeypatch.setenv("LLM_MODEL", "modelo-ex21")
    monkeypatch.setenv("LLM_LIMITE_MIN", "900")
    monkeypatch.setenv("LLM_TIMEOUT_SEGUNDOS", "5")
    monkeypatch.setenv("LLM_MAX_TOKENS", "1200")
    instalar_respondedor(llm_falso)
    chat.limpiar_cuotas()
    try:
        yield llm_falso
    finally:
        chat.limpiar_cuotas()


def agente_auth(agente: AgenteSembrado) -> dict[str, str]:
    return {"Authorization": f"Bearer {agente.token}"}


def agente_peticion(
    client,
    agente: AgenteSembrado,
    metodo: str,
    ruta: str,
    cuerpo: Any = None,
    estado: int = 200,
) -> dict[str, Any]:
    respuesta = client.request(metodo, ruta, json=cuerpo, headers=agente_auth(agente))
    assert respuesta.status_code == estado, (
        f"{metodo} {ruta} -> {respuesta.status_code}: {respuesta.text}"
    )
    if not respuesta.content:
        return {}
    return respuesta.json()
