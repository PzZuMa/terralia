"""EX-04 · aislamiento, gate humano, ledger y concurrencia de oficina.

Se derivan las lecciones de la matriz adversarial y de integridad del sistema
anterior, adaptadas a la arquitectura nueva:

* el aislamiento vive en RLS: ``terralia_app`` no lee, inserta, mueve ni borra
  filas de otro asiento aunque conozca los identificadores;
* el gate humano de EX-03 actúa sobre los DELETE nuevos sin duplicar lógica:
  sin ``X-Confirmar: SI`` → 428 ``HUMAN_GATE_CONFIRMACION`` y el dato sigue;
* toda mutación deja ``intent`` y ``result`` con el estado real (200, 401,
  403, 404, 422, 428), módulo ``oficina`` y el asiento de la sesión; los GET
  (incluida ``/api/buscar``) no se auditan;
* 20 altas simultáneas no pierden filas.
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

CLIENTE = {"nombre": "Comunidad Mar 3", "nif": "B-1", "email": "c@x.es"}
EXPEDIENTE = {"ref": "2026-001", "titulo": "Rehabilitación fachada"}
ENCARGO = {"titulo": "Concurso escuela", "probabilidad": 30}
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
        f"/api/oficina/{coleccion}/{item_id}", json={"item": item}, headers=auth(token)
    )


def _borrar(client, token: str | None, coleccion: str, item_id: str, confirmar_si=True):
    headers = auth(token) if token else {}
    if confirmar_si:
        headers = confirmar(headers)
    return client.delete(f"/api/oficina/{coleccion}/{item_id}", headers=headers)


def _sembrar_tres(client, token: str) -> dict[str, str]:
    cliente = _crear(client, token, "clientes", CLIENTE).json()["item"]
    expediente = _crear(
        client,
        token,
        "expedientes",
        {**EXPEDIENTE, "clienteId": cliente["id"]},
    ).json()["item"]
    encargo = _crear(client, token, "encargos", ENCARGO).json()["item"]
    return {
        "clientes": cliente["id"],
        "expedientes": expediente["id"],
        "encargos": encargo["id"],
    }


# ---------------------------------------------------------------------------
# Aislamiento a nivel SQL
# ---------------------------------------------------------------------------


def test_rls_sql_aislamiento_en_las_tres_tablas(client, escenario_oficina):
    ids_a = _sembrar_tres(client, escenario_oficina.a_gestor_token)
    ids_b = _sembrar_tres(client, escenario_oficina.b_gestor_token)

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla, propio, ajeno in (
            ("clientes", ids_a["clientes"], ids_b["clientes"]),
            ("expedientes", ids_a["expedientes"], ids_b["expedientes"]),
            ("encargos", ids_a["encargos"], ids_b["encargos"]),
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
        for tabla in ("clientes", "expedientes", "encargos"):
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 1, tabla

    with conexion_rls(None) as cursor:
        for tabla in ("clientes", "expedientes", "encargos"):
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 0, f"{tabla}: sin contexto no filtra"


def test_rls_sql_no_permite_mutar_ni_mover_lo_ajeno(client, escenario_oficina):
    ids_a = _sembrar_tres(client, escenario_oficina.a_gestor_token)
    ids_b = _sembrar_tres(client, escenario_oficina.b_gestor_token)

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla, ajeno in (
            ("clientes", ids_b["clientes"]),
            ("expedientes", ids_b["expedientes"]),
            ("encargos", ids_b["encargos"]),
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
                "UPDATE clientes SET asiento_id = CAST(%s AS uuid) "
                "WHERE id = CAST(%s AS uuid)",
                (str(ASIENTO_B), ids_a["clientes"]),
            )

    # La transacción anterior queda abortada: el insert va en otra conexión.
    with pytest.raises(errors.InsufficientPrivilege):
        with conexion_rls(ASIENTO_A) as cursor:
            cursor.execute(
                "INSERT INTO clientes (id, asiento_id, nombre, creado_en, actualizado_en) "
                "VALUES (CAST(%s AS uuid), CAST(%s AS uuid), 'Intruso', now(), now())",
                (str(uuid.uuid4()), str(ASIENTO_B)),
            )

    # Control positivo: insertar en el asiento propio funciona.
    nuevo = uuid.uuid4()
    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute(
            "INSERT INTO clientes (id, asiento_id, nombre, creado_en, actualizado_en) "
            "VALUES (CAST(%s AS uuid), CAST(%s AS uuid), 'Propio', now(), now())",
            (str(nuevo), str(ASIENTO_A)),
        )
        assert cursor.rowcount == 1

    with conexion_rol("terralia_user") as cursor:
        cursor.execute("SELECT count(*) FROM clientes WHERE id = CAST(%s AS uuid)", (str(nuevo),))
        assert cursor.fetchone()[0] == 1


def test_catalogo_rls_y_privilegios_de_oficina(client, escenario_oficina):
    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            """
            SELECT relname, relrowsecurity
            FROM pg_class
            WHERE relname IN ('clientes', 'expedientes', 'encargos')
            """
        )
        estado = dict(cursor.fetchall())
        assert estado == {"clientes": True, "expedientes": True, "encargos": True}

        cursor.execute(
            """
            SELECT tablename, policyname, cmd, qual, with_check
            FROM pg_policies
            WHERE tablename IN ('clientes', 'expedientes', 'encargos')
            """
        )
        politicas = cursor.fetchall()
        nombres = {fila[1] for fila in politicas}
        for tabla in ("clientes", "expedientes", "encargos"):
            assert {
                f"{tabla}_tenant_select",
                f"{tabla}_tenant_insert",
                f"{tabla}_tenant_update",
                f"{tabla}_tenant_delete",
            } <= nombres
        assert all(
            "current_setting" in (fila[3] or "") or "current_setting" in (fila[4] or "")
            for fila in politicas
        )

        cursor.execute(
            """
            SELECT
                has_table_privilege('terralia_app', 'clientes', 'SELECT'),
                has_table_privilege('terralia_app', 'clientes', 'INSERT'),
                has_table_privilege('terralia_app', 'clientes', 'UPDATE'),
                has_table_privilege('terralia_app', 'clientes', 'DELETE'),
                has_table_privilege('terralia_app', 'clientes', 'TRUNCATE'),
                has_table_privilege('terralia_app', 'expedientes', 'SELECT'),
                has_table_privilege('terralia_app', 'encargos', 'SELECT')
            """
        )
        assert cursor.fetchone() == (True, True, True, True, False, True, True)


# ---------------------------------------------------------------------------
# Aislamiento a nivel API
# ---------------------------------------------------------------------------


def test_api_dos_asientos_no_se_ven_ni_se_mutan(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    ids_a = _sembrar_tres(client, token_a)
    _sembrar_tres(client, token_b)

    for coleccion in ("clientes", "expedientes", "encargos"):
        assert [fila["id"] for fila in _listar(client, token_a, coleccion).json()["items"]] == [
            ids_a[coleccion]
        ]
        # El parámetro asiento no cambia el ámbito: manda la sesión.
        ajenos = _listar(
            client, token_b, coleccion, params={"asiento": str(ASIENTO_A)}
        ).json()["items"]
        assert ids_a[coleccion] not in {fila["id"] for fila in ajenos}

        respuesta = _actualizar(
            client, token_b, coleccion, ids_a[coleccion], {"notas": "HACKED"}
        )
        assert respuesta.status_code == 404
        assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

        respuesta = _borrar(client, token_b, coleccion, ids_a[coleccion])
        assert respuesta.status_code == 404
        assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

    # El dato del asiento A sigue intacto y sin la mutación ajena.
    for coleccion in ("clientes", "expedientes", "encargos"):
        filas = _listar(client, token_a, coleccion).json()["items"]
        assert [fila["id"] for fila in filas] == [ids_a[coleccion]]
        assert filas[0].get("notas") != "HACKED"

    with conexion_rol("terralia_user") as cursor:
        for coleccion in ("clientes", "expedientes", "encargos"):
            cursor.execute(f"SELECT count(*) FROM {coleccion}")
            assert cursor.fetchone()[0] == 2, coleccion


def test_html_almacenado_se_devuelve_como_dato_json(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    creada = _crear(
        client,
        token,
        "clientes",
        {"nombre": HTML, "notas": HTML, "direccion": "<script>alert(1)</script>"},
    )
    assert creada.status_code == 200

    respuesta = _listar(client, token, "clientes")
    assert respuesta.headers["content-type"].startswith("application/json")
    guardado = respuesta.json()["items"][0]
    assert guardado["nombre"] == HTML
    assert guardado["notas"] == HTML
    assert guardado["direccion"] == "<script>alert(1)</script>"
    assert "&lt;" not in guardado["nombre"]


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
    client, escenario_oficina, malicioso
):
    token = escenario_oficina.a_gestor_token
    respuesta = _actualizar(
        client, token, "clientes", malicioso, {"telefono": "600"}
    )
    assert respuesta.status_code == 404

    respuesta = _borrar(client, token, "clientes", malicioso)
    assert respuesta.status_code == 404

    assert client.get("/api/health").status_code == 200
    assert _listar(client, token, "clientes").json()["items"] == []


# ---------------------------------------------------------------------------
# Gate humano sobre las rutas nuevas (sin duplicar el de EX-03)
# ---------------------------------------------------------------------------


def test_gate_humano_borrado_oficina(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    item = _crear(client, token, "clientes", CLIENTE).json()["item"]

    respuesta = _borrar(client, token, "clientes", item["id"], confirmar_si=False)
    assert respuesta.status_code == 428
    assert respuesta.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert [fila["id"] for fila in _listar(client, token, "clientes").json()["items"]] == [
        item["id"]
    ]

    # Las cabeceras HTTP son ASCII; «SÍ» con acento viaja como bytes latin-1 y
    # tampoco vale: el contrato exige el literal ASCII «SI».
    for cabecera in ("NO", "", "SÍ".encode("latin-1"), "true"):
        respuesta = client.delete(
            f"/api/oficina/clientes/{item['id']}",
            headers={**auth(token), "X-Confirmar": cabecera},
        )
        assert respuesta.status_code == 428, repr(cabecera)

    # La normalización del gate de EX-03 acepta minúsculas y espacios.
    respuesta = client.delete(
        f"/api/oficina/clientes/{item['id']}",
        headers={**auth(token), "X-Confirmar": " si "},
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ok": True}


def test_gate_humano_deja_el_428_auditado(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    item = _crear(client, token, "clientes", CLIENTE).json()["item"]
    antes = len(filas_ledger())

    respuesta = _borrar(client, token, "clientes", item["id"], confirmar_si=False)
    assert respuesta.status_code == 428

    eventos = filas_ledger()[antes:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert {str(evento["request_id"]) for evento in eventos} == {
        respuesta.headers["x-request-id"]
    }
    assert eventos[0]["estado"] is None
    assert eventos[1]["estado"] == 428
    assert {evento["modulo"] for evento in eventos} == {"oficina"}
    assert {evento["ruta"] for evento in eventos} == {"/api/oficina/clientes/" + item["id"]}


def test_borrado_ajeno_y_sin_sesion(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    ajeno = _crear(client, token_b, "clientes", {"nombre": "Solo de B"}).json()["item"]

    respuesta = _borrar(client, token_a, "clientes", ajeno["id"])
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}
    assert contar("clientes") == 1

    # Sin sesión: el gate puede responder 428 antes de la autenticación.
    respuesta = _borrar(client, None, "clientes", ajeno["id"], confirmar_si=False)
    assert respuesta.status_code in (401, 428)
    respuesta = _borrar(client, None, "clientes", ajeno["id"])
    assert respuesta.status_code == 401
    assert contar("clientes") == 1


# ---------------------------------------------------------------------------
# Ledger de las mutaciones nuevas
# ---------------------------------------------------------------------------


def test_ledger_de_mutaciones_oficina(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    creada = _crear(client, token, "clientes", CLIENTE)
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

    actualizada = _actualizar(
        client, token, "clientes", item_id, {"telefono": "600"}
    )
    assert actualizada.status_code == 200
    assert [evento["evento"] for evento in filas_ledger()[2:]] == ["intent", "result"]
    assert filas_ledger()[3]["estado"] == 200

    inexistente = _actualizar(
        client, token, "clientes", str(uuid.uuid4()), {"telefono": "600"}
    )
    assert inexistente.status_code == 404
    assert filas_ledger()[5]["estado"] == 404

    invalida = _crear(client, token, "clientes", {})
    assert invalida.status_code == 422
    assert filas_ledger()[7]["estado"] == 422

    sin_sesion = client.post("/api/oficina/clientes", json={"item": CLIENTE})
    assert sin_sesion.status_code == 401
    assert filas_ledger()[9]["estado"] == 401

    plataforma = _crear(client, escenario_oficina.plataforma_token, "clientes", CLIENTE)
    assert plataforma.status_code == 403
    assert filas_ledger()[11]["estado"] == 403

    borrada = _borrar(client, token, "clientes", item_id)
    assert borrada.status_code == 200
    assert filas_ledger()[13]["estado"] == 200
    assert filas_ledger()[12]["evento"] == "intent"

    # Los GET de oficina y de búsqueda no se auditan.
    antes = len(filas_ledger())
    assert _listar(client, token, "clientes").status_code == 200
    assert client.get(
        "/api/buscar", params={"q": "comunidad"}, headers=auth(token)
    ).status_code == 200
    assert len(filas_ledger()) == antes


def test_ledger_registra_el_asiento_de_la_sesion_no_la_query(client, escenario_oficina):
    respuesta = client.post(
        "/api/oficina/clientes",
        json={"item": CLIENTE},
        headers=auth(escenario_oficina.a_gestor_token),
        params={"asiento": str(ASIENTO_B)},
    )
    assert respuesta.status_code == 200
    filas = filas_ledger()
    assert {str(fila["asiento_id"]) for fila in filas} == {str(ASIENTO_A)}
    assert "OFI-A" not in str([fila["asiento_id"] for fila in filas])


# ---------------------------------------------------------------------------
# Concurrencia (lección de integridad del legacy)
# ---------------------------------------------------------------------------


def test_veinte_altas_simultaneas_no_pierden_filas(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    def crear(indice: int):
        return _crear(
            client, token, "clientes", {"nombre": f"Concurrente {indice}"}
        )

    with ThreadPoolExecutor(max_workers=20) as pool:
        respuestas = list(pool.map(crear, range(20)))

    assert [respuesta.status_code for respuesta in respuestas] == [200] * 20
    ids = {respuesta.json()["item"]["id"] for respuesta in respuestas}
    assert len(ids) == 20
    assert contar("clientes") == 20
    listado = _listar(client, token, "clientes").json()["items"]
    assert len(listado) == 20
    assert {fila["id"] for fila in listado} == ids
