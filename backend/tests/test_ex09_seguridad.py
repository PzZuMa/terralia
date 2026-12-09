"""EX-09 · seguridad: roles, RLS, privilegios, aislamiento y ledger.

Divergencia deliberada y documentada respecto al legacy: ``esInterno`` dejaba
entrar a estudio, gestor, **socio y técnico**. El plan manda que los datos del
estudio sean solo ``estudio``/``gestor``; aquí socio, técnico, delineante y
operator reciben 403 ``SOLO_ESTUDIO_TITULAR``. Se fija con test porque ese bug
se cazó una vez en el sistema anterior.

También se fija:

* el asiento de las rutas de oficina sale de la sesión y la query ``asiento``
  se ignora; ninguna respuesta expone ``asiento_id``;
* ``estudio_datos`` lleva RLS por asiento con SELECT/INSERT/UPDATE y sin
  DELETE ni TRUNCATE para ``terralia_app``;
* las tablas globales (códigos, respuestas y accesos) no llevan RLS, así que
  su filtro por código es explícito; ``terralia_app`` tiene exactamente los
  privilegios que fija el plan;
* los GET no se auditan; las mutaciones dejan intent/result con el estado real
  y el módulo correcto, sin cuerpos ni códigos;
* un token de formulario no vale en la plataforma y viceversa.
"""

from __future__ import annotations

import json

import pytest
from ex09_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    CODIGO_DIAG_A,
    CODIGO_DIAG_B,
    CODIGO_F2_A,
    EMPRESA_A,
    auth,
    filas_accesos,
    headers_diag,
    ledger_crudo,
    sembrar_codigos,
    sembrar_respuesta_diag,
)
from oficina_soporte import (
    GESTOR_A,
    conexion_rls,
    conexion_rol,
    contar,
    filas_ledger,
)
from psycopg2 import errors

RUTAS_ESTUDIO = (
    "/api/oficina/estudio",
    "/api/estudio-datos",
    "/api/diagnostico/vigilancia",
    "/api/formulario2/vigilancia",
)

ROLES_SIN_ACCESO = (
    ("socio_token", "socio"),
    ("delineante_token", "delineante"),
    ("tecnico_token", "tecnico"),
    ("operador_token", "operator"),
)


def _error(respuesta) -> str:
    return respuesta.json().get("error", "")


# ---------------------------------------------------------------------------
# Matriz de roles
# ---------------------------------------------------------------------------


def test_rutas_del_estudio_sin_sesion_401(client, escenario_ex09):
    for ruta in RUTAS_ESTUDIO:
        assert client.get(ruta).status_code == 401, ruta


def test_usuario_de_plataforma_sin_asiento_403(client, escenario_ex09):
    headers = auth(escenario_ex09.plataforma_token)
    for ruta in RUTAS_ESTUDIO:
        respuesta = client.get(ruta, headers=headers)
        assert respuesta.status_code == 403, ruta


def test_solo_estudio_y_gestor_ven_los_datos_del_estudio(client, escenario_ex09):
    for atributo in ("estudio_token", "gestor_token"):
        headers = auth(getattr(escenario_ex09, atributo))
        for ruta in RUTAS_ESTUDIO:
            respuesta = client.get(ruta, headers=headers)
            assert respuesta.status_code == 200, (atributo, ruta, respuesta.text)

    for atributo, _rol in ROLES_SIN_ACCESO:
        headers = auth(getattr(escenario_ex09, atributo))
        for ruta in RUTAS_ESTUDIO:
            respuesta = client.get(ruta, headers=headers)
            assert respuesta.status_code == 403, (atributo, ruta)
            assert _error(respuesta) == "SOLO_ESTUDIO_TITULAR", (atributo, ruta)

    # El PUT del estudio también está restringido, no solo la lectura.
    for atributo, _rol in ROLES_SIN_ACCESO:
        token = getattr(escenario_ex09, atributo)
        respuesta = client.put(
            "/api/oficina/estudio",
            json={"estudio": {"nombre": "Intruso"}},
            headers=auth(token),
        )
        assert respuesta.status_code == 403, atributo
        assert _error(respuesta) == "SOLO_ESTUDIO_TITULAR"

    # Y no se ha escrito nada.
    propio = client.get(
        "/api/oficina/estudio", headers=auth(escenario_ex09.gestor_token)
    ).json()["estudio"]
    assert propio["nombre"] == ""


# ---------------------------------------------------------------------------
# Asiento: sesión, no query
# ---------------------------------------------------------------------------


def test_el_asiento_sale_de_la_sesion_y_no_de_la_query(client, escenario_ex09):
    token_a = escenario_ex09.gestor_token
    token_b = escenario_ex09.operador_b_token

    client.put(
        "/api/oficina/estudio",
        json={"estudio": {"nombre": "Estudio A"}},
        headers=auth(token_a),
        params={"asiento": str(ASIENTO_B)},
    )
    a = client.get(
        "/api/oficina/estudio",
        headers=auth(token_a),
        params={"asiento": str(ASIENTO_B)},
    ).json()["estudio"]
    assert a["nombre"] == "Estudio A"

    # El asiento B no tiene estudio (y su usuario no puede leerlo: rol).
    respuesta_b = client.get(
        "/api/oficina/estudio",
        headers=auth(token_b),
        params={"asiento": str(ASIENTO_A)},
    )
    assert respuesta_b.status_code == 403

    # RLS a nivel SQL: cada asiento ve su propia fila y solo la suya.
    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT nombre FROM estudio_datos")
        assert [fila[0] for fila in cursor.fetchall()] == ["Estudio A"]
    with conexion_rls(ASIENTO_B) as cursor:
        cursor.execute("SELECT count(*) FROM estudio_datos")
        assert cursor.fetchone()[0] == 0


def test_las_respuestas_no_exponen_asiento_id(client, escenario_ex09):
    token = escenario_ex09.gestor_token
    client.put(
        "/api/oficina/estudio",
        json={"estudio": {"nombre": "Alfa"}},
        headers=auth(token),
    )
    client.post("/api/oficina/clientes", json={"item": {"nombre": "C"}}, headers=auth(token))
    sembrar_respuesta_diag(
        CODIGO_DIAG_A,
        {"empresa": {"nombre": "Alfa"}, "_meta": {"codigo": CODIGO_DIAG_A}},
    )
    sembrar_codigos()

    cuerpos = [
        client.get("/api/oficina/estudio", headers=auth(token)).text,
        client.get("/api/estudio-datos", headers=auth(token)).text,
        client.get(
            "/api/diagnostico/vigilancia", headers=auth(token)
        ).text,
    ]
    for cuerpo in cuerpos:
        assert "asiento_id" not in cuerpo
        assert "asientoId" not in cuerpo
        assert str(ASIENTO_A) not in cuerpo


# ---------------------------------------------------------------------------
# RLS y privilegios de estudio_datos
# ---------------------------------------------------------------------------


def test_rls_de_estudio_datos_impide_ver_o_mover_lo_ajeno(client, escenario_ex09):
    client.put(
        "/api/oficina/estudio",
        json={"estudio": {"nombre": "A"}},
        headers=auth(escenario_ex09.gestor_token),
    )
    # Sembrar B como propietario (la API no deja a un operator escribir).
    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            """
            INSERT INTO estudio_datos (asiento_id, nombre, cif, direccion, telefono,
                                       email, colegiado, poliza_rc, iban,
                                       creado_en, actualizado_en)
            VALUES (%s, 'B', '', '', '', '', '', '', '', now(), now())
            """,
            (str(ASIENTO_B),),
        )

    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT count(*) FROM estudio_datos")
        assert cursor.fetchone()[0] == 1
        cursor.execute("SELECT nombre FROM estudio_datos")
        assert cursor.fetchone()[0] == "A"
        cursor.execute(
            "UPDATE estudio_datos SET nombre = 'MOVED' WHERE asiento_id = %s",
            (str(ASIENTO_B),),
        )
        assert cursor.rowcount == 0

    with conexion_rls(ASIENTO_B) as cursor:
        cursor.execute("SELECT nombre FROM estudio_datos")
        assert cursor.fetchone()[0] == "B"

    # Insertar una fila de otro asiento con contexto A viola la política.
    with pytest.raises(errors.InsufficientPrivilege):
        with conexion_rls(ASIENTO_A) as cursor:
            cursor.execute(
                """
                INSERT INTO estudio_datos (asiento_id, nombre, cif, direccion,
                                           telefono, email, colegiado, poliza_rc,
                                           iban, creado_en, actualizado_en)
                VALUES (%s, 'X', '', '', '', '', '', '', '', now(), now())
                """,
                (str(ASIENTO_B),),
            )

    # Sin contexto no se ve nada.
    with conexion_rls(None) as cursor:
        cursor.execute("SELECT count(*) FROM estudio_datos")
        assert cursor.fetchone()[0] == 0


def test_privilegios_de_estudio_datos(client, escenario_ex09):
    token = escenario_ex09.gestor_token
    client.put(
        "/api/oficina/estudio",
        json={"estudio": {"nombre": "A"}},
        headers=auth(token),
    )
    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT count(*) FROM estudio_datos")
        assert cursor.fetchone()[0] == 1
        cursor.execute("UPDATE estudio_datos SET nombre = nombre")
        assert cursor.rowcount == 1
    with pytest.raises(errors.InsufficientPrivilege):
        with conexion_rol("terralia_app") as cursor:
            cursor.execute("DELETE FROM estudio_datos")
    with pytest.raises(errors.InsufficientPrivilege):
        with conexion_rol("terralia_app") as cursor:
            cursor.execute("TRUNCATE TABLE estudio_datos")


# ---------------------------------------------------------------------------
# Privilegios de las tablas globales
# ---------------------------------------------------------------------------


def test_codigos_solo_lectura_para_la_app(client, escenario_ex09):
    sembrar_codigos()
    with conexion_rol("terralia_app") as cursor:
        cursor.execute("SELECT count(*) FROM diagnostico_codigos")
        assert cursor.fetchone()[0] >= 1
        cursor.execute("SELECT count(*) FROM formulario2_codigos")
        assert cursor.fetchone()[0] >= 1
    for tabla in ("diagnostico_codigos", "formulario2_codigos"):
        with pytest.raises(errors.InsufficientPrivilege):
            with conexion_rol("terralia_app") as cursor:
                cursor.execute(
                    f"INSERT INTO {tabla} (id, codigo, empresa, rol) "
                    "VALUES (gen_random_uuid(), 'NUEVO', 'X', 'empresa')"
                )
        with pytest.raises(errors.InsufficientPrivilege):
            with conexion_rol("terralia_app") as cursor:
                cursor.execute(f"UPDATE {tabla} SET empresa = 'X'")
        with pytest.raises(errors.InsufficientPrivilege):
            with conexion_rol("terralia_app") as cursor:
                cursor.execute(f"DELETE FROM {tabla}")


def test_respuestas_seleccion_insert_y_update_sin_delete_ni_truncate(
    client, escenario_ex09
):
    sembrar_codigos()
    sembrar_respuesta_diag(
        CODIGO_DIAG_A,
        {"empresa": {"nombre": "Alfa"}, "_meta": {"codigo": CODIGO_DIAG_A}},
    )
    for tabla in ("diagnostico_respuestas", "formulario2_respuestas"):
        with conexion_rol("terralia_app") as cursor:
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] >= 0
        with pytest.raises(errors.InsufficientPrivilege):
            with conexion_rol("terralia_app") as cursor:
                cursor.execute(f"DELETE FROM {tabla}")
        with pytest.raises(errors.InsufficientPrivilege):
            with conexion_rol("terralia_app") as cursor:
                cursor.execute(f"TRUNCATE TABLE {tabla}")

    with conexion_rol("terralia_app") as cursor:
        cursor.execute("UPDATE diagnostico_respuestas SET datos = datos")
        assert cursor.rowcount >= 1


def test_accesos_append_only_para_la_app(client, escenario_ex09):
    sembrar_codigos()
    client.post("/api/diagnostico/login", json={"codigo": CODIGO_DIAG_A})
    assert len(filas_accesos()) == 1
    with conexion_rol("terralia_app") as cursor:
        cursor.execute("SELECT count(*) FROM formulario_accesos")
        assert cursor.fetchone()[0] == 1
        cursor.execute(
            """
            INSERT INTO formulario_accesos
                (id, formulario, codigo, ok, empresa, t, origen)
            VALUES (gen_random_uuid(), 'diagnostico', 'X', true, 'X', now(), 'api')
            """
        )
    assert len(filas_accesos()) == 2
    for sentencia in (
        "UPDATE formulario_accesos SET ok = ok",
        "DELETE FROM formulario_accesos",
        "TRUNCATE TABLE formulario_accesos",
    ):
        with pytest.raises(errors.InsufficientPrivilege):
            with conexion_rol("terralia_app") as cursor:
                cursor.execute(sentencia)


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------


def test_los_get_del_estudio_y_formularios_no_se_auditan(client, escenario_ex09):
    sembrar_codigos()
    login = client.post("/api/diagnostico/login", json={"codigo": CODIGO_DIAG_A})
    token = login.json()["token"]
    token_plataforma = escenario_ex09.estudio_token

    antes = len(filas_ledger())
    for _ in range(2):
        client.get("/api/oficina/estudio", headers=auth(token_plataforma))
        client.get("/api/estudio-datos", headers=auth(token_plataforma))
        client.get(
            "/api/diagnostico/vigilancia", headers=auth(token_plataforma)
        )
        client.get(
            "/api/formulario2/vigilancia", headers=auth(token_plataforma)
        )
        client.get("/api/diagnostico/datos", headers=headers_diag(token))
    assert len(filas_ledger()) == antes


def test_ledger_registra_estado_real_y_modulo_en_las_mutaciones(client, escenario_ex09):
    sembrar_codigos()
    # 401 del PUT del estudio: intent + result con estado 401.
    client.put("/api/oficina/estudio", json={"estudio": {"nombre": "X"}})
    eventos = [
        fila
        for fila in filas_ledger()
        if fila["ruta"] == "/api/oficina/estudio"
    ]
    assert [fila["evento"] for fila in eventos] == ["intent", "result"]
    assert eventos[1]["estado"] == 401
    assert {fila["modulo"] for fila in eventos} == {"oficina"}
    assert {fila["asiento_id"] for fila in eventos} == {None}

    # Login de formulario fallido: 401 y módulo propio.
    client.post("/api/formulario2/login", json={"codigo": "NO-VALE"})
    fallidos = [
        fila
        for fila in filas_ledger()
        if fila["ruta"] == "/api/formulario2/login" and fila["evento"] == "result"
    ]
    assert fallidos[-1]["estado"] == 401
    assert fallidos[-1]["modulo"] == "formulario2"


def test_el_ledger_no_guarda_codigos_ni_cuerpos(client, escenario_ex09):
    sembrar_codigos()
    token = client.post(
        "/api/diagnostico/login", json={"codigo": CODIGO_DIAG_A}
    ).json()["token"]
    client.put(
        "/api/diagnostico/datos",
        json={"seccion": "empresa", "datos": {"nombre": "Secreto de Alfa"}},
        headers=headers_diag(token),
    )
    client.post("/api/formulario2/login", json={"codigo": CODIGO_F2_A})

    crudo = json.dumps(ledger_crudo(), default=str)
    assert CODIGO_DIAG_A not in crudo
    assert CODIGO_F2_A not in crudo
    assert EMPRESA_A not in crudo
    assert "Secreto de Alfa" not in crudo
    assert "payload" not in crudo or "duracion_ms" in crudo


def test_actor_y_asiento_del_ledger_salen_de_la_sesion(client, escenario_ex09):
    token = escenario_ex09.gestor_token
    client.post(
        "/api/oficina/clientes",
        json={"item": {"nombre": "Traza"}},
        headers=auth(token),
        params={"asiento": str(ASIENTO_B)},
    )
    filas = [
        fila
        for fila in filas_ledger()
        if fila["ruta"] == "/api/oficina/clientes"
        and fila["evento"] == "result"
    ]
    assert filas[-1]["asiento_id"] == ASIENTO_A
    assert filas[-1]["actor_id"] == GESTOR_A


# ---------------------------------------------------------------------------
# Aislamiento entre códigos (tablas globales sin RLS)
# ---------------------------------------------------------------------------


def test_el_filtro_por_codigo_es_explicito_en_las_tablas_globales(
    client, escenario_ex09
):
    sembrar_codigos()
    sembrar_respuesta_diag(
        CODIGO_DIAG_B,
        {"empresa": {"nombre": "Beta"}, "_meta": {"codigo": CODIGO_DIAG_B}},
    )
    token_a = client.post(
        "/api/diagnostico/login", json={"codigo": CODIGO_DIAG_A}
    ).json()["token"]
    datos = client.get(
        "/api/diagnostico/datos",
        headers=headers_diag(token_a),
        params={"codigo": CODIGO_DIAG_B, "s": token_a},
    ).json()
    assert datos["datos"] == {}
    assert "Beta" not in json.dumps(datos)


def test_los_formularios_no_crean_ni_revocan_codigos(client, escenario_ex09):
    sembrar_codigos()
    antes = contar("diagnostico_codigos")
    token = client.post(
        "/api/diagnostico/login", json={"codigo": CODIGO_DIAG_A}
    ).json()["token"]
    for metodo, ruta, kwargs in (
        ("post", "/api/diagnostico/codigos", {"json": {"codigo": "NUEVO"}}),
        ("post", "/api/formulario2/codigos", {"json": {"codigo": "NUEVO"}}),
        ("delete", "/api/diagnostico/codigos", {}),
    ):
        respuesta = getattr(client, metodo)(
            ruta, headers=headers_diag(token), **kwargs
        )
        assert respuesta.status_code in (404, 405), (metodo, ruta)
    assert contar("diagnostico_codigos") == antes


def test_estudio_no_admite_escrituras(client, escenario_ex09):
    token = escenario_ex09.gestor_token
    assert client.post(
        "/api/estudio-datos", json={}, headers=auth(token)
    ).status_code == 405


def test_las_trazas_de_oficina_estan_retiradas(client, escenario_ex09):
    """La auditoría vive en /plataforma; la ruta de oficina ya no existe."""
    for atributo in ("gestor_token", "estudio_token"):
        respuesta = client.get(
            "/api/oficina/trazas",
            headers=auth(getattr(escenario_ex09, atributo)),
        )
        assert respuesta.status_code == 404


def test_estudio_put_de_un_asiento_no_toca_al_otro(client, escenario_ex09):
    client.put(
        "/api/oficina/estudio",
        json={"estudio": {"nombre": "A"}},
        headers=auth(escenario_ex09.gestor_token),
    )
    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            "SELECT count(*) FROM estudio_datos WHERE asiento_id = %s",
            (str(ASIENTO_B),),
        )
        assert cursor.fetchone()[0] == 0
