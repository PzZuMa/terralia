"""EX-10 · proyectos, mediciones, planos y valores calculados.

Especificación ejecutable derivada de ``server.js`` (rutas de proyectos y
subida de planos) y de ``geom.js``/``medicion.js`` (valores en servidor). Fija:

* el alta con valores por defecto, el listado ordenado y el 404 sin revelar;
* el PUT que fusiona, recorta y reemplaza las mediciones de forma atómica;
* la calibración y las sugerencias como rutas de consulta (sin ledger);
* la subida binaria con magic bytes, nombre generado, sha256 y descarga
  autenticada con RLS;
* el gate humano del DELETE sin snapshots.

El asiento sale siempre de la sesión, nunca del cuerpo ni de la query.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime

import pytest
from ex10_soporte import auth, confirmar
from oficina_soporte import filas_ledger
from sqlalchemy import text

from app.database.base import engine

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 24
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 16
PDF = b"%PDF-1.4\n% prueba\n"
ARCHIVO_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(png|jpg|webp|pdf)$"
)


@pytest.fixture
def planos_dir(tmp_path, monkeypatch):
    destino = tmp_path / "planos"
    destino.mkdir()
    monkeypatch.setenv("PLANOS_DIR", str(destino))
    yield destino
    for fichero in destino.iterdir():
        if fichero.is_file():
            fichero.unlink()


def _crear_proyecto(client, token, **campos):
    respuesta = client.post("/api/proyectos", json=campos, headers=auth(token))
    return respuesta


def _subir(client, token, contenido, tipo, nombre="plano.png"):
    return client.post(
        "/api/planos",
        content=contenido,
        headers={
            **auth(token),
            "X-Tipo": tipo,
            "X-Nombre": nombre,
        },
    )


def _items(*items):
    return list(items)


def test_lista_vacia(asiento_vacio):
    client, token = asiento_vacio
    respuesta = client.get("/api/proyectos", headers=auth(token))
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ok": True, "proyectos": []}


def test_alta_valores_por_defecto_utc(client, escenario_ex10):
    respuesta = _crear_proyecto(client, escenario_ex10.tokens["gestor"])
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    proyecto = cuerpo["proyecto"]
    assert proyecto["nombre"] == "Proyecto sin nombre"
    assert proyecto["escala"] is None
    assert proyecto["items"] == []
    assert proyecto["comprobaciones"] == []
    assert proyecto["conversacion"] == []
    assert proyecto["coordinaciones"] == []
    assert proyecto["pagina"] == 1
    assert proyecto["sistema"] == "m"
    assert proyecto["zona"] == ""
    assert proyecto["plano"] is None
    uuid.UUID(proyecto["id"])
    for clave in ("creadoEn", "actualizadoEn"):
        fecha = datetime.fromisoformat(proyecto[clave].replace("Z", "+00:00"))
        assert fecha.tzinfo is not None
        assert fecha.utcoffset().total_seconds() == 0


def test_alta_nombre_por_defecto_y_recorte_120(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    vacio = _crear_proyecto(client, token, nombre="   ").json()["proyecto"]
    assert vacio["nombre"] == "Proyecto sin nombre"

    largo = "N" * 200
    recortado = _crear_proyecto(client, token, nombre=largo).json()["proyecto"]
    assert recortado["nombre"] == "N" * 120


def test_lista_ordenada_por_actualizado_desc_con_numitems(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    primero = _crear_proyecto(client, token, nombre="Primero").json()["proyecto"]
    segundo = _crear_proyecto(client, token, nombre="Segundo").json()["proyecto"]

    actualizado = client.put(
        f"/api/proyectos/{primero['id']}",
        json={"proyecto": {"nombre": "Primero actualizado"}},
        headers=auth(token),
    ).json()["actualizadoEn"]

    lista = client.get("/api/proyectos", headers=auth(token)).json()["proyectos"]
    assert [p["id"] for p in lista] == [primero["id"], segundo["id"]]
    assert lista[0]["nombre"] == "Primero actualizado"
    assert lista[0]["actualizadoEn"] == actualizado
    assert all(set(p) == {"id", "nombre", "actualizadoEn", "numItems", "plano"} for p in lista)
    assert lista[0]["numItems"] == 0
    assert lista[0]["plano"] is None


def test_get_proyecto_completo_y_404(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token, nombre="Completo").json()["proyecto"]

    respuesta = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token))
    assert respuesta.status_code == 200
    assert respuesta.json()["proyecto"]["id"] == proyecto["id"]

    for ajeno in (str(uuid.uuid4()), "no-es-uuid", "x" * 300):
        assert (
            client.get(f"/api/proyectos/{ajeno}", headers=auth(token)).json()["error"]
            == "PROYECTO_NO_EXISTE"
        )


def test_put_acepta_envoltorio_y_cuerpo_plano(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token).json()["proyecto"]

    envuelto = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"proyecto": {"nombre": "Envuelto", "zona": "Norte"}},
        headers=auth(token),
    )
    assert envuelto.status_code == 200
    cuerpo = envuelto.json()
    assert set(cuerpo) == {"ok", "actualizadoEn", "items"}
    assert cuerpo["items"] == []

    plano = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"nombre": "Plano", "zona": "Sur"},
        headers=auth(token),
    )
    assert plano.status_code == 200
    detalle = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token)).json()["proyecto"]
    assert detalle["nombre"] == "Plano"
    assert detalle["zona"] == "Sur"


def test_put_fusiona_recorta_y_recalcula_actualizado(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token, nombre="Base").json()["proyecto"]

    primer = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={
            "proyecto": {
                "escala": 0.02,
                "sistema": "ft",
                "pagina": 3,
                "zona": "Ático",
                "comprobaciones": [{"tipo": "ok"}],
            }
        },
        headers=auth(token),
    ).json()
    assert primer["actualizadoEn"] != proyecto["actualizadoEn"]

    conversacion = [{"n": numero} for numero in range(70)]
    coordinaciones = [{"n": numero} for numero in range(40)]
    segundo = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"conversacion": conversacion, "coordinaciones": coordinaciones},
        headers=auth(token),
    )
    assert segundo.status_code == 200

    detalle = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token)).json()["proyecto"]
    assert detalle["nombre"] == "Base"
    assert detalle["escala"] == pytest.approx(0.02)
    assert detalle["sistema"] == "ft"
    assert detalle["pagina"] == 3
    assert detalle["zona"] == "Ático"
    assert detalle["comprobaciones"] == [{"tipo": "ok"}]
    assert detalle["conversacion"] == conversacion[-60:]
    assert detalle["coordinaciones"] == coordinaciones[-30:]


def test_put_escala_cero_vuelve_a_sin_calibrar(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token, nombre="Escala").json()["proyecto"]
    client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"escala": 0.01},
        headers=auth(token),
    )
    client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"escala": 0},
        headers=auth(token),
    )
    detalle = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token)).json()["proyecto"]
    assert detalle["escala"] is None


def test_mediciones_valor_y_unidad_en_servidor(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token).json()["proyecto"]
    escala = 0.01

    items = _items(
        {
            "tipo": "longitud",
            "etiqueta": "Muro",
            "puntos": [{"x": 0, "y": 0}, {"x": 400, "y": 0}],
            "precio": 10,
            "desperdicio": 5,
        },
        {
            "tipo": "area",
            "etiqueta": "Sala",
            "puntos": [
                {"x": 0, "y": 0},
                {"x": 200, "y": 0},
                {"x": 200, "y": 500},
                {"x": 0, "y": 500},
            ],
        },
        {
            "tipo": "recuento",
            "etiqueta": "Puertas",
            "puntos": [{"x": 1, "y": 1}, {"x": 2, "y": 2}, {"x": 3, "y": 3}],
        },
        {
            "tipo": "ifc",
            "etiqueta": "Partida IFC",
            "puntos": [],
            "cantidad": 5,
            "unidad": "m³",
        },
    )
    respuesta = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"escala": escala, "items": items},
        headers=auth(token),
    )
    assert respuesta.status_code == 200
    devueltos = respuesta.json()["items"]
    assert [item["tipo"] for item in devueltos] == [
        "longitud",
        "area",
        "recuento",
        "ifc",
    ]
    assert devueltos[0]["valor"] == pytest.approx(4)
    assert devueltos[0]["unidad"] == "m"
    assert devueltos[0]["precio"] == 10
    assert devueltos[0]["desperdicio"] == 5
    assert devueltos[0]["origen"] == "manual"
    assert devueltos[0]["confianza"] is None
    assert devueltos[0]["pagina"] == 1
    assert devueltos[1]["valor"] == pytest.approx(10)
    assert devueltos[1]["unidad"] == "m²"
    assert devueltos[2]["valor"] == 3
    assert devueltos[2]["unidad"] == "ud"
    assert devueltos[3]["valor"] == pytest.approx(5)
    assert devueltos[3]["unidad"] == "m³"
    for item in devueltos:
        uuid.UUID(item["id"])
        datetime.fromisoformat(item["creadoEn"].replace("Z", "+00:00"))


def test_sin_escala_los_valores_van_en_px(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token).json()["proyecto"]
    items = [
        {
            "tipo": "area",
            "puntos": [
                {"x": 0, "y": 0},
                {"x": 100, "y": 0},
                {"x": 100, "y": 50},
                {"x": 0, "y": 50},
            ],
        },
        {"tipo": "longitud", "puntos": [{"x": 0, "y": 0}, {"x": 100, "y": 0}]},
    ]
    devueltos = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"items": items},
        headers=auth(token),
    ).json()["items"]
    assert (devueltos[0]["valor"], devueltos[0]["unidad"]) == (5000, "px²")
    assert (devueltos[1]["valor"], devueltos[1]["unidad"]) == (100, "px")


def test_put_reemplaza_mediciones_por_id_de_forma_atomica(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token, nombre="Reemplazo").json()["proyecto"]

    primeros = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={
            "items": [
                {
                    "tipo": "longitud",
                    "etiqueta": "A",
                    "puntos": [{"x": 0, "y": 0}, {"x": 100, "y": 0}],
                },
                {
                    "tipo": "longitud",
                    "etiqueta": "B",
                    "puntos": [{"x": 0, "y": 0}, {"x": 200, "y": 0}],
                },
            ]
        },
        headers=auth(token),
    ).json()["items"]
    id_a, creado_a = primeros[0]["id"], primeros[0]["creadoEn"]

    segundos = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={
            "items": [
                {
                    "id": id_a,
                    "tipo": "longitud",
                    "etiqueta": "A bis",
                    "puntos": [{"x": 0, "y": 0}, {"x": 300, "y": 0}],
                },
                {
                    "tipo": "longitud",
                    "etiqueta": "C",
                    "puntos": [{"x": 0, "y": 0}, {"x": 50, "y": 0}],
                },
            ]
        },
        headers=auth(token),
    ).json()["items"]

    assert [item["etiqueta"] for item in segundos] == ["A bis", "C"]
    assert segundos[0]["id"] == id_a
    assert segundos[0]["creadoEn"] == creado_a
    assert len(segundos) == 2

    detalle = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token)).json()["proyecto"]
    assert len(detalle["items"]) == 2

    # Un ítem inválido aborta el reemplazo completo: nada cambia.
    invalido = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={
            "items": [
                {
                    "tipo": "longitud",
                    "puntos": [{"x": 0, "y": 0}, {"x": 999, "y": 0}],
                },
                {"tipo": "area", "puntos": [{"x": 0, "y": 0}]},
            ]
        },
        headers=auth(token),
    )
    assert invalido.status_code == 422
    assert invalido.json()["error"] == "MEDICION_INVALIDA"
    despues = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token)).json()["proyecto"]
    assert [item["etiqueta"] for item in despues["items"]] == ["A bis", "C"]


@pytest.mark.parametrize(
    "item",
    [
        {"tipo": "desconocido", "puntos": [{"x": 0, "y": 0}]},
        {"tipo": "longitud", "puntos": [{"x": 0, "y": 0}]},
        {"tipo": "area", "puntos": [{"x": 0, "y": 0}, {"x": 1, "y": 1}]},
        {"tipo": "recuento", "puntos": []},
        {"tipo": "longitud", "puntos": [{"x": 0, "y": 0}, {"x": "NaN", "y": 0}]},
        {
            "tipo": "longitud",
            "puntos": [{"x": 0, "y": 0}, {"x": "Infinity", "y": 0}],
        },
        {"tipo": "ifc", "puntos": [], "cantidad": 5},
        {"tipo": "ifc", "puntos": [{"x": 0, "y": 0}], "cantidad": 5, "unidad": "m"},
        {"tipo": "ifc", "puntos": []},
    ],
)
def test_medicion_invalida_422(client, escenario_ex10, item):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token).json()["proyecto"]
    respuesta = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"items": [item]},
        headers=auth(token),
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "MEDICION_INVALIDA"


def test_calibrar_convierte_unidades(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    casos = [
        ({"px": 200, "valor": 4, "unidad": "m"}, 0.02),
        ({"px": 100, "valor": 400, "unidad": "cm"}, 0.04),
        ({"px": 100, "valor": 4000, "unidad": "mm"}, 0.04),
        ({"px": 100, "valor": 10, "unidad": "ft"}, 0.03048),
    ]
    for cuerpo, esperado in casos:
        respuesta = client.post("/api/proyectos/calibrar", json=cuerpo, headers=auth(token))
        assert respuesta.status_code == 200
        assert respuesta.json() == {"ok": True, "escala": pytest.approx(esperado)}


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"px": 0, "valor": 2, "unidad": "m"},
        {"px": -5, "valor": 2, "unidad": "m"},
        {"px": 100, "valor": 2, "unidad": "pulgadas"},
        {"px": 100, "valor": 0, "unidad": "m"},
    ],
)
def test_calibrar_invalido_422(client, escenario_ex10, cuerpo):
    respuesta = client.post(
        "/api/proyectos/calibrar",
        json=cuerpo,
        headers=auth(escenario_ex10.tokens["gestor"]),
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "ESCALA_INVALIDA"


def test_sugerencias_aviso_y_vacio(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    losa = {
        "id": "a1",
        "tipo": "area",
        "etiqueta": "Losa",
        "puntos": [
            {"x": 0, "y": 0},
            {"x": 500, "y": 0},
            {"x": 500, "y": 400},
            {"x": 0, "y": 400},
        ],
    }
    respuesta = client.post(
        "/api/proyectos/sugerencias",
        json={"escala": 0.01, "sistema": "m", "items": [losa]},
        headers=auth(token),
    )
    assert respuesta.status_code == 200
    sugerencia = respuesta.json()["sugerencia"]
    assert sugerencia["tipo"] == "aviso"
    assert "20.0 m²" in sugerencia["texto"]

    vacia = client.post(
        "/api/proyectos/sugerencias",
        json={"escala": None, "sistema": "m", "items": []},
        headers=auth(token),
    )
    assert vacia.json()["sugerencia"] is None


def test_planos_subida_valida_y_descarga_autenticada(client, escenario_ex10, planos_dir):
    token = escenario_ex10.tokens["gestor"]
    respuesta = _subir(client, token, PNG, "image/png", nombre="mi plano.png")
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["tipo"] == "image/png"
    assert cuerpo["bytes"] == len(PNG)
    assert ARCHIVO_RE.match(cuerpo["archivo"])
    fichero = planos_dir / cuerpo["archivo"]
    assert fichero.read_bytes() == PNG

    descarga = client.get(f"/api/planos/{cuerpo['archivo']}", headers=auth(token))
    assert descarga.status_code == 200
    assert descarga.content == PNG
    assert descarga.headers["content-type"] == "image/png"
    assert descarga.headers["content-disposition"].startswith("inline")
    assert "mi plano.png" in descarga.headers["content-disposition"]
    assert descarga.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("contenido", "tipo", "extension"),
    [
        (JPEG, "image/jpeg", "jpg"),
        (WEBP, "image/webp", "webp"),
        (PDF, "application/pdf", "pdf"),
    ],
)
def test_planos_admite_los_cuatro_tipos(
    client, escenario_ex10, planos_dir, contenido, tipo, extension
):
    respuesta = _subir(client, escenario_ex10.tokens["gestor"], contenido, tipo, nombre="x")
    assert respuesta.status_code == 200
    assert respuesta.json()["archivo"].endswith(f".{extension}")
    assert respuesta.json()["tipo"] == tipo


def test_planos_tipo_no_admitido_y_contenido_no_coincide(client, escenario_ex10, planos_dir):
    token = escenario_ex10.tokens["gestor"]

    dxf = _subir(client, token, b"0\nSECTION\n", "application/dxf")
    assert dxf.status_code == 415
    assert dxf.json()["error"] == "TIPO_NO_ADMITIDO"

    sin_tipo = client.post("/api/planos", content=PNG, headers=auth(token))
    assert sin_tipo.status_code == 415
    assert sin_tipo.json()["error"] == "TIPO_NO_ADMITIDO"

    falso = _subir(client, token, PDF, "image/png")
    assert falso.status_code == 415
    assert falso.json()["error"] == "CONTENIDO_NO_COINCIDE"

    # Un fallo de validación no deja fichero en disco.
    assert list(planos_dir.iterdir()) == []


def test_plano_demasiado_grande_413(client, escenario_ex10, planos_dir):
    exceso = PNG + b"\x00" * (25 * 1024 * 1024)
    respuesta = _subir(client, escenario_ex10.tokens["gestor"], exceso, "image/png")
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "PLANO_DEMASIADO_GRANDE"
    assert list(planos_dir.iterdir()) == []


def test_plano_original_se_recorta_a_160(client, escenario_ex10, planos_dir):
    nombre = "a" * 300 + ".png"
    respuesta = _subir(client, escenario_ex10.tokens["gestor"], PNG, "image/png", nombre=nombre)
    archivo = respuesta.json()["archivo"]
    with engine.connect() as connection:
        original = connection.execute(
            text("SELECT original, sha256 FROM planos WHERE archivo = :archivo"),
            {"archivo": archivo},
        ).one()
    assert len(original.original) == 160
    assert original.sha256 == hashlib.sha256(PNG).hexdigest()


def test_proyecto_vincula_plano_del_asiento_y_deriva_el_tipo(client, escenario_ex10, planos_dir):
    token = escenario_ex10.tokens["gestor"]
    subida = _subir(client, token, PNG, "image/png", nombre="original.png").json()

    respuesta = _crear_proyecto(
        client,
        token,
        nombre="Con plano",
        plano={
            "archivo": subida["archivo"],
            "original": "otro nombre.png",
            "tipo": "application/pdf",
        },
    )
    assert respuesta.status_code == 200
    plano = respuesta.json()["proyecto"]["plano"]
    assert plano["archivo"] == subida["archivo"]
    assert plano["tipo"] == "image/png"  # deriva del registro, no del cliente
    # El original canónico es el del registro (X-Nombre al subir); el de la
    # referencia del proyecto se acepta pero no se usa.
    assert plano["original"] == "original.png"
    assert plano["bytes"] == len(PNG)
    uuid.UUID(plano["id"])

    detalle = client.get(
        f"/api/proyectos/{respuesta.json()['proyecto']['id']}", headers=auth(token)
    ).json()
    assert detalle["proyecto"]["plano"] == plano

    lista = client.get("/api/proyectos", headers=auth(token)).json()["proyectos"]
    assert lista[0]["plano"] == plano


def test_proyecto_plano_ajeno_o_inexistente_404(client, escenario_ex10, planos_dir):
    token_a = escenario_ex10.tokens["gestor"]
    token_b = escenario_ex10.b_gestor_token
    archivo = _subir(client, token_a, PNG, "image/png").json()["archivo"]

    ajeno = _crear_proyecto(client, token_b, nombre="Ajeno", plano={"archivo": archivo})
    assert ajeno.status_code == 404
    assert ajeno.json()["error"] == "PLANO_NO_EXISTE"

    inexistente = _crear_proyecto(
        client, token_a, nombre="Nada", plano={"archivo": f"{uuid.uuid4()}.png"}
    )
    assert inexistente.status_code == 404
    assert inexistente.json()["error"] == "PLANO_NO_EXISTE"

    # EX-11: un DXF registrado se vincula; uno no registrado sigue 404.
    dxf = _crear_proyecto(client, token_a, nombre="DXF", plano={"archivo": "a.dxf"})
    assert dxf.status_code == 404
    assert dxf.json()["error"] == "PLANO_NO_EXISTE"


def test_descarga_plano_ajeno_o_invalido_404(client, escenario_ex10, planos_dir):
    token_a = escenario_ex10.tokens["gestor"]
    token_b = escenario_ex10.b_gestor_token
    archivo = _subir(client, token_a, PNG, "image/png").json()["archivo"]

    assert client.get(f"/api/planos/{archivo}", headers=auth(token_b)).status_code == 404
    for ruta in (
        f"/api/planos/{uuid.uuid4()}.png",
        "/api/planos/no-es-un-archivo.png",
    ):
        respuesta = client.get(ruta, headers=auth(token_a))
        assert respuesta.status_code == 404
        assert respuesta.json()["error"] == "PLANO_NO_EXISTE"

    # Sin path traversal: la ruta con segmentos extra no llega al archivo.
    assert (
        client.get("/api/planos/..%2F..%2Fetc%2Fpasswd", headers=auth(token_a)).status_code == 404
    )


def test_no_existe_el_servido_estatico_de_planos(client, escenario_ex10, planos_dir):
    token = escenario_ex10.tokens["gestor"]
    archivo = _subir(client, token, PNG, "image/png").json()["archivo"]
    respuesta = client.get(f"/planos/{archivo}", headers=auth(token))
    assert respuesta.status_code == 404


def test_borrado_con_gate_humano_y_sin_snapshots(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = _crear_proyecto(client, token, nombre="Borrar").json()["proyecto"]
    antes = len(filas_ledger())

    sin_gate = client.delete(f"/api/proyectos/{proyecto['id']}", headers=auth(token))
    assert sin_gate.status_code == 428
    assert sin_gate.json()["error"] == "HUMAN_GATE_CONFIRMACION"
    assert sin_gate.json()["modulo"] == "mesa_obra"
    assert client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token)).status_code == 200

    con_gate = client.delete(f"/api/proyectos/{proyecto['id']}", headers=confirmar(auth(token)))
    assert con_gate.status_code == 200
    assert con_gate.json() == {"ok": True}
    assert client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token)).status_code == 404

    for ajeno in (str(uuid.uuid4()), "no-es-uuid"):
        respuesta = client.delete(f"/api/proyectos/{ajeno}", headers=confirmar(auth(token)))
        assert respuesta.status_code == 404
        assert respuesta.json()["error"] == "PROYECTO_NO_EXISTE"

    eventos = filas_ledger()[antes:]
    assert not any(evento["evento"] == "snapshot_pre_borrado" for evento in eventos)
    resultados = [evento for evento in eventos if evento["evento"] == "result"]
    assert [evento["estado"] for evento in resultados] == [428, 200, 404, 404]
    assert {evento["modulo"] for evento in eventos} == {"mesa_obra"}


def test_borrado_arrastra_mediciones_pero_no_el_plano(client, escenario_ex10, planos_dir):
    token = escenario_ex10.tokens["gestor"]
    subida = _subir(client, token, PNG, "image/png").json()
    proyecto = _crear_proyecto(
        client,
        token,
        nombre="Con mediciones",
        plano={"archivo": subida["archivo"]},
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
        headers=auth(token),
    )
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM mediciones")).scalar_one() == 1

    client.delete(f"/api/proyectos/{proyecto['id']}", headers=confirmar(auth(token)))
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM mediciones")).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM planos")).scalar_one() == 1
    assert (planos_dir / subida["archivo"]).is_file()


def test_ledger_mutaciones_y_rutas_de_consulta(client, escenario_ex10, planos_dir):
    token = escenario_ex10.tokens["gestor"]

    # La calibración y las sugerencias no escriben en el ledger.
    ledger_previo = filas_ledger()
    antes = len(ledger_previo)
    ultimo_seq = ledger_previo[-1]["seq"] if ledger_previo else 0
    client.post(
        "/api/proyectos/calibrar",
        json={"px": 100, "valor": 1, "unidad": "m"},
        headers=auth(token),
    )
    client.post(
        "/api/proyectos/sugerencias",
        json={"escala": None, "sistema": "m", "items": []},
        headers=auth(token),
    )
    assert len(filas_ledger()) == antes

    proyecto = _crear_proyecto(client, token, nombre="Ledger").json()["proyecto"]
    client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"nombre": "Ledger 2"},
        headers=auth(token),
    )
    archivo = _subir(client, token, PNG, "image/png").json()["archivo"]

    # Los GET no se auditan.
    despues_mutaciones = len(filas_ledger())
    client.get("/api/proyectos", headers=auth(token))
    client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token))
    client.get(f"/api/planos/{archivo}", headers=auth(token))
    assert len(filas_ledger()) == despues_mutaciones

    eventos = filas_ledger()[antes:]
    rutas = {(evento["metodo"], evento["ruta"]) for evento in eventos}
    assert ("POST", "/api/proyectos") in rutas
    assert ("PUT", f"/api/proyectos/{proyecto['id']}") in rutas
    assert ("POST", "/api/planos") in rutas
    assert {evento["modulo"] for evento in eventos} == {"mesa_obra"}
    with engine.connect() as connection:
        payloads = [
            fila[0]
            for fila in connection.execute(
                text("SELECT payload FROM auditoria_eventos WHERE seq > :seq ORDER BY seq"),
                {"seq": ultimo_seq},
            )
        ]
    assert payloads
    # El intent guarda {} y el result solo la duración: nunca cuerpos ni binarios.
    assert all(set(payload) in (set(), {"duracion_ms"}) for payload in payloads)


def test_asiento_vacio_respuestas_estables(asiento_vacio):
    client, token = asiento_vacio
    assert client.get("/api/proyectos", headers=auth(token)).json()["proyectos"] == []
    sugerencias = client.post(
        "/api/proyectos/sugerencias",
        json={"escala": None, "sistema": "m", "items": []},
        headers=auth(token),
    )
    assert sugerencias.json()["sugerencia"] is None


@pytest.fixture
def asiento_vacio(client, escenario_ex10):
    """Token de un asiento recién creado, sin datos de mesa."""
    from sqlalchemy import text as sql_text

    from app.core.security import create_access_token

    asiento_id = uuid.uuid4()
    user_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            sql_text(
                """
                INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
                VALUES (CAST(:id AS uuid), :codigo, 'Asiento vacío EX-10', true, now(), now())
                """
            ),
            {"id": str(asiento_id), "codigo": f"VAC-{asiento_id.hex[:8]}"},
        )
        connection.execute(
            sql_text(
                """
                INSERT INTO users (
                    id, email, hashed_password, full_name, role, is_active,
                    asiento_id, created_at, updated_at
                )
                VALUES (
                    CAST(:id AS uuid), :email, 'x', 'Vacío', 'gestor', true,
                    CAST(:asiento AS uuid), now(), now()
                )
                """
            ),
            {
                "id": str(user_id),
                "email": f"vacio-{user_id.hex[:8]}@terralia.es",
                "asiento": str(asiento_id),
            },
        )
    return client, create_access_token(str(user_id))
