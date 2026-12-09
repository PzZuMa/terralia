"""EX-05 · aislamiento, gate humano, ledger y concurrencia.

Se derivan las mismas lecciones de la matriz adversarial y de integridad del
sistema anterior, aplicadas a las colecciones nuevas:

* el aislamiento vive en RLS: ``terralia_app`` no lee, inserta, mueve ni borra
  filas de otro asiento aunque conozca los identificadores;
* el gate humano de EX-03 actúa sobre los DELETE nuevos sin duplicar lógica;
* toda mutación deja ``intent`` y ``result`` con el estado real, módulo
  ``oficina`` y el asiento de la sesión; los GET no se auditan;
* 20 altas simultáneas no pierden filas;
* el HTML almacenado se devuelve como dato JSON.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from ex05_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    GESTOR_A,
    auth,
    confirmar,
)
from oficina_soporte import conexion_rls, conexion_rol, contar, filas_ledger
from psycopg2 import errors

COLECCIONES = ("ordenes", "certificaciones", "actas", "licencias")
TABLAS_NUEVAS = (*COLECCIONES, "acta_evaluaciones", "acta_evaluacion_pronunciamientos")
HTML = '<img src=x onerror="window.__xss=true"><b>negrita</b>'


def _crear(client, token: str, coleccion: str, item: dict):
    return client.post(
        f"/api/oficina/{coleccion}", json={"item": item}, headers=auth(token)
    )


def _listar(client, token: str, coleccion: str, params: dict | None = None):
    return client.get(
        f"/api/oficina/{coleccion}", headers=auth(token), params=params
    )


def _actualizar(client, token: str, coleccion: str, item_id: str, item: dict):
    return client.put(
        f"/api/oficina/{coleccion}/{item_id}",
        json={"item": item},
        headers=auth(token),
    )


def _borrar(client, token: str | None, coleccion: str, item_id: str, confirmar_si=True):
    headers = auth(token) if token else {}
    if confirmar_si:
        headers = confirmar(headers)
    return client.delete(f"/api/oficina/{coleccion}/{item_id}", headers=headers)


def _expediente(client, token: str, ref: str) -> str:
    respuesta = _crear(client, token, "expedientes", {"ref": ref, "titulo": ref})
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]["id"]


def _item(coleccion: str, expediente_id: str, sufijo: str = "") -> dict:
    return {
        "ordenes": {
            "fecha": "2026-03-01",
            "expedienteId": expediente_id,
            "descripcion": f"Orden {sufijo}",
        },
        "certificaciones": {
            "numero": f"1{sufijo}",
            "fecha": "2026-04-01",
            "expedienteId": expediente_id,
            "importe": 100,
        },
        "actas": {
            "fecha": "2026-05-01",
            "expedienteId": expediente_id,
            "resumen": f"Acta {sufijo}",
        },
        "licencias": {
            "expedienteId": expediente_id,
            "tramite": f"Trámite {sufijo}",
        },
    }[coleccion]


def _mutacion(coleccion: str) -> dict:
    return {
        "ordenes": {"descripcion": "HACKED"},
        "certificaciones": {"concepto": "HACKED"},
        "actas": {"resumen": "HACKED"},
        "licencias": {"notas": "HACKED"},
    }[coleccion]


def _campo_mutado(coleccion: str) -> str:
    return {
        "ordenes": "descripcion",
        "certificaciones": "concepto",
        "actas": "resumen",
        "licencias": "notas",
    }[coleccion]


def _sembrar_tres(client, token: str, sufijo: str) -> dict[str, str]:
    expediente = _expediente(client, token, f"2026-{sufijo}")
    ids = {"expedientes": expediente}
    for coleccion in COLECCIONES:
        respuesta = _crear(client, token, coleccion, _item(coleccion, expediente))
        assert respuesta.status_code == 200, respuesta.text
        ids[coleccion] = respuesta.json()["item"]["id"]
    consulta = client.post(
        "/api/acta-evaluacion/consulta",
        json={"pregunta": f"Pregunta {sufijo}", "respuesta": "Respuesta"},
        headers=auth(token),
    )
    assert consulta.status_code == 200, consulta.text
    return ids


# ---------------------------------------------------------------------------
# Aislamiento a nivel SQL
# ---------------------------------------------------------------------------


def test_rls_sql_aislamiento_en_las_tablas_nuevas(client, escenario_ex05):
    ids_a = _sembrar_tres(client, escenario_ex05.a_gestor_token, "A")
    _sembrar_tres(client, escenario_ex05.b_gestor_token, "B")

    # Acta de evaluación: una consulta y un pronunciamiento por asiento.
    for token in (
        escenario_ex05.a_socio_token,
        escenario_ex05.b_socio_token,
    ):
        respuesta = client.post(
            "/api/acta-evaluacion/pronunciamiento",
            json={"pronunciamiento": "GO"},
            headers=auth(token),
        )
        assert respuesta.status_code == 200, respuesta.text

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla in COLECCIONES:
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 1, tabla
            cursor.execute(
                f"SELECT count(*) FROM {tabla} WHERE id = CAST(%s AS uuid)",
                (ids_a[tabla],),
            )
            assert cursor.fetchone()[0] == 1, f"{tabla}: no ve lo propio"

        cursor.execute("SELECT count(*) FROM acta_evaluaciones")
        assert cursor.fetchone()[0] == 1
        cursor.execute("SELECT count(*) FROM acta_evaluacion_pronunciamientos")
        assert cursor.fetchone()[0] == 1

    with conexion_rls(ASIENTO_B) as cursor:
        for tabla in COLECCIONES:
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 1, tabla
        cursor.execute("SELECT count(*) FROM acta_evaluaciones")
        assert cursor.fetchone()[0] == 1

    with conexion_rls(None) as cursor:
        for tabla in TABLAS_NUEVAS:
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 0, f"{tabla}: sin contexto no filtra"


def test_rls_sql_no_permite_mutar_ni_mover_lo_ajeno(client, escenario_ex05):
    ids_a = _sembrar_tres(client, escenario_ex05.a_gestor_token, "A")
    ids_b = _sembrar_tres(client, escenario_ex05.b_gestor_token, "B")

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla in COLECCIONES:
            cursor.execute(
                f"UPDATE {tabla} SET asiento_id = asiento_id "
                "WHERE id = CAST(%s AS uuid)",
                (ids_b[tabla],),
            )
            assert cursor.rowcount == 0, f"{tabla}: UPDATE ajeno"
            cursor.execute(
                f"DELETE FROM {tabla} WHERE id = CAST(%s AS uuid)", (ids_b[tabla],)
            )
            assert cursor.rowcount == 0, f"{tabla}: DELETE ajeno"

        cursor.execute(
            "UPDATE acta_evaluaciones SET usuario = usuario "
            "WHERE asiento_id = CAST(%s AS uuid)",
            (str(ASIENTO_B),),
        )
        assert cursor.rowcount == 0, "acta_evaluaciones: UPDATE ajeno"

        # Mover una fila propia a otro asiento choca con el WITH CHECK.
        with pytest.raises(errors.InsufficientPrivilege):
            cursor.execute(
                "UPDATE ordenes SET asiento_id = CAST(%s AS uuid) "
                "WHERE id = CAST(%s AS uuid)",
                (str(ASIENTO_B), ids_a["ordenes"]),
            )

    # La transacción anterior queda abortada: el insert va en otra conexión.
    with pytest.raises(errors.InsufficientPrivilege):
        with conexion_rls(ASIENTO_A) as cursor:
            cursor.execute(
                "INSERT INTO ordenes "
                "(id, asiento_id, expediente_id, fecha, descripcion, "
                "creado_en, actualizado_en) "
                "VALUES (CAST(%s AS uuid), CAST(%s AS uuid), CAST(%s AS uuid), "
                "DATE '2026-01-01', 'Intruso', now(), now())",
                (
                    str(uuid.uuid4()),
                    str(ASIENTO_B),
                    ids_a["expedientes"],
                ),
            )

    # Control positivo: insertar en el asiento propio funciona.
    nuevo = uuid.uuid4()
    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute(
            "INSERT INTO ordenes "
            "(id, asiento_id, expediente_id, fecha, descripcion, "
            "creado_en, actualizado_en) "
            "VALUES (CAST(%s AS uuid), CAST(%s AS uuid), CAST(%s AS uuid), "
            "DATE '2026-01-01', 'Propio', now(), now())",
            (str(nuevo), str(ASIENTO_A), ids_a["expedientes"]),
        )
        assert cursor.rowcount == 1

    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            "SELECT count(*) FROM ordenes WHERE id = CAST(%s AS uuid)", (str(nuevo),)
        )
        assert cursor.fetchone()[0] == 1


def test_catalogo_rls_y_privilegios_de_las_tablas_nuevas(client, escenario_ex05):
    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            "SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(%s)",
            (list(TABLAS_NUEVAS),),
        )
        estado = dict(cursor.fetchall())
        assert estado == {tabla: True for tabla in TABLAS_NUEVAS}

        cursor.execute(
            "SELECT tablename, policyname FROM pg_policies WHERE tablename = ANY(%s)",
            (list(TABLAS_NUEVAS),),
        )
        nombres = {(tabla, politica) for tabla, politica in cursor.fetchall()}
        for tabla in TABLAS_NUEVAS:
            assert {
                (tabla, f"{tabla}_tenant_select"),
                (tabla, f"{tabla}_tenant_insert"),
                (tabla, f"{tabla}_tenant_update"),
                (tabla, f"{tabla}_tenant_delete"),
            } <= nombres

        for tabla in TABLAS_NUEVAS:
            cursor.execute(
                """
                SELECT
                    has_table_privilege('terralia_app', %s, 'SELECT'),
                    has_table_privilege('terralia_app', %s, 'INSERT'),
                    has_table_privilege('terralia_app', %s, 'UPDATE'),
                    has_table_privilege('terralia_app', %s, 'DELETE'),
                    has_table_privilege('terralia_app', %s, 'TRUNCATE')
                """,
                (tabla, tabla, tabla, tabla, tabla),
            )
            assert cursor.fetchone() == (True, True, True, True, False), tabla


# ---------------------------------------------------------------------------
# Aislamiento a nivel API
# ---------------------------------------------------------------------------


def test_api_dos_asientos_no_se_ven_ni_se_mutan(client, escenario_ex05):
    token_a = escenario_ex05.a_gestor_token
    token_b = escenario_ex05.b_gestor_token
    ids_a = _sembrar_tres(client, token_a, "A")
    _sembrar_tres(client, token_b, "B")

    for coleccion in COLECCIONES:
        assert [
            fila["id"] for fila in _listar(client, token_a, coleccion).json()["items"]
        ] == [ids_a[coleccion]]
        # El parámetro asiento no cambia el ámbito: manda la sesión.
        ajenos = _listar(
            client, token_b, coleccion, params={"asiento": str(ASIENTO_A)}
        ).json()["items"]
        assert ids_a[coleccion] not in {fila["id"] for fila in ajenos}

        respuesta = _actualizar(
            client, token_b, coleccion, ids_a[coleccion], _mutacion(coleccion)
        )
        assert respuesta.status_code == 404
        assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

        respuesta = _borrar(client, token_b, coleccion, ids_a[coleccion])
        assert respuesta.status_code == 404
        assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

    for coleccion in COLECCIONES:
        filas = _listar(client, token_a, coleccion).json()["items"]
        assert [fila["id"] for fila in filas] == [ids_a[coleccion]]
        assert filas[0].get(_campo_mutado(coleccion)) != "HACKED"

    with conexion_rol("terralia_user") as cursor:
        for coleccion in COLECCIONES:
            cursor.execute(f"SELECT count(*) FROM {coleccion}")
            assert cursor.fetchone()[0] == 2, coleccion


def test_acta_evaluacion_aislada_entre_asientos(client, escenario_ex05):
    client.post(
        "/api/acta-evaluacion/consulta",
        json={"pregunta": "Solo A", "respuesta": "A"},
        headers=auth(escenario_ex05.a_socio_token),
    )
    client.post(
        "/api/acta-evaluacion/consulta",
        json={"pregunta": "Solo B", "respuesta": "B"},
        headers=auth(escenario_ex05.b_socio_token),
    )
    client.post(
        "/api/acta-evaluacion/pronunciamiento",
        json={"pronunciamiento": "GO"},
        headers=auth(escenario_ex05.a_socio_token),
    )
    client.post(
        "/api/acta-evaluacion/pronunciamiento",
        json={"pronunciamiento": "NO-GO"},
        headers=auth(escenario_ex05.b_socio_token),
    )

    acta_a = client.get(
        "/api/acta-evaluacion", headers=auth(escenario_ex05.a_socio_token)
    ).json()["acta"]
    acta_b = client.get(
        "/api/acta-evaluacion", headers=auth(escenario_ex05.b_socio_token)
    ).json()["acta"]

    assert [consulta["pregunta"] for consulta in acta_a["consultas"]] == ["Solo A"]
    assert [consulta["pregunta"] for consulta in acta_b["consultas"]] == ["Solo B"]
    assert acta_a["pronunciamiento"]["decision"] == "GO"
    assert acta_b["pronunciamiento"]["decision"] == "NO-GO"


def test_html_almacenado_se_devuelve_como_dato_json(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token, "2026-HTML")
    creada = _crear(
        client,
        token,
        "actas",
        {
            "fecha": "2026-05-01",
            "expedienteId": expediente,
            "resumen": HTML,
            "participantes": HTML,
        },
    )
    assert creada.status_code == 200

    respuesta = _listar(client, token, "actas")
    assert respuesta.headers["content-type"].startswith("application/json")
    guardado = respuesta.json()["items"][0]
    assert guardado["resumen"] == HTML
    assert guardado["participantes"] == HTML
    assert "&lt;" not in guardado["resumen"]


@pytest.mark.parametrize("coleccion", COLECCIONES)
@pytest.mark.parametrize(
    "malicioso",
    [
        "no-es-un-uuid",
        "<script>alert(1)</script>",
        "a" * 300,
        str(uuid.uuid4()),
    ],
)
def test_ids_maliciosos_no_rompen_el_servidor(
    client, escenario_ex05, coleccion, malicioso
):
    token = escenario_ex05.a_gestor_token
    respuesta = _actualizar(
        client, token, coleccion, malicioso, _mutacion(coleccion)
    )
    assert respuesta.status_code == 404

    respuesta = _borrar(client, token, coleccion, malicioso)
    assert respuesta.status_code == 404

    assert client.get("/api/health").status_code == 200
    assert _listar(client, token, coleccion).json()["items"] == []


# ---------------------------------------------------------------------------
# Gate humano sobre las rutas nuevas
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("coleccion", COLECCIONES)
def test_gate_humano_borrado_de_las_cuatro_colecciones(
    client, escenario_ex05, coleccion
):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token, "2026-GATE")
    item = _crear(client, token, coleccion, _item(coleccion, expediente)).json()["item"]

    respuesta = _borrar(client, token, coleccion, item["id"], confirmar_si=False)
    assert respuesta.status_code == 428
    assert respuesta.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert [fila["id"] for fila in _listar(client, token, coleccion).json()["items"]] == [
        item["id"]
    ]

    respuesta = _borrar(client, token, coleccion, item["id"])
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ok": True}
    assert _listar(client, token, coleccion).json()["items"] == []


def test_gate_humano_deja_el_428_auditado(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token, "2026-GATE")
    item = _crear(client, token, "actas", _item("actas", expediente)).json()["item"]
    antes = len(filas_ledger())

    respuesta = _borrar(client, token, "actas", item["id"], confirmar_si=False)
    assert respuesta.status_code == 428

    eventos = filas_ledger()[antes:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert {str(evento["request_id"]) for evento in eventos} == {
        respuesta.headers["x-request-id"]
    }
    assert eventos[0]["estado"] is None
    assert eventos[1]["estado"] == 428
    assert {evento["modulo"] for evento in eventos} == {"oficina"}
    assert {evento["ruta"] for evento in eventos} == {"/api/oficina/actas/" + item["id"]}


def test_borrado_ajeno_y_sin_sesion(client, escenario_ex05):
    token_a = escenario_ex05.a_gestor_token
    token_b = escenario_ex05.b_gestor_token
    expediente_b = _expediente(client, token_b, "2026-B")
    ajeno = _crear(
        client, token_b, "licencias", _item("licencias", expediente_b)
    ).json()["item"]

    respuesta = _borrar(client, token_a, "licencias", ajeno["id"])
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}
    assert contar("licencias") == 1

    # Sin sesión: el gate puede responder 428 antes de la autenticación.
    respuesta = _borrar(client, None, "licencias", ajeno["id"], confirmar_si=False)
    assert respuesta.status_code in (401, 428)
    respuesta = _borrar(client, None, "licencias", ajeno["id"])
    assert respuesta.status_code == 401
    assert contar("licencias") == 1


# ---------------------------------------------------------------------------
# Ledger de las mutaciones nuevas
# ---------------------------------------------------------------------------


def test_ledger_de_mutaciones_de_las_cuatro_colecciones(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token, "2026-LEDGER")
    # El alta del expediente (EX-04) también se audita; se toma como base.
    base = len(filas_ledger())
    cerrada = _crear(
        client, token, "certificaciones", _item("certificaciones", expediente)
    )
    assert cerrada.status_code == 200
    item_id = cerrada.json()["item"]["id"]

    eventos = filas_ledger()[base:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[0]["metodo"] == "POST"
    assert eventos[1]["estado"] == 200
    assert {evento["modulo"] for evento in eventos} == {"oficina"}
    assert {str(evento["asiento_id"]) for evento in eventos} == {str(ASIENTO_A)}
    assert {str(evento["actor_id"]) for evento in eventos} == {str(GESTOR_A)}
    assert {str(evento["request_id"]) for evento in eventos} == {
        cerrada.headers["x-request-id"]
    }

    actualizada = _actualizar(
        client, token, "certificaciones", item_id, {"estado": "emitida"}
    )
    assert actualizada.status_code == 200
    assert filas_ledger()[base + 3]["estado"] == 200

    inexistente = _actualizar(
        client, token, "certificaciones", str(uuid.uuid4()), {"estado": "emitida"}
    )
    assert inexistente.status_code == 404
    assert filas_ledger()[base + 5]["estado"] == 404

    invalida = _crear(client, token, "certificaciones", {})
    assert invalida.status_code == 422
    assert filas_ledger()[base + 7]["estado"] == 422

    sin_sesion = client.post(
        "/api/oficina/licencias",
        json={"item": _item("licencias", expediente)},
    )
    assert sin_sesion.status_code == 401
    assert filas_ledger()[base + 9]["estado"] == 401

    plataforma = _crear(
        client, escenario_ex05.plataforma_token, "licencias", _item("licencias", expediente)
    )
    assert plataforma.status_code == 403
    assert filas_ledger()[base + 11]["estado"] == 403

    sin_gate = _borrar(client, token, "certificaciones", item_id, confirmar_si=False)
    assert sin_gate.status_code == 428
    assert filas_ledger()[base + 13]["estado"] == 428
    assert filas_ledger()[base + 12]["evento"] == "intent"

    borrada = _borrar(client, token, "certificaciones", item_id)
    assert borrada.status_code == 200
    assert filas_ledger()[base + 14]["evento"] == "intent"
    assert filas_ledger()[base + 15]["estado"] == 200

    # Los GET de oficina, hechos y búsqueda no se auditan.
    antes = len(filas_ledger())
    assert _listar(client, token, "certificaciones").status_code == 200
    assert client.get(
        "/api/oficina/hechos", headers=auth(token)
    ).status_code == 200
    assert client.get(
        "/api/buscar", params={"q": "2026"}, headers=auth(token)
    ).status_code == 200
    assert len(filas_ledger()) == antes


def test_ledger_registra_el_asiento_de_la_sesion_no_la_query(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token, "2026-QUERY")
    respuesta = client.post(
        "/api/oficina/ordenes",
        json={"item": _item("ordenes", expediente)},
        headers=auth(token),
        params={"asiento": str(ASIENTO_B)},
    )
    assert respuesta.status_code == 200
    filas = filas_ledger()
    assert {str(fila["asiento_id"]) for fila in filas} == {str(ASIENTO_A)}


# ---------------------------------------------------------------------------
# Concurrencia (lección de integridad del legacy)
# ---------------------------------------------------------------------------


def test_veinte_altas_simultaneas_no_pierden_filas(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token, "2026-CONC")

    def crear(indice: int):
        return _crear(
            client,
            token,
            "certificaciones",
            {
                "numero": f"{indice}",
                "fecha": "2026-04-01",
                "expedienteId": expediente,
                "importe": indice,
                "estado": "emitida",
            },
        )

    with ThreadPoolExecutor(max_workers=20) as pool:
        respuestas = list(pool.map(crear, range(20)))

    assert [respuesta.status_code for respuesta in respuestas] == [200] * 20
    ids = {respuesta.json()["item"]["id"] for respuesta in respuestas}
    assert len(ids) == 20
    assert contar("certificaciones") == 20
    listado = _listar(client, token, "certificaciones").json()["items"]
    assert len(listado) == 20
    assert {fila["id"] for fila in listado} == ids
