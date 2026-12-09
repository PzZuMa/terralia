"""EX-11 · FreeCAD: cola, validaciones, informe, artefactos y descargas.

No hay ``freecadcmd`` ni ``ifcopenshell`` en este host: la generación real
queda **bloqueada y documentada**. Estos tests prueban el worker con un
binario falso que habla el mismo protocolo de entorno (``OBRA_FC_ENTRADA``,
``OBRA_FC_SALIDA`` y ``OBRA_FC_PARAM``) y escribe el informe con los campos
del contrato. No simulan un éxito de FreeCAD real.

Valores del fixture (los mismos de la fuente): 2 segmentos de muro, 7,5 ml,
1 losa de 12,5 m², 2 marcadores y 1 partida sin geometría.
"""

from __future__ import annotations

import json
import uuid

import pytest
from cad_soporte import auth, crear_freecad_falso
from ex10_soporte import ASIENTO_A, ASIENTO_B
from oficina_soporte import conexion_rls
from sqlalchemy import text

from app.database.base import engine

FIXTURE = {
    "nombre": "Test FreeCAD Terralia",
    "escala": 0.005,
    "items": [
        {
            "id": "m1",
            "tipo": "longitud",
            "etiqueta": "Muro fachada ñ",
            "puntos": [[100, 100], [1100, 100], [1100, 600]],
        },
        {
            "id": "a1",
            "tipo": "area",
            "etiqueta": "Losa principal",
            "puntos": [[100, 100], [1100, 100], [1100, 600], [100, 600]],
        },
        {
            "id": "c1",
            "tipo": "recuento",
            "etiqueta": "Puerta",
            "puntos": [{"x": 400, "y": 100}, {"x": 800, "y": 100}],
        },
        {
            "id": "x1",
            "tipo": "bc3",
            "etiqueta": "Partida sin geometría",
            "puntos": [],
            "cantidad": 5,
        },
    ],
}


def _post(client, token, cuerpo):
    return client.post("/api/freecad/modelo", json=cuerpo, headers=auth(token))


def _generar(client, escenario, monkeypatch, tmp_path, **cambios):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    cuerpo = {**FIXTURE, **cambios}
    return _post(client, escenario.tokens["gestor"], cuerpo)


def test_sin_sesion_401(client):
    assert client.post("/api/freecad/modelo", json={}).status_code == 401
    assert client.get("/api/freecad/estado").status_code == 401


def test_sin_binario_501(client, escenario_ex10, monkeypatch):
    monkeypatch.setenv("FREECAD_CMD", "/ruta/que/no/existe/freecadcmd")
    respuesta = _post(client, escenario_ex10.tokens["gestor"], FIXTURE)
    assert respuesta.status_code == 501
    assert respuesta.json()["error"] == "FREECAD_NO_DISPONIBLE"
    # El plan manda 501; el B0 legacy usaba 503. Se documenta la diferencia.
    assert respuesta.status_code != 503


def test_estado_sin_binario(client, escenario_ex10, monkeypatch):
    monkeypatch.setenv("FREECAD_CMD", "/ruta/que/no/existe/freecadcmd")
    respuesta = client.get("/api/freecad/estado", headers=auth(escenario_ex10.tokens["gestor"]))
    assert respuesta.status_code == 200
    assert respuesta.json()["ok"] is True
    assert respuesta.json()["disponible"] is False
    assert "FreeCAD" in respuesta.json()["motor"]


def test_estado_con_binario_falso(client, escenario_ex10, monkeypatch, tmp_path):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    respuesta = client.get("/api/freecad/estado", headers=auth(escenario_ex10.tokens["gestor"]))
    assert respuesta.json()["disponible"] is True


@pytest.mark.parametrize("escala", [0, -1, None, "abc", True])
def test_escala_no_calibrada_400(client, escenario_ex10, monkeypatch, tmp_path, escala):
    respuesta = _generar(client, escenario_ex10, monkeypatch, tmp_path, escala=escala)
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "ESCALA_NO_CALIBRADA"


def test_sin_partidas_400(client, escenario_ex10, monkeypatch, tmp_path):
    respuesta = _generar(client, escenario_ex10, monkeypatch, tmp_path, items=[])
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "SIN_PARTIDAS"


@pytest.mark.parametrize(
    "parametros",
    [
        {"grosorMuro": 0.01},
        {"grosorMuro": 2.01},
        {"alturaMuro": 0.09},
        {"alturaMuro": 30.1},
        {"cantoLosa": 0.01},
        {"cantoLosa": 2.1},
        {"grosorMuro": "grueso"},
    ],
)
def test_parametros_invalidos_400(client, escenario_ex10, monkeypatch, tmp_path, parametros):
    respuesta = _generar(client, escenario_ex10, monkeypatch, tmp_path, parametros=parametros)
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "PARAMETROS_INVALIDOS"


def test_generacion_con_binario_falso(client, escenario_ex10, freecad_dir, monkeypatch, tmp_path):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))

    respuesta = _post(client, escenario_ex10.tokens["gestor"], FIXTURE)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    identificador = cuerpo["id"]
    uuid.UUID(identificador)
    informe = cuerpo["informe"]

    assert informe["ok"] is True
    assert informe["segmentos"] == 2
    assert abs(informe["ml_muros"] - 7.5) < 0.01
    assert informe["losas"] == 1
    assert abs(informe["m2_losas"] - 12.5) < 0.01
    assert informe["marcadores"] == 2
    assert informe["sin_geometria"] == 1
    assert informe["volumen_muros_m3"] == pytest.approx(6.75, abs=0.001)
    assert informe["losas_detalle"][0]["area_m2"] == 12.5
    assert informe["parametros"] == {
        "grosor_muro_m": 0.3,
        "altura_muro_m": 3.0,
        "canto_losa_m": 0.3,
    }
    assert isinstance(informe["avisos"], list)

    directorio = freecad_dir / identificador
    assert (directorio / "modelo.ifc").read_text().startswith("ISO-10303-21")
    assert (directorio / "modelo.FCStd").read_bytes().startswith(b"PK\x03\x04")
    assert json.loads((directorio / "informe.json").read_text())["ok"] is True

    with engine.connect() as connection:
        fila = (
            connection.execute(
                text("SELECT nombre, informe FROM freecad_modelos WHERE id = :id"),
                {"id": identificador},
            )
            .mappings()
            .one()
        )
    assert fila["nombre"] == "Test FreeCAD Terralia"
    assert fila["informe"]["segmentos"] == 2


def test_parametros_editables(client, escenario_ex10, freecad_dir, monkeypatch, tmp_path):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    respuesta = _post(
        client,
        escenario_ex10.tokens["gestor"],
        {
            **FIXTURE,
            "items": FIXTURE["items"][:1],
            "parametros": {
                "grosorMuro": 0.2,
                "alturaMuro": 3,
                "cantoLosa": 0.25,
            },
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["informe"]["parametros"] == {
        "grosor_muro_m": 0.2,
        "altura_muro_m": 3.0,
        "canto_losa_m": 0.25,
    }


def test_fallo_real_422(client, escenario_ex10, monkeypatch, tmp_path):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd", modo="fallo")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    respuesta = _post(client, escenario_ex10.tokens["gestor"], FIXTURE)
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "FREECAD_FALLO"
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM freecad_modelos")).scalar_one() == 0


def test_binario_sin_informe_422(client, escenario_ex10, monkeypatch, tmp_path):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd", modo="sin_informe")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    respuesta = _post(client, escenario_ex10.tokens["gestor"], FIXTURE)
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "FREECAD_FALLO"


def test_timeout_422(client, escenario_ex10, monkeypatch, tmp_path, freecad_dir):
    from app.services import freecad as servicio

    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd", dormir=5)
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    monkeypatch.setattr(servicio, "TIMEOUT_SEGUNDOS", 0.2)
    respuesta = _post(client, escenario_ex10.tokens["gestor"], FIXTURE)
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "FREECAD_FALLO"


def test_maximo_500_items(client, escenario_ex10, freecad_dir, monkeypatch, tmp_path):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    items = [
        {"tipo": "recuento", "etiqueta": f"P{i}", "puntos": [{"x": i, "y": 0}]} for i in range(501)
    ]
    respuesta = _post(
        client,
        escenario_ex10.tokens["gestor"],
        {"nombre": "Muchos", "escala": 0.01, "items": items},
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["informe"]["items_recibidos"] == 500


def test_descargas_autenticadas_y_aisladas(
    client, escenario_ex10, freecad_dir, monkeypatch, tmp_path
):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    token = escenario_ex10.tokens["gestor"]
    identificador = _post(client, token, FIXTURE).json()["id"]

    for fichero, tipo in (
        ("modelo.ifc", "application/x-step"),
        ("modelo.FCStd", "application/octet-stream"),
        ("informe.json", "application/json"),
    ):
        respuesta = client.get(
            f"/api/freecad/descarga/{identificador}/{fichero}", headers=auth(token)
        )
        assert respuesta.status_code == 200, fichero
        assert respuesta.headers["content-type"] == tipo
        assert respuesta.headers["cache-control"] == "no-store"
        assert respuesta.headers["content-disposition"].startswith("attachment")
        assert "../" not in respuesta.headers["content-disposition"]

    # Otro asiento: 404 sin revelar que existe.
    for fichero in ("modelo.ifc", "modelo.FCStd", "informe.json"):
        ajeno = client.get(
            f"/api/freecad/descarga/{identificador}/{fichero}",
            headers=auth(escenario_ex10.b_gestor_token),
        )
        assert ajeno.status_code == 404
        assert ajeno.json()["error"] == "MODELO_NO_ENCONTRADO"

    assert (
        client.get(
            f"/api/freecad/descarga/{identificador}/server.js", headers=auth(token)
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/freecad/descarga/{uuid.uuid4()}/modelo.ifc", headers=auth(token)
        ).status_code
        == 404
    )
    assert client.get(f"/api/freecad/descarga/{identificador}/modelo.ifc").status_code == 401


def test_rls_sql_freecad_modelos(client, escenario_ex10, freecad_dir, monkeypatch, tmp_path):
    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    _post(client, escenario_ex10.tokens["gestor"], FIXTURE)

    with conexion_rls(ASIENTO_A) as cursor:
        cursor.execute("SELECT count(*) FROM freecad_modelos")
        assert cursor.fetchone()[0] == 1
    with conexion_rls(ASIENTO_B) as cursor:
        cursor.execute("SELECT count(*) FROM freecad_modelos")
        assert cursor.fetchone()[0] == 0
    with conexion_rls(None) as cursor:
        cursor.execute("SELECT count(*) FROM freecad_modelos")
        assert cursor.fetchone()[0] == 0


def test_las_descargas_no_se_auditan(client, escenario_ex10, freecad_dir, monkeypatch, tmp_path):
    from oficina_soporte import filas_ledger

    binario = crear_freecad_falso(tmp_path / "bin" / "freecadcmd")
    monkeypatch.setenv("FREECAD_CMD", str(binario))
    token = escenario_ex10.tokens["gestor"]
    identificador = _post(client, token, FIXTURE).json()["id"]
    antes = len(filas_ledger())
    for fichero in ("modelo.ifc", "modelo.FCStd", "informe.json"):
        client.get(f"/api/freecad/descarga/{identificador}/{fichero}", headers=auth(token))
    assert len(filas_ledger()) == antes
