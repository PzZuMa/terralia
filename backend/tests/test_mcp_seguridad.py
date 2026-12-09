"""EX-22 · Seguridad del servidor MCP stdio.

No repite el comportamiento funcional de ``test_mcp.py``: aquí se prueba que
el token no sale por stdout/stderr ni por los resultados, que solo se acepta
``http``/``https`` sin credenciales ni query, que no se siguen redirecciones ni
se usa un proxy del entorno, que las rutas son una allowlist fija, que el
proceso no abre puertos ni lee la base o ficheros locales, y que la API real
sigue aplicando ámbitos/RLS y deja traza en ``agentes_uso``/ledger sin escribir
``ia_uso`` ni las colecciones.
"""

from __future__ import annotations

import json

import pytest
from mcp_soporte import (
    BACKEND_DIR,
    MODELO_ID,
    PROYECTO_ID,
    TOKEN_FALSO,
    ApiFalsa,
    ClienteMcp,
    esperar,
)
from organizacion_soporte import ASIENTO_A
from sqlalchemy import text

from app.database.base import engine

RUTAS_PERMITIDAS = {
    ("GET", "/api/agentes/skills"),
    ("POST", "/api/agentes/skill"),
    ("GET", "/api/agentes/organizacion"),
    ("GET", "/api/agentes/cad"),
    ("GET", "/api/agentes/proyectos"),
    ("POST", "/api/agentes/skill-mesa"),
    ("POST", "/api/agentes/freecad"),
    ("GET", f"/api/agentes/freecad/{MODELO_ID}"),
    ("POST", "/api/agentes/normativa"),
}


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
# Secretos y configuración
# ---------------------------------------------------------------------------


def test_token_fuera_de_stdout_stderr_y_resultados(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        mcp.initialize()
        mcp.tools_list()
        correcta = mcp.llamar("terralia_skills", {})
        ejecutada = mcp.llamar(
            "terralia_ejecutar_skill", {"vista": "Panel", "skill": "parte-dia"}
        )
        api_falsa.fallar(401, "TOKEN_INVALIDO", "credencial no válida")
        fallida = mcp.llamar("terralia_skills", {})
        assert mcp.es_error(fallida)

    assert TOKEN_FALSO not in mcp.stdout_completo
    assert TOKEN_FALSO not in mcp.stderr_completo
    for respuesta in (correcta, ejecutada, fallida):
        assert TOKEN_FALSO not in json.dumps(respuesta, ensure_ascii=False)
        assert TOKEN_FALSO not in mcp.texto(respuesta)
    for peticion in api_falsa.peticiones_copia():
        assert peticion.cabeceras["authorization"] == f"Bearer {TOKEN_FALSO}"
        assert TOKEN_FALSO not in peticion.ruta
        assert TOKEN_FALSO not in peticion.cuerpo.decode("utf-8")


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/terralia",
        "ftp://127.0.0.1/terralia",
        "http://",
        "http://usuario:clave@127.0.0.1:9000",
        "http://127.0.0.1:9000/?x=1",
        "http://127.0.0.1:9000/#x",
    ],
)
def test_solo_http_https_sin_credenciales_ni_query(
    api_falsa: ApiFalsa, url: str
) -> None:
    with ClienteMcp(url, TOKEN_FALSO) as mcp:
        respuesta = mcp.llamar("terralia_skills", {})
        assert mcp.es_error(respuesta)
        assert mcp.texto(respuesta).startswith("ERROR: CONFIGURACION_INVALIDA")
    assert api_falsa.peticiones_copia() == []


def test_url_valida_con_barra_final(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url + "/", TOKEN_FALSO) as mcp:
        respuesta = mcp.llamar("terralia_skills", {})
        assert not mcp.es_error(respuesta)
    peticiones = api_falsa.peticiones_copia()
    assert len(peticiones) == 1
    assert peticiones[0].ruta == "/api/agentes/skills"


def test_sin_token_falla_cerrado(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, None) as mcp:
        assert mcp.initialize()["result"]["serverInfo"]["name"] == "terralia"
        assert len(mcp.tools_list()["result"]["tools"]) == 12
        respuesta = mcp.llamar("terralia_skills", {})
        assert mcp.es_error(respuesta)
        assert mcp.texto(respuesta).startswith("ERROR: TOKEN_FALTA")
    assert api_falsa.peticiones_copia() == []


def test_sin_proxy_arbitrario(api_falsa: ApiFalsa) -> None:
    proxy = ApiFalsa()
    try:
        entorno = {
            "HTTP_PROXY": proxy.base_url,
            "HTTPS_PROXY": proxy.base_url,
            "ALL_PROXY": proxy.base_url,
            "NO_PROXY": "",
            "no_proxy": "",
        }
        with ClienteMcp(
            api_falsa.base_url, TOKEN_FALSO, env_extra=entorno
        ) as mcp:
            respuesta = mcp.llamar("terralia_skills", {})
            assert not mcp.es_error(respuesta)
        assert proxy.peticiones_copia() == []
        assert len(api_falsa.peticiones_copia()) == 1
    finally:
        proxy.parar()


def test_no_sigue_redirecciones(api_falsa: ApiFalsa) -> None:
    api_falsa.responder(
        "GET", "/api/agentes/skills", {"ok": True, "skills": {}}, estado=302
    )
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        respuesta = mcp.llamar("terralia_skills", {})
        assert mcp.es_error(respuesta)
        assert mcp.texto(respuesta).startswith("ERROR: REDIRECCION_RECHAZADA")
    assert len(api_falsa.peticiones_copia()) == 1


# ---------------------------------------------------------------------------
# Superficie: rutas, puertos, base de datos y contrato
# ---------------------------------------------------------------------------


def test_solo_rutas_allowlist_y_sin_acceso_local(api_falsa: ApiFalsa) -> None:
    with ClienteMcp(api_falsa.base_url, TOKEN_FALSO) as mcp:
        for nombre, argumentos in (
            ("terralia_skills", {}),
            (
                "terralia_ejecutar_skill",
                {"vista": "Panel", "skill": "parte-dia"},
            ),
            ("terralia_boletin", {}),
            ("terralia_bandeja", {}),
            ("terralia_cad_estado", {}),
            ("terralia_proyectos", {}),
            (
                "terralia_skill_mesa",
                {
                    "proyectoId": PROYECTO_ID,
                    "vista": "Mesa:Med",
                    "skill": "revisar-partidas",
                },
            ),
            ("terralia_freecad_modelo", {"proyectoId": PROYECTO_ID}),
            ("terralia_freecad_informe", {"id": MODELO_ID}),
            (
                "terralia_normativa",
                {"consulta": "¿Altura mínima de barandilla?"},
            ),
        ):
            respuesta = mcp.llamar(nombre, argumentos)
            assert not mcp.es_error(respuesta), mcp.texto(respuesta)

        invalida = mcp.llamar(
            "terralia_freecad_informe", {"id": "../../etc/passwd"}
        )
        assert mcp.es_error(invalida)
        assert mcp.texto(invalida).startswith("ERROR: ARGUMENTOS_INVALIDOS")

    peticiones = api_falsa.peticiones_copia()
    assert len(peticiones) == 10
    rutas = {(peticion.metodo, peticion.ruta) for peticion in peticiones}
    assert rutas <= RUTAS_PERMITIDAS
    for peticion in peticiones:
        assert ".." not in peticion.ruta
        assert "%2e" not in peticion.ruta.lower()
        assert "data/" not in peticion.ruta
        assert peticion.ruta.startswith("/api/agentes/")


def test_servidor_no_usa_base_de_datos_ni_ficheros_locales() -> None:
    fuente = (
        BACKEND_DIR / "scripts" / "mcp_servidor.py"
    ).read_text(encoding="utf-8")
    for prohibido in (
        "data/",
        "open(",
        "Path(",
        "sqlite",
        "psycopg",
        "sqlalchemy",
        "from app",
        "import app",
        "socket",
        "HTTPServer",
        "serve_forever",
        "uvicorn",
    ):
        assert prohibido not in fuente, (
            f"el servidor MCP no debe contener {prohibido!r}"
        )


def test_servidor_sale_al_cerrar_stdin(api_falsa: ApiFalsa) -> None:
    mcp = ClienteMcp(api_falsa.base_url, TOKEN_FALSO)
    try:
        assert (
            mcp.initialize()["result"]["serverInfo"]["name"] == "terralia"
        )
    finally:
        mcp.cerrar()
    assert mcp.codigo_salida == 0


def test_contrato_sin_modulo_mcp(client) -> None:
    with engine.begin() as connection:
        modulos = list(
            connection.execute(
                text("SELECT id FROM modulos_contrato ORDER BY orden")
            ).scalars()
        )
    assert "agentes" in modulos
    assert "mcp" not in modulos


# ---------------------------------------------------------------------------
# API real: traza, sin secretos y sin escrituras ajenas
# ---------------------------------------------------------------------------


def test_api_real_traza_sin_secretos_y_sin_escrituras_ajenas(
    client, escenario_agentes, api_real: str
) -> None:
    with engine.begin() as connection:
        antes = {
            "ia_uso": connection.execute(
                text("SELECT count(*) FROM ia_uso")
            ).scalar(),
            "tareas": connection.execute(
                text("SELECT count(*) FROM tareas")
            ).scalar(),
            "expedientes": connection.execute(
                text("SELECT count(*) FROM expedientes")
            ).scalar(),
            "org_bandeja": connection.execute(
                text("SELECT count(*) FROM org_bandeja")
            ).scalar(),
        }

    token = escenario_agentes.panel.token
    with ClienteMcp(api_real, token) as mcp:
        respuesta = mcp.llamar(
            "terralia_ejecutar_skill", {"vista": "Panel", "skill": "parte-dia"}
        )
        assert not mcp.es_error(respuesta), "la skill devolvió isError"

    assert token not in mcp.stdout_completo
    assert token not in mcp.stderr_completo

    esperar(lambda: len(_uso_agentes()) >= 1)
    usos = _uso_agentes()
    assert any(
        fila["metodo"] == "POST"
        and fila["ruta"] == "/api/agentes/skill"
        and fila["estado"] == 200
        for fila in usos
    )
    assert all(
        str(fila["agente_id"]) == str(escenario_agentes.panel.id)
        for fila in usos
    )
    assert all(str(fila["asiento_id"]) == str(ASIENTO_A) for fila in usos)

    ledger = _ledger()
    assert any(
        fila["evento"] == "result"
        and fila["ruta"] == "/api/agentes/skill"
        and fila["modulo"] == "agentes"
        and fila["actor_id"] is None
        for fila in ledger
    )

    volcado_uso = json.dumps(usos, default=str)
    volcado_ledger = json.dumps(ledger, default=str)
    assert token not in volcado_uso
    assert token not in volcado_ledger
    assert "Bearer" not in volcado_uso
    assert "Bearer" not in volcado_ledger

    with engine.begin() as connection:
        despues = {
            "ia_uso": connection.execute(
                text("SELECT count(*) FROM ia_uso")
            ).scalar(),
            "tareas": connection.execute(
                text("SELECT count(*) FROM tareas")
            ).scalar(),
            "expedientes": connection.execute(
                text("SELECT count(*) FROM expedientes")
            ).scalar(),
            "org_bandeja": connection.execute(
                text("SELECT count(*) FROM org_bandeja")
            ).scalar(),
        }
    assert despues == antes
