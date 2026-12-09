"""EX-29 · Trazas de auditoría en plataforma.

La consulta es global y solo para ``platform_admins``. Fija los filtros
mínimos del backoffice: estudio, evento, método, resultado, fechas, módulo,
texto, actor y paginación. Nunca devuelve payloads ni hashes de la cadena.
"""

from __future__ import annotations

import uuid

from plataforma_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    GESTOR_A,
    auth,
)

RUTA = "/api/plataforma/auditoria"


def _cliente(client, token: str, nombre: str):
    return client.post(
        "/api/oficina/clientes",
        headers=auth(token),
        json={"item": {"nombre": nombre}},
    )


def _sembrar(client, escenario):
    assert _cliente(client, escenario.a_gestor_token, "Cliente A").status_code == 200
    assert _cliente(client, escenario.b_gestor_token, "Cliente B").status_code == 200
    plataforma = client.post(
        "/api/plataforma/estudios",
        headers=auth(escenario.plataforma_token),
        json={"nombre": "Estudio auditado EX29"},
    )
    assert plataforma.status_code == 201, plataforma.text
    # Mutación fallida: también deja intent/result con estado 422.
    assert (
        client.post(
            "/api/oficina/clientes",
            headers=auth(escenario.a_gestor_token),
            json={"item": {}},
        ).status_code
        == 422
    )


def test_auditoria_exige_platform_admin(client, escenario_plataforma):
    assert client.get(RUTA).status_code == 401
    respuesta = client.get(RUTA, headers=auth(escenario_plataforma.a_gestor_token))
    assert respuesta.status_code == 403


def test_auditoria_devuelve_metadatos_sin_payloads(client, escenario_plataforma):
    _sembrar(client, escenario_plataforma)
    respuesta = client.get(RUTA, headers=auth(escenario_plataforma.plataforma_token))
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["total"] >= 6
    assert cuerpo["eventos"]
    assert isinstance(cuerpo["modulos"], list)

    evento = cuerpo["eventos"][0]
    assert set(evento) == {
        "seq",
        "t",
        "evento",
        "metodo",
        "ruta",
        "estado",
        "modulo",
        "asiento_id",
        "asiento_codigo",
        "asiento_nombre",
        "actor_id",
        "actor_email",
        "actor_nombre",
        "actor_tipo",
    }
    assert "payload" not in respuesta.text
    assert "prev_hash" not in respuesta.text
    assert "event_hash" not in respuesta.text
    assert "hashed_password" not in respuesta.text


def test_auditoria_filtra_por_estudio(client, escenario_plataforma):
    _sembrar(client, escenario_plataforma)
    headers = auth(escenario_plataforma.plataforma_token)

    solo_a = client.get(
        RUTA, headers=headers, params={"estudio_id": str(ASIENTO_A)}
    ).json()
    assert solo_a["eventos"]
    assert all(evento["asiento_id"] == str(ASIENTO_A) for evento in solo_a["eventos"])
    assert all(
        evento["asiento_codigo"] == "PLA-A" for evento in solo_a["eventos"]
    )
    assert all("Cliente" not in evento["ruta"] for evento in solo_a["eventos"])
    assert any(
        evento["ruta"] == "/api/oficina/clientes" for evento in solo_a["eventos"]
    )

    solo_b = client.get(
        RUTA, headers=headers, params={"estudio_id": str(ASIENTO_B)}
    ).json()
    assert solo_b["eventos"]
    assert all(evento["asiento_id"] == str(ASIENTO_B) for evento in solo_b["eventos"])

    plataforma = client.get(RUTA, headers=headers, params={"sin_asiento": True}).json()
    assert plataforma["eventos"]
    assert all(evento["asiento_id"] is None for evento in plataforma["eventos"])


def test_auditoria_filtra_por_evento_metodo_y_resultado(client, escenario_plataforma):
    _sembrar(client, escenario_plataforma)
    headers = auth(escenario_plataforma.plataforma_token)

    results = client.get(
        RUTA, headers=headers, params={"evento": "result"}
    ).json()
    assert results["eventos"]
    assert all(evento["evento"] == "result" for evento in results["eventos"])

    intents = client.get(RUTA, headers=headers, params={"evento": "intent"}).json()
    assert intents["eventos"]
    assert all(evento["evento"] == "intent" for evento in intents["eventos"])

    posts = client.get(RUTA, headers=headers, params={"metodo": "post"}).json()
    assert posts["eventos"]
    assert all(evento["metodo"] == "POST" for evento in posts["eventos"])

    errores = client.get(
        RUTA, headers=headers, params={"resultado": "error", "evento": "result"}
    ).json()
    assert errores["eventos"]
    assert all(evento["estado"] is not None and evento["estado"] >= 400 for evento in errores["eventos"])

    ok = client.get(
        RUTA, headers=headers, params={"resultado": "ok", "evento": "result"}
    ).json()
    assert ok["eventos"]
    assert all(200 <= (evento["estado"] or 0) < 400 for evento in ok["eventos"])


def test_auditoria_filtra_por_texto_modulo_y_actor(client, escenario_plataforma):
    _sembrar(client, escenario_plataforma)
    headers = auth(escenario_plataforma.plataforma_token)

    por_estudio = client.get(RUTA, headers=headers, params={"q": "PLA-A"}).json()
    assert por_estudio["eventos"]
    assert all(evento["asiento_codigo"] == "PLA-A" for evento in por_estudio["eventos"])

    por_ruta = client.get(
        RUTA, headers=headers, params={"q": "/api/oficina/clientes"}
    ).json()
    assert por_ruta["eventos"]
    assert all("/api/oficina/clientes" in evento["ruta"] for evento in por_ruta["eventos"])

    por_actor = client.get(
        RUTA, headers=headers, params={"actor_id": str(GESTOR_A)}
    ).json()
    assert por_actor["eventos"]
    assert all(evento["actor_id"] == str(GESTOR_A) for evento in por_actor["eventos"])
    assert all(evento["actor_tipo"] == "estudio" for evento in por_actor["eventos"])

    modulo = client.get(
        RUTA, headers=headers, params={"modulo": "oficina"}
    ).json()
    assert modulo["eventos"]
    assert all(evento["modulo"] == "oficina" for evento in modulo["eventos"])
    assert "oficina" in modulo["modulos"]


def test_auditoria_pagina_y_valida_filtros(client, escenario_plataforma):
    _sembrar(client, escenario_plataforma)
    headers = auth(escenario_plataforma.plataforma_token)

    primera = client.get(
        RUTA, headers=headers, params={"limite": 1, "offset": 0}
    ).json()
    segunda = client.get(
        RUTA, headers=headers, params={"limite": 1, "offset": 1}
    ).json()
    assert len(primera["eventos"]) == 1
    assert len(segunda["eventos"]) == 1
    assert primera["total"] == segunda["total"]
    assert primera["eventos"][0]["seq"] != segunda["eventos"][0]["seq"]

    assert (
        client.get(RUTA, headers=headers, params={"metodo": "GET"}).json()["error"]
        == "METODO_INVALIDO"
    )
    assert (
        client.get(RUTA, headers=headers, params={"evento": "otro"}).json()["error"]
        == "EVENTO_INVALIDO"
    )
    assert (
        client.get(RUTA, headers=headers, params={"resultado": "otro"}).json()["error"]
        == "RESULTADO_INVALIDO"
    )
    assert (
        client.get(
            RUTA,
            headers=headers,
            params={
                "desde": "2026-10-27T00:00:00Z",
                "hasta": "2026-10-26T00:00:00Z",
            },
        ).json()["error"]
        == "RANGO_INVALIDO"
    )
    assert client.get(RUTA, headers=headers, params={"limite": 0}).status_code == 422
    assert client.get(RUTA, headers=headers, params={"limite": 501}).status_code == 422


def test_auditoria_filtra_por_fechas(client, escenario_plataforma):
    _sembrar(client, escenario_plataforma)
    headers = auth(escenario_plataforma.plataforma_token)
    eventos = client.get(RUTA, headers=headers).json()["eventos"]
    assert eventos
    # La cadena usa timestamps canónicos con milisegundos y sufijo Z.
    ts = eventos[0]["t"]
    assert ts.endswith("Z") and "T" in ts

    fuera = client.get(
        RUTA,
        headers=headers,
        params={
            "desde": "2000-01-01T00:00:00Z",
            "hasta": "2000-01-02T00:00:00Z",
        },
    ).json()
    assert fuera["total"] == 0
    assert fuera["eventos"] == []


def test_auditoria_id_malformado_es_422(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    assert (
        client.get(RUTA, headers=headers, params={"estudio_id": "no-es-uuid"}).status_code
        == 422
    )
    assert (
        client.get(
            RUTA, headers=headers, params={"actor_id": str(uuid.uuid4())}
        ).json()["total"]
        == 0
    )
