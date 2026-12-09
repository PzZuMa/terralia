"""EX-11 · aislamiento, roles y ledger de CAD/FreeCAD.

Cualquier rol del asiento puede usar CAD y FreeCAD, como la mesa. El usuario
de plataforma sin asiento recibe 403 y sin sesión 401. El asiento sale siempre
de ``get_tenant_context``; la query ``asiento`` se ignora. RLS se prueba a
nivel SQL sobre ``cad_dxf``, ``planos`` y ``freecad_modelos``.

Los GET no se auditan; las mutaciones de CAD/FreeCAD dejan intent/result con el
estado real y módulo ``cad`` (la 0014 añade ``/api/freecad`` al contrato). El
ledger no guarda cuerpos, geometrías ni binarios.
"""

from __future__ import annotations

import uuid

import psycopg2
import pytest
from cad_soporte import auth, subir_dxf
from ex10_soporte import ASIENTO_A, ASIENTO_B, ROLES_ASIENTO
from oficina_soporte import conexion_rls, filas_ledger
from sqlalchemy import text

from app.database.base import engine


def _eventos() -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT evento, metodo, ruta, estado, modulo, payload "
                    "FROM auditoria_eventos ORDER BY seq"
                )
            ).mappings()
        ]


def test_rutas_sin_sesion_401(client):
    assert client.post("/api/cad/dxf", content=b"x").status_code == 401
    assert client.get(f"/api/cad/dxf/{uuid.uuid4()}.dxf").status_code == 401
    assert (
        client.post(f"/api/cad/dxf/{uuid.uuid4()}.dxf/unidades", json={"unidades": "m"}).status_code
        == 401
    )
    assert client.get("/api/cad/estado").status_code == 401
    assert client.post("/api/freecad/modelo", json={}).status_code == 401
    assert client.get("/api/freecad/estado").status_code == 401
    assert client.get(f"/api/freecad/descarga/{uuid.uuid4()}/modelo.ifc").status_code == 401


def test_plataforma_sin_asiento_403(client, escenario_ex10, dxf_dir):
    token = escenario_ex10.plataforma_token
    assert client.post("/api/cad/dxf", content=b"x", headers=auth(token)).status_code == 403
    assert client.get("/api/cad/estado", headers=auth(token)).status_code == 403
    assert client.get("/api/freecad/estado", headers=auth(token)).status_code == 403


def test_cualquier_rol_del_asiento_usa_cad(client, escenario_ex10, dxf_dir, planos_dir):
    contenido = dxf_dir["vivienda"].read_bytes()
    for rol in ROLES_ASIENTO:
        token = escenario_ex10.tokens[rol]
        subida = subir_dxf(client, token, contenido, f"{rol}.dxf")
        assert subida.status_code == 200, (rol, subida.text)
        archivo = subida.json()["archivo"]
        assert client.get(f"/api/cad/dxf/{archivo}", headers=auth(token)).status_code == 200
        assert (
            client.post(
                f"/api/cad/dxf/{archivo}/unidades",
                json={"unidades": "mm"},
                headers=auth(token),
            ).status_code
            == 200
        )
        assert client.get("/api/cad/estado", headers=auth(token)).status_code == 200


def test_query_asiento_se_ignora(client, escenario_ex10, dxf_dir):
    token_a = escenario_ex10.tokens["gestor"]
    token_b = escenario_ex10.b_gestor_token
    subida = subir_dxf(client, token_a, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf")
    archivo = subida.json()["archivo"]
    # Aunque B pida el asiento A en la query, RLS manda.
    assert (
        client.get(f"/api/cad/dxf/{archivo}?asiento={ASIENTO_A}", headers=auth(token_b)).status_code
        == 404
    )
    # La respuesta no expone el asiento.
    geometria = client.get(f"/api/cad/dxf/{archivo}", headers=auth(token_a))
    assert "asiento" not in geometria.text
    estado = client.get("/api/cad/estado", headers=auth(token_a))
    assert "asiento" not in estado.text


def test_rls_sql_cad_dxf_y_planos(client, escenario_ex10, dxf_dir):
    token = escenario_ex10.tokens["gestor"]
    archivo = subir_dxf(client, token, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf").json()[
        "archivo"
    ]
    with engine.connect() as connection:
        plano_id = connection.execute(
            text("SELECT id FROM planos WHERE archivo = :archivo"),
            {"archivo": archivo},
        ).scalar_one()
    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT count(*) FROM planos")
        assert cursor.fetchone()[0] == 1
        cursor.execute("SELECT count(*) FROM cad_dxf")
        assert cursor.fetchone()[0] == 1
        # No puede mover la fila al otro asiento.
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cursor.execute(
                "UPDATE cad_dxf SET asiento_id = %s WHERE plano_id = %s",
                (str(ASIENTO_B), str(plano_id)),
            )

    with conexion_rls(ASIENTO_B) as cursor:
        cursor.execute("SELECT count(*) FROM planos")
        assert cursor.fetchone()[0] == 0
        cursor.execute("SELECT count(*) FROM cad_dxf")
        assert cursor.fetchone()[0] == 0

    with conexion_rls(None) as cursor:
        cursor.execute("SELECT count(*) FROM cad_dxf")
        assert cursor.fetchone()[0] == 0


def test_rls_sql_insert_ajeno_denegado(client, escenario_ex10, dxf_dir):
    # Planos de A y B creados por el propietario (sin RLS) para probar INSERT.
    plano_a = uuid.uuid4()
    plano_b = uuid.uuid4()
    with engine.begin() as connection:
        for plano_id, asiento, original in (
            (plano_a, ASIENTO_A, "a.dxf"),
            (plano_b, ASIENTO_B, "b.dxf"),
        ):
            connection.execute(
                text(
                    "INSERT INTO planos (id, asiento_id, archivo, tipo, original, bytes, sha256) "
                    "VALUES (:id, :asiento, :archivo, 'application/dxf', :original, 1, 'x')"
                ),
                {
                    "id": plano_id,
                    "asiento": asiento,
                    "archivo": f"{uuid.uuid4()}.dxf",
                    "original": original,
                },
            )

    with conexion_rls(ASIENTO_A) as cursor:
        # La fila propia sí se puede insertar.
        cursor.execute(
            "INSERT INTO cad_dxf (plano_id, asiento_id, unidades, geometria, resumen, avisos) "
            "VALUES (%s, %s, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '[]'::jsonb)",
            (str(plano_a), str(ASIENTO_A)),
        )
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cursor.execute("SAVEPOINT intento_ajeno")
            cursor.execute(
                "INSERT INTO cad_dxf (plano_id, asiento_id, unidades, geometria, resumen, avisos) "
                "VALUES (%s, %s, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '[]'::jsonb)",
                (str(plano_b), str(ASIENTO_B)),
            )
        cursor.execute("ROLLBACK TO SAVEPOINT intento_ajeno")


def test_privilegios_del_rol_de_ejecucion():
    with engine.connect() as connection:
        filas = connection.execute(
            text(
                """
                SELECT table_name, privilege_type
                FROM information_schema.role_table_grants
                WHERE grantee = 'terralia_app'
                  AND table_name IN ('cad_dxf', 'freecad_modelos', 'planos')
                """
            )
        ).all()
    concesiones = {(tabla, privilegio) for tabla, privilegio in filas}
    assert ("cad_dxf", "SELECT") in concesiones
    assert ("cad_dxf", "INSERT") in concesiones
    assert ("cad_dxf", "UPDATE") in concesiones
    assert ("cad_dxf", "DELETE") not in concesiones
    assert ("cad_dxf", "TRUNCATE") not in concesiones
    assert ("freecad_modelos", "SELECT") in concesiones
    assert ("freecad_modelos", "INSERT") in concesiones
    assert ("freecad_modelos", "DELETE") not in concesiones
    assert ("freecad_modelos", "TRUNCATE") not in concesiones


def test_ledger_de_mutaciones_cad(client, escenario_ex10, dxf_dir, monkeypatch):
    monkeypatch.setenv("FREECAD_CMD", "/ruta/que/no/existe/freecadcmd")
    token = escenario_ex10.tokens["gestor"]
    archivo = subir_dxf(client, token, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf").json()[
        "archivo"
    ]
    client.post(
        f"/api/cad/dxf/{archivo}/unidades",
        json={"unidades": "mm"},
        headers=auth(token),
    )
    client.post(
        "/api/freecad/modelo",
        json={"escala": 0.01, "items": [{"tipo": "recuento", "puntos": [{"x": 1, "y": 1}]}]},
        headers=auth(token),
    )

    eventos = _eventos()
    mutaciones = [e for e in eventos if e["ruta"].startswith(("/api/cad", "/api/freecad"))]
    assert [e["evento"] for e in mutaciones] == ["intent", "result"] * 3
    assert all(e["modulo"] == "cad" for e in mutaciones)
    assert [e["estado"] for e in mutaciones if e["evento"] == "result"] == [200, 200, 501]
    # Ni cuerpos ni geometrías en el ledger.
    for evento in mutaciones:
        texto_payload = str(evento["payload"])
        assert "recintos" not in texto_payload
        assert "SECTION" not in texto_payload


def test_los_get_no_se_auditan(client, escenario_ex10, dxf_dir):
    token = escenario_ex10.tokens["gestor"]
    archivo = subir_dxf(client, token, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf").json()[
        "archivo"
    ]
    antes = len(filas_ledger())
    assert client.get(f"/api/cad/dxf/{archivo}", headers=auth(token)).status_code == 200
    assert client.get("/api/cad/estado", headers=auth(token)).status_code == 200
    assert client.get("/api/freecad/estado", headers=auth(token)).status_code == 200
    assert len(filas_ledger()) == antes
