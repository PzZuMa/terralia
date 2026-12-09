"""EX-09 · Formularios públicos (diagnóstico y Formulario 2).

Fuente: ``server.js`` (``/api/diagnostico/*`` y ``/api/formulario2/*``),
``diagnostico.html`` y ``formulario2.html`` (las ocho secciones son datos de
contrato) y ``vigilancia.js``.

Decisiones fijadas aquí:

* login propio con código (trim + mayúsculas) y token de 24 h con ``type``
  distinto de ``access``/``refresh``; un token de plataforma no vale en el
  formulario ni el del formulario en la plataforma;
* el código de las rutas de datos sale **siempre** del token
  (``X-Diag-Session`` / ``X-F2-Session``), nunca del cuerpo ni de la query;
* guardado por sección con merge que reemplaza la sección; ``_meta`` con
  código, empresa, fecha UTC y secciones completadas;
* «sección completada» = al menos un valor no vacío (criterio del legacy en
  F2), no el conteo por claves del legacy en diagnóstico; la diferencia queda
  documentada y fijada en test;
* admin solo en diagnóstico; ``/api/formulario2/admin`` no existe (404), como
  en la fuente;
* cada intento de login escribe una fila append-only en ``formulario_accesos``;
  el código nunca se guarda en el ledger;
* los GET no se auditan; login y PUT dejan intent/result con el módulo real.
"""

from __future__ import annotations

import json
from datetime import datetime

from ex09_soporte import (
    CODIGO_DIAG_A,
    CODIGO_DIAG_ADMIN,
    CODIGO_DIAG_B,
    CODIGO_F2_A,
    EMPRESA_A,
    EMPRESA_B,
    SECCIONES_DIAG,
    SECCIONES_F2,
    auth,
    filas_accesos,
    headers_diag,
    headers_f2,
    ledger_crudo,
    sembrar_codigos,
    sembrar_respuesta_diag,
    sembrar_respuesta_f2,
)
from oficina_soporte import filas_ledger

from app.core.security import decode_token


def _login_diag(client, codigo: str = CODIGO_DIAG_A):
    return client.post("/api/diagnostico/login", json={"codigo": codigo})


def _login_f2(client, codigo: str = CODIGO_F2_A):
    return client.post("/api/formulario2/login", json={"codigo": codigo})


def _token_diag(client, codigo: str = CODIGO_DIAG_A) -> str:
    respuesta = _login_diag(client, codigo)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["token"]


def _token_f2(client, codigo: str = CODIGO_F2_A) -> str:
    respuesta = _login_f2(client, codigo)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["token"]


def _put_diag(client, token: str, seccion: str, datos: dict):
    return client.put(
        "/api/diagnostico/datos",
        json={"seccion": seccion, "datos": datos},
        headers=headers_diag(token),
    )


def _put_f2(client, token: str, seccion: str, datos: dict):
    return client.put(
        "/api/formulario2/datos",
        json={"seccion": seccion, "datos": datos},
        headers=headers_f2(token),
    )


def _meta_de(datos: dict) -> dict:
    meta = datos["_meta"]
    datetime.fromisoformat(meta["actualizadoEn"].replace("Z", "+00:00"))
    return meta


# ---------------------------------------------------------------------------
# Login y tokens
# ---------------------------------------------------------------------------


def test_login_diagnostico_devuelve_token_empresa_sin_rol(client, escenario_ex09):
    sembrar_codigos()
    respuesta = _login_diag(client)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["empresa"] == EMPRESA_A
    assert "rol" not in cuerpo

    payload = decode_token(cuerpo["token"], expected_type="diag")
    assert payload is not None
    assert payload["sub"] == CODIGO_DIAG_A
    assert payload["exp"] - payload["iat"] == 24 * 3600
    assert decode_token(cuerpo["token"], expected_type="access") is None


def test_login_formulario2_devuelve_token_empresa_y_rol(client, escenario_ex09):
    sembrar_codigos()
    respuesta = _login_f2(client)
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["empresa"] == EMPRESA_A
    assert cuerpo["rol"] == "empresa"

    payload = decode_token(cuerpo["token"], expected_type="f2")
    assert payload is not None
    assert payload["sub"] == CODIGO_F2_A
    assert payload["exp"] - payload["iat"] == 24 * 3600
    assert decode_token(cuerpo["token"], expected_type="access") is None


def test_login_normaliza_el_codigo(client, escenario_ex09):
    sembrar_codigos()
    respuesta = _login_diag(client, f"  {CODIGO_DIAG_A.lower()}  ")
    assert respuesta.status_code == 200
    assert respuesta.json()["empresa"] == EMPRESA_A

    respuesta_f2 = _login_f2(client, f" {CODIGO_F2_A.lower()} ")
    assert respuesta_f2.status_code == 200


def test_login_con_codigo_invalido_401_y_codigo_estable(client, escenario_ex09):
    sembrar_codigos()
    diag = _login_diag(client, "DIAG-NO-EXISTE")
    assert diag.status_code == 401
    assert diag.json() == {"ok": False, "error": "CODIGO_DIAG_INVALIDO"}

    f2 = _login_f2(client, "F2-NO-EXISTE")
    assert f2.status_code == 401
    assert f2.json() == {"ok": False, "error": "CODIGO_F2_INVALIDO"}


def test_tokens_de_plataforma_y_formulario_no_se_cruzan(client, escenario_ex09):
    sembrar_codigos()
    token_diag = _token_diag(client)

    # El token de plataforma no vale en el formulario...
    assert (
        client.get(
            "/api/diagnostico/datos",
            headers=headers_diag(escenario_ex09.estudio_token),
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/formulario2/datos", headers=headers_f2(escenario_ex09.estudio_token)
        ).status_code
        == 401
    )
    # ...ni el del formulario en la plataforma.
    assert (
        client.get(
            "/api/panel", headers={"Authorization": f"Bearer {token_diag}"}
        ).status_code
        == 401
    )


def test_las_rutas_de_datos_exigen_la_cabecera_y_la_query_no_vale(
    client, escenario_ex09
):
    sembrar_codigos()
    token = _token_diag(client)
    assert client.get("/api/diagnostico/datos").status_code == 401
    assert (
        client.get("/api/diagnostico/datos", params={"s": token}).status_code == 401
    )

    token_f2 = _token_f2(client)
    assert client.get("/api/formulario2/datos").status_code == 401
    assert (
        client.get("/api/formulario2/datos", params={"s": token_f2}).status_code == 401
    )


# ---------------------------------------------------------------------------
# Guardado por sección y _meta
# ---------------------------------------------------------------------------


def test_put_y_get_por_seccion_con_meta(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client)

    respuesta = _put_diag(client, token, "empresa", {"nombre": EMPRESA_A, "cif": "B1"})
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json() == {"ok": True, "completadas": 1}

    leido = client.get("/api/diagnostico/datos", headers=headers_diag(token))
    assert leido.status_code == 200
    cuerpo = leido.json()
    assert cuerpo["ok"] is True
    assert cuerpo["empresa"] == EMPRESA_A
    assert cuerpo["datos"]["empresa"] == {"nombre": EMPRESA_A, "cif": "B1"}
    meta = _meta_de(cuerpo["datos"])
    assert meta["codigo"] == CODIGO_DIAG_A
    assert meta["empresa"] == EMPRESA_A
    assert meta["completadas"] == 1


def test_merge_por_seccion_reemplaza_solo_esa_seccion(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client)
    _put_diag(client, token, "empresa", {"nombre": "Alfa", "cif": "B1"})
    _put_diag(client, token, "equipo", {"arquitectos": 2})

    _put_diag(client, token, "empresa", {"nombre": "Alfa 2"})
    datos = client.get("/api/diagnostico/datos", headers=headers_diag(token)).json()[
        "datos"
    ]
    assert datos["empresa"] == {"nombre": "Alfa 2"}
    assert datos["equipo"] == {"arquitectos": 2}


def test_seccion_completada_es_al_menos_un_valor_no_vacio(client, escenario_ex09):
    sembrar_codigos()
    token = _token_f2(client)

    # Valores vacíos (cadena, null, lista vacía) no cuentan.
    _put_f2(
        client,
        token,
        "estudio",
        {"telefono": "", "email": None, "colegio": []},
    )
    assert client.get("/api/formulario2/datos", headers=headers_f2(token)).json()[
        "datos"
    ]["_meta"]["completadas"] == 0

    # false y 0 sí son valores; una cadena con texto también.
    _put_f2(client, token, "socios", {"retribucionObjetivo": 0})
    _put_f2(client, token, "gastos", {"alquiler": False})
    _put_f2(client, token, "precios", {"valorHora": "50"})
    datos = client.get("/api/formulario2/datos", headers=headers_f2(token)).json()[
        "datos"
    ]
    assert datos["_meta"]["completadas"] == 3

    # Reemplazar la sección por vacío la descuenta.
    _put_f2(client, token, "socios", {"retribucionObjetivo": ""})
    datos = client.get("/api/formulario2/datos", headers=headers_f2(token)).json()[
        "datos"
    ]
    assert datos["_meta"]["completadas"] == 2


def test_meta_actualizado_en_es_utc_y_avanza(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client)
    _put_diag(client, token, "empresa", {"nombre": "Alfa"})
    primero = _meta_de(
        client.get("/api/diagnostico/datos", headers=headers_diag(token)).json()["datos"]
    )["actualizadoEn"]
    _put_diag(client, token, "empresa", {"nombre": "Alfa 2"})
    segundo = _meta_de(
        client.get("/api/diagnostico/datos", headers=headers_diag(token)).json()["datos"]
    )["actualizadoEn"]
    assert primero != segundo
    assert primero.endswith("Z")
    assert segundo.endswith("Z")


# ---------------------------------------------------------------------------
# Validación de cuerpos
# ---------------------------------------------------------------------------


def test_payload_invalido_400_y_codigo_estable(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client)
    token_f2 = _token_f2(client)

    casos = (
        ({"datos": {}}, "DIAG_INVALIDO"),
        ({"seccion": "empresa", "datos": []}, "DIAG_INVALIDO"),
        ({"seccion": "empresa", "datos": "texto"}, "DIAG_INVALIDO"),
        ({"seccion": "no-existe", "datos": {}}, "DIAG_INVALIDO"),
    )
    for cuerpo, error in casos:
        respuesta = client.put(
            "/api/diagnostico/datos", json=cuerpo, headers=headers_diag(token)
        )
        assert respuesta.status_code == 400, (cuerpo, respuesta.text)
        assert respuesta.json() == {"ok": False, "error": error}

    for cuerpo in (
        {"seccion": "estudio", "datos": []},
        {"seccion": "no-existe", "datos": {}},
        {"datos": {}},
    ):
        respuesta = client.put(
            "/api/formulario2/datos", json=cuerpo, headers=headers_f2(token_f2)
        )
        assert respuesta.status_code == 400, (cuerpo, respuesta.text)
        assert respuesta.json() == {"ok": False, "error": "F2_INVALIDO"}


def test_rechaza_claves_peligrosas_y_tipos_no_permitidos(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client)

    for datos in (
        {"__proto__": {"x": 1}},
        {"constructor": "x"},
        {"_meta": {"codigo": "OTRO"}},
        {"anidado": {"a": 1}},
        {"lista": [{"a": 1}]},
    ):
        respuesta = _put_diag(client, token, "empresa", datos)
        assert respuesta.status_code == 400, (datos, respuesta.text)
        assert respuesta.json()["error"] == "DIAG_INVALIDO"

    # Tipos permitidos: texto, número, booleano, null y listas de escalares.
    respuesta = _put_diag(
        client,
        token,
        "equipo",
        {
            "texto": "ok",
            "entero": 2,
            "decimal": 2.5,
            "booleano": True,
            "nulo": None,
            "lista": ["a", 1, False],
        },
    )
    assert respuesta.status_code == 200, respuesta.text


def test_tope_de_tres_megas_por_seccion(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client)
    respuesta = _put_diag(client, token, "gestion", {"comentario": "x" * (3 * 1024 * 1024)})
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "ITEM_DEMASIADO_GRANDE"


# ---------------------------------------------------------------------------
# Aislamiento entre códigos
# ---------------------------------------------------------------------------


def test_un_codigo_no_lee_ni_escribe_los_datos_de_otro(client, escenario_ex09):
    sembrar_codigos()
    sembrar_respuesta_diag(
        CODIGO_DIAG_B,
        {
            "empresa": {"nombre": "Beta"},
            "_meta": {"codigo": CODIGO_DIAG_B, "empresa": EMPRESA_B},
        },
    )
    token_a = _token_diag(client, CODIGO_DIAG_A)

    leido = client.get("/api/diagnostico/datos", headers=headers_diag(token_a)).json()
    assert leido["datos"] == {}
    assert "Beta" not in json.dumps(leido)

    _put_diag(client, token_a, "empresa", {"nombre": "Alfa"})
    datos_b = client.get(
        "/api/diagnostico/datos",
        headers=headers_diag(_token_diag(client, CODIGO_DIAG_B)),
        params={"codigo": CODIGO_DIAG_A},
    ).json()["datos"]
    assert datos_b["empresa"] == {"nombre": "Beta"}
    assert datos_b["_meta"]["codigo"] == CODIGO_DIAG_B


def test_el_codigo_del_cuerpo_o_de_la_query_no_manda(client, escenario_ex09):
    sembrar_codigos()
    token_a = _token_diag(client, CODIGO_DIAG_A)
    respuesta = client.put(
        "/api/diagnostico/datos",
        json={
            "codigo": CODIGO_DIAG_B,
            "seccion": "empresa",
            "datos": {"nombre": "Alfa"},
        },
        headers=headers_diag(token_a),
    )
    assert respuesta.status_code == 200

    leido_b = client.get(
        "/api/diagnostico/datos",
        headers=headers_diag(_token_diag(client, CODIGO_DIAG_B)),
        params={"codigo": CODIGO_DIAG_A},
    ).json()
    assert leido_b["datos"] == {}

    leido_a = client.get(
        "/api/diagnostico/datos",
        headers=headers_diag(token_a),
        params={"codigo": CODIGO_DIAG_B},
    ).json()
    assert leido_a["datos"]["empresa"] == {"nombre": "Alfa"}


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------


def test_admin_diagnostico_lista_todas_las_respuestas(client, escenario_ex09):
    sembrar_codigos()
    sembrar_respuesta_diag(
        CODIGO_DIAG_A,
        {
            "empresa": {"nombre": "Alfa"},
            "_meta": {"codigo": CODIGO_DIAG_A, "empresa": EMPRESA_A},
        },
    )
    sembrar_respuesta_diag(
        CODIGO_DIAG_B,
        {
            "empresa": {"nombre": "Beta"},
            "_meta": {"codigo": CODIGO_DIAG_B, "empresa": EMPRESA_B},
        },
    )
    token_admin = _token_diag(client, CODIGO_DIAG_ADMIN)
    respuesta = client.get("/api/diagnostico/admin", headers=headers_diag(token_admin))
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    codigos = {fila["codigo"] for fila in cuerpo["diagnosticos"]}
    assert codigos == {CODIGO_DIAG_A, CODIGO_DIAG_B}
    for fila in cuerpo["diagnosticos"]:
        assert set(fila) == {
            "codigo",
            "empresa",
            "completadas",
            "actualizadoEn",
            "datos",
        }
        assert fila["completadas"] == 1
        assert fila["datos"]["empresa"]["nombre"] in {"Alfa", "Beta"}


def test_admin_diagnostico_solo_para_codigo_admin(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client, CODIGO_DIAG_A)
    respuesta = client.get("/api/diagnostico/admin", headers=headers_diag(token))
    assert respuesta.status_code == 403
    assert respuesta.json() == {"ok": False, "error": "NO_ADMIN"}


def test_formulario2_admin_no_existe(client, escenario_ex09):
    sembrar_codigos()
    token = _token_f2(client)
    assert (
        client.get("/api/formulario2/admin", headers=headers_f2(token)).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# Vigilancia
# ---------------------------------------------------------------------------


def test_vigilancia_diagnostico_detalle_progreso_y_accesos(client, escenario_ex09):
    sembrar_codigos()
    sembrar_respuesta_diag(
        CODIGO_DIAG_A,
        {
            "empresa": {"nombre": "Alfa", "personas": 4},
            "equipo": {"arquitectos": ""},
            "contabilidad": {"facturacionAnual": 120000, "gastoMensual": 8000},
            "honorarios": {
                "metodoHonorarios": "Por horas",
                "comentarioFinal": "Gracias",
            },
            "actividades": {"actividadPrincipal": "Obra nueva"},
            "herramientas": {"cad": "AutoCAD", "queFalta": "BIM"},
            "_meta": {
                "codigo": CODIGO_DIAG_A,
                "empresa": EMPRESA_A,
                "actualizadoEn": "2026-05-01T10:00:00.000Z",
            },
        },
        actualizado_en="2026-05-01T10:00:00+00:00",
    )
    sembrar_respuesta_diag(
        CODIGO_DIAG_B,
        {
            "empresa": {"nombre": "Beta", "personas": 2},
            "_meta": {
                "codigo": CODIGO_DIAG_B,
                "empresa": EMPRESA_B,
                "actualizadoEn": "2026-06-01T10:00:00.000Z",
            },
        },
        actualizado_en="2026-06-01T10:00:00+00:00",
    )
    _login_diag(client, CODIGO_DIAG_A)
    _login_diag(client, "DIAG-NO-EXISTE")

    respuesta = client.get(
        "/api/diagnostico/vigilancia", headers=auth(escenario_ex09.estudio_token)
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()

    assert [fila["codigo"] for fila in cuerpo["diagnosticos"]] == [
        CODIGO_DIAG_B,
        CODIGO_DIAG_A,
    ]
    fila = next(
        item for item in cuerpo["diagnosticos"] if item["codigo"] == CODIGO_DIAG_A
    )
    assert fila["empresa"] == EMPRESA_A
    assert fila["seccionesCompletadas"] == 5
    assert fila["totalSecciones"] == 8
    assert fila["ultimaActividad"] == "2026-05-01T10:00:00.000Z"
    assert fila["detalle"] == {
        "nombre": "Alfa",
        "personas": 4,
        "facturacion": 120000,
        "gastoMensual": 8000,
        "metodoHonorarios": "Por horas",
        "actividadPrincipal": "Obra nueva",
        "herramientas": "AutoCAD",
        "queFalta": "BIM",
        "comentarioFinal": "Gracias",
    }
    assert fila["camposPorSeccion"] == {
        "empresa": 2,
        "equipo": 0,
        "contabilidad": 2,
        "honorarios": 2,
        "actividades": 1,
        "herramientas": 2,
    }
    assert fila["datosCompletos"]["empresa"]["nombre"] == "Alfa"

    # Accesos: los dos intentos, el más reciente primero.
    assert len(cuerpo["accesos"]) == 2
    assert cuerpo["accesos"][0]["ok"] is False
    assert cuerpo["accesos"][1]["ok"] is True
    assert cuerpo["accesos"][1]["codigo"] == CODIGO_DIAG_A
    assert set(cuerpo["accesos"][1]) >= {"t", "codigo", "ok", "empresa"}


def test_vigilancia_vacia_devuelve_listas_vacias(client, escenario_ex09):
    diag = client.get(
        "/api/diagnostico/vigilancia",
        headers=auth(escenario_ex09.estudio_token),
    )
    assert diag.status_code == 200
    assert diag.json() == {"ok": True, "diagnosticos": [], "accesos": []}

    f2 = client.get(
        "/api/formulario2/vigilancia", headers=auth(escenario_ex09.estudio_token)
    )
    assert f2.status_code == 200
    assert f2.json() == {"ok": True, "formularios": []}


def test_vigilancia_formulario2_campos_del_legacy(client, escenario_ex09):
    sembrar_codigos()
    sembrar_respuesta_f2(
        CODIGO_F2_A,
        {
            "socios": {"retribucionObjetivo": 45000},
            "expedientes": {"pendienteCobro": 12000},
            "precios": {"valorHora": 55},
            "gastos": {"alquiler": ""},
            "_meta": {
                "codigo": CODIGO_F2_A,
                "empresa": EMPRESA_A,
                "actualizadoEn": "2026-07-01T10:00:00.000Z",
            },
        },
        actualizado_en="2026-07-01T10:00:00+00:00",
    )
    respuesta = client.get(
        "/api/formulario2/vigilancia", headers=auth(escenario_ex09.estudio_token)
    )
    assert respuesta.status_code == 200
    formularios = respuesta.json()["formularios"]
    assert len(formularios) == 1
    fila = formularios[0]
    assert fila == {
        "codigo": CODIGO_F2_A,
        "empresa": EMPRESA_A,
        "seccionesCompletadas": 3,
        "totalSecciones": 8,
        "ultimaActividad": "2026-07-01T10:00:00.000Z",
        "retribucionObjetivo": 45000,
        "pendienteCobro": 12000,
        "valorHora": 55,
    }


# ---------------------------------------------------------------------------
# Accesos y ledger
# ---------------------------------------------------------------------------


def test_cada_intento_de_login_escribe_un_acceso_append_only(client, escenario_ex09):
    sembrar_codigos()
    _login_diag(client, CODIGO_DIAG_A)
    _login_diag(client, "DIAG-MAL")
    _login_f2(client, CODIGO_F2_A)

    diag = filas_accesos("diagnostico")
    assert len(diag) == 2
    assert diag[0]["codigo"] == CODIGO_DIAG_A
    assert diag[0]["ok"] is True
    assert diag[0]["empresa"] == EMPRESA_A
    assert diag[1]["ok"] is False
    assert diag[1]["empresa"] is None

    f2 = filas_accesos("formulario2")
    assert len(f2) == 1
    assert f2[0]["codigo"] == CODIGO_F2_A
    assert f2[0]["ok"] is True


def test_el_codigo_no_se_escribe_en_el_ledger(client, escenario_ex09):
    sembrar_codigos()
    _login_diag(client, CODIGO_DIAG_A)
    _login_diag(client, "DIAG-MAL")
    _login_f2(client, CODIGO_F2_A)

    crudo = json.dumps(ledger_crudo(), default=str)
    assert CODIGO_DIAG_A not in crudo
    assert CODIGO_F2_A not in crudo
    assert "DIAG-MAL" not in crudo


def test_login_y_put_se_auditan_con_su_modulo_y_estado_real(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client)
    _put_diag(client, token, "empresa", {"nombre": "Alfa"})

    login = [
        fila
        for fila in filas_ledger()
        if fila["ruta"] == "/api/diagnostico/login"
    ]
    assert [fila["evento"] for fila in login] == ["intent", "result"]
    assert login[0]["estado"] is None
    assert login[1]["estado"] == 200
    assert {fila["modulo"] for fila in login} == {"diagnostico"}

    put = [
        fila
        for fila in filas_ledger()
        if fila["ruta"] == "/api/diagnostico/datos" and fila["metodo"] == "PUT"
    ]
    assert [fila["evento"] for fila in put] == ["intent", "result"]
    assert put[1]["estado"] == 200
    assert {fila["modulo"] for fila in put} == {"diagnostico"}

    # Un login fallido también deja el estado real.
    _login_f2(client, "F2-MAL")
    fallido = [
        fila
        for fila in filas_ledger()
        if fila["ruta"] == "/api/formulario2/login"
        and fila["evento"] == "result"
    ]
    assert fallido[-1]["estado"] == 401
    assert fallido[-1]["modulo"] == "formulario2"


def test_los_get_de_los_formularios_no_se_auditan(client, escenario_ex09):
    sembrar_codigos()
    token = _token_diag(client)
    token_f2 = _token_f2(client)
    antes = len(filas_ledger())
    assert (
        client.get("/api/diagnostico/datos", headers=headers_diag(token)).status_code
        == 200
    )
    assert (
        client.get("/api/formulario2/datos", headers=headers_f2(token_f2)).status_code
        == 200
    )
    assert len(filas_ledger()) == antes


def test_las_ocho_secciones_son_el_contrato(client, escenario_ex09):
    # Las secciones válidas son exactamente las ocho transcritas del HTML.
    assert len(SECCIONES_DIAG) == len(set(SECCIONES_DIAG)) == 8
    assert len(SECCIONES_F2) == len(set(SECCIONES_F2)) == 8
    sembrar_codigos()
    token = _token_diag(client)
    for seccion in SECCIONES_DIAG:
        assert _put_diag(client, token, seccion, {"campo": "x"}).status_code == 200
    datos = client.get("/api/diagnostico/datos", headers=headers_diag(token)).json()[
        "datos"
    ]
    assert {clave for clave in datos if clave != "_meta"} == set(SECCIONES_DIAG)
    assert datos["_meta"]["completadas"] == 8
