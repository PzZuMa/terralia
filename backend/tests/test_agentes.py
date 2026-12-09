"""EX-21 · API de agentes: comportamiento funcional (sin MCP).

Re-deriva el test de agentes del sistema anterior **sin el bloque MCP** (EX-22)
y añade los casos que el paquete exige: propuestas a la bandeja, aislamiento,
cuotas, FreeCAD, mesa y normativa. Los tests usan siempre tokens de agente
reales creados por el servicio; nunca insertan filas de agente a mano.
"""

from __future__ import annotations

import json
import time

from agentes_soporte import agente_auth, agente_peticion
from organizacion_soporte import auth
from sqlalchemy import text

from app.database.base import engine


def _tareas(client, token: str) -> list[dict]:
    return client.get("/api/oficina/tareas", headers=auth(token)).json()["items"]


def _bandeja(client, token: str) -> list[dict]:
    return client.get("/api/organizacion", headers=auth(token)).json()["bandeja"]


def test_401_sin_token_inventado_o_revocado(client, escenario_agentes):
    assert client.get("/api/agentes/yo").status_code == 401

    inventado = client.get("/api/agentes/yo", headers={"Authorization": "Bearer obra_ag_inventado"})
    assert inventado.status_code == 401
    assert inventado.json()["error"] == "TOKEN_INVALIDO"
    assert inventado.headers["www-authenticate"] == "Bearer"

    revocado = client.get("/api/agentes/yo", headers=agente_auth(escenario_agentes.revocado))
    assert revocado.status_code == 401
    assert revocado.json()["error"] == "TOKEN_INVALIDO"

    # Un JWT de usuario no es una credencial de agente.
    jwt = client.get("/api/agentes/yo", headers=auth(escenario_agentes.tokens["gestor"]))
    assert jwt.status_code == 401


def test_yo_devuelve_ambitos_y_no_secretos(client, escenario_agentes):
    agente = escenario_agentes.panel
    respuesta = agente_peticion(client, agente, "GET", "/api/agentes/yo")
    assert respuesta["ambitos"] == ["Panel"]
    assert respuesta["agente"]["asiento"] == "ORG-A"
    assert respuesta["agente"]["nombre"] == "Panel de Terralia"
    assert respuesta["rol"] == "operator"
    texto = json.dumps(respuesta)
    assert "obra_ag_" not in texto
    assert "hash" not in texto
    assert "sal" not in texto


def test_skills_filtrado_por_ambito_y_rol(client, escenario_agentes):
    panel = agente_peticion(client, escenario_agentes.panel, "GET", "/api/agentes/skills")
    assert list(panel["skills"]) == ["Panel"]
    assert any(skill["id"] == "parte-dia" for skill in panel["skills"]["Panel"])
    assert "instr" not in json.dumps(panel)

    trazas = agente_peticion(client, escenario_agentes.trazas, "GET", "/api/agentes/skills")
    assert list(trazas["skills"]) == ["Trazas"]

    # ``Mesa:*`` expande a todas las vistas de mesa (divergencia documentada
    # frente al legacy, que no las listaba).
    obra = agente_peticion(client, escenario_agentes.obra, "GET", "/api/agentes/skills")
    assert "Mesa:Med" in obra["skills"]
    assert "Mesa:IA" in obra["skills"]
    assert "Panel" not in obra["skills"]

    # Un ámbito explícito no amplía el rol efectivo del agente.
    datos = agente_peticion(client, escenario_agentes.datos, "GET", "/api/agentes/skills")
    assert datos["skills"] == {}
    economia = agente_peticion(client, escenario_agentes.economia, "GET", "/api/agentes/skills")
    assert economia["skills"] == {}


def test_fuera_de_ambito_403(client, escenario_agentes):
    respuesta = client.post(
        "/api/agentes/skill",
        json={"vista": "Trazas", "skill": "auditoria-actividad"},
        headers=agente_auth(escenario_agentes.panel),
    )
    assert respuesta.status_code == 403
    assert respuesta.json()["error"] == "FUERA_DE_AMBITO"

    # El ámbito manda antes que la ruta de mesa: un agente sin mesa no recibe
    # un 400 de proyecto, sino el 403 de ámbito.
    respuesta = client.post(
        "/api/agentes/skill",
        json={"vista": "Mesa:Med", "skill": "revisar-partidas"},
        headers=agente_auth(escenario_agentes.captar),
    )
    assert respuesta.status_code == 403
    assert respuesta.json()["error"] == "FUERA_DE_AMBITO"


def test_skill_con_llm_no_devuelve_propuestas_accionables(client, escenario_agentes, llm_agentes):
    agente = escenario_agentes.panel
    antes = len(_tareas(client, escenario_agentes.tokens["gestor"]))

    respuesta = agente_peticion(
        client,
        agente,
        "POST",
        "/api/agentes/skill",
        {"vista": "Panel", "skill": "plan-semana"},
    )
    assert respuesta["propuesta"] == []
    assert respuesta["aBandeja"] >= 1
    assert respuesta["detalleBandeja"]
    assert respuesta["llm"] is True

    pendientes = [
        propuesta
        for propuesta in _bandeja(client, escenario_agentes.tokens["gestor"])
        if propuesta["estado"] == "pendiente"
    ]
    del_agente = [
        propuesta
        for propuesta in pendientes
        if (propuesta.get("origen") or {}).get("agente") == str(agente.id)
    ]
    assert del_agente
    assert all(propuesta["item"]["origen"] == f"agente:{agente.id}" for propuesta in del_agente)

    # Nada se aplicó solo: la colección de tareas no creció.
    despues = _tareas(client, escenario_agentes.tokens["gestor"])
    assert len(despues) == antes
    assert not any(tarea["titulo"] == "Pedir licencia" for tarea in despues)


def test_skill_sin_llm_devuelve_hechos_y_aviso(client, escenario_agentes):
    respuesta = agente_peticion(
        client,
        escenario_agentes.panel,
        "POST",
        "/api/agentes/skill",
        {"vista": "Panel", "skill": "parte-dia"},
    )
    assert respuesta["llm"] is False
    assert respuesta["texto"] is None
    assert respuesta["propuesta"] == []
    assert respuesta["aBandeja"] == 0
    assert respuesta["aviso"]


def test_aislamiento_entre_asientos(client, escenario_agentes):
    a = escenario_agentes.obra
    b = escenario_agentes.b

    org_b = agente_peticion(client, b, "GET", "/api/agentes/organizacion")
    assert org_b["bandejaPendiente"] == 0

    cad_b = agente_peticion(client, b, "GET", "/api/agentes/cad")
    assert cad_b["modelos"] == []
    cad_a = agente_peticion(client, a, "GET", "/api/agentes/cad")
    assert any(modelo["id"] == escenario_agentes.modelo_a for modelo in cad_a["modelos"])

    proyectos_b = agente_peticion(client, b, "GET", "/api/agentes/proyectos")
    ids_b = {proyecto["id"] for proyecto in proyectos_b["proyectos"]}
    assert escenario_agentes.proyecto_b in ids_b
    assert escenario_agentes.proyecto_a not in ids_b

    proyectos_a = agente_peticion(client, a, "GET", "/api/agentes/proyectos")
    ids_a = {proyecto["id"] for proyecto in proyectos_a["proyectos"]}
    assert escenario_agentes.proyecto_a in ids_a
    assert escenario_agentes.proyecto_b not in ids_a

    ajeno = client.get(
        f"/api/agentes/freecad/{escenario_agentes.modelo_a}",
        headers=agente_auth(b),
    )
    assert ajeno.status_code == 404
    assert ajeno.json()["error"] == "MODELO_NO_ENCONTRADO"

    mesa_ajena = client.post(
        "/api/agentes/skill-mesa",
        json={
            "vista": "Mesa:Med",
            "skill": "revisar-partidas",
            "proyectoId": escenario_agentes.proyecto_a,
        },
        headers=agente_auth(b),
    )
    assert mesa_ajena.status_code == 404
    assert mesa_ajena.json()["error"] == "PROYECTO_NO_EXISTE"


def test_get_organizacion_sin_bandeja_completa(client, escenario_agentes):
    respuesta = agente_peticion(client, escenario_agentes.obra, "GET", "/api/agentes/organizacion")
    assert set(respuesta) == {
        "ok",
        "ultimoCiclo",
        "boletin",
        "bandejaPendiente",
    }
    assert isinstance(respuesta["bandejaPendiente"], int)


def test_cad_y_proyectos_exigen_ambito_de_mesa(client, escenario_agentes):
    for ruta in ("/api/agentes/cad", "/api/agentes/proyectos"):
        respuesta = client.get(ruta, headers=agente_auth(escenario_agentes.captar))
        assert respuesta.status_code == 403
        assert respuesta.json()["error"] == "FUERA_DE_AMBITO"


def test_proyectos_resuelve_expediente_por_obra(client, escenario_agentes):
    respuesta = agente_peticion(client, escenario_agentes.obra, "GET", "/api/agentes/proyectos")
    proyecto = next(p for p in respuesta["proyectos"] if p["id"] == escenario_agentes.proyecto_a)
    # ``escenario_org`` no enlaza la obra con un expediente: null, no inventado.
    assert proyecto["expedienteId"] is None
    assert proyecto["partidas"] == 3
    assert proyecto["escala"] == 0.01
    assert "conPlano" in proyecto


def test_skill_mesa_propio_proyecto_no_encola_capitulos(client, escenario_agentes, llm_agentes):
    respuesta = agente_peticion(
        client,
        escenario_agentes.obra,
        "POST",
        "/api/agentes/skill-mesa",
        {
            "vista": "Mesa:Med",
            "skill": "agrupar-capitulos",
            "proyectoId": escenario_agentes.proyecto_a,
        },
    )
    assert respuesta["propuesta"] == []
    assert respuesta["aBandeja"] == 0
    assert respuesta["detalleBandeja"]
    assert respuesta["col"] == "partidas-capitulo"


def test_freecad_cuota_y_propiedad(client, escenario_agentes):
    agente = escenario_agentes.obra
    for _ in range(3):
        respuesta = agente_peticion(
            client,
            agente,
            "POST",
            "/api/agentes/freecad",
            {"proyectoId": escenario_agentes.proyecto_a},
        )
        assert respuesta["ok"] is True
        assert respuesta["id"]

    cuarta = client.post(
        "/api/agentes/freecad",
        json={"proyectoId": escenario_agentes.proyecto_a},
        headers=agente_auth(agente),
    )
    assert cuarta.status_code == 429
    assert cuarta.json()["error"] == "CUOTA_FREECAD_AGENTE"

    modelo = agente_peticion(
        client,
        agente,
        "GET",
        f"/api/agentes/freecad/{respuesta['id']}",
    )
    assert modelo["id"] == respuesta["id"]
    assert modelo["informe"]["ok"] is True


def test_freecad_sin_binario_501(client, escenario_agentes, monkeypatch):
    monkeypatch.setenv("FREECAD_CMD", "/ruta/que/no/existe/freecadcmd")
    respuesta = client.post(
        "/api/agentes/freecad",
        json={"proyectoId": escenario_agentes.proyecto_a},
        headers=agente_auth(escenario_agentes.obra),
    )
    assert respuesta.status_code == 501
    assert respuesta.json()["error"] == "FREECAD_NO_DISPONIBLE"


def test_cuota_30_llamadas_por_minuto(client, escenario_agentes):
    agente = escenario_agentes.panel
    for indice in range(30):
        respuesta = client.get("/api/agentes/yo", headers=agente_auth(agente))
        assert respuesta.status_code == 200, f"llamada {indice + 1}: {respuesta.text}"

    limite = client.get("/api/agentes/yo", headers=agente_auth(agente))
    assert limite.status_code == 429
    assert limite.json()["error"] == "CUOTA_AGENTE"


def test_uso_de_agente_queda_en_agentes_uso(client, escenario_agentes, llm_agentes):
    agente = escenario_agentes.panel
    for _ in range(2):
        agente_peticion(
            client,
            agente,
            "POST",
            "/api/agentes/skill",
            {"vista": "Panel", "skill": "plan-semana"},
        )

    uso = client.get("/api/ia-uso", headers=auth(escenario_agentes.tokens["gestor"])).json()
    funcion = next(f for f in uso["funciones"] if f["clave"] == "agentes")
    assert funcion["eventos"] >= 2
    assert funcion["llm"] >= 2
    assert funcion["propuestas"] >= 2
    assert uso["guardiaEEE"] == {"activa": False}
    assert uso["subencargados"]

    with engine.begin() as connection:
        filas = connection.execute(
            text(
                "SELECT agente_id, metodo, ruta, estado, llm, propuestas "
                "FROM agentes_uso ORDER BY creado_en"
            )
        ).all()
    assert filas
    assert all(str(fila.agente_id) == str(agente.id) for fila in filas)
    assert {fila.metodo for fila in filas} <= {"GET", "POST"}
    assert all(fila.estado in (200, 201) for fila in filas)


def test_cuota_llm_compartida_por_agente(client, escenario_agentes, llm_agentes, monkeypatch):
    from app.services import chat

    monkeypatch.setenv("LLM_LIMITE_MIN", "1")
    chat.limpiar_cuotas()

    primera = agente_peticion(
        client,
        escenario_agentes.panel,
        "POST",
        "/api/agentes/skill",
        {"vista": "Panel", "skill": "parte-dia"},
    )
    assert primera["llm"] is True

    segunda = client.post(
        "/api/agentes/skill",
        json={"vista": "Panel", "skill": "parte-dia"},
        headers=agente_auth(escenario_agentes.panel),
    )
    assert segunda.status_code == 429
    assert segunda.json()["error"] == "CUOTA_LLM"

    # La ventana es por agente: otro token no la comparte.
    otro = agente_peticion(
        client,
        escenario_agentes.trazas,
        "POST",
        "/api/agentes/skill",
        {"vista": "Trazas", "skill": "auditoria-actividad"},
    )
    assert otro["llm"] is True


def test_ciclo_lento_y_propuesta_de_agente_simultanea(
    client, escenario_agentes, llm_agentes, monkeypatch
):
    from ia_soporte import responder as responder_ia

    monkeypatch.setenv("ORG_MAX_LLAMADAS", "20")
    monkeypatch.setenv("ORG_MAX_EXPEDIENTES", "5")
    llm_agentes.demora = 0.25

    # El ciclo y el agente comparten el proveedor falso: se le da al ciclo un
    # título propio para que la prueba mida la concurrencia y no el dedupe.
    def responder_ciclo(_ruta, cuerpo):
        sistema = ""
        for mensaje in cuerpo.get("messages") or []:
            if isinstance(mensaje, dict) and mensaje.get("role") == "system":
                sistema = mensaje.get("content") or ""
                break
        if "Plan semanal" in sistema:
            return responder_ia(cuerpo)
        return json.dumps(
            {
                "texto": "Ciclo",
                "items": [{"titulo": "Tarea del ciclo lento", "vence": "2030-03-01"}],
            },
            ensure_ascii=False,
        )

    llm_agentes.respondedor = responder_ciclo

    lanzado = client.post(
        "/api/organizacion/ciclo",
        json={"departamento": "gestion", "forzar": True},
        headers=auth(escenario_agentes.tokens["gestor"]),
    )
    assert lanzado.status_code == 202, lanzado.text

    time.sleep(0.9)
    respuesta = client.post(
        "/api/agentes/skill",
        json={"vista": "Panel", "skill": "plan-semana"},
        headers=agente_auth(escenario_agentes.panel),
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["aBandeja"] >= 1, respuesta.text

    for _ in range(150):
        estado = client.get(
            "/api/organizacion", headers=auth(escenario_agentes.tokens["gestor"])
        ).json()
        if not estado["estado"]["enCurso"] and estado["ciclos"]:
            break
        time.sleep(0.2)

    pendientes = [
        propuesta for propuesta in estado["bandeja"] if propuesta["estado"] == "pendiente"
    ]
    assert any((propuesta.get("origen") or {}).get("agente") for propuesta in pendientes)
    assert any(not (propuesta.get("origen") or {}).get("agente") for propuesta in pendientes)


def test_normativa_requiere_ambito_y_usa_el_servicio(
    client, escenario_agentes, urbalex_configurado
):
    respuesta = agente_peticion(
        client,
        escenario_agentes.obra,
        "POST",
        "/api/agentes/normativa",
        {"consulta": "¿Qué altura mínima exige el DB-SUA en barandillas?"},
    )
    assert respuesta["ok"] is True
    assert isinstance(respuesta["abstencion"], bool)
    assert isinstance(respuesta["fuentes"], list)
    assert "respuesta" in respuesta
    assert "aviso" in respuesta
    assert "TERRAL_CODIGO" not in json.dumps(respuesta)

    fuera = client.post(
        "/api/agentes/normativa",
        json={"consulta": "¿Qué altura mínima exige el DB-SUA en barandillas?"},
        headers=agente_auth(escenario_agentes.captar),
    )
    assert fuera.status_code == 403
    assert fuera.json()["error"] == "FUERA_DE_AMBITO"


def test_normativa_sin_sidecar_503(client, escenario_agentes, sin_urbalex):
    respuesta = client.post(
        "/api/agentes/normativa",
        json={"consulta": "¿Qué altura mínima exige el DB-SUA en barandillas?"},
        headers=agente_auth(escenario_agentes.obra),
    )
    assert respuesta.status_code == 503
    assert respuesta.json()["error"] == "URBALEX_NO_CONFIGURADO"


def test_normativa_expediente_ajeno_404(client, escenario_agentes, urbalex_configurado):
    respuesta = client.post(
        "/api/agentes/normativa",
        json={
            "consulta": "¿Qué altura mínima exige el DB-SUA en barandillas?",
            "expedienteId": "00000000-0000-4000-8000-000000000000",
        },
        headers=agente_auth(escenario_agentes.obra),
    )
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "EXPEDIENTE_NO_EXISTE"
