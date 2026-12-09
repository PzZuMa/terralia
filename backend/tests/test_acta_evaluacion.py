"""EX-05 · acta de evaluación: consultas append-only y pronunciamiento único.

Derivación clean-room del acta del sistema anterior:

* ``GET /api/acta-evaluacion`` devuelve ``{ok, acta}``; si no existe el
  documento, ``{ok: true, acta: {consultas: [], pronunciamiento: null}}``.
* ``POST /api/acta-evaluacion/consulta`` añade una consulta con
  ``id``/``t``/``usuario``/``pregunta``/``respuesta``/``fuentes``/
  ``valoracion``/``minutosAhorrados`` y devuelve ``{ok, total}``. El texto se
  recorta (2000/5000) y las fuentes se limitan a 10, como en el legacy.
* ``POST /api/acta-evaluacion/pronunciamiento`` solo lo puede emitir un
  ``socio``, ``estudio`` o ``gestor``; la decisión es única y se reemplaza.
  ``delineante``/``operator`` reciben 403 ``ROL_SIN_AUTORIZACION``.
* No hay DELETE: el acta no se borra (405).
* El documento pertenece al módulo ``oficina`` del contrato (decisión fijada
  en la migración de seed 0007), así que sus mutaciones se auditan con ese
  módulo.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from ex05_soporte import auth


def _consulta(client, token: str | None, **datos):
    headers = auth(token) if token else {}
    return client.post("/api/acta-evaluacion/consulta", json=datos, headers=headers)


def _pronunciar(client, token: str | None, decision):
    headers = auth(token) if token else {}
    return client.post(
        "/api/acta-evaluacion/pronunciamiento",
        json={"pronunciamiento": decision},
        headers=headers,
    )


def _acta(client, token: str):
    respuesta = client.get("/api/acta-evaluacion", headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    return cuerpo["acta"]


def _instante(valor: str) -> datetime:
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# Lectura y consultas
# ---------------------------------------------------------------------------


def test_get_vacio_si_no_existe_documento(client, escenario_ex05):
    respuesta = client.get(
        "/api/acta-evaluacion", headers=auth(escenario_ex05.a_socio_token)
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "ok": True,
        "acta": {"consultas": [], "pronunciamiento": None},
    }


def test_post_consulta_guarda_todos_los_campos(client, escenario_ex05):
    token = escenario_ex05.a_socio_token
    respuesta = _consulta(
        client,
        token,
        pregunta="¿Qué DSO tenemos?",
        respuesta="18 días",
        fuentes=[{"vista": "certificaciones"}, "informe"],
        valoracion=4,
        minutosAhorrados=12.5,
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ok": True, "total": 1}

    acta = _acta(client, token)
    assert len(acta["consultas"]) == 1
    consulta = acta["consultas"][0]
    uuid.UUID(consulta["id"])
    assert _instante(consulta["t"]).tzinfo is not None
    assert consulta["usuario"] in {"socio-ex05", "socio-ex05@terralia.es"}
    assert consulta["pregunta"] == "¿Qué DSO tenemos?"
    assert consulta["respuesta"] == "18 días"
    assert consulta["fuentes"] == [{"vista": "certificaciones"}, "informe"]
    assert consulta["valoracion"] == 4
    assert consulta["minutosAhorrados"] == 12.5

    # Append-only: la segunda consulta no pisa la primera.
    assert _consulta(client, token, pregunta="Segunda", respuesta="B").json() == {
        "ok": True,
        "total": 2,
    }
    acta = _acta(client, token)
    assert [consulta["pregunta"] for consulta in acta["consultas"]] == [
        "¿Qué DSO tenemos?",
        "Segunda",
    ]


def test_consulta_recorta_texto_y_fuentes_como_el_legacy(client, escenario_ex05):
    token = escenario_ex05.a_socio_token
    respuesta = _consulta(
        client,
        token,
        pregunta="p" * 2500,
        respuesta="r" * 6000,
        fuentes=[f"fuente-{indice}" for indice in range(12)],
    )
    assert respuesta.status_code == 200

    consulta = _acta(client, token)["consultas"][0]
    assert len(consulta["pregunta"]) == 2000
    assert len(consulta["respuesta"]) == 5000
    assert consulta["fuentes"] == [f"fuente-{indice}" for indice in range(10)]
    assert consulta["valoracion"] is None
    assert consulta["minutosAhorrados"] is None


def test_consulta_sin_campos_guarda_vacios(client, escenario_ex05):
    respuesta = _consulta(client, escenario_ex05.a_socio_token)
    assert respuesta.status_code == 200
    consulta = _acta(client, escenario_ex05.a_socio_token)["consultas"][0]
    assert consulta["pregunta"] == ""
    assert consulta["respuesta"] == ""
    assert consulta["fuentes"] == []


def test_consulta_sin_sesion(client):
    assert (
        client.post("/api/acta-evaluacion/consulta", json={"pregunta": "x"}).status_code
        == 401
    )


# ---------------------------------------------------------------------------
# Pronunciamiento y roles
# ---------------------------------------------------------------------------


def test_pronunciamiento_valido_y_unico(client, escenario_ex05):
    respuesta = _pronunciar(client, escenario_ex05.a_socio_token, "GO")
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["pronunciamiento"]["decision"] == "GO"
    assert cuerpo["pronunciamiento"]["por"] in {
        "socio-ex05",
        "socio-ex05@terralia.es",
    }
    assert _instante(cuerpo["pronunciamiento"]["fecha"]).tzinfo is not None

    acta = _acta(client, escenario_ex05.a_socio_token)
    assert acta["pronunciamiento"]["decision"] == "GO"

    # Es único: un segundo pronunciamiento reemplaza al anterior.
    respuesta = _pronunciar(client, escenario_ex05.a_estudio_token, "NO-GO")
    assert respuesta.status_code == 200
    assert respuesta.json()["pronunciamiento"]["decision"] == "NO-GO"
    acta = _acta(client, escenario_ex05.a_socio_token)
    assert acta["pronunciamiento"]["decision"] == "NO-GO"
    assert acta["pronunciamiento"]["por"] in {
        "estudio-ex05",
        "estudio-ex05@terralia.es",
    }

    respuesta = _pronunciar(client, escenario_ex05.a_gestor_token, "GO CON AJUSTES")
    assert respuesta.status_code == 200
    assert (
        _acta(client, escenario_ex05.a_socio_token)["pronunciamiento"]["decision"]
        == "GO CON AJUSTES"
    )


@pytest.mark.parametrize(
    ("atributo", "rol"),
    [
        ("a_delineante_token", "delineante"),
        ("a_operador_token", "operator"),
    ],
)
def test_pronunciamiento_rechaza_roles_no_autorizados(
    client, escenario_ex05, atributo, rol
):
    token = getattr(escenario_ex05, atributo)
    respuesta = _pronunciar(client, token, "GO")
    assert respuesta.status_code == 403, rol
    assert respuesta.json() == {"ok": False, "error": "ROL_SIN_AUTORIZACION"}
    assert _acta(client, token)["pronunciamiento"] is None


def test_pronunciamiento_del_plataforma_sin_asiento_es_403(client, escenario_ex05):
    respuesta = _pronunciar(client, escenario_ex05.plataforma_token, "GO")
    assert respuesta.status_code == 403


def test_pronunciamiento_invalido_no_escribe_nada(client, escenario_ex05):
    token = escenario_ex05.a_socio_token
    assert _pronunciar(client, token, "GO").status_code == 200

    for decision in ("MAYBE", "", None):
        respuesta = _pronunciar(client, token, decision)
        assert respuesta.status_code == 422, decision
        assert respuesta.json() == {"ok": False, "error": "DECISION_INVALIDA"}

    assert _acta(client, token)["pronunciamiento"]["decision"] == "GO"


def test_pronunciamiento_sin_sesion(client):
    assert _pronunciar(client, "", "GO").status_code == 401


def test_acta_no_tiene_delete(client, escenario_ex05):
    token = escenario_ex05.a_socio_token
    _consulta(client, token, pregunta="No se borra")
    for ruta in (
        "/api/acta-evaluacion",
        "/api/acta-evaluacion/consulta",
        "/api/acta-evaluacion/pronunciamiento",
    ):
        respuesta = client.delete(ruta, headers=auth(token))
        assert respuesta.status_code == 405, ruta
    assert len(_acta(client, token)["consultas"]) == 1


# ---------------------------------------------------------------------------
# Ledger y contrato
# ---------------------------------------------------------------------------


def test_ledger_del_acta_usa_el_modulo_oficina(client, escenario_ex05):
    from oficina_soporte import ASIENTO_A, filas_ledger

    token = escenario_ex05.a_socio_token
    assert _consulta(client, token, pregunta="Ledger", respuesta="ok").status_code == 200

    eventos = filas_ledger()
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert {evento["modulo"] for evento in eventos} == {"oficina"}
    assert {str(evento["asiento_id"]) for evento in eventos} == {str(ASIENTO_A)}
    assert eventos[1]["estado"] == 200

    # El 403 por rol también queda auditado con su estado real.
    respuesta = _pronunciar(client, escenario_ex05.a_delineante_token, "GO")
    assert respuesta.status_code == 403
    eventos = filas_ledger()[2:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[1]["estado"] == 403
    assert {evento["modulo"] for evento in eventos} == {"oficina"}

    # La decisión inválida (422) también.
    respuesta = _pronunciar(client, token, "MAYBE")
    assert respuesta.status_code == 422
    assert filas_ledger()[5]["estado"] == 422

    # Los GET no se auditan.
    antes = len(filas_ledger())
    assert client.get("/api/acta-evaluacion", headers=auth(token)).status_code == 200
    assert len(filas_ledger()) == antes


def test_el_contrato_atribuye_acta_evaluacion_a_oficina():
    from app.core.contratos import recargar_contratos, resolver_modulo

    recargar_contratos()
    assert resolver_modulo("/api/acta-evaluacion").id == "oficina"
    assert resolver_modulo("/api/acta-evaluacion/consulta").id == "oficina"
    assert resolver_modulo("/api/acta-evaluacion/pronunciamiento").id == "oficina"
