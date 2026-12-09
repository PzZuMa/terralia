"""EX-10 · aislamiento, roles y privilegios de la mesa.

La mesa no es solo estudio/gestor: **cualquier** rol del asiento puede usarla,
como en el legacy. El usuario de plataforma sin asiento recibe 403 y sin sesión
401. El asiento sale siempre de ``get_tenant_context``; la query ``asiento`` se
ignora. RLS se prueba a nivel SQL sobre ``proyectos``, ``mediciones`` y
``planos``, y se fija que ``/planos/...`` (servido estático del legacy) ya no
existe.
"""

from __future__ import annotations

import uuid

import psycopg2
import pytest
from ex10_soporte import ROLES_ASIENTO, auth, confirmar
from oficina_soporte import conexion_rls
from sqlalchemy import text

from app.database.base import engine

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24

RUTAS_CON_SESION = (
    ("GET", "/api/proyectos", None),
    ("POST", "/api/proyectos", {"nombre": "X"}),
    ("GET", "/api/proyectos/{id}", None),
    ("PUT", "/api/proyectos/{id}", {"nombre": "Y"}),
    ("DELETE", "/api/proyectos/{id}", None),
    ("POST", "/api/proyectos/calibrar", {"px": 10, "valor": 1, "unidad": "m"}),
    (
        "POST",
        "/api/proyectos/sugerencias",
        {"escala": None, "sistema": "m", "items": []},
    ),
    ("POST", "/api/planos", None),
    ("GET", "/api/planos/{archivo}", None),
)


def _peticion(client, metodo, ruta, headers, cuerpo=None, contenido=None):
    kwargs = {"headers": headers}
    if metodo == "DELETE":
        # El gate global de EX-03 responde antes que la autenticación; aquí se
        # prueba el 401/403, así que la confirmación humana va presente.
        kwargs["headers"] = {**headers, "X-Confirmar": "SI"}
    if cuerpo is not None:
        kwargs["json"] = cuerpo
    if contenido is not None:
        kwargs["content"] = contenido
        kwargs["headers"] = {**kwargs["headers"], "X-Tipo": "image/png"}
    return client.request(metodo, ruta, **kwargs)


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), RUTAS_CON_SESION)
def test_sin_sesion_401(client, metodo, ruta, cuerpo):
    resuelta = ruta.replace("{id}", str(uuid.uuid4())).replace("{archivo}", f"{uuid.uuid4()}.png")
    respuesta = _peticion(
        client, metodo, resuelta, {}, cuerpo, contenido=PNG if "planos" in ruta else None
    )
    assert respuesta.status_code == 401


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), RUTAS_CON_SESION)
def test_usuario_de_plataforma_sin_asiento_403(client, escenario_ex10, metodo, ruta, cuerpo):
    resuelta = ruta.replace("{id}", str(uuid.uuid4())).replace("{archivo}", f"{uuid.uuid4()}.png")
    respuesta = _peticion(
        client,
        metodo,
        resuelta,
        auth(escenario_ex10.plataforma_token),
        cuerpo,
        contenido=PNG if "planos" in ruta else None,
    )
    assert respuesta.status_code == 403


@pytest.mark.parametrize("rol", ROLES_ASIENTO)
def test_todos_los_roles_del_asiento_pueden_usar_la_mesa(client, escenario_ex10, planos_dir, rol):
    token = escenario_ex10.tokens[rol]
    alta = client.post("/api/proyectos", json={"nombre": f"Proyecto {rol}"}, headers=auth(token))
    assert alta.status_code == 200
    proyecto = alta.json()["proyecto"]

    lista = client.get("/api/proyectos", headers=auth(token))
    assert lista.status_code == 200
    assert any(item["id"] == proyecto["id"] for item in lista.json()["proyectos"])

    detalle = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token))
    assert detalle.status_code == 200

    put = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"nombre": f"Proyecto {rol} v2"},
        headers=auth(token),
    )
    assert put.status_code == 200

    subida = client.post(
        "/api/planos",
        content=PNG,
        headers={**auth(token), "X-Tipo": "image/png"},
    )
    assert subida.status_code == 200
    assert (
        client.get(f"/api/planos/{subida.json()['archivo']}", headers=auth(token)).status_code
        == 200
    )

    borrado = client.delete(f"/api/proyectos/{proyecto['id']}", headers=confirmar(auth(token)))
    assert borrado.status_code == 200


def test_query_asiento_se_ignora_y_no_se_expone(client, escenario_ex10):
    token_a = escenario_ex10.tokens["gestor"]
    token_b = escenario_ex10.b_gestor_token

    alta = client.post(
        "/api/proyectos",
        json={"nombre": "Solo A"},
        headers=auth(token_a),
    ).json()["proyecto"]

    # B pide con ?asiento=<A>: la query no cambia el filtro de la sesión.
    lista_b = client.get(
        "/api/proyectos", params={"asiento": "MES-A"}, headers=auth(token_b)
    ).json()
    assert lista_b["proyectos"] == []
    assert "asiento_id" not in str(lista_b)
    assert "asientoId" not in str(lista_b)

    # B no puede leer, modificar ni borrar el proyecto de A.
    assert client.get(f"/api/proyectos/{alta['id']}", headers=auth(token_b)).status_code == 404
    assert (
        client.put(
            f"/api/proyectos/{alta['id']}",
            json={"nombre": "Robado"},
            headers=auth(token_b),
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/proyectos/{alta['id']}", headers=confirmar(auth(token_b))).status_code
        == 404
    )

    # El cuerpo tampoco puede fijar el asiento.
    alta_ignorada = client.post(
        "/api/proyectos",
        json={"nombre": "Cuerpo", "asiento": "MES-B", "asientoId": "MES-B"},
        headers=auth(token_a),
    )
    assert alta_ignorada.status_code == 200
    assert alta_ignorada.json()["proyecto"]["nombre"] == "Cuerpo"


def test_rls_sql_en_proyectos_mediciones_y_planos(client, escenario_ex10, planos_dir):
    token_a = escenario_ex10.tokens["gestor"]
    archivo = client.post(
        "/api/planos",
        content=PNG,
        headers={**auth(token_a), "X-Tipo": "image/png"},
    ).json()["archivo"]
    proyecto = client.post(
        "/api/proyectos",
        json={"nombre": "RLS", "plano": {"archivo": archivo}},
        headers=auth(token_a),
    ).json()["proyecto"]
    client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={
            "items": [
                {
                    "tipo": "longitud",
                    "puntos": [{"x": 0, "y": 0}, {"x": 10, "y": 0}],
                }
            ]
        },
        headers=auth(token_a),
    )
    proyecto_id = proyecto["id"]

    from ex10_soporte import ASIENTO_A, ASIENTO_B

    with conexion_rls(ASIENTO_A) as cursor:
        for tabla in ("proyectos", "mediciones", "planos"):
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] >= 1, tabla

    with conexion_rls(ASIENTO_B) as cursor:
        for tabla in ("proyectos", "mediciones", "planos"):
            cursor.execute(f"SELECT count(*) FROM {tabla}")
            assert cursor.fetchone()[0] == 0, tabla

    # INSERT con el asiento de otro viola el WITH CHECK de la política.
    with pytest.raises(psycopg2.Error):
        with conexion_rls(ASIENTO_B) as cursor:
            cursor.execute(
                """
                INSERT INTO proyectos (
                    id, asiento_id, nombre, escala, sistema, pagina, zona,
                    plano_id, comprobaciones, conversacion, coordinaciones,
                    creado_en, actualizado_en
                )
                VALUES (
                    gen_random_uuid(), %s, 'Intruso', NULL, 'm', 1, '',
                    NULL, '[]'::jsonb, '[]'::jsonb, '[]'::jsonb, now(), now()
                )
                """,
                (str(ASIENTO_A),),
            )

    # UPDATE/DELETE de una fila ajena no afecta a ninguna fila.
    with conexion_rls(ASIENTO_B) as cursor:
        cursor.execute(
            "UPDATE proyectos SET nombre = 'Hackeado' WHERE id = %s",
            (proyecto_id,),
        )
        assert cursor.rowcount == 0
        cursor.execute("DELETE FROM proyectos WHERE id = %s", (proyecto_id,))
        assert cursor.rowcount == 0

    with engine.connect() as connection:
        nombre = connection.execute(
            text("SELECT nombre FROM proyectos WHERE id = :id"), {"id": proyecto_id}
        ).scalar_one()
    assert nombre == "RLS"


def test_privilegios_de_terralia_app(client, escenario_ex10):
    with engine.connect() as connection:
        filas = connection.execute(
            text(
                """
                SELECT table_name, privilege_type
                FROM information_schema.role_table_grants
                WHERE grantee = 'terralia_app'
                  AND table_name IN ('proyectos', 'mediciones', 'planos')
                """
            )
        ).all()
    privilegios: dict[str, set[str]] = {}
    for tabla, privilegio in filas:
        privilegios.setdefault(tabla, set()).add(privilegio)

    assert privilegios["proyectos"] == {"SELECT", "INSERT", "UPDATE", "DELETE"}
    assert privilegios["mediciones"] == {"SELECT", "INSERT", "UPDATE", "DELETE"}
    # Un plano es dato del asiento: no se borra ni se reescribe desde la API.
    assert privilegios["planos"] == {"SELECT", "INSERT"}


def test_plano_de_otro_asiento_no_se_descarga_ni_vincula(client, escenario_ex10, planos_dir):
    token_a = escenario_ex10.tokens["gestor"]
    token_b = escenario_ex10.b_gestor_token
    archivo = client.post(
        "/api/planos",
        content=PNG,
        headers={**auth(token_a), "X-Tipo": "image/png"},
    ).json()["archivo"]

    assert (
        client.get(f"/api/planos/{archivo}", headers=auth(token_b)).json()["error"]
        == "PLANO_NO_EXISTE"
    )
    enlace = client.post(
        "/api/proyectos",
        json={"nombre": "Robo", "plano": {"archivo": archivo}},
        headers=auth(token_b),
    )
    assert enlace.status_code == 404
    assert enlace.json()["error"] == "PLANO_NO_EXISTE"


def test_rutas_fuera_de_alcance_son_404(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    # CAD/FreeCAD (EX-11) e IFC/BCF (EX-12) ya existen. Siguen fuera la
    # automedición y las rutas no declaradas de IFC/BCF.
    for ruta in (
        "/api/ifc/modelos",
        "/api/ifc/otra-cosa",
        "/api/proyectos/1/automedir",
    ):
        respuesta = client.post(ruta, json={}, headers=auth(token))
        assert respuesta.status_code == 404, ruta


@pytest.fixture
def planos_dir(tmp_path, monkeypatch):
    destino = tmp_path / "planos"
    destino.mkdir()
    monkeypatch.setenv("PLANOS_DIR", str(destino))
    yield destino
    for fichero in destino.iterdir():
        if fichero.is_file():
            fichero.unlink()
