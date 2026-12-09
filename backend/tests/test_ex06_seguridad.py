"""EX-06 · aislamiento, gate humano, ledger y concurrencia de las colecciones nuevas.

Se derivan las lecciones de la matriz adversarial y de integridad del sistema
anterior, adaptadas a la arquitectura nueva:

* el aislamiento vive en RLS: ``terralia_app`` no lee, inserta, mueve ni borra
  filas de otro asiento aunque conozca los identificadores; ``calendario`` es
  dato global de claves (sin RLS, solo SELECT para el rol de ejecución);
* el gate humano de EX-03 actúa sobre los DELETE nuevos sin duplicar lógica:
  sin ``X-Confirmar: SI`` → 428 ``HUMAN_GATE_CONFIRMACION`` y el dato sigue;
* toda mutación deja ``intent`` y ``result`` con el estado real (200, 401, 403,
  404, 422, 428), módulo ``oficina`` y el asiento de la sesión; los GET no se
  auditan;
* 20 altas simultáneas de tareas no pierden filas.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from oficina_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    GESTOR_A,
    auth,
    conexion_rls,
    conexion_rol,
    confirmar,
    contar,
    filas_ledger,
)
from psycopg2 import errors

TABLAS_NEGOCIO = ("tareas", "lecciones", "peritaciones", "apuntes", "backlog")
HTML = '<img src=x onerror="window.__xss=true"><b>negrita</b>'

CAMPOS_MINIMOS = {
    "tareas": {"titulo": "X"},
    "lecciones": {"fecha": "2026-01-04", "titulo": "X", "detalle": "d"},
    "peritaciones": {"fecha": "2026-01-03"},
    "apuntes": {"fecha": "2026-02-01", "tipo": "gasto", "concepto": "C", "importe": 1},
}

# Campo editable por colección para probar que la mutación ajena no toca nada.
CAMPO_MUTACION = {
    "tareas": ("notas", "HACKED"),
    "lecciones": ("detalle", "HACKED"),
    "peritaciones": ("hallazgos", "HACKED"),
    "apuntes": ("concepto", "HACKED"),
}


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
        f"/api/oficina/{coleccion}/{item_id}", json={"item": item}, headers=auth(token)
    )


def _borrar(client, token: str | None, coleccion: str, item_id: str, confirmar_si=True):
    headers = auth(token) if token else {}
    if confirmar_si:
        headers = confirmar(headers)
    return client.delete(f"/api/oficina/{coleccion}/{item_id}", headers=headers)


def _sembrar_cuatro(client, token: str) -> dict[str, str]:
    expediente = _crear(
        client, token, "expedientes", {"ref": "2026-900", "titulo": "Base EX-06"}
    ).json()["item"]
    tarea = _crear(
        client,
        token,
        "tareas",
        {"titulo": "Tarea del asiento", "expedienteId": expediente["id"]},
    ).json()["item"]
    leccion = _crear(
        client,
        token,
        "lecciones",
        {"fecha": "2026-01-04", "titulo": "Lección", "detalle": "Detalle"},
    ).json()["item"]
    peritacion = _crear(
        client, token, "peritaciones", {"fecha": "2026-01-03", "cliente": "Cliente"}
    ).json()["item"]
    apunte = _crear(
        client,
        token,
        "apuntes",
        {
            "fecha": "2026-02-01",
            "tipo": "gasto",
            "concepto": "Concepto",
            "importe": 10,
        },
    ).json()["item"]
    return {
        "tareas": tarea["id"],
        "lecciones": leccion["id"],
        "peritaciones": peritacion["id"],
        "apuntes": apunte["id"],
    }


def _sembrar_backlog(client, token: str) -> str:
    respuesta = client.post(
        "/api/backlog", json={"titulo": "Ítem del asiento"}, headers=auth(token)
    )
    assert respuesta.status_code == 200, respuesta.text
    return client.get("/api/backlog", headers=auth(token)).json()["backlog"]["items"][0][
        "id"
    ]


# ---------------------------------------------------------------------------
# Aislamiento a nivel SQL
# ---------------------------------------------------------------------------


def test_rls_sql_aislamiento_en_las_cinco_tablas(client, escenario_oficina):
    ids_a = _sembrar_cuatro(client, escenario_oficina.a_gestor_token)
    ids_b = _sembrar_cuatro(client, escenario_oficina.b_gestor_token)
    backlog_a = _sembrar_backlog(client, escenario_oficina.a_gestor_token)
    backlog_b = _sembrar_backlog(client, escenario_oficina.b_gestor_token)

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla, propio, ajeno in (
            ("tareas", ids_a["tareas"], ids_b["tareas"]),
            ("lecciones", ids_a["lecciones"], ids_b["lecciones"]),
            ("peritaciones", ids_a["peritaciones"], ids_b["peritaciones"]),
            ("apuntes", ids_a["apuntes"], ids_b["apuntes"]),
            ("backlog", backlog_a, backlog_b),
        ):
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 1, tabla
            cursor.execute(
                f"SELECT count(*) FROM {tabla} WHERE id = CAST(%s AS uuid)", (propio,)
            )
            assert cursor.fetchone()[0] == 1, f"{tabla}: no ve lo propio"
            cursor.execute(
                f"SELECT count(*) FROM {tabla} WHERE id = CAST(%s AS uuid)", (ajeno,)
            )
            assert cursor.fetchone()[0] == 0, f"{tabla}: ve lo ajeno"

    with conexion_rls(ASIENTO_B) as cursor:
        for tabla in TABLAS_NEGOCIO:
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 1, tabla

    with conexion_rls(None) as cursor:
        for tabla in TABLAS_NEGOCIO:
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 0, f"{tabla}: sin contexto no filtra"


def test_rls_sql_no_permite_mutar_ni_mover_lo_ajeno(client, escenario_oficina):
    ids_a = _sembrar_cuatro(client, escenario_oficina.a_gestor_token)
    ids_b = _sembrar_cuatro(client, escenario_oficina.b_gestor_token)

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla, ajeno in (
            ("tareas", ids_b["tareas"]),
            ("lecciones", ids_b["lecciones"]),
            ("peritaciones", ids_b["peritaciones"]),
            ("apuntes", ids_b["apuntes"]),
        ):
            cursor.execute(
                f"UPDATE {tabla} SET asiento_id = asiento_id WHERE id = CAST(%s AS uuid)",
                (ajeno,),
            )
            assert cursor.rowcount == 0, f"{tabla}: UPDATE ajeno"
            cursor.execute(
                f"DELETE FROM {tabla} WHERE id = CAST(%s AS uuid)", (ajeno,)
            )
            assert cursor.rowcount == 0, f"{tabla}: DELETE ajeno"

        # Mover una fila propia a otro asiento choca con el WITH CHECK.
        with pytest.raises(errors.InsufficientPrivilege):
            cursor.execute(
                "UPDATE tareas SET asiento_id = CAST(%s AS uuid) "
                "WHERE id = CAST(%s AS uuid)",
                (str(ASIENTO_B), ids_a["tareas"]),
            )

    # La transacción anterior queda abortada: el insert va en otra conexión.
    with pytest.raises(errors.InsufficientPrivilege):
        with conexion_rls(ASIENTO_A) as cursor:
            cursor.execute(
                "INSERT INTO tareas (id, asiento_id, titulo, creado_en, actualizado_en) "
                "VALUES (CAST(%s AS uuid), CAST(%s AS uuid), 'Intruso', now(), now())",
                (str(uuid.uuid4()), str(ASIENTO_B)),
            )

    # Control positivo: insertar en el asiento propio funciona.
    nuevo = uuid.uuid4()
    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute(
            "INSERT INTO tareas (id, asiento_id, titulo, creado_en, actualizado_en) "
            "VALUES (CAST(%s AS uuid), CAST(%s AS uuid), 'Propia', now(), now())",
            (str(nuevo), str(ASIENTO_A)),
        )
        assert cursor.rowcount == 1

    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            "SELECT count(*) FROM tareas WHERE id = CAST(%s AS uuid)", (str(nuevo),)
        )
        assert cursor.fetchone()[0] == 1


def test_catalogo_rls_y_privilegios_de_ex06(client, escenario_oficina):
    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            """
            SELECT relname, relrowsecurity
            FROM pg_class
            WHERE relname IN (
                'tareas', 'lecciones', 'peritaciones', 'apuntes', 'backlog', 'calendario'
            )
            """
        )
        estado = dict(cursor.fetchall())
        for tabla in TABLAS_NEGOCIO:
            assert estado[tabla] is True, tabla
        assert estado["calendario"] is False, "calendario es dato global de claves"

        cursor.execute(
            """
            SELECT tablename, policyname, qual, with_check
            FROM pg_policies
            WHERE tablename IN ('tareas', 'lecciones', 'peritaciones', 'apuntes', 'backlog')
            """
        )
        politicas = cursor.fetchall()
        nombres = {fila[1] for fila in politicas}
        for tabla in TABLAS_NEGOCIO:
            assert {
                f"{tabla}_tenant_select",
                f"{tabla}_tenant_insert",
                f"{tabla}_tenant_update",
                f"{tabla}_tenant_delete",
            } <= nombres
        assert all(
            "current_setting" in (fila[2] or "") or "current_setting" in (fila[3] or "")
            for fila in politicas
        )

        cursor.execute("SELECT count(*) FROM pg_policies WHERE tablename = 'calendario'")
        assert cursor.fetchone()[0] == 0

        cursor.execute(
            """
            SELECT
                has_table_privilege('terralia_app', 'tareas', 'SELECT'),
                has_table_privilege('terralia_app', 'tareas', 'INSERT'),
                has_table_privilege('terralia_app', 'tareas', 'UPDATE'),
                has_table_privilege('terralia_app', 'tareas', 'DELETE'),
                has_table_privilege('terralia_app', 'tareas', 'TRUNCATE'),
                has_table_privilege('terralia_app', 'lecciones', 'SELECT'),
                has_table_privilege('terralia_app', 'peritaciones', 'SELECT'),
                has_table_privilege('terralia_app', 'apuntes', 'SELECT'),
                has_table_privilege('terralia_app', 'backlog', 'SELECT'),
                has_table_privilege('terralia_app', 'calendario', 'SELECT'),
                has_table_privilege('terralia_app', 'calendario', 'INSERT'),
                has_table_privilege('terralia_app', 'calendario', 'UPDATE'),
                has_table_privilege('terralia_app', 'calendario', 'DELETE'),
                has_table_privilege('terralia_app', 'calendario', 'TRUNCATE')
            """
        )
        assert cursor.fetchone() == (
            True,
            True,
            True,
            True,
            False,
            True,
            True,
            True,
            True,
            True,
            False,
            False,
            False,
            False,
        )


# ---------------------------------------------------------------------------
# Aislamiento a nivel API
# ---------------------------------------------------------------------------


def test_api_dos_asientos_no_se_ven_ni_se_mutan(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    ids_a = _sembrar_cuatro(client, token_a)
    _sembrar_cuatro(client, token_b)

    for coleccion in TABLAS_NEGOCIO[:4]:
        assert [
            fila["id"] for fila in _listar(client, token_a, coleccion).json()["items"]
        ] == [ids_a[coleccion]]
        # El parámetro asiento no cambia el ámbito: manda la sesión.
        ajenos = _listar(
            client, token_b, coleccion, params={"asiento": str(ASIENTO_A)}
        ).json()["items"]
        assert ids_a[coleccion] not in {fila["id"] for fila in ajenos}

        respuesta = _actualizar(
            client,
            token_b,
            coleccion,
            ids_a[coleccion],
            {CAMPO_MUTACION[coleccion][0]: CAMPO_MUTACION[coleccion][1]},
        )
        assert respuesta.status_code == 404
        assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

        respuesta = _borrar(client, token_b, coleccion, ids_a[coleccion])
        assert respuesta.status_code == 404
        assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

    # El dato del asiento A sigue intacto y sin la mutación ajena.
    for coleccion in TABLAS_NEGOCIO[:4]:
        filas = _listar(client, token_a, coleccion).json()["items"]
        assert [fila["id"] for fila in filas] == [ids_a[coleccion]]
        campo, valor = CAMPO_MUTACION[coleccion]
        assert filas[0].get(campo) != valor

    with conexion_rol("terralia_user") as cursor:
        for coleccion in TABLAS_NEGOCIO[:4]:
            cursor.execute(f"SELECT count(*) FROM {coleccion}")
            assert cursor.fetchone()[0] == 2, coleccion


def test_html_almacenado_se_devuelve_como_dato_json(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    creada = _crear(
        client, token, "tareas", {"titulo": HTML, "notas": HTML}
    )
    assert creada.status_code == 200

    respuesta = _listar(client, token, "tareas")
    assert respuesta.headers["content-type"].startswith("application/json")
    guardada = respuesta.json()["items"][0]
    assert guardada["titulo"] == HTML
    assert guardada["notas"] == HTML
    assert "&lt;" not in guardada["titulo"]


@pytest.mark.parametrize(
    "malicioso",
    [
        "no-es-un-uuid",
        "<script>alert(1)</script>",
        "a" * 300,
        str(uuid.uuid4()),
    ],
)
def test_ids_maliciosos_no_rompen_el_servidor(client, escenario_oficina, malicioso):
    token = escenario_oficina.a_gestor_token
    respuesta = _actualizar(client, token, "tareas", malicioso, {"notas": "x"})
    assert respuesta.status_code == 404

    respuesta = _borrar(client, token, "tareas", malicioso)
    assert respuesta.status_code == 404

    assert client.get("/api/health").status_code == 200
    assert _listar(client, token, "tareas").json()["items"] == []


# ---------------------------------------------------------------------------
# Gate humano sobre las rutas nuevas (sin duplicar el de EX-03)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("coleccion", ["tareas", "lecciones", "peritaciones", "apuntes"])
def test_gate_humano_borrado_ex06(client, escenario_oficina, coleccion):
    token = escenario_oficina.a_gestor_token
    item = _crear(client, token, coleccion, CAMPOS_MINIMOS[coleccion]).json()["item"]

    respuesta = _borrar(client, token, coleccion, item["id"], confirmar_si=False)
    assert respuesta.status_code == 428
    assert respuesta.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert [
        fila["id"] for fila in _listar(client, token, coleccion).json()["items"]
    ] == [item["id"]]

    # La normalización del gate de EX-03 acepta minúsculas y espacios.
    respuesta = client.delete(
        f"/api/oficina/{coleccion}/{item['id']}",
        headers={**auth(token), "X-Confirmar": " si "},
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ok": True}


def test_gate_humano_deja_el_428_auditado(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    item = _crear(client, token, "tareas", {"titulo": "X"}).json()["item"]
    antes = len(filas_ledger())

    respuesta = _borrar(client, token, "tareas", item["id"], confirmar_si=False)
    assert respuesta.status_code == 428

    eventos = filas_ledger()[antes:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert {str(evento["request_id"]) for evento in eventos} == {
        respuesta.headers["x-request-id"]
    }
    assert eventos[0]["estado"] is None
    assert eventos[1]["estado"] == 428
    assert {evento["modulo"] for evento in eventos} == {"oficina"}


def test_borrado_ajeno_y_sin_sesion(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    ajeno = _crear(client, token_b, "tareas", {"titulo": "Solo de B"}).json()["item"]

    respuesta = _borrar(client, token_a, "tareas", ajeno["id"])
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}
    assert contar("tareas") == 1

    # Sin sesión: el gate puede responder 428 antes de la autenticación.
    respuesta = _borrar(client, None, "tareas", ajeno["id"], confirmar_si=False)
    assert respuesta.status_code in (401, 428)
    respuesta = _borrar(client, None, "tareas", ajeno["id"])
    assert respuesta.status_code == 401
    assert contar("tareas") == 1


# ---------------------------------------------------------------------------
# Ledger de las mutaciones nuevas
# ---------------------------------------------------------------------------


def test_ledger_de_mutaciones_ex06(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    creada = _crear(client, token, "tareas", {"titulo": "Auditada"})
    assert creada.status_code == 200
    item_id = creada.json()["item"]["id"]

    eventos = filas_ledger()
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[0]["metodo"] == "POST"
    assert eventos[1]["estado"] == 200
    assert {evento["modulo"] for evento in eventos} == {"oficina"}
    assert {evento["asiento_id"] for evento in eventos} == {ASIENTO_A}
    assert {evento["actor_id"] for evento in eventos} == {GESTOR_A}
    assert {str(evento["request_id"]) for evento in eventos} == {
        creada.headers["x-request-id"]
    }

    actualizada = _actualizar(client, token, "tareas", item_id, {"notas": "x"})
    assert actualizada.status_code == 200
    assert filas_ledger()[3]["estado"] == 200

    inexistente = _actualizar(
        client, token, "tareas", str(uuid.uuid4()), {"notas": "x"}
    )
    assert inexistente.status_code == 404
    assert filas_ledger()[5]["estado"] == 404

    invalida = _crear(client, token, "tareas", {})
    assert invalida.status_code == 422
    assert filas_ledger()[7]["estado"] == 422

    sin_sesion = client.post("/api/oficina/tareas", json={"item": {"titulo": "X"}})
    assert sin_sesion.status_code == 401
    assert filas_ledger()[9]["estado"] == 401

    plataforma = _crear(
        client, escenario_oficina.plataforma_token, "tareas", {"titulo": "X"}
    )
    assert plataforma.status_code == 403
    assert filas_ledger()[11]["estado"] == 403

    borrada = _borrar(client, token, "tareas", item_id)
    assert borrada.status_code == 200
    assert filas_ledger()[13]["estado"] == 200
    assert filas_ledger()[12]["evento"] == "intent"

    # Los GET de oficina y de búsqueda no se auditan.
    antes = len(filas_ledger())
    assert _listar(client, token, "tareas").status_code == 200
    assert client.get(
        "/api/buscar", params={"q": "auditada"}, headers=auth(token)
    ).status_code == 200
    assert len(filas_ledger()) == antes


def test_ledger_de_la_accion_leccion_a_tarea(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    leccion = _crear(
        client,
        token,
        "lecciones",
        {"fecha": "2026-01-04", "titulo": "L", "detalle": "d"},
    ).json()["item"]

    respuesta = client.post(
        f"/api/oficina/lecciones/{leccion['id']}/tarea", headers=auth(token)
    )
    assert respuesta.status_code == 200

    # Las dos escrituras de la lección (alta + acción) dejan su propio par.
    eventos = filas_ledger()[-2:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[1]["estado"] == 200
    assert {evento["modulo"] for evento in eventos} == {"oficina"}
    assert {evento["ruta"] for evento in eventos} == {
        f"/api/oficina/lecciones/{leccion['id']}/tarea"
    }


# ---------------------------------------------------------------------------
# Concurrencia (lección de integridad del legacy)
# ---------------------------------------------------------------------------


def test_veinte_altas_simultaneas_no_pierden_filas(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    def crear(indice: int):
        return _crear(
            client, token, "tareas", {"titulo": f"Concurrente {indice}"}
        )

    with ThreadPoolExecutor(max_workers=20) as pool:
        respuestas = list(pool.map(crear, range(20)))

    assert [respuesta.status_code for respuesta in respuestas] == [200] * 20
    ids = {respuesta.json()["item"]["id"] for respuesta in respuestas}
    assert len(ids) == 20
    assert contar("tareas") == 20
    listado = _listar(client, token, "tareas").json()["items"]
    assert len(listado) == 20
    assert {fila["id"] for fila in listado} == ids
