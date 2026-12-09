"""EX-18 · seguridad, roles, RLS, ledger y límites de la automedición.

Fija: 401 sin sesión y 403 del usuario de plataforma; los seis roles del
asiento pueden automedir; RLS entre asientos (404 sin revelar); la query
``?asiento=`` se ignora; el cuerpo cerrado rechaza ``imagen``, ``contexto``,
``datos``, ``items``, ``asiento_id`` y campos libres; la clave de visión nunca
sale en respuesta, cabeceras, logs, ledger ni ``ia_uso``; la imagen tampoco se
guarda; y ``POST /api/ia/automedir`` **sí** se audita (módulo
``ia_automedicion``, solo ``duracion_ms``), sin añadirlo a
``RUTAS_CONSULTA_POST``.
"""

from __future__ import annotations

import json
import logging
import uuid

import pytest
from automedir_soporte import (
    ASIENTO_B,
    CLAVE_VISION,
    ROLES_ASIENTO,
    auth,
)
from sqlalchemy import text

from app.core.audit_middleware import RUTAS_CONSULTA_POST
from app.database.base import engine


def _post(client, token, proyecto_id=None, buscar=None, **extra):
    cuerpo: dict[str, object] = {}
    if proyecto_id is not None:
        cuerpo["proyectoId"] = proyecto_id
    if buscar is not None:
        cuerpo["buscar"] = buscar
    cuerpo.update(extra)
    return client.post("/api/ia/automedir", json=cuerpo, headers=auth(token))


def _ledger() -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT seq, request_id, evento, metodo, ruta, estado, "
                    "asiento_id, actor_id, modulo, payload "
                    "FROM auditoria_eventos ORDER BY seq"
                )
            ).mappings()
        ]


def _uso() -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text("SELECT * FROM ia_uso ORDER BY creado_en, id")
            ).mappings()
        ]


# ---------------------------------------------------------------------------
# Sesión y roles
# ---------------------------------------------------------------------------


def test_sin_sesion_401(client, escenario_automedir, sin_vision):
    salida = client.post("/api/ia/automedir", json={"proyectoId": escenario_automedir.proyecto_id})
    assert salida.status_code == 401
    assert client.get("/api/ia/automedir").status_code == 401


def test_usuario_de_plataforma_sin_asiento_403(client, escenario_automedir, vision_configurada):
    salida = _post(
        client,
        escenario_automedir.plataforma_token,
        escenario_automedir.proyecto_id,
    )
    assert salida.status_code == 403
    assert (
        client.get(
            "/api/ia/automedir", headers=auth(escenario_automedir.plataforma_token)
        ).status_code
        == 403
    )


@pytest.mark.parametrize("rol", ROLES_ASIENTO)
def test_los_seis_roles_del_asiento_pueden_automedir(
    client, escenario_automedir, vision_configurada, rol
):
    salida = _post(client, escenario_automedir.tokens[rol], escenario_automedir.proyecto_id)
    assert salida.status_code == 200, (rol, salida.text)
    assert len(salida.json()["elementos"]) == 3


def test_rls_entre_asientos_404(client, escenario_automedir, vision_configurada):
    salida = _post(
        client,
        escenario_automedir.tokens["gestor"],
        escenario_automedir.proyecto_ajeno_id,
    )
    assert salida.status_code == 404
    assert salida.json()["error"] == "PROYECTO_NO_EXISTE"
    assert vision_configurada.servidor.peticiones == []

    # El asiento B ve el suyo.
    propio = _post(client, escenario_automedir.b_gestor_token, escenario_automedir.proyecto_ajeno_id)
    assert propio.status_code == 200, propio.text


def test_query_asiento_ignorada(client, escenario_automedir, vision_configurada):
    token = escenario_automedir.tokens["gestor"]
    propia = client.post(
        f"/api/ia/automedir?asiento={ASIENTO_B}",
        json={"proyectoId": escenario_automedir.proyecto_id},
        headers=auth(token),
    )
    assert propia.status_code == 200, propia.text
    assert str(escenario_automedir.a_gestor_id) not in propia.text

    oculta = client.post(
        f"/api/ia/automedir?asiento={ASIENTO_B}",
        json={"proyectoId": escenario_automedir.proyecto_ajeno_id},
        headers=auth(token),
    )
    assert oculta.status_code == 404
    assert oculta.json()["error"] == "PROYECTO_NO_EXISTE"


# ---------------------------------------------------------------------------
# Cuerpo cerrado
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        {"imagen": "data:image/png;base64,AAAA"},
        {"contexto": {"buscar": "salón"}},
        {"datos": {"items": []}},
        {"items": []},
        {"asiento_id": str(ASIENTO_B)},
        {"asientoId": str(ASIENTO_B)},
        {"html": "<script>alert(1)</script>"},
        {"filename": "../../etc/passwd"},
        {"path": "/tmp/plano.png"},
        {"campo_libre": "x"},
    ],
)
def test_campos_libres_imagen_y_contexto_rechazados_422(
    client, escenario_automedir, vision_configurada, extra
):
    salida = _post(
        client,
        escenario_automedir.tokens["gestor"],
        escenario_automedir.proyecto_id,
        **extra,
    )
    assert salida.status_code == 422, extra
    assert salida.json()["error"] == "AUTOMEDIR_INVALIDO"
    assert vision_configurada.servidor.peticiones == []


def test_tipos_invalidos_y_buscar_no_texto_422(client, escenario_automedir, vision_configurada):
    casos = (
        {"proyectoId": 123},
        {"proyectoId": escenario_automedir.proyecto_id, "buscar": 42},
        {"proyectoId": escenario_automedir.proyecto_id, "buscar": ["x"]},
    )
    for cuerpo in casos:
        salida = client.post(
            "/api/ia/automedir",
            json=cuerpo,
            headers=auth(escenario_automedir.tokens["gestor"]),
        )
        assert salida.status_code == 422, cuerpo
        assert salida.json()["error"] == "AUTOMEDIR_INVALIDO"
    assert vision_configurada.servidor.peticiones == []


# ---------------------------------------------------------------------------
# Clave, imagen y trazas
# ---------------------------------------------------------------------------


def test_clave_nunca_sale_en_respuesta_cabeceras_logs_ledger_ni_ia_uso(
    client, escenario_automedir, vision_configurada, caplog
):
    caplog.set_level(logging.DEBUG)
    salida = _post(client, escenario_automedir.tokens["gestor"], escenario_automedir.proyecto_id)
    assert salida.status_code == 200, salida.text

    assert CLAVE_VISION not in salida.text
    assert CLAVE_VISION not in json.dumps(dict(salida.headers))
    assert CLAVE_VISION not in caplog.text

    peticion = vision_configurada.servidor.ultima
    assert CLAVE_VISION not in peticion.cuerpo.decode("utf-8")

    serializado_ledger = json.dumps(_ledger(), default=str)
    serializado_uso = json.dumps(_uso(), default=str)
    assert CLAVE_VISION not in serializado_ledger
    assert CLAVE_VISION not in serializado_uso


def test_imagen_ni_elementos_no_se_guardan(client, escenario_automedir, vision_configurada):
    salida = _post(client, escenario_automedir.tokens["gestor"], escenario_automedir.proyecto_id)
    assert salida.status_code == 200

    serializado_uso = json.dumps(_uso(), default=str)
    serializado_ledger = json.dumps(_ledger(), default=str)
    for huella in (
        "data:image",
        "iVBORw0KGgo",
        "Salón",
        "Muro fachada",
        str(escenario_automedir.proyecto_id),
    ):
        assert huella not in serializado_uso
        assert huella not in serializado_ledger


def test_ledger_intent_y_result_con_modulo_ia_automedicion(
    client, escenario_automedir, vision_configurada
):
    # Decisión fijada: la automedición se audita (llamada externa con coste).
    assert "/api/ia/automedir" not in RUTAS_CONSULTA_POST

    salida = _post(client, escenario_automedir.tokens["gestor"], escenario_automedir.proyecto_id)
    assert salida.status_code == 200

    eventos = [fila for fila in _ledger() if fila["ruta"] == "/api/ia/automedir"]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[0]["metodo"] == "POST"
    assert eventos[1]["estado"] == 200
    assert {evento["modulo"] for evento in eventos} == {"ia_automedicion"}

    for evento in eventos:
        payload = evento["payload"] or {}
        assert set(payload) <= {"duracion_ms"}
        serializado = json.dumps(evento, default=str)
        assert "Salón" not in serializado
        assert "data:image" not in serializado
        assert CLAVE_VISION not in serializado


def test_ledger_de_error_tambien_se_escribe(client, escenario_automedir, vision_configurada):
    salida = _post(
        client,
        escenario_automedir.tokens["gestor"],
        escenario_automedir.proyecto_id,
        imagen="data:image/png;base64,AAAA",
    )
    assert salida.status_code == 422

    eventos = [fila for fila in _ledger() if fila["ruta"] == "/api/ia/automedir"]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[-1]["estado"] == 422
    assert eventos[-1]["modulo"] == "ia_automedicion"


def test_get_de_estado_no_se_audita(client, escenario_automedir, vision_configurada):
    antes = len(_ledger())
    assert (
        client.get(
            "/api/ia/automedir", headers=auth(escenario_automedir.tokens["gestor"])
        ).status_code
        == 200
    )
    assert len(_ledger()) == antes


# ---------------------------------------------------------------------------
# Límites
# ---------------------------------------------------------------------------


def test_cuerpo_grande_413(client, escenario_automedir, vision_configurada):
    cuerpo = {
        "proyectoId": escenario_automedir.proyecto_id,
        "buscar": "x" * (16 * 1024),
    }
    salida = client.post(
        "/api/ia/automedir",
        content=json.dumps(cuerpo).encode("utf-8"),
        headers={
            **auth(escenario_automedir.tokens["gestor"]),
            "Content-Type": "application/json",
        },
    )
    assert salida.status_code == 413
    assert salida.json()["error"] == "AUTOMEDIR_DEMASIADO_GRANDE"
    assert vision_configurada.servidor.peticiones == []


def test_cuota_compartida_con_el_chat_429(
    client, escenario_automedir, vision_configurada, monkeypatch
):
    from app.services import chat

    monkeypatch.setenv("LLM_LIMITE_MIN", "2")
    chat.limpiar_cuotas()
    token = escenario_automedir.tokens["gestor"]
    for _ in range(2):
        assert _post(client, token, escenario_automedir.proyecto_id).status_code == 200
    tercera = _post(client, token, escenario_automedir.proyecto_id)
    assert tercera.status_code == 429
    assert tercera.json()["error"] == "CUOTA_LLM"
    assert len(vision_configurada.servidor.peticiones) == 2

    # La cuota es por usuario del asiento: otro usuario sigue teniendo cupo.
    assert (
        _post(
            client, escenario_automedir.tokens["tecnico"], escenario_automedir.proyecto_id
        ).status_code
        == 200
    )


def test_proyecto_inexistente_no_revela_si_es_ajeno(
    client, escenario_automedir, vision_configurada
):
    token = escenario_automedir.tokens["gestor"]
    respuestas = []
    for proyecto_id in (str(uuid.uuid4()), "no-es-uuid"):
        salida = _post(client, token, proyecto_id)
        assert salida.status_code == 404
        respuestas.append(salida.json())
    assert respuestas[0] == respuestas[1]
    assert respuestas[0]["error"] == "PROYECTO_NO_EXISTE"
