"""EX-17 · copiloto: catálogo, todas las skills, hechos, propuestas y uso.

Fija el contrato del paquete contra el servidor LLM falso (no hay proveedor
real en este host): el catálogo público no expone instrucciones, todas las
skills del banco se ejecutan, las propuestas se sanean contra la lista blanca
(el expediente foco manda y no viaja ningún importe), los hechos coinciden con
los sellados del legacy, sin LLM se responde 200 con hechos y aviso, y cada
ejecución deja una fila en ``ia_uso`` sin contenido.
"""

from __future__ import annotations

import json

import pytest
from chat_soporte import MODELO_ANTHROPIC, MODELO_OPENAI
from ia_soporte import (
    ASIENTO_A,
    FORMATO,
    ITEM_VALIDO,
    auth,
    instalar_propuestas,
    instalar_respondedor,
)
from sqlalchemy import text

from app.database.base import engine
from app.services.ia.propuestas import extraer_json

VISTAS_MESA = (
    "Mesa:Med",
    "Mesa:Escala",
    "Mesa:Comprobaciones",
    "Mesa:Terral",
    "Mesa:Predim",
    "Mesa:Asistente",
    "Mesa:IA",
    "Mesa:CAD",
    "Mesa:BCF",
    "Mesa:Ayuda",
)
# EX-20: ``Organizacion`` deja de ser no portada y devuelve hechos reales.
VISTAS_NO_PORTADAS = {"Normativa", "Mesa:Terral"}


def _catalogo(client, token, vista=None):
    ruta = "/api/ia/skills"
    if vista is not None:
        ruta += "?vista=" + vista
    return client.get(ruta, headers=auth(token))


def _skill(client, token, vista, skill, **extra):
    cuerpo = {"vista": vista, "skill": skill, **extra}
    return client.post("/api/ia/skill", json=cuerpo, headers=auth(token))


def _filas_uso() -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT asiento_id, usuario_id, vista, skill, llm, proveedor, "
                    "modelo, propuestas, descartados, duracion_ms, ok, error "
                    "FROM ia_uso ORDER BY creado_en, id"
                )
            ).mappings()
        ]


# ---------------------------------------------------------------------------
# Catálogo
# ---------------------------------------------------------------------------


def test_catalogo_publico_sin_instrucciones(client, escenario_ia):
    """25 vistas de oficina (PanelPrecio fuera) y metadatos exactos."""
    respuesta = _catalogo(client, escenario_ia.tokens["gestor"])
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["vista"] is None
    assert set(cuerpo) >= {"ok", "llm", "proveedor", "modelo", "vista", "skills"}
    skills = cuerpo["skills"]
    assert len(skills) == 25
    assert sum(len(lista) for lista in skills.values()) == 78
    assert "Panel" in skills
    assert "PanelPrecio" not in skills
    assert not any(vista.startswith("Mesa:") for vista in skills)
    for lista in skills.values():
        for skill in lista:
            assert set(skill) == {
                "id",
                "nombre",
                "desc",
                "ref",
                "refObligatoria",
                "entrada",
                "salida",
                "col",
            }
            assert "instr" not in skill
            assert "prompt" not in json.dumps(skill).lower()


def test_catalogo_por_vista_incluye_panel_precio_y_mesa(client, escenario_ia):
    token = escenario_ia.tokens["gestor"]
    panel = _catalogo(client, token, "PanelPrecio")
    assert panel.status_code == 200
    # 1 skill explícita + «preguntar».
    assert len(panel.json()["skills"]["PanelPrecio"]) == 2

    med = _catalogo(client, token, "Mesa:Med")
    assert med.status_code == 200
    assert len(med.json()["skills"]["Mesa:Med"]) == 3

    invalida = _catalogo(client, token, "Nada")
    assert invalida.status_code == 404
    assert invalida.json()["error"] == "VISTA_INVALIDA"


def test_catalogo_sin_llm_lo_dice(client, escenario_ia, sin_llm):
    cuerpo = _catalogo(client, escenario_ia.tokens["gestor"]).json()
    assert cuerpo["llm"] is False
    assert cuerpo["proveedor"] is None
    assert cuerpo["modelo"] is None


# ---------------------------------------------------------------------------
# Todas las skills del banco
# ---------------------------------------------------------------------------


def _referencia(escenario, coleccion: str) -> str | None:
    return {
        "expedientes": escenario.ids["expediente"],
        "clientes": escenario.ids["cliente"],
        "peritaciones": escenario.ids["peritacion"],
        "honorarios": escenario.ids["honorario"],
        "encargos": escenario.ids["encargo"],
    }.get(coleccion)


def _todas_las_vistas(client, token) -> dict[str, list[dict]]:
    catalogo = _catalogo(client, token).json()["skills"]
    catalogo["PanelPrecio"] = _catalogo(client, token, "PanelPrecio").json()["skills"][
        "PanelPrecio"
    ]
    for vista in VISTAS_MESA:
        catalogo[vista] = _catalogo(client, token, vista).json()["skills"][vista]
    return catalogo


def test_todas_las_skills_del_catalogo_se_ejecutan(client, escenario_ia, llm_configurado):
    # El banco completo supera la cuota por minuto: se amplía para el barrido.
    llm_configurado.configurar("openai", LLM_LIMITE_MIN=500)
    instalar_respondedor(llm_configurado.servidor)
    token = escenario_ia.tokens["gestor"]
    catalogo = _todas_las_vistas(client, token)
    assert len(catalogo) == 36  # 25 oficina + PanelPrecio + 10 mesa
    assert sum(len(lista) for lista in catalogo.values()) == 102

    ejecutadas = 0
    for vista, skills in catalogo.items():
        for skill in skills:
            extra = {
                "entrada": "texto de prueba suficiente",
                "refId": _referencia(escenario_ia, skill["ref"]) if skill["ref"] else None,
            }
            if vista.startswith("Mesa:"):
                extra["proyectoId"] = escenario_ia.proyecto_id
            respuesta = _skill(client, token, vista, skill["id"], **extra)
            assert respuesta.status_code == 200, f"{vista}/{skill['id']}: {respuesta.text}"
            cuerpo = respuesta.json()
            assert cuerpo["ok"] is True
            assert cuerpo["vista"] == vista
            assert cuerpo["skill"] == skill["id"]
            assert isinstance(cuerpo["hechos"], list)
            assert cuerpo["fecha"]

            if vista in VISTAS_NO_PORTADAS:
                assert cuerpo["llm"] is False
                assert cuerpo["aviso"], vista
                assert cuerpo["texto"] is None
            else:
                assert cuerpo["llm"] is True, f"{vista}/{skill['id']}"

            if skill["salida"] == "propuesta":
                assert cuerpo["propuesta"], f"{vista}/{skill['id']} sin propuesta"
                for item in cuerpo["propuesta"]:
                    assert "importe" not in item, (vista, skill["id"], item)
                    if skill["col"] == "partidas-capitulo":
                        assert set(item) == {"id", "capitulo"}
                    else:
                        assert item["origen"] == "ia-propuesta"
                        if "expedienteId" in item:
                            assert item["expedienteId"] == escenario_ia.ids["expediente"]
            elif vista not in VISTAS_NO_PORTADAS:
                assert "acción 1" in cuerpo["texto"], (vista, skill["id"])
            ejecutadas += 1

    assert ejecutadas == 102


# ---------------------------------------------------------------------------
# Propuestas saneadas
# ---------------------------------------------------------------------------


def test_propuesta_fuera_de_esquema_descartada_y_foco_manda(client, escenario_ia, llm_configurado):
    instalar_respondedor(llm_configurado.servidor)
    respuesta = _skill(
        client,
        escenario_ia.tokens["gestor"],
        "Expedientes",
        "proximos-pasos",
        refId=escenario_ia.ids["expediente"],
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["salida"] == "propuesta"
    assert len(cuerpo["propuesta"]) == 2
    assert cuerpo["descartados"] == 1
    assert sorted(cuerpo["propuesta"][0]) == [
        "estado",
        "expedienteId",
        "origen",
        "titulo",
        "vence",
    ]
    assert cuerpo["propuesta"][1] == {
        "titulo": "Malo",
        "expedienteId": escenario_ia.ids["expediente"],
        "estado": "pendiente",
        "origen": "ia-propuesta",
    }
    assert all("importe" not in item for item in cuerpo["propuesta"])


def test_propuesta_de_capitulos_solo_ids_reales(client, escenario_ia, llm_configurado):
    instalar_respondedor(llm_configurado.servidor)
    respuesta = _skill(
        client,
        escenario_ia.tokens["gestor"],
        "Mesa:Med",
        "agrupar-capitulos",
        proyectoId=escenario_ia.proyecto_id,
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["col"] == "partidas-capitulo"
    proyecto = client.get(
        f"/api/proyectos/{escenario_ia.proyecto_id}",
        headers=auth(escenario_ia.tokens["gestor"]),
    ).json()["proyecto"]
    ids = {item["id"] for item in proyecto["items"]}
    assert cuerpo["propuesta"]
    for item in cuerpo["propuesta"]:
        assert item["id"] in ids
        assert isinstance(item["capitulo"], str) and item["capitulo"]
    assert cuerpo["descartados"] == 2  # id inventado + basura


def test_el_put_de_la_mesa_persiste_el_capitulo(client, escenario_ia):
    token = escenario_ia.tokens["gestor"]
    proyecto = client.get(f"/api/proyectos/{escenario_ia.proyecto_id}", headers=auth(token)).json()[
        "proyecto"
    ]
    items = []
    for item in proyecto["items"]:
        limpio = {
            clave: item[clave]
            for clave in (
                "id",
                "tipo",
                "etiqueta",
                "puntos",
                "precio",
                "desperdicio",
                "origen",
                "pagina",
            )
        }
        if item.get("cantidad") is not None:
            limpio["cantidad"] = item["cantidad"]
        if item.get("unidad"):
            limpio["unidad"] = item["unidad"]
        items.append(limpio)
    items[0]["capitulo"] = "Estructura"
    respuesta = client.put(
        f"/api/proyectos/{escenario_ia.proyecto_id}",
        json={"proyecto": {"items": items}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    guardados = respuesta.json()["items"]
    assert any(item.get("capitulo") == "Estructura" for item in guardados)

    releido = client.get(f"/api/proyectos/{escenario_ia.proyecto_id}", headers=auth(token)).json()[
        "proyecto"
    ]["items"]
    assert releido[0]["capitulo"] == "Estructura"


def test_maximo_doce_propuestas(client, escenario_ia, llm_configurado):
    items = [{**ITEM_VALIDO, "titulo": f"Tarea {indice}"} for indice in range(15)]
    instalar_propuestas(llm_configurado.servidor, items)
    respuesta = _skill(
        client,
        escenario_ia.tokens["gestor"],
        "Tareas",
        "desglosar",
        entrada="preparar el proyecto básico",
        refId=escenario_ia.ids["expediente"],
    )
    assert respuesta.status_code == 200, respuesta.text
    assert len(respuesta.json()["propuesta"]) == 12
    assert respuesta.json()["descartados"] == 3


def test_maximo_ochenta_capitulos(client, escenario_ia, llm_configurado):
    proyecto = client.get(
        f"/api/proyectos/{escenario_ia.proyecto_id}",
        headers=auth(escenario_ia.tokens["gestor"]),
    ).json()["proyecto"]
    partida = proyecto["items"][0]["id"]
    items = [{"id": partida, "capitulo": f"Capítulo {indice} " + "x" * 80} for indice in range(85)]
    instalar_propuestas(llm_configurado.servidor, items)
    respuesta = _skill(
        client,
        escenario_ia.tokens["gestor"],
        "Mesa:Med",
        "agrupar-capitulos",
        proyectoId=escenario_ia.proyecto_id,
    )
    assert respuesta.status_code == 200, respuesta.text
    assert len(respuesta.json()["propuesta"]) == 80
    assert respuesta.json()["descartados"] == 5
    assert all(len(item["capitulo"]) <= 60 for item in respuesta.json()["propuesta"])


# ---------------------------------------------------------------------------
# Hechos deterministas
# ---------------------------------------------------------------------------


def test_hechos_sellados_del_legacy(client, escenario_ia, sin_llm):
    token = escenario_ia.tokens["gestor"]

    cobros = _skill(client, token, "Certificaciones", "control-cobros")
    assert cobros.status_code == 200
    hechos = cobros.json()["hechos"]
    assert any("3.000 € en 1 certificaciones" in linea for linea in hechos)
    assert any(">90 d 3.000" in linea for linea in hechos)

    panel = _skill(client, token, "Panel", "parte-dia").json()["hechos"]
    unido = " | ".join(panel)
    assert "1 vencidas" in unido
    assert "1 con más de 60 días" in unido

    clientes = _skill(client, token, "Clientes", "calidad-datos")
    assert "1 posibles duplicados" in clientes.json()["hechos"][0]


def test_hechos_de_mesa(client, escenario_ia, sin_llm):
    token = escenario_ia.tokens["gestor"]

    def hechos(vista, skill):
        respuesta = _skill(client, token, vista, skill, proyectoId=escenario_ia.proyecto_id)
        assert respuesta.status_code == 200, respuesta.text
        assert respuesta.json()["llm"] is False
        return respuesta.json()["hechos"]

    med = " | ".join(hechos("Mesa:Med", "revisar-partidas"))
    assert "3 partidas" in med
    assert "2.268 €" in med
    assert "2 sin precio" in med
    assert "1 de construcción sin desperdicio" in med

    comprobaciones = " ".join(hechos("Mesa:Comprobaciones", "explicar-resultados"))
    assert "1 con datos incompletos" in comprobaciones
    assert "2 comprobaciones registradas" in comprobaciones


def test_sin_llm_200_hechos_y_aviso_sin_llamar(client, escenario_ia, sin_llm, llm_falso):
    respuesta = _skill(client, escenario_ia.tokens["gestor"], "Economia", "lectura-plan")
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["llm"] is False
    assert cuerpo["texto"] is None
    assert cuerpo["propuesta"] == []
    assert "LLM no configurado" in cuerpo["aviso"]
    assert cuerpo["hechos"]
    assert llm_falso.peticiones == []


# ---------------------------------------------------------------------------
# Validación, aislamiento y permisos de ejecución
# ---------------------------------------------------------------------------


def test_validacion_entrada_registro_y_vista(client, escenario_ia, sin_llm):
    token = escenario_ia.tokens["gestor"]

    sin_registro = _skill(client, token, "Expedientes", "estado-expediente")
    assert sin_registro.status_code == 400
    assert sin_registro.json()["error"] == "REGISTRO_REQUERIDO"

    sin_entrada = _skill(client, token, "Panel", "preguntar")
    assert sin_entrada.status_code == 400
    assert sin_entrada.json()["error"] == "ENTRADA_REQUERIDA"

    vista = _skill(client, token, "Nada", "x")
    assert vista.status_code == 404
    assert vista.json()["error"] == "VISTA_INVALIDA"

    skill = _skill(client, token, "Panel", "no-existe")
    assert skill.status_code == 404
    assert skill.json()["error"] == "SKILL_INVALIDA"


def test_mesa_exige_proyecto_y_no_revela_ajenos(client, escenario_ia, sin_llm):
    token = escenario_ia.tokens["gestor"]
    sin_proyecto = _skill(client, token, "Mesa:Med", "revisar-partidas")
    assert sin_proyecto.status_code == 400
    assert sin_proyecto.json()["error"] == "PROYECTO_REQUERIDO"

    for proyecto in ("no-es-uuid", "00000000-0000-4000-8000-000000000000"):
        respuesta = _skill(client, token, "Mesa:Med", "revisar-partidas", proyectoId=proyecto)
        assert respuesta.status_code == 404
        assert respuesta.json()["error"] == "PROYECTO_NO_EXISTE"

    ajeno = _skill(
        client,
        escenario_ia.b_gestor_token,
        "Mesa:Med",
        "revisar-partidas",
        proyectoId=escenario_ia.proyecto_id,
    )
    assert ajeno.status_code == 404
    assert ajeno.json()["error"] == "PROYECTO_NO_EXISTE"


def test_aislamiento_de_registro_y_vista_interna(client, escenario_ia, sin_llm):
    ajeno = _skill(
        client,
        escenario_ia.b_gestor_token,
        "Expedientes",
        "estado-expediente",
        refId=escenario_ia.ids["expediente"],
    )
    assert ajeno.status_code == 404
    assert ajeno.json()["error"] == "REGISTRO_NO_EXISTE"

    interno = _skill(
        client,
        escenario_ia.tokens["tecnico"],
        "Vigilancia",
        "seguimiento-diagnosticos",
    )
    assert interno.status_code == 403
    assert interno.json()["error"] == "SOLO_ESTUDIO_TITULAR"


# ---------------------------------------------------------------------------
# Traza de uso
# ---------------------------------------------------------------------------


def test_ia_uso_traza_ejecuciones_sin_contenido(client, escenario_ia, sin_llm):
    token = escenario_ia.tokens["gestor"]
    respuesta = _skill(client, token, "Clientes", "calidad-datos")
    assert respuesta.status_code == 200

    filas = _filas_uso()
    assert len(filas) == 1
    fila = filas[0]
    assert str(fila["asiento_id"]) == str(ASIENTO_A)
    assert fila["vista"] == "Clientes"
    assert fila["skill"] == "calidad-datos"
    assert fila["llm"] is False
    assert fila["proveedor"] is None
    assert fila["modelo"] is None
    assert fila["propuestas"] == 0
    assert fila["descartados"] == 0
    assert fila["ok"] is True
    assert fila["error"] is None
    assert fila["duracion_ms"] >= 0
    serializado = json.dumps(filas, default=str)
    assert "Comunidad Mar 3" not in serializado
    assert "Pedir licencia" not in serializado


def test_ia_uso_traza_llm_y_propuestas(client, escenario_ia, llm_configurado):
    instalar_respondedor(llm_configurado.servidor)
    respuesta = _skill(
        client,
        escenario_ia.tokens["gestor"],
        "Expedientes",
        "proximos-pasos",
        refId=escenario_ia.ids["expediente"],
    )
    assert respuesta.status_code == 200
    filas = _filas_uso()
    assert len(filas) == 1
    fila = filas[0]
    assert fila["llm"] is True
    assert fila["proveedor"] == "openai"
    assert fila["modelo"] == MODELO_OPENAI
    assert fila["propuestas"] == len(respuesta.json()["propuesta"])
    assert fila["descartados"] == 1
    assert fila["ok"] is True


def test_ia_uso_traza_de_error_del_proveedor(client, escenario_ia, llm_configurado):
    llm_configurado.servidor.estado = 503
    respuesta = _skill(client, escenario_ia.tokens["gestor"], "Panel", "parte-dia")
    assert respuesta.status_code == 502
    assert respuesta.json()["error"] == "LLM_NO_DISPONIBLE"
    filas = _filas_uso()
    assert len(filas) == 1
    fila = filas[0]
    assert fila["llm"] is True
    assert fila["ok"] is False
    assert fila["error"] == "LLM_NO_DISPONIBLE"
    assert fila["propuestas"] == 0
    assert fila["descartados"] == 0


def test_chat_deja_uso_de_ia_sin_mensajes(client, escenario_ia, llm_configurado):
    respuesta = client.post(
        "/api/chat",
        json={"mensajes": [{"role": "user", "content": "hola privado"}]},
        headers=auth(escenario_ia.tokens["gestor"]),
    )
    assert respuesta.status_code == 200, respuesta.text
    filas = _filas_uso()
    assert len(filas) == 1
    fila = filas[0]
    assert fila["vista"] == "chat"
    assert fila["skill"] == "asistente"
    assert fila["llm"] is True
    assert fila["proveedor"] == "openai"
    assert fila["modelo"] == MODELO_OPENAI
    assert fila["ok"] is True
    assert "hola privado" not in json.dumps(filas, default=str)


# ---------------------------------------------------------------------------
# Anthropic y utilidades
# ---------------------------------------------------------------------------


def test_anthropic_recibe_doctrina_y_formato_json(client, escenario_ia, llm_configurado):
    llm_configurado.configurar("anthropic")
    instalar_respondedor(llm_configurado.servidor)
    respuesta = _skill(
        client,
        escenario_ia.tokens["gestor"],
        "Expedientes",
        "proximos-pasos",
        refId=escenario_ia.ids["expediente"],
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["modelo"] == MODELO_ANTHROPIC
    peticion = llm_configurado.servidor.ultima
    assert peticion.ruta == "/v1/messages"
    assert peticion.cabeceras["x-api-key"]
    sistema = peticion.json["system"]
    assert "REGLAS INNEGOCIABLES" in sistema
    assert FORMATO in sistema
    assert sistema.count("FORMATO DE SALIDA OBLIGATORIO") == 1


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ('```json\n{"a":1}\n```', {"a": 1}),
        ('Aquí: {"a":2} fin', {"a": 2}),
        ("nada", None),
    ],
)
def test_extraer_json_tolera_vallas_y_texto(entrada, esperado):
    assert extraer_json(entrada) == esperado
