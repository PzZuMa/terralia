"""EX-19 · seguridad, RLS, auditoría, límites y secretos de UrbaLex.

Fija la matriz de permisos (cualquier rol del asiento consulta y gestiona sus
evidencias; plataforma sin asiento 403), el aislamiento RLS entre asientos, la
ignorancia de ``?asiento=``, los cuerpos cerrados, la allowlist del sidecar
(sin SSRF), la auditoría de mutaciones con módulo ``urbaLex`` y solo
``duracion_ms``, el gate humano del DELETE y la ausencia de claves/URLs
internas en respuestas, cabeceras, logs, ledger y evidencias.
"""

from __future__ import annotations

import json
import logging

import pytest
from sqlalchemy import text
from urbalex_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    CERTIFICADO_ID,
    EVIDENCIA_ID,
    EVIDENCIA_TEXTO,
    NORMA,
    ROLES_ASIENTO,
    SECRETO_PAPERLESS,
    SECRETO_TERRAL,
    SECRETO_URL,
    auth,
)

from app.core.audit_middleware import RUTAS_CONSULTA_POST
from app.database.base import engine


def _ledger() -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT seq, evento, metodo, ruta, estado, asiento_id, "
                    "actor_id, modulo, payload FROM auditoria_eventos ORDER BY seq"
                )
            ).mappings()
        ]


def _evidencias_db() -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text("SELECT * FROM evidencias ORDER BY creado_en, id")
            ).mappings()
        ]


def _crear(client, token, **cuerpo):
    return client.post("/api/evidencias", json=cuerpo, headers=auth(token))


def _crear_ok(client, token, **cuerpo):
    respuesta = _crear(client, token, **cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["evidencia"]


# ---------------------------------------------------------------------------
# Sesión y plataforma
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("metodo", "ruta", "cuerpo"),
    [
        ("GET", "/api/urbalex/health", None),
        ("GET", "/api/urbalex/sentinel/status", None),
        ("GET", "/api/urbalex/official/norms", None),
        ("GET", "/api/urbalex/chat_decide?q=altura&limit=5", None),
        ("POST", "/api/urbalex/official/certificates", {"norm_id": NORMA}),
        ("POST", "/api/urbalex/consulta", {"q": "¿Qué actuaciones se permiten?"}),
        ("GET", "/api/evidencias", None),
        ("POST", "/api/evidencias", {"tipo": "consulta"}),
        ("PUT", "/api/evidencias/e-1", {"dossier": True}),
        ("GET", "/api/enlaces/urbalex", None),
        ("POST", "/api/geo/consulta", {"x": 1, "y": 2}),
    ],
)
def test_sin_sesion_401(client, metodo, ruta, cuerpo):
    respuesta = client.request(metodo, ruta, json=cuerpo)
    assert respuesta.status_code == 401, respuesta.text


def test_delete_sin_sesion_con_confirmacion_401(client):
    # Sin X-Confirmar el gate global responde 428 antes de la ruta (EX-03);
    # con la cabecera, la falta de sesión se resuelve como 401.
    respuesta = client.delete("/api/evidencias/e-1", headers={"X-Confirmar": "SI"})
    assert respuesta.status_code == 401, respuesta.text


def test_plataforma_sin_asiento_403(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.plataforma_token
    rutas = [
        ("GET", "/api/urbalex/health", None),
        ("GET", "/api/evidencias", None),
        ("POST", "/api/evidencias", {"tipo": "consulta"}),
        ("GET", "/api/enlaces/urbalex", None),
        ("POST", "/api/geo/consulta", {"x": 1, "y": 2}),
    ]
    for metodo, ruta, cuerpo in rutas:
        respuesta = client.request(metodo, ruta, json=cuerpo, headers=auth(token))
        assert respuesta.status_code == 403, (metodo, ruta, respuesta.text)


@pytest.mark.parametrize("rol", ROLES_ASIENTO)
def test_los_seis_roles_consultan_y_gestionan_evidencias(
    client, escenario_urbalex, urbalex_configurado, rol
):
    token = escenario_urbalex.tokens[rol]
    assert client.get("/api/urbalex/health", headers=auth(token)).status_code == 200
    assert client.get("/api/evidencias", headers=auth(token)).status_code == 200
    evidencia = _crear_ok(
        client,
        token,
        tipo="consulta",
        expedienteId=escenario_urbalex.expediente_id,
        resumen=f"Evidencia {rol}",
    )
    actualizada = client.put(
        f"/api/evidencias/{evidencia['id']}",
        json={"dossier": True},
        headers=auth(token),
    )
    assert actualizada.status_code == 200, actualizada.text
    borrada = client.delete(
        f"/api/evidencias/{evidencia['id']}",
        headers={**auth(token), "X-Confirmar": "SI"},
    )
    assert borrada.status_code == 200, borrada.text


# ---------------------------------------------------------------------------
# RLS y ?asiento=
# ---------------------------------------------------------------------------


def test_rls_entre_asientos(client, escenario_urbalex, urbalex_configurado):
    evidencia = _crear_ok(client, escenario_urbalex.tokens["gestor"], tipo="consulta", resumen="A")
    b = escenario_urbalex.b_gestor_token
    assert client.get("/api/evidencias", headers=auth(b)).json()["evidencias"] == []
    assert (
        client.put(
            f"/api/evidencias/{evidencia['id']}",
            json={"dossier": True},
            headers=auth(b),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/evidencias/{evidencia['id']}",
            headers={**auth(b), "X-Confirmar": "SI"},
        ).status_code
        == 404
    )
    assert (
        _crear(
            client,
            b,
            tipo="consulta",
            expedienteId=escenario_urbalex.expediente_id,
        ).status_code
        == 404
    )


def test_parametro_asiento_se_ignora(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(client, token, tipo="consulta", resumen="A")
    datos = client.get(
        f"/api/evidencias?asiento={ASIENTO_B}",
        headers=auth(token),
    ).json()
    assert [item["id"] for item in datos["evidencias"]] == [evidencia["id"]]
    with engine.connect() as connection:
        asiento = connection.execute(
            text("SELECT asiento_id FROM evidencias WHERE id = CAST(:id AS uuid)"),
            {"id": evidencia["id"]},
        ).scalar()
    assert str(asiento) == str(ASIENTO_A)


def test_rls_a_nivel_sql(client, escenario_urbalex, urbalex_configurado):
    _crear_ok(client, escenario_urbalex.tokens["gestor"], tipo="consulta", resumen="A")
    with engine.begin() as connection:
        connection.exec_driver_sql("SET LOCAL ROLE terralia_app")
        connection.execute(
            text("SELECT set_config('app.asiento', :asiento, true)"),
            {"asiento": str(ASIENTO_B)},
        )
        visibles = connection.execute(text("SELECT id FROM evidencias")).all()
    assert visibles == []


# ---------------------------------------------------------------------------
# Cuerpos cerrados y límites
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ruta", "cuerpo", "codigo"),
    [
        (
            "/api/urbalex/consulta",
            {"q": "¿Qué actuaciones se permiten?", "asiento": "UL-B"},
            "URBALEX_INVALIDO",
        ),
        (
            "/api/urbalex/respuesta",
            {
                "q": "¿Qué actuaciones se permiten?",
                "evidencias": [{"id": "e1", "extracto": "x"}],
                "contexto": "libre",
            },
            "URBALEX_INVALIDO",
        ),
        (
            "/api/urbalex/official/certificates",
            {"norm_id": NORMA, "clave": "x"},
            "URBALEX_INVALIDO",
        ),
        (
            "/api/evidencias",
            {"tipo": "consulta", "contexto": "libre"},
            "EVIDENCIA_INVALIDA",
        ),
        (
            "/api/geo/consulta",
            {"x": 1, "y": 2, "html": "<b>x</b>"},
            "GEO_INVALIDO",
        ),
    ],
)
def test_cuerpos_cerrados(client, escenario_urbalex, urbalex_configurado, ruta, cuerpo, codigo):
    respuesta = client.post(ruta, json=cuerpo, headers=auth(escenario_urbalex.tokens["gestor"]))
    assert respuesta.status_code == 422, respuesta.text
    assert respuesta.json()["error"] == codigo


def test_limite_de_cuerpo_de_evidencias_413(client, escenario_urbalex, urbalex_configurado):
    respuesta = client.post(
        "/api/evidencias",
        content=json.dumps({"tipo": "consulta", "resumen": "x" * (300 * 1024)}).encode(),
        headers={
            **auth(escenario_urbalex.tokens["gestor"]),
            "Content-Type": "application/json",
        },
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "EVIDENCIA_DEMASIADO_GRANDE"


def test_geo_cuerpo_demasiado_grande_413(client, escenario_urbalex, terral_configurado):
    respuesta = client.post(
        "/api/geo/consulta",
        content=json.dumps({"x": 1, "y": 2, "capa": "x" * 20_000}).encode(),
        headers={
            **auth(escenario_urbalex.tokens["gestor"]),
            "Content-Type": "application/json",
        },
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "GEO_DEMASIADO_GRANDE"


def test_extractos_y_afectaciones_acotados(client, escenario_urbalex, urbalex_configurado):
    evidencia = _crear_ok(
        client,
        escenario_urbalex.tokens["gestor"],
        tipo="consulta",
        payload={
            "fuentes": [{"id": f"E{i}", "extracto": "x" * 9000} for i in range(20)],
            "afectaciones": ["y" * 900 for _ in range(20)],
            "avisos": ["z" * 900 for _ in range(20)],
        },
    )
    payload = evidencia["payload"]
    assert len(payload["fuentes"]) == 10
    assert all(len(fuente["extracto"]) <= 3500 for fuente in payload["fuentes"])
    assert len(payload["afectaciones"]) == 10
    assert all(len(aviso) <= 300 for aviso in payload["avisos"])


# ---------------------------------------------------------------------------
# Allowlist, SSRF y secretos
# ---------------------------------------------------------------------------


def test_rutas_fuera_de_allowlist_no_llaman_al_sidecar(
    client, escenario_urbalex, urbalex_configurado
):
    token = escenario_urbalex.tokens["gestor"]
    for ruta in (
        "/api/urbalex/admin",
        "/api/urbalex/official/desconocido",
        "/api/urbalex/official/verify/BOE-A-2021-20916/extra",
        "/api/urbalex/certificates/0123456789abcdef0123456789abcdef.pdf",
    ):
        respuesta = client.get(ruta, headers=auth(token))
        assert respuesta.status_code == 404, (ruta, respuesta.text)
        assert respuesta.json()["error"] == "RUTA_URBALEX_INVALIDA"
    assert urbalex_configurado.servidor.peticiones == []


@pytest.mark.parametrize(
    "base",
    [
        "file:///etc/passwd",
        "http://usuario:clave@127.0.0.1:1",
        "ftp://127.0.0.1:1",
        "",
    ],
)
def test_base_url_insegura_deja_el_modulo_sin_configurar(
    client, escenario_urbalex, monkeypatch, base
):
    monkeypatch.setenv("URBALEX_BASE_URL", base)
    respuesta = client.get("/api/urbalex/health", headers=auth(escenario_urbalex.tokens["gestor"]))
    assert respuesta.status_code == 503
    assert respuesta.json()["error"] == "URBALEX_NO_CONFIGURADO"


def test_enlace_inseguro_no_se_entrega(client, escenario_urbalex, monkeypatch):
    monkeypatch.setenv("OBRA_URBALEX_COMPLETO_URL", "javascript:alert(1)")
    respuesta = client.get("/api/enlaces/urbalex", headers=auth(escenario_urbalex.tokens["gestor"]))
    assert respuesta.status_code == 501
    assert respuesta.json()["error"] == "ENLACE_NO_CONFIGURADO"


def test_secretos_fuera_de_respuestas_cabeceras_logs_y_ledger(
    client, escenario_urbalex, urbalex_configurado, caplog
):
    caplog.set_level(logging.DEBUG)
    token = escenario_urbalex.tokens["gestor"]
    respuestas = [
        client.get("/api/urbalex/health", headers=auth(token)),
        client.get("/api/urbalex/sentinel/status", headers=auth(token)),
        client.get("/api/urbalex/official/norms", headers=auth(token)),
        client.get("/api/urbalex/chat_decide?q=altura&limit=5", headers=auth(token)),
        client.post(
            "/api/urbalex/official/certificates",
            json={"norm_id": NORMA},
            headers=auth(token),
        ),
        client.get("/api/enlaces/urbalex", headers=auth(token)),
        _crear(
            client,
            token,
            tipo="consulta",
            payload={
                "pregunta_original": "¿Pregunta?",
                "fuentes": [
                    {
                        "id": EVIDENCIA_ID,
                        "extracto": EVIDENCIA_TEXTO,
                        "url": "http://interno.example/SECRETO-INTERNO",
                    }
                ],
            },
        ),
    ]
    for respuesta in respuestas:
        serializado = json.dumps(dict(respuesta.headers)) + respuesta.text
        for secreto in (
            "SECRETO-INTERNO",
            "SECRETO-TUNEL",
            "SECRETO-TERRAL",
            SECRETO_PAPERLESS,
            "10.0.0.5",
        ):
            assert secreto not in serializado
    # La URL del enlace sí se entrega con sesión, pero solo en su ruta.
    enlace = client.get("/api/enlaces/urbalex", headers=auth(token)).json()
    assert enlace["url"] == SECRETO_URL

    assert "SECRETO-INTERNO" not in caplog.text
    assert "10.0.0.5" not in caplog.text
    assert SECRETO_TERRAL not in caplog.text

    ledger = json.dumps(_ledger(), ensure_ascii=False, default=str)
    assert "SECRETO" not in ledger
    assert "10.0.0.5" not in ledger
    assert "¿Pregunta?" not in ledger
    assert "interno.example" not in ledger

    base_datos = json.dumps(_evidencias_db(), ensure_ascii=False, default=str)
    assert "SECRETO" not in base_datos
    assert "interno.example" not in base_datos


# ---------------------------------------------------------------------------
# Auditoría y gate
# ---------------------------------------------------------------------------


def test_post_put_delete_auditados_y_get_no(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(client, token, tipo="consulta")

    post = [fila for fila in _ledger() if fila["ruta"] == "/api/evidencias"]
    assert [fila["evento"] for fila in post] == ["intent", "result"]
    assert {fila["modulo"] for fila in post} == {"urbaLex"}
    assert post[0]["asiento_id"] == ASIENTO_A
    assert set(post[0]["payload"]) == set()
    assert set(post[1]["payload"]) == {"duracion_ms"}

    client.put(
        f"/api/evidencias/{evidencia['id']}",
        json={"dossier": True},
        headers=auth(token),
    )
    puts = [
        fila
        for fila in _ledger()
        if fila["ruta"] == f"/api/evidencias/{evidencia['id']}" and fila["metodo"] == "PUT"
    ]
    assert [fila["evento"] for fila in puts] == ["intent", "result"]
    assert {fila["modulo"] for fila in puts} == {"urbaLex"}
    assert set(puts[1]["payload"]) == {"duracion_ms"}

    antes = len(_ledger())
    assert client.get("/api/evidencias", headers=auth(token)).status_code == 200
    assert client.get("/api/urbalex/health", headers=auth(token)).status_code == 200
    assert len(_ledger()) == antes

    client.delete(
        f"/api/evidencias/{evidencia['id']}",
        headers={**auth(token), "X-Confirmar": "SI"},
    )
    deletes = [fila for fila in _ledger() if fila["metodo"] == "DELETE"]
    assert [fila["evento"] for fila in deletes] == ["intent", "result"]
    assert deletes[0]["estado"] is None
    assert deletes[1]["estado"] == 200
    assert {fila["modulo"] for fila in deletes} == {"urbaLex"}
    assert set(deletes[1]["payload"]) == {"duracion_ms"}


def test_posts_de_urbalex_auditados(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    client.post(
        "/api/urbalex/official/certificates",
        json={"norm_id": NORMA},
        headers=auth(token),
    )
    rutas = {fila["ruta"] for fila in _ledger()}
    assert "/api/urbalex/official/certificates" in rutas
    eventos = [fila for fila in _ledger() if fila["ruta"] == "/api/urbalex/official/certificates"]
    assert [fila["evento"] for fila in eventos] == ["intent", "result"]
    assert {fila["modulo"] for fila in eventos} == {"urbaLex"}
    assert set(eventos[1]["payload"]) == {"duracion_ms"}
    serializado = json.dumps(eventos, ensure_ascii=False, default=str)
    assert SECRETO_URL not in serializado
    assert NORMA not in serializado


def test_gate_428_queda_auditado(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(client, token, tipo="consulta")
    respuesta = client.delete(f"/api/evidencias/{evidencia['id']}", headers=auth(token))
    assert respuesta.status_code == 428
    resultado = [
        fila for fila in _ledger() if fila["metodo"] == "DELETE" and fila["evento"] == "result"
    ]
    assert resultado[-1]["estado"] == 428


def test_geo_es_consulta_y_no_escribe_ledger(client, escenario_urbalex, terral_configurado):
    assert "/api/geo/consulta" in RUTAS_CONSULTA_POST
    antes = len(_ledger())
    respuesta = client.post(
        "/api/geo/consulta",
        json={"x": 1, "y": 2},
        headers=auth(escenario_urbalex.tokens["gestor"]),
    )
    assert respuesta.status_code == 200, respuesta.text
    assert len(_ledger()) == antes


def test_archivo_se_audita(client, escenario_urbalex, urbalex_configurado, archivo_falso):
    token = escenario_urbalex.tokens["gestor"]
    evidencia = _crear_ok(
        client,
        token,
        tipo="certificado",
        norm_id=NORMA,
        certificado_id=CERTIFICADO_ID,
    )
    antes = len(_ledger())
    respuesta = client.post(f"/api/evidencias/{evidencia['id']}/archivo", headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    eventos = _ledger()[antes:]
    assert [fila["evento"] for fila in eventos] == ["intent", "result"]
    assert {fila["modulo"] for fila in eventos} == {"urbaLex"}
    assert set(eventos[1]["payload"]) == {"duracion_ms"}


def test_entrada_invalida_no_llama_al_sidecar(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    client.post(
        "/api/urbalex/consulta",
        json={"q": "ab"},
        headers=auth(token),
    )
    client.post(
        "/api/urbalex/official/certificates",
        json={"norm_id": "BOJA-1"},
        headers=auth(token),
    )
    assert urbalex_configurado.servidor.peticiones == []
