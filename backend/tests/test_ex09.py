"""EX-09 · Estudio y datos del estudio.

La fuente es ``server.js`` (``/api/oficina/estudio`` y ``/api/estudio-datos``)
y ``oficina.js`` (``ESTUDIO_CAMPOS`` y ``pintarEstudio``). Se fija:

* el estudio es un documento por asiento: ``GET`` devuelve los ocho campos de
  ``ESTUDIO_CAMPOS`` (vacíos si no hay documento) y ``PUT`` **reemplaza** el
  documento entero, como el fichero del legacy;
* ``nombre`` es obligatorio; el resto son textos opcionales; no hay DELETE;
* ``/api/estudio-datos`` devuelve **todas** las respuestas identificadas
  (rondas archivadas + ronda vigente) y el Formulario 2, sin economía (EX-13)
  y sin códigos hardcodeados; el HTML almacenado viaja como dato JSON;
* los GET no se auditan y el PUT del estudio deja ``intent``/``result`` con
  módulo ``oficina``.

Las trazas de auditoría ya no se consultan desde la oficina: su vista vive en
``/plataforma/auditoria`` y el endpoint ``/api/oficina/trazas`` se retiró.
"""

from __future__ import annotations

from ex09_soporte import (
    CODIGO_DIAG_A,
    CODIGO_DIAG_B,
    CODIGO_F2_A,
    EMPRESA_A,
    auth,
    sembrar_respuesta_diag,
    sembrar_respuesta_f2,
)
from oficina_soporte import filas_ledger

ESTUDIO_CAMPOS = {
    "nombre": "Estudio Alfa",
    "cif": "B12345678",
    "direccion": "Calle Mayor 1",
    "telefono": "600000000",
    "email": "hola@alfa.es",
    "colegiado": "COAM-1234",
    "polizaRc": "RC-2026 / 2027",
    "iban": "ES00 0000 0000 0000 0000 0000",
}

HTML = '<img src=x onerror="window.__xss=true"><b>negrita</b>'


def _put_estudio(client, token: str, estudio: dict, **kwargs):
    return client.put(
        "/api/oficina/estudio",
        json={"estudio": estudio},
        headers=auth(token),
        **kwargs,
    )


# ---------------------------------------------------------------------------
# Estudio: documento por asiento
# ---------------------------------------------------------------------------


def test_estudio_vacio_devuelve_los_ocho_campos_sin_null_ni_asiento(client, escenario_ex09):
    respuesta = client.get(
        "/api/oficina/estudio", headers=auth(escenario_ex09.estudio_token)
    )
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert set(cuerpo["estudio"]) == set(ESTUDIO_CAMPOS)
    assert all(valor == "" for valor in cuerpo["estudio"].values())
    assert "asiento_id" not in respuesta.text
    assert "asientoId" not in respuesta.text


def test_put_y_get_del_estudio_forma_legacy(client, escenario_ex09):
    respuesta = _put_estudio(
        client, escenario_ex09.estudio_token, ESTUDIO_CAMPOS
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json() == {"ok": True}

    leido = client.get(
        "/api/oficina/estudio", headers=auth(escenario_ex09.estudio_token)
    )
    assert leido.status_code == 200
    assert leido.json()["estudio"] == ESTUDIO_CAMPOS


def test_put_reemplaza_el_documento_entero_no_fusiona(client, escenario_ex09):
    token = escenario_ex09.estudio_token
    assert _put_estudio(client, token, ESTUDIO_CAMPOS).status_code == 200

    respuesta = _put_estudio(client, token, {"nombre": "Solo el nombre"})
    assert respuesta.status_code == 200
    leido = client.get("/api/oficina/estudio", headers=auth(token)).json()["estudio"]
    assert leido["nombre"] == "Solo el nombre"
    assert leido["cif"] == ""
    assert leido["iban"] == ""


def test_estudio_exige_nombre_y_rechaza_campos_desconocidos(client, escenario_ex09):
    token = escenario_ex09.estudio_token
    assert _put_estudio(client, token, {"cif": "B1"}).status_code == 422
    assert _put_estudio(client, token, {"nombre": "   "}).status_code == 422
    assert (
        _put_estudio(client, token, {"nombre": "Alfa", "inventado": "x"}).status_code
        == 422
    )


def test_estudio_no_tiene_delete(client, escenario_ex09):
    token = escenario_ex09.estudio_token
    respuesta = client.delete(
        "/api/oficina/estudio", headers=auth(token)
    )
    assert respuesta.status_code == 405


def test_estudio_ignora_la_query_asiento(client, escenario_ex09):
    from ex09_soporte import ASIENTO_B

    _put_estudio(
        client,
        escenario_ex09.estudio_token,
        ESTUDIO_CAMPOS,
        params={"asiento": str(ASIENTO_B)},
    )
    propio = client.get(
        "/api/oficina/estudio", headers=auth(escenario_ex09.estudio_token)
    ).json()["estudio"]
    ajeno = client.get(
        "/api/oficina/estudio", headers=auth(escenario_ex09.operador_b_token)
    )
    assert propio["nombre"] == "Estudio Alfa"
    assert ajeno.status_code == 403


def test_estudio_get_no_se_audita_y_put_deja_intent_result(client, escenario_ex09):
    token = escenario_ex09.estudio_token
    antes = len(filas_ledger())
    assert client.get("/api/oficina/estudio", headers=auth(token)).status_code == 200
    assert len(filas_ledger()) == antes

    assert _put_estudio(client, token, ESTUDIO_CAMPOS).status_code == 200
    eventos = [
        fila
        for fila in filas_ledger()
        if fila["ruta"] == "/api/oficina/estudio"
    ]
    assert [fila["evento"] for fila in eventos] == ["intent", "result"]
    assert eventos[0]["estado"] is None
    assert eventos[1]["estado"] == 200
    assert {fila["modulo"] for fila in eventos} == {"oficina"}
    assert {fila["metodo"] for fila in eventos} == {"PUT"}


# ---------------------------------------------------------------------------
# /api/estudio-datos
# ---------------------------------------------------------------------------


def test_estudio_datos_vacio_sin_economia(client, escenario_ex09):
    respuesta = client.get(
        "/api/estudio-datos", headers=auth(escenario_ex09.estudio_token)
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo == {
        "ok": True,
        "diagnostico": {"archivo": [], "actual": None},
        "formulario2": None,
    }
    assert "economia" not in respuesta.text


def test_estudio_datos_archivo_actual_y_f2_sin_codigos_hardcodeados(
    client, escenario_ex09
):
    sembrar_respuesta_diag(
        CODIGO_DIAG_A,
        {
            "empresa": {"nombre": EMPRESA_A, "personas": 4},
            "contabilidad": {"facturacionAnual": 120000},
            "_meta": {
                "codigo": CODIGO_DIAG_A,
                "empresa": EMPRESA_A,
                "actualizadoEn": "2026-01-10T10:00:00.000Z",
                "completadas": 2,
            },
        },
        archivada=True,
        ronda=1,
        actualizado_en="2026-01-10T10:00:00+00:00",
    )
    sembrar_respuesta_diag(
        CODIGO_DIAG_A,
        {
            "empresa": {"nombre": EMPRESA_A, "personas": 5},
            "_meta": {
                "codigo": CODIGO_DIAG_A,
                "empresa": EMPRESA_A,
                "actualizadoEn": "2026-02-10T10:00:00.000Z",
                "completadas": 1,
            },
        },
        actualizado_en="2026-02-10T10:00:00+00:00",
    )
    # Un código arbitrario (no el FORM2 hardcodeado del legacy) también sale.
    sembrar_respuesta_diag(
        CODIGO_DIAG_B,
        {"empresa": {"nombre": "Beta"}, "_meta": {"codigo": CODIGO_DIAG_B}},
        actualizado_en="2026-03-01T10:00:00+00:00",
    )
    sembrar_respuesta_f2(
        CODIGO_F2_A,
        {
            "socios": {"retribucionObjetivo": 45000},
            "_meta": {
                "codigo": CODIGO_F2_A,
                "empresa": EMPRESA_A,
                "actualizadoEn": "2026-04-01T10:00:00.000Z",
                "completadas": 1,
            },
        },
        actualizado_en="2026-04-01T10:00:00+00:00",
    )

    respuesta = client.get(
        "/api/estudio-datos", headers=auth(escenario_ex09.estudio_token)
    )
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert "economia" not in cuerpo

    archivo = cuerpo["diagnostico"]["archivo"]
    assert len(archivo) == 1
    assert archivo[0]["ronda"] == 1
    assert archivo[0]["datos"]["empresa"]["personas"] == 4

    actual = cuerpo["diagnostico"]["actual"]
    assert actual["empresa"]["personas"] == 5
    assert cuerpo["formulario2"]["socios"]["retribucionObjetivo"] == 45000

    # El archivo no filtra la ronda vigente ni al revés.
    assert actual["empresa"]["personas"] != archivo[0]["datos"]["empresa"]["personas"]


def test_estudio_datos_devuelve_html_como_dato_json(client, escenario_ex09):
    sembrar_respuesta_diag(
        CODIGO_DIAG_A,
        {
            "herramientas": {"queFalta": HTML},
            "_meta": {"codigo": CODIGO_DIAG_A, "empresa": EMPRESA_A},
        },
    )
    respuesta = client.get(
        "/api/estudio-datos", headers=auth(escenario_ex09.estudio_token)
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["diagnostico"]["actual"]["herramientas"]["queFalta"] == HTML
