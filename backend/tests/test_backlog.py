"""Especificación ejecutable de EX-06 · Backlog por asiento.

Derivación clean-room de ``/api/backlog`` del sistema anterior:

* ``GET`` devuelve ``{ok, backlog: {items: []}}``; sin fichero, la lista vacía
  (nunca 404).
* ``POST`` recibe un cuerpo **plano** ``{titulo, prioridad}`` (sin envoltorio
  ``item``) y responde ``{ok, total}``. El servidor añade ``id``, ``t``,
  ``titulo`` recortado a 200, ``prioridad`` restringida a alta|media|baja
  (defecto media), ``estado: 'pendiente'`` y ``pedidoPor`` de la sesión.
* Máximo 12 ítems: el 13.º responde 409 ``BACKLOG_LLENO`` con el detalle del
  legacy.
* No existe PUT ni DELETE: el legacy no los tenía y no se inventan.
* El aislamiento es por asiento (lección de ``contrato.test.js``: el piloto no
  ve el backlog del estudio) y las mutaciones se auditan con módulo ``oficina``
  (migración de seed 0009; la 0004/0007 no se editan).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from oficina_soporte import ASIENTO_A, auth, filas_ledger

PEDIDO_POR_A = "gestor-oficina"
PEDIDO_POR_B = "gestor-oficina-b"


def _listar(client, token: str | None):
    headers = auth(token) if token else {}
    return client.get("/api/backlog", headers=headers)


def _crear(client, token: str | None, cuerpo: dict):
    headers = auth(token) if token else {}
    return client.post("/api/backlog", json=cuerpo, headers=headers)


def _instante(valor: str) -> datetime:
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


def test_backlog_vacio_y_alta_plana(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    vacio = _listar(client, token)
    assert vacio.status_code == 200
    assert vacio.json() == {"ok": True, "backlog": {"items": []}}

    respuesta = _crear(client, token, {"titulo": "Revisar precios"})
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ok": True, "total": 1}

    listado = _listar(client, token).json()["backlog"]["items"]
    assert len(listado) == 1
    item = listado[0]
    uuid.UUID(item["id"])
    assert item["titulo"] == "Revisar precios"
    assert item["prioridad"] == "media"
    assert item["estado"] == "pendiente"
    assert item["pedidoPor"] == PEDIDO_POR_A
    assert _instante(item["t"]).tzinfo is not None
    assert set(item) == {"id", "t", "titulo", "prioridad", "estado", "pedidoPor"}

    # La prioridad solo admite alta|media|baja; cualquier otro valor cae a media.
    for prioridad, esperada in (
        ("alta", "alta"),
        ("baja", "baja"),
        ("urgente", "media"),
        (None, "media"),
        ("", "media"),
    ):
        cuerpo = {"titulo": f"Ítem {prioridad}"}
        if prioridad is not None:
            cuerpo["prioridad"] = prioridad
        assert _crear(client, token, cuerpo).status_code == 200
        assert _listar(client, token).json()["backlog"]["items"][-1][
            "prioridad"
        ] == esperada


def test_backlog_recorta_el_titulo_a_doscientos(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    assert _crear(client, token, {"titulo": "T" * 250}).status_code == 200

    item = _listar(client, token).json()["backlog"]["items"][0]
    assert item["titulo"] == "T" * 200

    # Sin título también entra (el legacy recortaba la cadena vacía).
    assert _crear(client, token, {}).status_code == 200
    assert _listar(client, token).json()["backlog"]["items"][1]["titulo"] == ""


def test_backlog_maximo_doce_items(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    for indice in range(12):
        respuesta = _crear(client, token, {"titulo": f"Ítem {indice}"})
        assert respuesta.status_code == 200
        assert respuesta.json()["total"] == indice + 1

    lleno = _crear(client, token, {"titulo": "El trece"})
    assert lleno.status_code == 409
    assert lleno.json() == {
        "ok": False,
        "error": "BACKLOG_LLENO",
        "detalle": "Máximo 12 ítems (cl. 3 Etapa 4).",
    }
    assert len(_listar(client, token).json()["backlog"]["items"]) == 12


def test_backlog_sin_put_ni_delete(client, escenario_oficina):
    """El legacy no tenía PUT ni DELETE: no se inventan rutas.

    Sin ruta declarada, Starlette responde 404 antes de ejecutar dependencias:
    el gate humano no llega a dispararse (no hay nada que borrar). La
    mutación, aun así, queda auditada con el módulo ``oficina``.
    """
    token = escenario_oficina.a_gestor_token
    assert _crear(client, token, {"titulo": "Ítem"}).status_code == 200
    item_id = _listar(client, token).json()["backlog"]["items"][0]["id"]

    assert client.put(
        f"/api/backlog/{item_id}", json={"titulo": "x"}, headers=auth(token)
    ).status_code == 404

    assert client.delete(f"/api/backlog/{item_id}", headers=auth(token)).status_code == 404
    assert client.delete(
        f"/api/backlog/{item_id}",
        headers={**auth(token), "X-Confirmar": "SI"},
    ).status_code == 404

    eventos = filas_ledger()[-2:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[0]["metodo"] == "DELETE"
    assert eventos[1]["estado"] == 404
    assert {evento["modulo"] for evento in eventos} == {"oficina"}

    assert len(_listar(client, token).json()["backlog"]["items"]) == 1


def test_backlog_sin_sesion(client):
    assert client.get("/api/backlog").status_code == 401
    assert client.post("/api/backlog", json={"titulo": "x"}).status_code == 401


def test_backlog_aislado_entre_asientos(client, escenario_oficina):
    """Lección de ``contrato.test.js``: el otro asiento no ve el backlog."""
    assert _crear(
        client, escenario_oficina.a_gestor_token, {"titulo": "Ítem del estudio"}
    ).status_code == 200

    ajeno = _listar(client, escenario_oficina.b_gestor_token)
    assert ajeno.status_code == 200
    assert ajeno.json() == {"ok": True, "backlog": {"items": []}}

    assert _crear(
        client, escenario_oficina.b_gestor_token, {"titulo": "Ítem del piloto"}
    ).status_code == 200
    assert [
        item["titulo"]
        for item in _listar(client, escenario_oficina.a_gestor_token).json()["backlog"][
            "items"
        ]
    ] == ["Ítem del estudio"]
    assert [
        item["pedidoPor"]
        for item in _listar(client, escenario_oficina.b_gestor_token).json()["backlog"][
            "items"
        ]
    ] == [PEDIDO_POR_B]


def test_backlog_audita_el_asiento_de_la_sesion(client, escenario_oficina):
    respuesta = client.post(
        "/api/backlog",
        json={"titulo": "Ítem"},
        headers=auth(escenario_oficina.a_gestor_token),
        params={"asiento": str(ASIENTO_A)},
    )
    assert respuesta.status_code == 200
    assert filas_ledger()[-1]["asiento_id"] == ASIENTO_A


def test_backlog_se_audita_con_modulo_oficina(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    antes = len(filas_ledger())

    assert _crear(client, token, {"titulo": "Ítem"}).status_code == 200
    eventos = filas_ledger()[antes:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[0]["metodo"] == "POST"
    assert eventos[0]["ruta"] == "/api/backlog"
    assert eventos[1]["estado"] == 200
    assert {evento["modulo"] for evento in eventos} == {"oficina"}

    # El GET no se audita.
    antes = len(filas_ledger())
    assert _listar(client, token).status_code == 200
    assert len(filas_ledger()) == antes
