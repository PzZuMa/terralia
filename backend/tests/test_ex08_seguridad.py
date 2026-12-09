"""EX-08 · seguridad del Panel: sesión, RLS, solo lectura y LEDGER.

El panel es un GET agregado sobre las tablas de EX-04…EX-07. Se fija:

* sin sesión → 401 y usuario de plataforma (sin asiento) → 403 en las dos rutas;
* el asiento sale SIEMPRE de ``get_tenant_context``; el parámetro ``asiento`` de
  la query se ignora y RLS filtra aunque el cliente conozca identificadores;
* el panel no expone ``asiento_id`` ni datos de otro asiento;
* el HTML almacenado se devuelve como dato JSON, nunca se ejecuta;
* es solo lectura: POST/PUT/PATCH/DELETE → 404/405 y no escriben filas;
* los GET del panel no dejan eventos en el ledger.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from oficina_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    auth,
    conexion_rls,
    contar,
    filas_ledger,
)

HTML = '<img src=x onerror="window.__xss=true"><b>negrita</b>'
TABLAS = (
    "expedientes",
    "clientes",
    "encargos",
    "tareas",
    "certificaciones",
    "licencias",
    "actas",
)


def _crear(client, token: str, coleccion: str, item: dict) -> dict:
    respuesta = client.post(f"/api/oficina/{coleccion}", json={"item": item}, headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]


def _sembrar(client, token: str, sufijo: str, *, titulo_html: bool = False) -> dict:
    hoy = datetime.now(UTC).date()
    cliente = _crear(client, token, "clientes", {"nombre": f"Cliente {sufijo}"})
    expediente = _crear(
        client,
        token,
        "expedientes",
        {
            "ref": f"REF-{sufijo}",
            "titulo": HTML if titulo_html else f"Expediente {sufijo}",
            "estado": "en obra",
            "clienteId": cliente["id"],
        },
    )
    _crear(
        client,
        token,
        "encargos",
        {
            "titulo": f"Encargo {sufijo}",
            "estado": "lead",
            "importe": 1000,
            "probabilidad": 50,
        },
    )
    _crear(
        client,
        token,
        "tareas",
        {
            "titulo": f"Tarea {sufijo}",
            "vence": (hoy - timedelta(days=2)).isoformat(),
            "estado": "pendiente",
            "expedienteId": expediente["id"],
        },
    )
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": f"C-{sufijo}",
            "fecha": hoy.isoformat(),
            "importe": 250.25,
            "estado": "emitida",
            "expedienteId": expediente["id"],
        },
    )
    _crear(
        client,
        token,
        "licencias",
        {
            "expedienteId": expediente["id"],
            "tramite": f"Licencia {sufijo}",
            "estado": "presentada",
            "fechaSolicitud": (hoy - timedelta(days=70)).isoformat(),
        },
    )
    return {"cliente": cliente, "expediente": expediente}


# ---------------------------------------------------------------------------
# Sesión y asiento
# ---------------------------------------------------------------------------


def test_panel_sin_sesion_401(client, escenario_oficina):
    assert client.get("/api/panel").status_code == 401
    assert client.get("/api/estado").status_code == 401


def test_panel_usuario_de_plataforma_sin_asiento_403(client, escenario_oficina):
    headers = auth(escenario_oficina.plataforma_token)
    assert client.get("/api/panel", headers=headers).status_code == 403
    assert client.get("/api/estado", headers=headers).status_code == 403


def test_dos_asientos_solo_ven_sus_datos_y_la_query_se_ignora(client, escenario_oficina):
    a = _sembrar(client, escenario_oficina.a_gestor_token, "A")
    b = _sembrar(client, escenario_oficina.b_gestor_token, "B")

    panel_a = client.get(
        "/api/panel",
        headers=auth(escenario_oficina.a_gestor_token),
        params={"asiento": str(ASIENTO_B)},
    )
    assert panel_a.status_code == 200
    cuerpo_a = panel_a.json()
    crudo_a = json.dumps(cuerpo_a)

    assert cuerpo_a["tarjetas"]["expedientes"] == 1
    assert cuerpo_a["tarjetas"]["clientes"] == 1
    assert cuerpo_a["tarjetas"]["encargosEnJuego"] == 1
    assert [fila["id"] for fila in cuerpo_a["cobrosPendientes"]] != []
    assert all(fila["id"] == a["expediente"]["id"] for fila in cuerpo_a["enObraSinActa30d"])
    assert "REF-A" in crudo_a
    assert "REF-B" not in crudo_a
    assert b["expediente"]["id"] not in crudo_a

    panel_b = client.get(
        "/api/panel",
        headers=auth(escenario_oficina.b_gestor_token),
        params={"asiento": str(ASIENTO_A)},
    )
    assert panel_b.status_code == 200
    crudo_b = json.dumps(panel_b.json())
    assert "REF-B" in crudo_b
    assert "REF-A" not in crudo_b


def test_rls_sql_aisla_las_tablas_que_lee_el_panel(client, escenario_oficina):
    a = _sembrar(client, escenario_oficina.a_gestor_token, "A")
    b = _sembrar(client, escenario_oficina.b_gestor_token, "B")
    hoy = datetime.now(UTC).date()
    for token, datos, sufijo in (
        (escenario_oficina.a_gestor_token, a, "A"),
        (escenario_oficina.b_gestor_token, b, "B"),
    ):
        _crear(
            client,
            token,
            "actas",
            {
                "fecha": hoy.isoformat(),
                "expedienteId": datos["expediente"]["id"],
                "resumen": f"Acta {sufijo}",
            },
        )

    for asiento in (ASIENTO_A, ASIENTO_B):
        with conexion_rls(asiento) as cursor:
            for tabla in TABLAS:
                cursor.execute(f"SELECT count(*) FROM {tabla}")
                assert cursor.fetchone()[0] == 1, (asiento, tabla)


# ---------------------------------------------------------------------------
# Solo lectura y ledger
# ---------------------------------------------------------------------------


def test_panel_no_escribe_y_sus_get_no_se_auditan(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    _sembrar(client, token, "A")
    antes_tablas = {tabla: contar(tabla) for tabla in TABLAS}
    antes_ledger = len(filas_ledger())

    assert client.get("/api/panel", headers=auth(token)).status_code == 200
    assert client.get("/api/estado", headers=auth(token)).status_code == 200
    assert {tabla: contar(tabla) for tabla in TABLAS} == antes_tablas
    assert len(filas_ledger()) == antes_ledger


def test_metodos_de_escritura_sobre_el_panel_no_escriben(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    _sembrar(client, token, "A")
    antes = {tabla: contar(tabla) for tabla in TABLAS}

    for ruta in ("/api/panel", "/api/estado"):
        for metodo in ("post", "put", "patch", "delete"):
            respuesta = getattr(client, metodo)(ruta, headers=auth(token))
            assert respuesta.status_code in (404, 405), (ruta, metodo, respuesta.text)

    assert {tabla: contar(tabla) for tabla in TABLAS} == antes


# ---------------------------------------------------------------------------
# Datos devueltos
# ---------------------------------------------------------------------------


def test_panel_no_expone_el_asiento_en_la_respuesta(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    _sembrar(client, token, "A")
    crudo = json.dumps(client.get("/api/panel", headers=auth(token)).json())

    assert "asiento_id" not in crudo
    assert "asientoId" not in crudo
    assert "asiento" not in crudo.lower()


def test_html_almacenado_se_devuelve_como_dato_json(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    _sembrar(client, token, "XSS", titulo_html=True)

    respuesta = client.get("/api/panel", headers=auth(token))
    assert respuesta.status_code == 200
    panel = respuesta.json()

    assert panel["enObraSinActa30d"][0]["titulo"] == HTML
    assert panel["indicadores"]["riesgos"]["conteos"]["expedientesEnObraSinActa30d"] == 1


def test_asiento_vacio_responde_ceros_y_tasa_exito_null(client, escenario_oficina):
    respuesta = client.get("/api/panel", headers=auth(escenario_oficina.a_gestor_token))
    assert respuesta.status_code == 200
    panel = respuesta.json()

    assert panel["tarjetas"] == {
        "expedientes": 0,
        "enObra": 0,
        "clientes": 0,
        "encargosEnJuego": 0,
        "ponderado": 0,
    }
    assert panel["tareas"]["abiertas"] == 0
    assert panel["tareas"]["lista"] == []
    assert panel["cobros"]["totalPendiente"] == 0.0
    assert panel["encargos"]["tasaExito"] is None
    assert panel["certificacionesPorMes"] == []
