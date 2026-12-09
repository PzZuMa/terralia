"""EX-22 · Servidor MCP stdio: protocolo, herramientas y errores.

Re-deriva el bloque MCP del test de agentes del sistema anterior:
``initialize`` (``serverInfo.name == "terralia"``),
``notifications/initialized`` sin respuesta, ``tools/list`` con los 12 nombres
exactos y en orden, ``tools/call`` reales, método desconocido ``-32601`` y
llamadas contra la API real con un token de agente de la semilla.

Los tests falsos usan ``ApiFalsa`` para fijar estados y comprobar la petición
exacta (método, ruta, cabecera y cuerpo). El test ``api_real`` arranca un
uvicorn de verdad sobre ``terralia_test`` para demostrar que el servidor MCP
no reimplementa la lógica: la API sigue aplicando ámbitos, RLS, cuotas y traza.
"""

from __future__ import annotations

import json

import pytest
from mcp_soporte import (
    MODELO_ID,
    PROYECTO_ID,
    TOKEN_FALSO,
    ApiFalsa,
    ClienteMcp,
    esperar,
)
from organizacion_soporte import ASIENTO_A, ASIENTO_B
from sqlalchemy import text

from app.database.base import engine

NOMBRES = [
    "terralia_skills",
    "terralia_ejecutar_skill",
    "terralia_boletin",
    "terralia_bandeja",
    "terralia_aprendizajes",
    "terralia_cad_estado",
    "terralia_normativa",
    "terralia_proyectos",
    "terralia_skill_mesa",
    "terralia_freecad_modelo",
    "terralia_freecad_informe",
    "terralia_comparar_presupuesto_modelo",
]


def _uso_agentes() -> list[dict]:
    with engine.begin() as connection:
        filas = connection.execute(
            text(
                "SELECT agente_id, asiento_id, metodo, ruta, estado, ok, error "
                "FROM agentes_uso ORDER BY creado_en, id"
            )
        ).mappings()
    return [dict(fila) for fila in filas]


def _ledger() -> list[dict]:
    with engine.begin() as connection:
        filas = connection.execute(
            text(
                "SELECT evento, metodo, ruta, estado, modulo, actor_id "
                "FROM auditoria_eventos ORDER BY seq"
            )
        ).mappings()
    return [dict(fila) for fila in filas]


# ---------------------------------------------------------------------------
# Protocolo
# ---------------------------------------------------------------------------


def test_initialize_notificacion_y_tools_list(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        init = mcp.initialize()
        assert init["jsonrpc"] == "2.0"
        assert init["result"]["protocolVersion"] == "2024-11-05"
        assert init["result"]["capabilities"] == {"tools": {}}
        assert init["result"]["serverInfo"]["name"] == "terralia"

        # La notificación no lleva id y no debe producir respuesta.
        mcp.notificar_inicializado()

        lista = mcp.tools_list()
        herramientas = lista["result"]["tools"]
        assert [herramienta["name"] for herramienta in herramientas] == NOMBRES
        for herramienta in herramientas:
            assert herramienta["description"].strip()
            esquema = herramienta["inputSchema"]
            assert esquema["type"] == "object"
            assert esquema["additionalProperties"] is False
            assert "properties" in esquema
        assert mcp.pendientes == []
        assert TOKEN_FALSO not in json.dumps(lista, ensure_ascii=False)
    assert mcp.codigo_salida == 0


def test_metodo_desconocido_32601(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        respuesta = mcp.peticion("x/y", {})
        assert respuesta["error"]["code"] == -32601
        assert "result" not in respuesta


def test_json_ilegible_32700_y_servidor_sigue_vivo(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        mcp.enviar_crudo("{esto no es json")
        respuesta = mcp.siguiente_mensaje()
        assert respuesta["error"]["code"] == -32700
        assert respuesta["id"] is None
        assert mcp.initialize()["result"]["serverInfo"]["name"] == "terralia"


def test_tools_call_con_nombre_desconocido_es_iserror(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        respuesta = mcp.llamar("terralia_inventada", {})
        assert mcp.es_error(respuesta)
        assert mcp.texto(respuesta).startswith("ERROR: HERRAMIENTA_DESCONOCIDA")
    assert api_falsa.peticiones_copia() == []


# ---------------------------------------------------------------------------
# Herramientas portadas
# ---------------------------------------------------------------------------


def test_skills_y_ejecutar_skill_contra_api_falsa(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        skills = mcp.llamar("terralia_skills", {})
        assert not mcp.es_error(skills)
        catalogo = mcp.json_contenido(skills)
        assert catalogo["llm"] is False
        assert any("parte-dia" in linea for linea in catalogo["skills"])

        ejecutar = mcp.llamar(
            "terralia_ejecutar_skill", {"vista": "Panel", "skill": "parte-dia"}
        )
        assert not mcp.es_error(ejecutar)
        hechos = mcp.json_contenido(ejecutar)
        assert hechos["hechos"]
        assert "tarea" in json.dumps(hechos, ensure_ascii=False).lower()
        assert hechos["aBandeja"] == 0

    peticiones = api_falsa.peticiones_copia()
    assert [(peticion.metodo, peticion.ruta) for peticion in peticiones] == [
        ("GET", "/api/agentes/skills"),
        ("POST", "/api/agentes/skill"),
    ]
    assert all(
        peticion.cabeceras["authorization"] == f"Bearer {TOKEN_FALSO}"
        for peticion in peticiones
    )
    assert peticiones[1].json == {
        "vista": "Panel",
        "skill": "parte-dia",
        "entrada": "",
        "refId": None,
    }
    assert TOKEN_FALSO not in peticiones[1].cuerpo.decode("utf-8")
    assert TOKEN_FALSO not in peticiones[0].ruta


@pytest.mark.parametrize(
    ("herramienta", "argumentos"),
    [
        ("terralia_ejecutar_skill", {"vista": "Panel"}),
        (
            "terralia_ejecutar_skill",
            {"vista": "Panel", "skill": "parte-dia", "extra": 1},
        ),
        ("terralia_skills", {"x": 1}),
        ("terralia_freecad_informe", {"id": "../../etc/passwd"}),
        (
            "terralia_freecad_modelo",
            {"proyectoId": PROYECTO_ID, "parametros": {"grosorMuro": 99}},
        ),
        (
            "terralia_freecad_modelo",
            {"proyectoId": PROYECTO_ID, "parametros": {"otro": 1}},
        ),
        ("terralia_normativa", {"consulta": "cort"}),
    ],
)
def test_argumentos_invalidos_no_llaman_a_la_api(
    api_falsa: ApiFalsa, herramienta: str, argumentos: dict
) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        respuesta = mcp.llamar(herramienta, argumentos)
        assert mcp.es_error(respuesta)
        assert mcp.texto(respuesta).startswith("ERROR: ARGUMENTOS_INVALIDOS")
    assert api_falsa.peticiones_copia() == []


@pytest.mark.parametrize(
    ("estado", "codigo", "herramienta", "argumentos"),
    [
        (401, "TOKEN_INVALIDO", "terralia_skills", {}),
        (403, "FUERA_DE_AMBITO", "terralia_proyectos", {}),
        (429, "CUOTA_AGENTE", "terralia_skills", {}),
        (
            429,
            "CUOTA_FREECAD_AGENTE",
            "terralia_freecad_modelo",
            {"proyectoId": PROYECTO_ID},
        ),
        (
            404,
            "PROYECTO_NO_EXISTE",
            "terralia_skill_mesa",
            {
                "proyectoId": PROYECTO_ID,
                "vista": "Mesa:Med",
                "skill": "revisar-partidas",
            },
        ),
        (
            404,
            "MODELO_NO_ENCONTRADO",
            "terralia_freecad_informe",
            {"id": MODELO_ID},
        ),
        (
            501,
            "FREECAD_NO_DISPONIBLE",
            "terralia_freecad_modelo",
            {"proyectoId": PROYECTO_ID},
        ),
        (
            503,
            "URBALEX_NO_CONFIGURADO",
            "terralia_normativa",
            {"consulta": "¿Altura mínima de barandilla?"},
        ),
        (
            503,
            "IA_SOLO_EEE",
            "terralia_ejecutar_skill",
            {"vista": "Panel", "skill": "parte-dia"},
        ),
    ],
)
def test_errores_de_la_api_a_iserror(
    api_falsa: ApiFalsa,
    estado: int,
    codigo: str,
    herramienta: str,
    argumentos: dict,
) -> None:
    api_falsa.fallar(estado, codigo, "detalle simulado")
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        respuesta = mcp.llamar(herramienta, argumentos)
        assert mcp.es_error(respuesta)
        texto = mcp.texto(respuesta)
        assert texto.startswith(f"ERROR: {codigo}")
        assert "detalle simulado" in texto
    assert len(api_falsa.peticiones_copia()) == 1


def test_herramientas_excluidas_no_tocan_la_api(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        for nombre in (
            "terralia_aprendizajes",
            "terralia_comparar_presupuesto_modelo",
        ):
            respuesta = mcp.llamar(nombre, {})
            assert mcp.es_error(respuesta)
            assert mcp.texto(respuesta).startswith(
                "ERROR: HERRAMIENTA_NO_DISPONIBLE"
            )
    assert api_falsa.peticiones_copia() == []


def test_resto_de_herramientas_mapean_a_sus_rutas(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        boletin = mcp.json_contenido(mcp.llamar("terralia_boletin", {}))
        assert boletin["boletin"] == "Boletín de prueba"
        assert boletin["bandejaPendiente"] == 2

        bandeja = mcp.json_contenido(mcp.llamar("terralia_bandeja", {}))
        assert bandeja == {"pendientes": 2}

        cad = mcp.json_contenido(mcp.llamar("terralia_cad_estado", {}))
        assert cad["dxf"]["disponible"] is True
        assert cad["freecad"]["disponible"] is False

        proyectos = mcp.json_contenido(mcp.llamar("terralia_proyectos", {}))
        assert proyectos["proyectos"][0]["id"] == PROYECTO_ID

        normativa = mcp.json_contenido(
            mcp.llamar(
                "terralia_normativa",
                {"consulta": "¿Altura mínima de barandilla?"},
            )
        )
        assert normativa["abstencion"] is False
        assert normativa["fuentes"]

        mesa = mcp.json_contenido(
            mcp.llamar(
                "terralia_skill_mesa",
                {
                    "proyectoId": PROYECTO_ID,
                    "vista": "Mesa:Med",
                    "skill": "revisar-partidas",
                },
            )
        )
        assert mesa["hechos"] == ["3 partidas en el proyecto"]

        modelo = mcp.json_contenido(
            mcp.llamar("terralia_freecad_modelo", {"proyectoId": PROYECTO_ID})
        )
        assert modelo["id"] == MODELO_ID
        assert modelo["informe"]["volumen_muros_m3"] == 12.5

        informe = mcp.json_contenido(
            mcp.llamar("terralia_freecad_informe", {"id": MODELO_ID})
        )
        assert informe["informe"]["ml_muros"] == 30.0

    peticiones = api_falsa.peticiones_copia()
    assert [(peticion.metodo, peticion.ruta) for peticion in peticiones] == [
        ("GET", "/api/agentes/organizacion"),
        ("GET", "/api/agentes/organizacion"),
        ("GET", "/api/agentes/cad"),
        ("GET", "/api/agentes/proyectos"),
        ("POST", "/api/agentes/normativa"),
        ("POST", "/api/agentes/skill-mesa"),
        ("POST", "/api/agentes/freecad"),
        ("GET", f"/api/agentes/freecad/{MODELO_ID}"),
    ]
    assert peticiones[4].json == {
        "consulta": "¿Altura mínima de barandilla?",
        "expedienteId": None,
    }
    assert peticiones[5].json == {
        "proyectoId": PROYECTO_ID,
        "vista": "Mesa:Med",
        "skill": "revisar-partidas",
        "entrada": "",
    }
    assert peticiones[6].json == {"proyectoId": PROYECTO_ID}


# ---------------------------------------------------------------------------
# API real
# ---------------------------------------------------------------------------


def test_api_real_skills_y_skill_dejan_traza(
    client, escenario_agentes, api_real: str
) -> None:
    with engine.begin() as connection:
        ia_antes = connection.execute(text("SELECT count(*) FROM ia_uso")).scalar()
        tareas_antes = connection.execute(text("SELECT count(*) FROM tareas")).scalar()

    token = escenario_agentes.panel.token
    with ClienteMcp(api_real, token) as mcp:
        skills = mcp.llamar("terralia_skills", {})
        assert not mcp.es_error(skills), "terralia_skills devolvió isError"
        catalogo = mcp.json_contenido(skills)
        volcado = json.dumps(catalogo, ensure_ascii=False)
        assert "Panel" in volcado
        assert "parte-dia" in volcado

        ejecutar = mcp.llamar(
            "terralia_ejecutar_skill", {"vista": "Panel", "skill": "parte-dia"}
        )
        assert not mcp.es_error(ejecutar), "terralia_ejecutar_skill devolvió isError"
        hechos = mcp.json_contenido(ejecutar)
        assert hechos["hechos"]
        assert "tarea" in json.dumps(hechos, ensure_ascii=False).lower()

    assert token not in mcp.stdout_completo
    assert token not in mcp.stderr_completo

    esperar(lambda: len(_uso_agentes()) >= 2)
    usos = _uso_agentes()
    rutas = {(fila["metodo"], fila["ruta"]) for fila in usos}
    assert ("GET", "/api/agentes/skills") in rutas
    assert ("POST", "/api/agentes/skill") in rutas
    assert all(
        str(fila["agente_id"]) == str(escenario_agentes.panel.id)
        for fila in usos
    )
    assert all(str(fila["asiento_id"]) == str(ASIENTO_A) for fila in usos)

    esperar(
        lambda: any(
            fila["evento"] == "result"
            and fila["ruta"] == "/api/agentes/skill"
            for fila in _ledger()
        )
    )
    ledger = _ledger()
    assert any(
        fila["evento"] == "result"
        and fila["metodo"] == "POST"
        and fila["ruta"] == "/api/agentes/skill"
        and fila["modulo"] == "agentes"
        and fila["actor_id"] is None
        for fila in ledger
    )
    assert not any(fila["metodo"] in {"MCP", "BUCLE"} for fila in ledger)

    with engine.begin() as connection:
        ia_despues = connection.execute(text("SELECT count(*) FROM ia_uso")).scalar()
        tareas_despues = connection.execute(
            text("SELECT count(*) FROM tareas")
        ).scalar()
    assert ia_despues == ia_antes
    assert tareas_despues == tareas_antes


def test_api_real_respeta_ambitos_y_rls(
    client, escenario_agentes, api_real: str
) -> None:
    with ClienteMcp(api_real, escenario_agentes.captar.token) as mcp:
        fuera = mcp.llamar("terralia_proyectos", {})
        assert mcp.es_error(fuera)
        assert mcp.texto(fuera).startswith("ERROR: FUERA_DE_AMBITO")

    with ClienteMcp(api_real, escenario_agentes.b.token) as mcp:
        ajeno = mcp.llamar(
            "terralia_freecad_informe", {"id": escenario_agentes.modelo_a}
        )
        assert mcp.es_error(ajeno)
        assert mcp.texto(ajeno).startswith("ERROR: MODELO_NO_ENCONTRADO")

    esperar(lambda: len(_uso_agentes()) >= 2)
    usos = _uso_agentes()
    assert any(
        fila["ruta"] == "/api/agentes/proyectos" and fila["estado"] == 403
        for fila in usos
    )
    assert any(
        fila["ruta"].startswith("/api/agentes/freecad/")
        and fila["estado"] == 404
        for fila in usos
    )
    permitidos = {
        str(escenario_agentes.captar.id),
        str(escenario_agentes.b.id),
    }
    assert all(str(fila["agente_id"]) in permitidos for fila in usos)
    assert {
        str(fila["agente_id"]): str(fila["asiento_id"]) for fila in usos
    } == {
        str(escenario_agentes.captar.id): str(ASIENTO_A),
        str(escenario_agentes.b.id): str(ASIENTO_B),
    }
