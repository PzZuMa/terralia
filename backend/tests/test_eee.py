"""EX-21 · Guardia EEE global y registro de subencargados.

La guardia es global: chat, skills, visión, organización (Grok y respaldo LLM)
y redactor de UrbaLex. Con ``IA_SOLO_EEE=1`` solo se permite un proveedor con
``eee: true``; ``"parcial"`` no cuenta. Sin registro legible, fail-closed.
"""

from __future__ import annotations

import json
import time

from agentes_soporte import agente_auth
from chat_soporte import CLAVE_LLM
from organizacion_soporte import auth, peticion
from sqlalchemy import text

from app.database.base import engine


def _ledger() -> str:
    with engine.begin() as connection:
        filas = connection.execute(
            text("SELECT evento, metodo, ruta, modulo, payload FROM auditoria_eventos")
        ).mappings()
    return json.dumps([dict(fila) for fila in filas], default=str)


def _registro_temporal(tmp_path, subencargados: list[dict]) -> str:
    ruta = tmp_path / "subencargados.json"
    ruta.write_text(
        json.dumps({"subencargados": subencargados}, ensure_ascii=False),
        encoding="utf-8",
    )
    return str(ruta)


def _esperar_ciclo(client, token: str, timeout: float = 10.0) -> dict:
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        cuerpo = peticion(client, token, "GET", "/api/organizacion")
        if cuerpo["estado"]["enCurso"] is None and cuerpo["ciclos"]:
            return cuerpo
        time.sleep(0.05)
    raise AssertionError("el ciclo no terminó a tiempo")


# ---------------------------------------------------------------------------
# Unidad: variable y registro
# ---------------------------------------------------------------------------


def test_variable_canonica_y_alias_legacy(monkeypatch):
    from app.services.ia import eee

    for valor in ("1", "true", "TRUE", "si", "sí", "on", "yes"):
        monkeypatch.setenv("IA_SOLO_EEE", valor)
        assert eee.activa() is True, valor
    for valor in ("0", "false", "no", ""):
        monkeypatch.setenv("IA_SOLO_EEE", valor)
        assert eee.activa() is False, valor

    monkeypatch.delenv("IA_SOLO_EEE")
    monkeypatch.setenv("OBRA_IA_SOLO_EEE", "1")
    assert eee.activa() is True

    monkeypatch.delenv("OBRA_IA_SOLO_EEE")
    assert eee.activa() is False


def test_registro_por_defecto_saneado():
    from app.services.ia import eee

    assert eee.disponible() is True
    entradas = eee.registro_publico()
    assert entradas
    claves = {"proveedor", "servicio", "ubicacion", "eee", "no_entrenamiento", "autorizacion"}
    for entrada in entradas:
        assert set(entrada) == claves
    assert any(entrada["eee"] is True for entrada in entradas)
    assert any(entrada["eee"] == "parcial" for entrada in entradas)


def test_guardia_inactiva_no_lee_el_registro(monkeypatch):
    from app.services.ia import eee

    monkeypatch.delenv("IA_SOLO_EEE", raising=False)
    monkeypatch.delenv("OBRA_IA_SOLO_EEE", raising=False)
    monkeypatch.setenv("SUBENCARGADOS_PATH", "/ruta/que/no/existe.json")
    assert eee.proveedor_permitido("openai") is True


def test_registro_ausente_o_ilegible_fail_closed(monkeypatch, tmp_path):
    from app.services.ia import eee

    monkeypatch.setenv("IA_SOLO_EEE", "1")
    monkeypatch.setenv("SUBENCARGADOS_PATH", "/ruta/que/no/existe.json")
    assert eee.disponible() is False
    assert eee.proveedor_permitido("openai") is False

    roto = tmp_path / "roto.json"
    roto.write_text("{no es json", encoding="utf-8")
    monkeypatch.setenv("SUBENCARGADOS_PATH", str(roto))
    assert eee.disponible() is False
    assert eee.proveedor_permitido("openai") is False


def test_solo_eee_true_y_parcial_no_cuenta(monkeypatch, tmp_path):
    from app.services.ia import eee

    monkeypatch.setenv("IA_SOLO_EEE", "1")
    monkeypatch.setenv(
        "SUBENCARGADOS_PATH",
        _registro_temporal(
            tmp_path,
            [
                {
                    "proveedor": "OpenAI",
                    "servicio": "LLM",
                    "ubicacion": "EEE",
                    "eee": True,
                    "no_entrenamiento": "sí",
                    "autorizacion": "autorizado",
                },
                {
                    "proveedor": "Cloudflare",
                    "servicio": "CDN",
                    "ubicacion": "Global",
                    "eee": "parcial",
                    "no_entrenamiento": "n/a",
                    "autorizacion": "pendiente",
                },
            ],
        ),
    )
    assert eee.proveedor_permitido("openai") is True
    assert eee.proveedor_permitido("cloudflare") is False
    assert eee.proveedor_permitido("anthropic") is False


# ---------------------------------------------------------------------------
# Chat y skills
# ---------------------------------------------------------------------------


def test_chat_bloqueado_sin_proveedor_eee(client, escenario_chat, llm_configurado, monkeypatch):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    falso = llm_configurado.servidor
    falso.reiniciar()

    respuesta = client.post(
        "/api/chat",
        json={"mensajes": [{"role": "user", "content": "¿Qué es el DB-SUA?"}]},
        headers=auth(escenario_chat.tokens["gestor"]),
    )
    assert respuesta.status_code == 503
    assert respuesta.json()["error"] == "IA_SOLO_EEE"
    assert falso.peticiones == []


def test_skill_degrada_a_hechos_con_aviso_eee(client, escenario_chat, llm_configurado, monkeypatch):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    falso = llm_configurado.servidor
    falso.reiniciar()

    respuesta = client.post(
        "/api/ia/skill",
        json={"vista": "Panel", "skill": "parte-dia"},
        headers=auth(escenario_chat.tokens["gestor"]),
    )
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["llm"] is False
    assert cuerpo["propuesta"] == []
    assert "EEE" in (cuerpo["aviso"] or "")
    assert falso.peticiones == []

    catalogo = client.get("/api/ia/skills", headers=auth(escenario_chat.tokens["gestor"])).json()
    assert catalogo["llm"] is False


def test_chat_permite_proveedor_eee_del_registro(
    client, escenario_chat, llm_configurado, monkeypatch, tmp_path
):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    monkeypatch.setenv(
        "SUBENCARGADOS_PATH",
        _registro_temporal(
            tmp_path,
            [
                {
                    "proveedor": "OpenAI",
                    "servicio": "LLM",
                    "ubicacion": "EEE",
                    "eee": True,
                    "no_entrenamiento": "sí",
                    "autorizacion": "autorizado",
                }
            ],
        ),
    )
    falso = llm_configurado.servidor
    falso.reiniciar()
    respuesta = client.post(
        "/api/chat",
        json={"mensajes": [{"role": "user", "content": "Hola"}]},
        headers=auth(escenario_chat.tokens["gestor"]),
    )
    assert respuesta.status_code == 200, respuesta.text
    assert len(falso.peticiones) == 1


def test_parcial_no_permite_el_proveedor(
    client, escenario_chat, llm_configurado, monkeypatch, tmp_path
):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    monkeypatch.setenv(
        "SUBENCARGADOS_PATH",
        _registro_temporal(
            tmp_path,
            [
                {
                    "proveedor": "OpenAI",
                    "servicio": "LLM",
                    "ubicacion": "EE. UU.",
                    "eee": "parcial",
                    "no_entrenamiento": "sí",
                    "autorizacion": "pendiente",
                }
            ],
        ),
    )
    respuesta = client.post(
        "/api/chat",
        json={"mensajes": [{"role": "user", "content": "Hola"}]},
        headers=auth(escenario_chat.tokens["gestor"]),
    )
    assert respuesta.status_code == 503
    assert respuesta.json()["error"] == "IA_SOLO_EEE"


# ---------------------------------------------------------------------------
# Visión
# ---------------------------------------------------------------------------


def test_vision_bloqueada_sin_proveedor_eee(
    client, escenario_automedir, vision_configurada, monkeypatch
):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    falso = vision_configurada.servidor
    falso.reiniciar()
    respuesta = client.post(
        "/api/ia/automedir",
        json={"proyectoId": escenario_automedir.proyecto_id},
        headers=auth(escenario_automedir.tokens["gestor"]),
    )
    assert respuesta.status_code == 503
    assert respuesta.json()["error"] == "IA_SOLO_EEE"
    assert falso.peticiones == []

    estado = client.get(
        "/api/ia/automedir", headers=auth(escenario_automedir.tokens["gestor"])
    ).json()
    assert estado["configurada"] is False


# ---------------------------------------------------------------------------
# Organización
# ---------------------------------------------------------------------------


def test_organizacion_degrada_sin_grok_ni_respaldo(
    client, escenario_org, grok_configurado, monkeypatch
):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    falso = grok_configurado.servidor
    falso.reiniciar()

    lectura = peticion(client, escenario_org.tokens["gestor"], "GET", "/api/organizacion")
    assert lectura["motor"] == {"grok": False, "modelo": None, "respaldo": None}

    lanzado = client.post(
        "/api/organizacion/ciclo",
        json={"departamento": "prensa", "forzar": True},
        headers=auth(escenario_org.tokens["gestor"]),
    )
    assert lanzado.status_code == 202
    _esperar_ciclo(client, escenario_org.tokens["gestor"])
    assert falso.peticiones == []


# ---------------------------------------------------------------------------
# UrbaLex y agentes
# ---------------------------------------------------------------------------


def test_urbalex_degrada_a_fuentes_con_aviso_eee(
    client, escenario_chat, llm_configurado, urbalex_configurado, monkeypatch
):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    falso = llm_configurado.servidor
    falso.reiniciar()

    respuesta = client.post(
        "/api/urbalex/consulta",
        json={"q": "¿Qué altura mínima exige el DB-SUA en barandillas?", "limit": 3},
        headers=auth(escenario_chat.tokens["gestor"]),
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["respuesta"] is None
    assert "EEE" in (cuerpo["aviso"] or "")
    assert falso.peticiones == []

    directa = client.post(
        "/api/urbalex/respuesta",
        json={
            "q": "¿Qué altura mínima exige el DB-SUA?",
            "evidencias": [
                {
                    "id": "EV-1",
                    "titulo": "DB-SUA",
                    "extracto": "Las barandillas tendrán una altura mínima de 0,90 m.",
                    "url": "https://example.es/db-sua",
                }
            ],
        },
        headers=auth(escenario_chat.tokens["gestor"]),
    )
    assert directa.status_code == 503
    assert directa.json()["error"] == "IA_SOLO_EEE"
    assert falso.peticiones == []


def test_agente_normativa_degrada_a_fuentes(
    client, escenario_agentes, llm_agentes, urbalex_configurado, monkeypatch
):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    falso = llm_agentes
    falso.reiniciar()

    respuesta = client.post(
        "/api/agentes/normativa",
        json={"consulta": "¿Qué altura mínima exige el DB-SUA en barandillas?"},
        headers=agente_auth(escenario_agentes.obra),
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["respuesta"] is None
    assert "EEE" in (cuerpo["aviso"] or "")
    assert falso.peticiones == []


# ---------------------------------------------------------------------------
# Transparencia y secretos
# ---------------------------------------------------------------------------


def test_ia_uso_incluye_subencargados_y_guardia(client, escenario_chat, monkeypatch):
    monkeypatch.setenv("IA_SOLO_EEE", "1")
    uso = client.get("/api/ia-uso", headers=auth(escenario_chat.tokens["gestor"])).json()
    assert uso["guardiaEEE"]["activa"] is True
    assert uso["subencargados"]
    assert any(entrada["eee"] is True for entrada in uso["subencargados"])
    serializado = json.dumps(uso)
    assert CLAVE_LLM not in serializado


def test_clave_llm_fuera_de_respuestas_logs_ledger_y_uso(
    client, escenario_chat, llm_configurado, caplog
):
    caplog.set_level("INFO")
    falso = llm_configurado.servidor
    respuesta = client.post(
        "/api/chat",
        json={"mensajes": [{"role": "user", "content": "Hola"}]},
        headers=auth(escenario_chat.tokens["gestor"]),
    )
    assert respuesta.status_code == 200, respuesta.text
    assert CLAVE_LLM not in respuesta.text
    assert CLAVE_LLM not in caplog.text
    assert CLAVE_LLM not in _ledger()

    uso = client.get("/api/ia-uso", headers=auth(escenario_chat.tokens["gestor"])).json()
    assert CLAVE_LLM not in json.dumps(uso)
    assert falso.peticiones
