"""EX-19 · ficha del expediente → última consulta citada.

Port de ``tests/test_urbalex_ficha.js`` del sistema anterior: la selección es
honesta. Solo cuenta ``tipo='consulta'``, solo con expediente, la más reciente;
sin registro no hay enlace. La pregunta visible prefiere
``payload.pregunta_original``, después ``payload.q`` y, por último, el resumen.
La selección es pura: no toca el sidecar ni la lógica de UrbaLex.
"""

from __future__ import annotations

from urbalex_soporte import auth

from app.services.urbalex.evidencias import (
    datos_visibles,
    seleccionar_ultima_consulta,
)

EVIDENCIAS = [
    {
        "id": "e1",
        "tipo": "consulta",
        "expedienteId": "exp-1",
        "creadoEn": "2026-10-05T10:00:00Z",
        "payload": {"pregunta_original": "¿Altura máxima edificable en suelo rústico?"},
    },
    {
        "id": "e2",
        "tipo": "consulta",
        "expedienteId": "exp-1",
        "creadoEn": "2026-10-08T19:48:56Z",
        "payload": {"pregunta_original": "Separación a lindero norte"},
    },
    {
        "id": "e3",
        "tipo": "vigencia",
        "expedienteId": "exp-1",
        "creadoEn": "2026-10-09T01:00:00Z",
        "norm_id": "RD 1234",
    },
    {
        "id": "e4",
        "tipo": "consulta",
        "expedienteId": "exp-2",
        "creadoEn": "2026-10-07T08:00:00Z",
        "payload": {"q": "Ocupación máxima"},
    },
    {
        "id": "e5",
        "tipo": "consulta",
        "expedienteId": None,
        "creadoEn": "2026-10-09T02:00:00Z",
        "payload": {"q": "sin expediente"},
    },
    {
        "id": "e6",
        "tipo": "certificado",
        "expedienteId": "exp-3",
        "creadoEn": "2026-10-09T03:00:00Z",
    },
]


def test_solo_expedientes_con_consulta_y_la_mas_reciente():
    mapa = seleccionar_ultima_consulta(EVIDENCIAS)
    assert set(mapa) == {"exp-1", "exp-2"}
    assert mapa["exp-1"]["creadoEn"] == "2026-10-08T19:48:56Z"
    assert mapa["exp-2"]["creadoEn"] == "2026-10-07T08:00:00Z"


def test_sin_registro_no_hay_enlace():
    assert seleccionar_ultima_consulta([]) == {}
    assert seleccionar_ultima_consulta(None) == {}


def test_datos_visibles_prefiere_pregunta_original_luego_q_y_resumen():
    mapa = seleccionar_ultima_consulta(EVIDENCIAS)
    assert datos_visibles(mapa["exp-1"])["pregunta"] == "Separación a lindero norte"
    assert datos_visibles(mapa["exp-2"])["pregunta"] == "Ocupación máxima"
    assert (
        datos_visibles({"tipo": "consulta", "expedienteId": "x", "resumen": "resumen viejo"})[
            "pregunta"
        ]
        == "resumen viejo"
    )
    assert datos_visibles(None) is None


def test_seleccion_pura_sin_tocar_el_sidecar(client, escenario_urbalex, urbalex_configurado):
    token = escenario_urbalex.tokens["gestor"]
    for pregunta in ("Primera consulta", "Consulta más reciente"):
        respuesta = client.post(
            "/api/evidencias",
            json={
                "tipo": "consulta",
                "expedienteId": escenario_urbalex.expediente_id,
                "resumen": pregunta,
                "payload": {"pregunta_original": pregunta},
            },
            headers=auth(token),
        )
        assert respuesta.status_code == 200, respuesta.text

    # La última evidencia es una vigencia: no debe ganar a las consultas.
    respuesta = client.post(
        "/api/evidencias",
        json={
            "tipo": "vigencia",
            "expedienteId": escenario_urbalex.expediente_id,
            "norm_id": "BOE-A-2021-20916",
        },
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text

    antes = len(urbalex_configurado.servidor.peticiones)
    lista = client.get("/api/evidencias", headers=auth(token)).json()["evidencias"]
    mapa = seleccionar_ultima_consulta(lista)
    elegida = mapa[escenario_urbalex.expediente_id]
    assert elegida["tipo"] == "consulta"
    assert datos_visibles(elegida)["pregunta"] == "Consulta más reciente"
    assert len(urbalex_configurado.servidor.peticiones) == antes
