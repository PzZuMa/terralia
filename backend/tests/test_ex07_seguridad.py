"""EX-07 · aislamiento, gate humano, ledger y concurrencia de horas y diario.

Se derivan las lecciones de la matriz adversarial y de integridad del sistema
anterior, adaptadas a la arquitectura nueva:

* el aislamiento vive en RLS: ``terralia_app`` no lee, inserta, mueve ni borra
  filas de otro asiento en ``horas``, ``diario_obra`` y ``diario_adjuntos``,
  aunque conozca los identificadores;
* el gate humano de EX-03 actúa sobre los dos DELETE nuevos sin duplicar
  lógica: sin ``X-Confirmar: SI`` → 428 ``HUMAN_GATE_CONFIRMACION`` y el dato
  sigue;
* toda mutación deja ``intent`` y ``result`` con el estado real (200, 401, 403,
  404, 422, 428), módulo ``oficina`` y el asiento de la sesión; los GET
  (incluida la descarga de adjuntos) no se auditan;
* 10 entradas de diario y 10 horas simultáneas no pierden filas y
  ``totalMinutos`` cuadra.
"""

from __future__ import annotations

import base64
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

TABLAS_NEGOCIO = ("horas", "diario_obra", "diario_adjuntos")
HTML = '<img src=x onerror="window.__xss=true"><b>negrita</b>'
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 96


def _data_url(contenido: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(contenido).decode("ascii")


def _expediente(client, token: str, ref: str = "2026-800") -> str:
    respuesta = client.post(
        "/api/oficina/expedientes",
        json={"item": {"ref": ref, "titulo": "Base seguridad"}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]["id"]


def _hora(client, token: str, minutos: int = 10, **extra):
    cuerpo = {"tipo": "estructural", "minutos": minutos, **extra}
    return client.post("/api/horas", json=cuerpo, headers=auth(token))


def _diario(client, token: str, texto: str, fotos: list | None = None):
    item = {"texto": texto}
    if fotos is not None:
        item["fotos"] = fotos
    return client.post(
        "/api/oficina/diarioobra", json={"item": item}, headers=auth(token)
    )


def _sembrar(client, token: str) -> dict[str, str]:
    expediente = _expediente(client, token)
    hora = _hora(client, token, 10, expedienteId=expediente).json()["hora"]
    entrada = _diario(
        client,
        token,
        "Entrada del asiento",
        [{"nombre": "foto.jpg", "datos": _data_url(JPEG), "kb": 1}],
    ).json()["item"]
    return {
        "expediente": expediente,
        "hora": hora["id"],
        "diario": entrada["id"],
        "adjunto": entrada["fotos"][0]["id"],
        "url_adjunto": entrada["fotos"][0]["url"],
    }


# ---------------------------------------------------------------------------
# Aislamiento a nivel SQL
# ---------------------------------------------------------------------------


def test_rls_sql_aislamiento_en_las_tres_tablas(client, escenario_oficina, tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIO_ADJUNTOS_DIR", str(tmp_path / "adjuntos"))
    ids_a = _sembrar(client, escenario_oficina.a_gestor_token)
    ids_b = _sembrar(client, escenario_oficina.b_gestor_token)

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla, propio, ajeno in (
            ("horas", ids_a["hora"], ids_b["hora"]),
            ("diario_obra", ids_a["diario"], ids_b["diario"]),
            ("diario_adjuntos", ids_a["adjunto"], ids_b["adjunto"]),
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


def test_rls_sql_no_permite_mutar_ni_mover_lo_ajeno(client, escenario_oficina, tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIO_ADJUNTOS_DIR", str(tmp_path / "adjuntos"))
    ids_a = _sembrar(client, escenario_oficina.a_gestor_token)
    ids_b = _sembrar(client, escenario_oficina.b_gestor_token)

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla, ajeno in (
            ("horas", ids_b["hora"]),
            ("diario_obra", ids_b["diario"]),
            ("diario_adjuntos", ids_b["adjunto"]),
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

        with pytest.raises(errors.InsufficientPrivilege):
            cursor.execute(
                "UPDATE horas SET asiento_id = CAST(%s AS uuid) "
                "WHERE id = CAST(%s AS uuid)",
                (str(ASIENTO_B), ids_a["hora"]),
            )

    with pytest.raises(errors.InsufficientPrivilege):
        with conexion_rls(ASIENTO_A) as cursor:
            cursor.execute(
                "INSERT INTO horas (id, asiento_id, usuario, fase, tipo, minutos, nota, t) "
                "VALUES (CAST(%s AS uuid), CAST(%s AS uuid), 'x', 'general', "
                "'directa', 1, '', now())",
                (str(uuid.uuid4()), str(ASIENTO_B)),
            )

    nuevo = uuid.uuid4()
    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute(
            "INSERT INTO horas (id, asiento_id, usuario, fase, tipo, minutos, nota, t) "
            "VALUES (CAST(%s AS uuid), CAST(%s AS uuid), 'x', 'general', "
            "'directa', 1, '', now())",
            (str(nuevo), str(ASIENTO_A)),
        )
        assert cursor.rowcount == 1

    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            "SELECT count(*) FROM horas WHERE id = CAST(%s AS uuid)", (str(nuevo),)
        )
        assert cursor.fetchone()[0] == 1


def test_catalogo_rls_y_privilegios_de_ex07(client, escenario_oficina):
    with conexion_rol("terralia_user") as cursor:
        cursor.execute(
            """
            SELECT relname, relrowsecurity
            FROM pg_class
            WHERE relname IN ('horas', 'diario_obra', 'diario_adjuntos')
            """
        )
        estado = dict(cursor.fetchall())
        for tabla in TABLAS_NEGOCIO:
            assert estado[tabla] is True, tabla

        cursor.execute(
            """
            SELECT tablename, policyname, qual, with_check
            FROM pg_policies
            WHERE tablename IN ('horas', 'diario_obra', 'diario_adjuntos')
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

        cursor.execute(
            """
            SELECT
                has_table_privilege('terralia_app', 'horas', 'SELECT'),
                has_table_privilege('terralia_app', 'horas', 'INSERT'),
                has_table_privilege('terralia_app', 'horas', 'UPDATE'),
                has_table_privilege('terralia_app', 'horas', 'DELETE'),
                has_table_privilege('terralia_app', 'horas', 'TRUNCATE'),
                has_table_privilege('terralia_app', 'diario_obra', 'SELECT'),
                has_table_privilege('terralia_app', 'diario_obra', 'TRUNCATE'),
                has_table_privilege('terralia_app', 'diario_adjuntos', 'SELECT'),
                has_table_privilege('terralia_app', 'diario_adjuntos', 'TRUNCATE')
            """
        )
        assert cursor.fetchone() == (
            True,
            True,
            True,
            True,
            False,
            True,
            False,
            True,
            False,
        )


# ---------------------------------------------------------------------------
# Aislamiento a nivel API
# ---------------------------------------------------------------------------


def test_api_dos_asientos_no_se_ven_ni_se_mutan(client, escenario_oficina, tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIO_ADJUNTOS_DIR", str(tmp_path / "adjuntos"))
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    ids_a = _sembrar(client, token_a)
    ids_b = _sembrar(client, token_b)

    assert [fila["id"] for fila in client.get(
        "/api/horas", headers=auth(token_a)
    ).json()["horas"]] == [ids_a["hora"]]
    assert [fila["id"] for fila in client.get(
        "/api/horas",
        params={"asiento": str(ASIENTO_B)},
        headers=auth(token_a),
    ).json()["horas"]] == [ids_a["hora"]]

    assert [fila["id"] for fila in client.get(
        "/api/oficina/diarioobra", headers=auth(token_a)
    ).json()["items"]] == [ids_a["diario"]]
    assert ids_b["diario"] not in {
        fila["id"]
        for fila in client.get(
            "/api/oficina/diarioobra",
            params={"asiento": str(ASIENTO_A)},
            headers=auth(token_a),
        ).json()["items"]
    }

    # Borrar lo ajeno: 404 y el dato sigue intacto.
    for url in (
        f"/api/horas/{ids_b['hora']}",
        f"/api/oficina/diarioobra/{ids_b['diario']}",
    ):
        respuesta = client.delete(url, headers=confirmar(auth(token_a)))
        assert respuesta.status_code == 404, (url, respuesta.status_code)
    descarga_ajena = client.get(ids_b["url_adjunto"], headers=auth(token_a))
    assert descarga_ajena.status_code == 404
    assert ids_b["hora"] in {
        fila["id"] for fila in client.get("/api/horas", headers=auth(token_b)).json()["horas"]
    }
    assert ids_b["diario"] in {
        fila["id"]
        for fila in client.get(
            "/api/oficina/diarioobra", headers=auth(token_b)
        ).json()["items"]
    }

    with conexion_rol("terralia_user") as cursor:
        for tabla, esperado in (
            ("horas", 2),
            ("diario_obra", 2),
            ("diario_adjuntos", 2),
        ):
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == esperado, tabla


def test_html_almacenado_se_devuelve_como_dato_json(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    hora = _hora(client, token, 5, nota=HTML).json()["hora"]
    entrada = _diario(client, token, HTML).json()["item"]

    respuesta_horas = client.get("/api/horas", headers=auth(token))
    assert respuesta_horas.headers["content-type"].startswith("application/json")
    assert respuesta_horas.json()["horas"][0]["nota"] == HTML
    assert "&lt;" not in respuesta_horas.json()["horas"][0]["nota"]

    respuesta_diario = client.get("/api/oficina/diarioobra", headers=auth(token))
    assert respuesta_diario.headers["content-type"].startswith("application/json")
    assert respuesta_diario.json()["items"][0]["texto"] == HTML
    assert respuesta_diario.json()["items"][0]["id"] == entrada["id"]
    assert "&lt;" not in respuesta_diario.json()["items"][0]["texto"]
    assert hora["nota"] == HTML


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
    respuesta = client.delete(
        f"/api/horas/{malicioso}", headers=confirmar(auth(token))
    )
    assert respuesta.status_code == 404
    respuesta = client.delete(
        f"/api/oficina/diarioobra/{malicioso}", headers=confirmar(auth(token))
    )
    assert respuesta.status_code == 404
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/horas", headers=auth(token)).json()["horas"] == []


# ---------------------------------------------------------------------------
# Gate humano y ledger
# ---------------------------------------------------------------------------


def test_gate_humano_borrado_de_horas_y_diario(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    hora = _hora(client, token, 5).json()["hora"]
    entrada = _diario(client, token, "A borrar").json()["item"]

    for url, item_id, listado in (
        (
            f"/api/horas/{hora['id']}",
            hora["id"],
            lambda: client.get("/api/horas", headers=auth(token)).json()["horas"],
        ),
        (
            f"/api/oficina/diarioobra/{entrada['id']}",
            entrada["id"],
            lambda: client.get(
                "/api/oficina/diarioobra", headers=auth(token)
            ).json()["items"],
        ),
    ):
        sin_gate = client.delete(url, headers=auth(token))
        assert sin_gate.status_code == 428
        assert sin_gate.json() == {
            "ok": False,
            "error": "HUMAN_GATE_CONFIRMACION",
            "modulo": "oficina",
        }
        assert item_id in {fila["id"] for fila in listado()}

        con_gate = client.delete(url, headers=confirmar(auth(token)))
        assert con_gate.status_code == 200
        assert item_id not in {fila["id"] for fila in listado()}


def test_gate_humano_deja_el_428_auditado(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    hora = _hora(client, token, 5).json()["hora"]
    entrada = _diario(client, token, "Auditada").json()["item"]

    for url in (
        f"/api/horas/{hora['id']}",
        f"/api/oficina/diarioobra/{entrada['id']}",
    ):
        antes = len(filas_ledger())
        respuesta = client.delete(url, headers=auth(token))
        assert respuesta.status_code == 428

        eventos = filas_ledger()[antes:]
        assert [evento["evento"] for evento in eventos] == ["intent", "result"]
        assert {str(evento["request_id"]) for evento in eventos} == {
            respuesta.headers["x-request-id"]
        }
        assert eventos[0]["estado"] is None
        assert eventos[1]["estado"] == 428
        assert {evento["modulo"] for evento in eventos} == {"oficina"}
        assert {evento["metodo"] for evento in eventos} == {"DELETE"}


def test_ledger_de_mutaciones_ex07(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    expediente = _expediente(client, token, "2026-810")

    creada = _hora(client, token, 30, expedienteId=expediente)
    assert creada.status_code == 200
    hora_id = creada.json()["hora"]["id"]
    eventos = filas_ledger()[-2:]
    assert [evento["evento"] for evento in eventos] == ["intent", "result"]
    assert eventos[0]["metodo"] == "POST"
    assert eventos[1]["estado"] == 200
    assert {evento["modulo"] for evento in eventos} == {"oficina"}
    assert {evento["asiento_id"] for evento in eventos} == {ASIENTO_A}
    assert {evento["actor_id"] for evento in eventos} == {GESTOR_A}
    assert {evento["ruta"] for evento in eventos} == {"/api/horas"}

    # 404 de expediente y 422 de UUID malformado.
    inexistente = _hora(
        client, token, 5, expedienteId=str(uuid.uuid4())
    )
    assert inexistente.status_code == 404
    assert filas_ledger()[-1]["estado"] == 404

    invalida = _hora(
        client, token, 5, expedienteId="no-es-un-uuid"
    )
    assert invalida.status_code == 422
    assert filas_ledger()[-1]["estado"] == 422

    # 401 sin sesión y 403 de usuario de plataforma.
    sin_sesion = client.post(
        "/api/oficina/diarioobra", json={"item": {"texto": "x"}}
    )
    assert sin_sesion.status_code == 401
    assert filas_ledger()[-1]["estado"] == 401
    assert filas_ledger()[-1]["actor_id"] is None

    plataforma = _diario(
        client, escenario_oficina.plataforma_token, "sin asiento"
    )
    assert plataforma.status_code == 403
    assert filas_ledger()[-1]["estado"] == 403
    assert filas_ledger()[-1]["asiento_id"] is None

    # Borrado correcto y borrado fantasma.
    borrada = client.delete(
        f"/api/horas/{hora_id}", headers=confirmar(auth(token))
    )
    assert borrada.status_code == 200
    assert filas_ledger()[-1]["estado"] == 200

    fantasma = client.delete(
        f"/api/horas/{hora_id}", headers=confirmar(auth(token))
    )
    assert fantasma.status_code == 404
    assert filas_ledger()[-1]["estado"] == 404


def test_get_y_descarga_no_se_auditan(client, escenario_oficina, tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIO_ADJUNTOS_DIR", str(tmp_path / "adjuntos"))
    token = escenario_oficina.a_gestor_token
    entrada = _diario(
        client,
        token,
        "Con foto",
        [{"nombre": "f.jpg", "datos": _data_url(JPEG)}],
    ).json()["item"]

    antes = len(filas_ledger())
    assert client.get("/api/horas", headers=auth(token)).status_code == 200
    assert (
        client.get("/api/oficina/diarioobra", headers=auth(token)).status_code == 200
    )
    assert (
        client.get(entrada["fotos"][0]["url"], headers=auth(token)).status_code == 200
    )
    assert len(filas_ledger()) == antes


# ---------------------------------------------------------------------------
# Concurrencia (lección de integridad del legacy)
# ---------------------------------------------------------------------------


def test_diez_diario_y_diez_horas_simultaneas_no_pierden_filas(
    client, escenario_oficina
):
    token = escenario_oficina.a_gestor_token

    def crear_diario(indice: int):
        return _diario(client, token, f"ráfaga {indice}").status_code

    def crear_hora(indice: int):
        return _hora(client, token, 5).status_code

    with ThreadPoolExecutor(max_workers=20) as pool:
        estados = list(pool.map(crear_diario, range(10))) + list(
            pool.map(crear_hora, range(10))
        )

    assert estados == [200] * 20
    diario = client.get(
        "/api/oficina/diarioobra", headers=auth(token)
    ).json()["items"]
    horas = client.get("/api/horas", headers=auth(token)).json()
    assert len([fila for fila in diario if fila["texto"].startswith("ráfaga ")]) == 10
    assert len(horas["horas"]) == 10
    assert horas["totalMinutos"] == 50
    assert horas["totalSemana"] == 50
    assert contar("diario_obra") == 10
    assert contar("horas") == 10
