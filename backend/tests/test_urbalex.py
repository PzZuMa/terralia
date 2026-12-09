"""EX-19 · contrato de UrbaLex, redactor grounded, enlace y geo.

El sidecar real no existe en este host: todas las rutas se prueban contra el
servidor HTTP falso de ``urbalex_soporte.py``. Se fija:

* allowlist de rutas y validaciones locales (BOE, artículo, consulta 3–1200,
  límite 1–10);
* transporte sin redirecciones, timeouts por ruta y concurrencia 2 con cola
  20 (503 ``URBALEX_SATURADO``);
* extracón saneada: el cliente nunca recibe campos internos del sidecar;
* abstención explícita y redacción grounded: sin citas válidas no se muestra
  texto; sin LLM se devuelven solo las fuentes con aviso;
* certificados (HTML con CSP de sandbox y reescritura de enlaces), enlace
  autenticado y proxy Terral de ``/api/geo/consulta``.
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from urbalex_soporte import (
    ARTICULO,
    CERTIFICADO_ID,
    ETIQUETA_CIERRE,
    EVIDENCIA_ID,
    EVIDENCIA_TEXTO,
    NORMA,
    NORMA_DEROGADA,
    SECRETO_TERRAL,
    SECRETO_URL,
    auth,
    configurar_redactor,
)

from app.core.errores import ErrorApi


def _get(client, token, ruta, estado=200):
    respuesta = client.get(ruta, headers=auth(token))
    assert respuesta.status_code == estado, respuesta.text
    return respuesta


def _post(client, token, ruta, cuerpo=None, estado=200, **extra):
    respuesta = client.post(ruta, json=cuerpo, headers=auth(token), **extra)
    assert respuesta.status_code == estado, respuesta.text
    return respuesta


def _consulta(client, token, q="¿Qué actuaciones se permiten en suelo rústico?", **extra):
    return _post(client, token, "/api/urbalex/consulta", {"q": q, **extra})


def _respuesta(client, token, **cuerpo):
    return _post(client, token, "/api/urbalex/respuesta", cuerpo)


# ---------------------------------------------------------------------------
# Configuración y rutas de lectura
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("metodo", "ruta", "cuerpo"),
    [
        ("get", "/api/urbalex/health", None),
        ("get", "/api/urbalex/sentinel/status", None),
        ("get", "/api/urbalex/official/norms", None),
        ("get", "/api/urbalex/chat_decide?q=altura&limit=5", None),
        ("post", "/api/urbalex/official/certificates", {"norm_id": NORMA}),
        ("post", "/api/urbalex/consulta", {"q": "¿Qué actuaciones se permiten?"}),
    ],
)
def test_sin_sidecar_todo_responde_503(
    client, escenario_urbalex, sin_urbalex, metodo, ruta, cuerpo
):
    respuesta = client.request(
        metodo,
        ruta,
        json=cuerpo,
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 503, respuesta.text
    assert respuesta.json()["error"] == "URBALEX_NO_CONFIGURADO"


def test_health_saneado(client, escenario_urbalex, urbalex_configurado):
    datos = _get(client, escenario_urbalex.tokens["gestor"], "/api/urbalex/health").json()
    assert datos["ok"] is True
    assert datos["estado"] == "disponible"
    assert datos["version"] == "1.4.2"
    assert datos["release"] == "2026.10"
    assert "internal" not in datos
    assert "10.0.0.5" not in json.dumps(datos)


def test_sentinel_expone_generacion_saneada(client, escenario_urbalex, urbalex_configurado):
    datos = _get(client, escenario_urbalex.tokens["gestor"], "/api/urbalex/sentinel/status").json()
    assert datos["ok"] is True
    assert datos["generation"] == "g1"
    assert datos["status"] == "ready"
    assert datos["active_nodes"] == 42
    assert "internal" not in json.dumps(datos)


def test_norms_saneado(client, escenario_urbalex, urbalex_configurado):
    datos = _get(client, escenario_urbalex.tokens["gestor"], "/api/urbalex/official/norms").json()
    assert [norma["id"] for norma in datos["norms"]] == [NORMA, NORMA_DEROGADA]
    assert "internal" not in json.dumps(datos)


def test_chat_decide_valida_y_sanea(client, escenario_urbalex, urbalex_configurado):
    datos = _get(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/urbalex/chat_decide?q=altura%20m%C3%A1xima&limit=4",
    ).json()
    assert datos["ok"] is True
    assert datos["status"] == "ok"
    assert datos["primary_evidence"][0]["evidence_id"] == EVIDENCIA_ID
    assert datos["primary_evidence"][0]["excerpt"] == EVIDENCIA_TEXTO
    assert "internal" not in json.dumps(datos)
    peticion = urbalex_configurado.servidor.ultima
    assert peticion.ruta.startswith("/chat_decide?")
    assert "q=altura+m%C3%A1xima" in peticion.ruta or "q=altura%20m%C3%A1xima" in peticion.ruta
    assert peticion.ruta.endswith("limit=4")


@pytest.mark.parametrize(
    ("q", "limit", "codigo"),
    [
        ("ab", "5", "CONSULTA_INVALIDA"),
        ("x" * 1201, "5", "CONSULTA_INVALIDA"),
        ("consulta válida", "0", "LIMIT_INVALIDO"),
        ("consulta válida", "11", "LIMIT_INVALIDO"),
        ("consulta válida", "abc", "LIMIT_INVALIDO"),
    ],
)
def test_chat_decide_validaciones_sin_llamar_al_sidecar(
    client, escenario_urbalex, urbalex_configurado, q, limit, codigo
):
    respuesta = client.get(
        "/api/urbalex/chat_decide",
        params={"q": q, "limit": limit},
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 400, respuesta.text
    assert respuesta.json()["error"] == codigo
    assert urbalex_configurado.servidor.peticiones == []


def test_verify_vigente_y_derogada(client, escenario_urbalex, urbalex_configurado):
    vigente = _get(
        client,
        escenario_urbalex.tokens["gestor"],
        f"/api/urbalex/official/verify/{NORMA}?article={ARTICULO}",
    ).json()
    assert vigente["ok"] is True
    assert vigente["verification"] == "official_norm"
    assert vigente["derogada"] is False
    assert ARTICULO in vigente["article_text"]
    assert "internal" not in json.dumps(vigente)

    urbalex_configurado.servidor.derogada = True
    derogada = _get(
        client,
        escenario_urbalex.tokens["gestor"],
        f"/api/urbalex/official/verify/{NORMA_DEROGADA}",
    ).json()
    assert derogada["verification"] == "official_norm_derogated"
    assert derogada["derogada"] is True
    assert "DEROGADA" in " ".join(derogada.get("warnings") or [])


@pytest.mark.parametrize(
    ("norma", "article", "codigo"),
    [
        ("BOJA-2021-1", None, "NORMA_INVALIDA"),
        ("BOE-A-21-1", None, "NORMA_INVALIDA"),
        (NORMA, "artículo con espacios", "ARTICULO_INVALIDO"),
        (NORMA, "x" * 25, "ARTICULO_INVALIDO"),
    ],
)
def test_verify_validaciones(
    client, escenario_urbalex, urbalex_configurado, norma, article, codigo
):
    ruta = f"/api/urbalex/official/verify/{norma}"
    if article is not None:
        ruta += f"?article={article}"
    respuesta = client.get(ruta, headers=auth(escenario_urbalex.tokens["gestor"]))
    assert respuesta.status_code == 400, respuesta.text
    assert respuesta.json()["error"] == codigo
    assert urbalex_configurado.servidor.peticiones == []


def test_certificado_se_emite_y_se_sanea(client, escenario_urbalex, urbalex_configurado):
    datos = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/urbalex/official/certificates",
        {"norm_id": NORMA, "article": ARTICULO},
    ).json()
    assert datos["ok"] is True
    assert datos["certificate_id"] == CERTIFICADO_ID
    assert "internal" not in json.dumps(datos)
    peticion = urbalex_configurado.servidor.ultima
    assert peticion.metodo == "POST"
    assert peticion.ruta == "/official/certificates"
    assert peticion.json == {"norm_id": NORMA, "article": ARTICULO}


def test_certificado_validaciones(client, escenario_urbalex, urbalex_configurado):
    invalida = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/urbalex/official/certificates",
        {"norm_id": "BOJA-1"},
        estado=400,
    )
    assert invalida.json()["error"] == "NORMA_INVALIDA"
    extra = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/urbalex/official/certificates",
        {"norm_id": NORMA, "interno": "x"},
        estado=422,
    )
    assert extra.json()["error"] == "URBALEX_INVALIDO"
    assert urbalex_configurado.servidor.peticiones == []


def test_certificado_html_reescribe_enlaces_y_aplica_csp(
    client, escenario_urbalex, urbalex_configurado
):
    respuesta = _get(
        client,
        escenario_urbalex.tokens["gestor"],
        f"/api/urbalex/certificates/{CERTIFICADO_ID}.html",
    )
    assert respuesta.headers["content-type"].startswith("text/html")
    csp = respuesta.headers.get("content-security-policy", "")
    assert "sandbox" in csp
    assert "default-src 'none'" in csp
    assert "/official/certificates/" not in respuesta.text
    assert f"/api/urbalex/certificates/{CERTIFICADO_ID}.json" in respuesta.text


def test_certificado_json_saneado(client, escenario_urbalex, urbalex_configurado):
    datos = _get(
        client,
        escenario_urbalex.tokens["gestor"],
        f"/api/urbalex/certificates/{CERTIFICADO_ID}.json",
    ).json()
    assert datos["certificate_id"] == CERTIFICADO_ID
    assert "internal" not in json.dumps(datos)


@pytest.mark.parametrize(
    "identificador",
    ["abc", "A" * 32, "0" * 15, "0" * 129, "0" * 32 + ".pdf"],
)
def test_certificado_id_fuera_de_allowlist_404(
    client, escenario_urbalex, urbalex_configurado, identificador
):
    respuesta = client.get(
        f"/api/urbalex/certificates/{identificador}.html",
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 404, respuesta.text
    assert respuesta.json()["error"] == "RUTA_URBALEX_INVALIDA"
    assert urbalex_configurado.servidor.peticiones == []


# ---------------------------------------------------------------------------
# Redactor grounded
# ---------------------------------------------------------------------------


def test_respuesta_cita_solo_evidencias_entregadas(
    client, escenario_urbalex, urbalex_configurado, llm_configurado
):
    configurar_redactor(llm_configurado.servidor)
    datos = _respuesta(
        client,
        escenario_urbalex.tokens["gestor"],
        q="¿Qué actuaciones se permiten en suelo rústico?",
        evidencias=[
            {
                "evidence_id": EVIDENCIA_ID,
                "title": "Ley 7/2021",
                "locator": "art. 72",
                "excerpt": EVIDENCIA_TEXTO,
                "source_url": "https://www.boe.es/buscar/act.php?id=BOE-A-2021-20916",
            }
        ],
    ).json()
    assert datos["ok"] is True
    assert datos["citacion_valida"] is True
    assert datos["respuesta"].endswith(ETIQUETA_CIERRE)
    assert datos["citas"] == [EVIDENCIA_ID]
    assert datos["urls"][EVIDENCIA_ID].startswith("https://www.boe.es/")
    assert list(datos["urls"]) == [EVIDENCIA_ID]


def test_respuesta_sin_citas_no_muestra_texto(
    client, escenario_urbalex, urbalex_configurado, llm_configurado
):
    configurar_redactor(
        llm_configurado.servidor, texto="Una respuesta sin citas que no se muestra."
    )
    datos = _respuesta(
        client,
        escenario_urbalex.tokens["gestor"],
        q="¿Qué actuaciones se permiten?",
        evidencias=[{"id": EVIDENCIA_ID, "extracto": EVIDENCIA_TEXTO}],
    ).json()
    assert datos["ok"] is True
    assert datos["citacion_valida"] is False
    assert datos["respuesta"] is None
    assert "detalle" in datos


def test_respuesta_sin_llm_501(client, escenario_urbalex, urbalex_configurado, sin_llm):
    respuesta = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/urbalex/respuesta",
        {
            "q": "¿Qué actuaciones se permiten?",
            "evidencias": [{"id": EVIDENCIA_ID, "extracto": EVIDENCIA_TEXTO}],
        },
        estado=503,
    )
    assert respuesta.json()["error"] == "RESPUESTA_NO_CONFIGURADA"


@pytest.mark.parametrize(
    ("cuerpo", "codigo"),
    [
        ({"q": "ab", "evidencias": [{"id": "e1", "extracto": "x"}]}, "CONSULTA_INVALIDA"),
        ({"q": "¿Qué actuaciones se permiten?", "evidencias": []}, "SIN_EVIDENCIAS"),
        (
            {"q": "¿Qué actuaciones se permiten?", "evidencias": [{"id": "", "extracto": "x"}]},
            "EVIDENCIAS_INVALIDAS",
        ),
        (
            {"q": "¿Qué actuaciones se permiten?", "evidencias": [{"id": "e1", "extracto": ""}]},
            "EVIDENCIAS_INVALIDAS",
        ),
    ],
)
def test_respuesta_validaciones(
    client, escenario_urbalex, urbalex_configurado, llm_configurado, cuerpo, codigo
):
    respuesta = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/urbalex/respuesta",
        cuerpo,
        estado=400,
    )
    assert respuesta.json()["error"] == codigo


def test_respuesta_cierra_con_revision_aunque_el_modelo_lo_omita(
    client, escenario_urbalex, urbalex_configurado, llm_configurado
):
    configurar_redactor(
        llm_configurado.servidor,
        texto=f"La norma exige X [{EVIDENCIA_ID}].",
    )
    datos = _respuesta(
        client,
        escenario_urbalex.tokens["gestor"],
        q="¿Qué actuaciones se permiten?",
        evidencias=[{"id": EVIDENCIA_ID, "extracto": EVIDENCIA_TEXTO}],
    ).json()
    assert datos["citacion_valida"] is True
    assert datos["respuesta"].endswith(ETIQUETA_CIERRE)


def test_respuesta_limita_a_diez_evidencias(
    client, escenario_urbalex, urbalex_configurado, llm_configurado
):
    configurar_redactor(llm_configurado.servidor)
    evidencias = [{"id": f"E{i:02d}", "extracto": f"Extracto {i}"} for i in range(15)]
    datos = _respuesta(
        client,
        escenario_urbalex.tokens["gestor"],
        q="¿Qué actuaciones se permiten?",
        evidencias=evidencias,
    ).json()
    assert datos["ok"] is True
    # El modelo cita E00 (la primera) y el resto no viaja.
    peticion = llm_configurado.servidor.peticiones[-1]
    unidades = peticion.json["messages"][1]["content"]
    assert "[E09]" in unidades
    assert "[E10]" not in unidades


# ---------------------------------------------------------------------------
# Consulta conversacional (normaliza → recupera → redacta)
# ---------------------------------------------------------------------------


def test_consulta_con_llm_normaliza_recupera_y_redacta(
    client, escenario_urbalex, urbalex_configurado, llm_configurado
):
    configurar_redactor(llm_configurado.servidor)
    datos = _consulta(client, escenario_urbalex.tokens["gestor"]).json()
    assert datos["ok"] is True
    assert datos["pregunta_original"] == "¿Qué actuaciones se permiten en suelo rústico?"
    assert datos["pregunta_usada"] == "¿Qué actuaciones se permiten en suelo rústico?"
    assert datos["normalizada"] is False
    assert datos["abstencion"] is False
    assert datos["resultado"]["primary_evidence"][0]["evidence_id"] == EVIDENCIA_ID
    assert datos["respuesta"]["citacion_valida"] is True
    assert datos["respuesta"]["texto"].endswith(ETIQUETA_CIERRE)
    assert datos["respuesta"]["citas"] == [EVIDENCIA_ID]
    # Dos llamadas reales al LLM: normalización y redacción.
    assert len(llm_configurado.servidor.peticiones) == 2


def test_consulta_sin_llm_devuelve_fuentes_y_aviso(
    client, escenario_urbalex, urbalex_configurado, sin_llm
):
    datos = _consulta(client, escenario_urbalex.tokens["gestor"]).json()
    assert datos["ok"] is True
    assert datos["abstencion"] is False
    assert datos["resultado"]["primary_evidence"]
    assert datos["respuesta"] is None
    assert "redactor" in datos["aviso"].lower()


def test_consulta_abstencion_es_explicita(
    client, escenario_urbalex, urbalex_configurado, llm_configurado
):
    urbalex_configurado.servidor.abstener = True
    datos = _consulta(client, escenario_urbalex.tokens["gestor"]).json()
    assert datos["abstencion"] is True
    assert datos["resultado"]["primary_evidence"] == []
    assert datos["respuesta"] is None
    # La abstención viene del sidecar; el LLM solo se usó para normalizar.
    assert len(llm_configurado.servidor.peticiones) == 1


def test_consulta_sin_normalizador_sigue_buscando(
    client, escenario_urbalex, urbalex_configurado, llm_configurado
):
    llm_configurado.servidor.estado = 500
    datos = _consulta(client, escenario_urbalex.tokens["gestor"]).json()
    assert datos["ok"] is True
    assert datos["normalizada"] is False
    assert datos["respuesta"] is None
    assert datos["resultado"]["primary_evidence"]


@pytest.mark.parametrize(
    ("q", "limit", "codigo"),
    [
        ("ab", 5, "CONSULTA_INVALIDA"),
        ("x" * 1201, 5, "CONSULTA_INVALIDA"),
        ("consulta válida", 0, "LIMIT_INVALIDO"),
        ("consulta válida", 11, "LIMIT_INVALIDO"),
    ],
)
def test_consulta_validaciones(client, escenario_urbalex, urbalex_configurado, q, limit, codigo):
    respuesta = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/urbalex/consulta",
        {"q": q, "limit": limit},
        estado=400,
    )
    assert respuesta.json()["error"] == codigo
    assert urbalex_configurado.servidor.peticiones == []


def test_consulta_error_del_sidecar_502(client, escenario_urbalex, urbalex_configurado):
    urbalex_configurado.servidor.estado = 500
    respuesta = client.post(
        "/api/urbalex/consulta",
        json={"q": "¿Qué actuaciones se permiten?"},
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 502
    assert respuesta.json()["error"] == "URBALEX_ERROR"


def test_consulta_json_ilegible_502(client, escenario_urbalex, urbalex_configurado):
    urbalex_configurado.servidor.json_ilegible = True
    respuesta = client.post(
        "/api/urbalex/consulta",
        json={"q": "¿Qué actuaciones se permiten?"},
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 502
    assert respuesta.json()["error"] == "URBALEX_ERROR"


def test_consulta_timeout_504(client, escenario_urbalex, urbalex_configurado, monkeypatch, sin_llm):
    from app.services.urbalex import cliente

    monkeypatch.setattr(cliente, "TIMEOUT_CONSULTA", 0.2)
    urbalex_configurado.servidor.demora = 0.6
    inicio = time.monotonic()
    respuesta = client.post(
        "/api/urbalex/consulta",
        json={"q": "¿Qué actuaciones se permiten?"},
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 504, respuesta.text
    assert respuesta.json()["error"] == "URBALEX_TIMEOUT"
    assert time.monotonic() - inicio < 5


def test_consulta_cuerpo_demasiado_grande_413(client, escenario_urbalex, urbalex_configurado):
    respuesta = client.post(
        "/api/urbalex/consulta",
        content=json.dumps({"q": "x" * (70 * 1024)}).encode(),
        headers={
            **auth(escenario_urbalex.tokens["gestor"]),
            "Content-Type": "application/json",
        },
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "URBALEX_DEMASIADO_GRANDE"


# ---------------------------------------------------------------------------
# Concurrencia y cola
# ---------------------------------------------------------------------------


def test_control_de_concurrencia_dos_activos_y_cola_veinte():
    from app.services.urbalex import cliente

    async def prueba() -> None:
        control = cliente.ControlConcurrencia(maximo=2, cola=2)
        await control.adquirir()
        await control.adquirir()
        esperando = [asyncio.create_task(control.adquirir()) for _ in range(2)]
        await asyncio.sleep(0)
        with pytest.raises(ErrorApi) as error:
            await control.adquirir()
        assert error.value.status_code == 503
        assert error.value.codigo == "URBALEX_SATURADO"
        control.liberar()
        control.liberar()
        await asyncio.gather(*esperando)
        control.liberar()
        control.liberar()

    asyncio.run(prueba())


def test_siguiente_en_cola_entra_al_liberarse_un_slot():
    from app.services.urbalex import cliente

    async def prueba() -> None:
        control = cliente.ControlConcurrencia(maximo=1, cola=1)
        await control.adquirir()
        tarea = asyncio.create_task(control.adquirir())
        await asyncio.sleep(0)
        control.liberar()
        await asyncio.wait_for(tarea, timeout=1)
        control.liberar()

    asyncio.run(prueba())


# ---------------------------------------------------------------------------
# Enlace y geo
# ---------------------------------------------------------------------------


def test_enlace_solo_con_sesion(client, escenario_urbalex, urbalex_configurado):
    assert client.get("/api/enlaces/urbalex").status_code == 401
    datos = _get(client, escenario_urbalex.tokens["gestor"], "/api/enlaces/urbalex").json()
    assert datos == {"ok": True, "url": SECRETO_URL}


def test_enlace_sin_configurar_501(client, escenario_urbalex, urbalex_configurado, monkeypatch):
    monkeypatch.delenv("OBRA_URBALEX_COMPLETO_URL", raising=False)
    respuesta = client.get("/api/enlaces/urbalex", headers=auth(escenario_urbalex.tokens["gestor"]))
    assert respuesta.status_code == 501
    assert respuesta.json()["error"] == "ENLACE_NO_CONFIGURADO"


def test_geo_consulta_usa_terral(client, escenario_urbalex, terral_configurado):
    datos = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/geo/consulta",
        {"x": 395000.5, "y": 4060000.25},
    ).json()
    assert datos["ok"] is True
    assert datos["datos"]["municipio"] == "Vélez-Málaga"
    peticion = terral_configurado.servidor.ultima
    assert peticion.metodo == "POST"
    assert peticion.ruta == "/api/geo/consulta"
    assert peticion.cabeceras["authorization"] == f"Bearer {SECRETO_TERRAL}"
    assert peticion.json == {"x": 395000.5, "y": 4060000.25}


def test_geo_sin_configurar_503(client, escenario_urbalex, sin_urbalex):
    respuesta = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/geo/consulta",
        {"x": 1, "y": 2},
        estado=503,
    )
    assert respuesta.json()["error"] == "GEO_NO_CONFIGURADO"


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"x": "no", "y": 2},
        {"x": 1},
        {"x": True, "y": 2},
        {"x": 1, "y": None},
    ],
)
def test_geo_coordenadas_invalidas_400(client, escenario_urbalex, terral_configurado, cuerpo):
    respuesta = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/geo/consulta",
        cuerpo,
        estado=400,
    )
    assert respuesta.json()["error"] == "COORDENADAS_INVALIDAS"
    assert terral_configurado.servidor.peticiones == []


def test_geo_cuerpo_cerrado_422(client, escenario_urbalex, terral_configurado):
    respuesta = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/geo/consulta",
        {"x": 1, "y": 2, "libre": "x"},
        estado=422,
    )
    assert respuesta.json()["error"] == "GEO_INVALIDO"


def test_geo_error_y_timeout(client, escenario_urbalex, terral_configurado, monkeypatch):
    terral_configurado.servidor.estado = 500
    respuesta = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/geo/consulta",
        {"x": 1, "y": 2},
        estado=502,
    )
    assert respuesta.json()["error"] == "GEO_NO_DISPONIBLE"

    from app.services import geo

    monkeypatch.setattr(geo, "TIMEOUT_GEO", 0.2)
    terral_configurado.servidor.estado = 200
    terral_configurado.servidor.demora = 0.6
    respuesta = _post(
        client,
        escenario_urbalex.tokens["gestor"],
        "/api/geo/consulta",
        {"x": 1, "y": 2},
        estado=504,
    )
    assert respuesta.json()["error"] == "GEO_TIMEOUT"
