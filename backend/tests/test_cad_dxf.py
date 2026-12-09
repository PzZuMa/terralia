"""EX-11 · DXF: contrato del parser, subida, geometría y unidades.

Especificación ejecutable derivada de la batería CAD de la fuente. Fija los
valores exactos del fixture sancionado:

* ``vivienda_mm.dxf``: R2018, ``$INSUNITS=4`` (mm), Salón 12,00 m², Cocina
  7,50 m², MUROS 20 m + π·0,5·2 m, PUERTA_82 ×3 en PUERTAS, una cota y ningún
  bloque de sistema (``*``/``_``);
* ``sin_unidades.dxf``: R12 sin ``$INSUNITS``, aviso, corrección a ``m`` y
  recinto Local de 20 m²; las unidades forzadas al subir mandan.

También fija la detección de firma, los errores (415/400/422), el nombre
generado por el servidor, el registro en ``planos``/``cad_dxf``, el vínculo al
proyecto y que el GET no reparsea.
"""

from __future__ import annotations

import hashlib
import math
import re
import uuid

from cad_soporte import auth, subir_dxf
from sqlalchemy import text

from app.database.base import engine

ARCHIVO_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.dxf$")


def _fila_plano(archivo: str) -> dict:
    with engine.connect() as connection:
        fila = (
            connection.execute(
                text(
                    "SELECT id, asiento_id, archivo, tipo, original, bytes, sha256 "
                    "FROM planos WHERE archivo = :archivo"
                ),
                {"archivo": archivo},
            )
            .mappings()
            .one()
        )
    return dict(fila)


def _fila_cad(archivo: str) -> dict:
    with engine.connect() as connection:
        fila = (
            connection.execute(
                text(
                    "SELECT c.plano_id, c.asiento_id, c.unidades, c.geometria, "
                    "c.resumen, c.avisos, c.unidades_indicadas "
                    "FROM cad_dxf c JOIN planos p ON p.id = c.plano_id "
                    "WHERE p.archivo = :archivo"
                ),
                {"archivo": archivo},
            )
            .mappings()
            .one()
        )
    return dict(fila)


def _abrir_proyecto(client, token: str, archivo: str):
    return client.post(
        "/api/proyectos",
        json={"nombre": "Vivienda", "plano": {"archivo": archivo}},
        headers=auth(token),
    )


# ---------------------------------------------------------------------------
# Subida y validaciones
# ---------------------------------------------------------------------------


def test_subida_sin_sesion_401(client, dxf_dir):
    respuesta = client.post(
        "/api/cad/dxf",
        content=dxf_dir["vivienda"].read_bytes(),
        headers={"X-Nombre": "vivienda.dxf"},
    )
    assert respuesta.status_code == 401


def test_fichero_vacio_400(client, escenario_ex10):
    respuesta = client.post(
        "/api/cad/dxf", content=b"", headers=auth(escenario_ex10.tokens["gestor"])
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "FICHERO_VACIO"


def test_no_es_dxf_415(client, escenario_ex10):
    respuesta = client.post(
        "/api/cad/dxf",
        content=b"%PDF-1.4 hola",
        headers={**auth(escenario_ex10.tokens["gestor"]), "X-Nombre": "x.pdf"},
    )
    assert respuesta.status_code == 415
    assert respuesta.json()["error"] == "NO_ES_DXF"


def test_dwg_no_soportado_415(client, escenario_ex10):
    respuesta = client.post(
        "/api/cad/dxf",
        content=b"AC1032" + b"\x00" * 200,
        headers={**auth(escenario_ex10.tokens["gestor"]), "X-Nombre": "x.dwg"},
    )
    assert respuesta.status_code == 415
    assert respuesta.json()["error"] == "DWG_NO_SOPORTADO"
    assert "DWG" in respuesta.json()["detalle"]


def test_dxf_ilegible_422(client, escenario_ex10, dxf_dir):
    respuesta = subir_dxf(
        client,
        escenario_ex10.tokens["gestor"],
        dxf_dir["ilegible"].read_bytes(),
        "roto.dxf",
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "DXF_ILEGIBLE"


def test_dxf_vacio_422(client, escenario_ex10, dxf_dir):
    respuesta = subir_dxf(
        client,
        escenario_ex10.tokens["gestor"],
        dxf_dir["vacio"].read_bytes(),
        "vacio.dxf",
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "DXF_VACIO"


def test_demasiado_grande_422(client, escenario_ex10, dxf_dir, monkeypatch):
    from app.services import cad_dxf as servicio

    monkeypatch.setattr(servicio, "MAX_SEGMENTOS", 3)
    respuesta = subir_dxf(
        client,
        escenario_ex10.tokens["gestor"],
        dxf_dir["extra"].read_bytes(),
        "extra.dxf",
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "DXF_DEMASIADO_GRANDE"


def test_un_dxf_invalido_no_deja_binario_ni_fila(client, escenario_ex10, planos_dir):
    respuesta = subir_dxf(client, escenario_ex10.tokens["gestor"], b"no es dxf", "x.dxf")
    assert respuesta.status_code == 415
    assert list(planos_dir.iterdir()) == []
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM planos")).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM cad_dxf")).scalar_one() == 0


# ---------------------------------------------------------------------------
# Contrato del fixture en milímetros
# ---------------------------------------------------------------------------


def test_subida_mm_registra_plano_y_geometria(client, escenario_ex10, planos_dir, dxf_dir):
    contenido = dxf_dir["vivienda"].read_bytes()
    respuesta = subir_dxf(client, escenario_ex10.tokens["gestor"], contenido, "vivienda.dxf")
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    archivo = cuerpo["archivo"]
    assert ARCHIVO_RE.fullmatch(archivo)
    assert cuerpo["unidades"]["nombre"] == "mm"
    assert cuerpo["unidades"]["metrosPorUnidad"] == 0.001
    assert cuerpo["unidades"]["origen"] == "$INSUNITS"
    assert cuerpo["resumen"]["recintos"] == 2
    assert isinstance(cuerpo["avisos"], list)

    fila = _fila_plano(archivo)
    assert fila["tipo"] == "application/dxf"
    assert fila["original"] == "vivienda.dxf"
    assert fila["bytes"] == len(contenido)
    assert fila["sha256"] == hashlib.sha256(contenido).hexdigest()
    assert (planos_dir / archivo).read_bytes() == contenido

    cad = _fila_cad(archivo)
    assert cad["unidades_indicadas"] is None
    assert cad["unidades"]["nombre"] == "mm"
    assert cad["geometria"]["version"] == 1
    assert len(cad["geometria"]["capas"]) >= 5


def test_geometria_mm_valores_exactos(client, escenario_ex10, dxf_dir):
    token = escenario_ex10.tokens["gestor"]
    archivo = subir_dxf(client, token, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf").json()[
        "archivo"
    ]

    respuesta = client.get(f"/api/cad/dxf/{archivo}", headers=auth(token))
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"] == "application/json; charset=utf-8"
    assert respuesta.headers["cache-control"] == "no-store"
    geometria = respuesta.json()

    assert geometria["ok"] is True
    assert geometria["version"] == 1
    assert geometria["unidades"] == {
        "insunits": 4,
        "nombre": "mm",
        "metrosPorUnidad": 0.001,
        "origen": "$INSUNITS",
    }
    assert set(geometria["extents"]) == {"minX", "minY", "maxX", "maxY"}
    assert geometria["motor"].startswith("ezdxf ")

    recintos = {r["etiqueta"]: r for r in geometria["recintos"]}
    assert set(recintos) == {"Salón", "Cocina"}
    assert recintos["Salón"]["areaM2"] == 12
    assert recintos["Cocina"]["areaM2"] == 7.5
    assert recintos["Salón"]["area"] == 12_000_000
    assert recintos["Salón"]["perimetro"] == 14_000

    muros = next(c for c in geometria["capas"] if c["nombre"] == "MUROS")
    assert abs(muros["longitudAbiertaM"] - (20 + math.pi * 0.5 * 2)) < 0.02
    assert abs(muros["longitudAbierta"] - 23_141.5927) < 10

    puertas = next(b for b in geometria["bloques"] if b["nombre"] == "PUERTA_82")
    assert puertas["n"] == 3
    assert geometria["capas"][puertas["capa"]]["nombre"] == "PUERTAS"
    assert not [b for b in geometria["bloques"] if b["nombre"].startswith("_")]
    assert not [b for b in geometria["bloques"] if b["nombre"].startswith("*")]
    assert geometria["resumen"]["cotas"] == 1
    assert geometria["resumen"]["capas"] == len(geometria["capas"])
    assert geometria["resumen"]["trazos"] == len(geometria["geometria"])


def test_parser_casos_de_borde(client, escenario_ex10, dxf_dir):
    token = escenario_ex10.tokens["gestor"]
    archivo = subir_dxf(client, token, dxf_dir["extra"].read_bytes(), "extra.dxf").json()["archivo"]
    geometria = client.get(f"/api/cad/dxf/{archivo}", headers=auth(token)).json()

    # El texto más alto dentro del recinto da la etiqueta. El círculo de MUROS
    # es una curva cerrada y también genera recinto (como en la fuente), pero
    # no tiene texto dentro.
    capas = geometria["capas"]
    recintos_recintos = [
        r for r in geometria["recintos"] if capas[r["capa"]]["nombre"] == "RECINTOS"
    ]
    assert [r["etiqueta"] for r in recintos_recintos] == ["Sala Grande"]

    # Herencia de la capa «0»: la línea del bloque aparece en CERO.
    cero = next(c for c in geometria["capas"] if c["nombre"] == "CERO")
    assert cero["entidades"] >= 1
    assert cero["longitudAbierta"] > 0

    # Bloques: dos INSERT de BLOQUE_A agrupados por capa; _FLECHA no cuenta.
    nombres = {b["nombre"] for b in geometria["bloques"]}
    assert nombres == {"BLOQUE_A"}
    assert sum(b["n"] for b in geometria["bloques"]) == 2

    # Curvas aplanadas: el bulge y el círculo generan varios vértices.
    muros = next(c for c in geometria["capas"] if c["nombre"] == "MUROS")
    assert muros["entidades"] >= 3
    assert geometria["resumen"]["vertices"] > geometria["resumen"]["trazos"]

    # Una polilínea abierta no genera recinto; el círculo sí (curva cerrada).
    assert len(recintos_recintos) == 1
    assert len(geometria["recintos"]) == 2
    assert geometria["resumen"]["cotas"] == 1


def test_nombre_original_recortado_y_decodificado(client, escenario_ex10, dxf_dir):
    nombre = "mi plano " + "x" * 200 + ".dxf"
    respuesta = subir_dxf(
        client,
        escenario_ex10.tokens["gestor"],
        dxf_dir["vivienda"].read_bytes(),
        nombre,
    )
    assert respuesta.status_code == 200
    fila = _fila_plano(respuesta.json()["archivo"])
    assert len(fila["original"]) == 160
    assert fila["original"].startswith("mi plano ")


# ---------------------------------------------------------------------------
# Unidades
# ---------------------------------------------------------------------------


def test_sin_unidades_aviso_y_correccion(client, escenario_ex10, planos_dir, dxf_dir):
    token = escenario_ex10.tokens["gestor"]
    contenido = dxf_dir["sin_unidades"].read_bytes()
    subida = subir_dxf(client, token, contenido, "sin_unidades.dxf")
    assert subida.status_code == 200, subida.text
    archivo = subida.json()["archivo"]
    assert subida.json()["unidades"]["metrosPorUnidad"] is None
    assert subida.json()["unidades"]["origen"] == "desconocida"
    assert subida.json()["avisos"]

    antes = client.get(f"/api/cad/dxf/{archivo}", headers=auth(token)).json()
    assert antes["recintos"][0]["etiqueta"] == "Local"
    assert antes["recintos"][0]["areaM2"] is None

    correccion = client.post(
        f"/api/cad/dxf/{archivo}/unidades",
        json={"unidades": "m"},
        headers=auth(token),
    )
    assert correccion.status_code == 200
    assert correccion.json()["unidades"]["nombre"] == "m"
    assert correccion.json()["unidades"]["origen"] == "indicada"

    despues = client.get(f"/api/cad/dxf/{archivo}", headers=auth(token)).json()
    assert despues["recintos"][0]["etiqueta"] == "Local"
    assert despues["recintos"][0]["areaM2"] == 20

    # Idempotente y sin tocar el binario ni su sha256.
    fila_antes = _fila_plano(archivo)
    otra = client.post(
        f"/api/cad/dxf/{archivo}/unidades",
        json={"unidades": "m"},
        headers=auth(token),
    )
    assert otra.status_code == 200
    fila_despues = _fila_plano(archivo)
    assert fila_despues["sha256"] == fila_antes["sha256"]
    assert (planos_dir / archivo).read_bytes() == contenido
    assert _fila_cad(archivo)["unidades_indicadas"] == "m"


def test_unidades_invalidas_400(client, escenario_ex10, dxf_dir):
    token = escenario_ex10.tokens["gestor"]
    archivo = subir_dxf(client, token, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf").json()[
        "archivo"
    ]
    for valor in ("km", "", "metros", None):
        respuesta = client.post(
            f"/api/cad/dxf/{archivo}/unidades",
            json={"unidades": valor},
            headers=auth(token),
        )
        assert respuesta.status_code == 400, valor
        assert respuesta.json()["error"] == "UNIDADES_INVALIDAS"


def test_unidades_forzadas_al_subir(client, escenario_ex10, dxf_dir):
    token = escenario_ex10.tokens["gestor"]
    respuesta = subir_dxf(
        client,
        token,
        dxf_dir["sin_unidades"].read_bytes(),
        "sin_unidades.dxf",
        unidades="cm",
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["unidades"]["nombre"] == "cm"
    assert respuesta.json()["unidades"]["metrosPorUnidad"] == 0.01
    assert respuesta.json()["unidades"]["origen"] == "indicada"
    assert _fila_cad(respuesta.json()["archivo"])["unidades_indicadas"] == "cm"


def test_unidades_desconocidas_al_subir_se_ignoran(client, escenario_ex10, dxf_dir):
    respuesta = subir_dxf(
        client,
        escenario_ex10.tokens["gestor"],
        dxf_dir["vivienda"].read_bytes(),
        "vivienda.dxf",
        unidades="km",
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["unidades"]["nombre"] == "mm"
    assert respuesta.json()["unidades"]["origen"] == "$INSUNITS"


def test_get_no_reparsea(client, escenario_ex10, dxf_dir, monkeypatch):
    token = escenario_ex10.tokens["gestor"]
    archivo = subir_dxf(client, token, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf").json()[
        "archivo"
    ]

    from app.services import cad_dxf as servicio

    def _fallar(*_args, **_kwargs):
        raise AssertionError("el GET no debe reparsear el DXF")

    monkeypatch.setattr(servicio, "parsear_dxf", _fallar)
    respuesta = client.get(f"/api/cad/dxf/{archivo}", headers=auth(token))
    assert respuesta.status_code == 200
    assert respuesta.json()["recintos"][0]["areaM2"] == 12


# ---------------------------------------------------------------------------
# Aislamiento y vínculo al proyecto
# ---------------------------------------------------------------------------


def test_geometria_aislada_entre_asientos(client, escenario_ex10, dxf_dir):
    token_a = escenario_ex10.tokens["gestor"]
    token_b = escenario_ex10.b_gestor_token
    archivo = subir_dxf(client, token_a, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf").json()[
        "archivo"
    ]

    assert client.get(f"/api/cad/dxf/{archivo}", headers=auth(token_b)).status_code == 404
    assert client.get(f"/api/cad/dxf/{archivo}", headers=auth(token_a)).status_code == 200
    for ruta in (
        f"/api/cad/dxf/{uuid.uuid4()}.dxf",
        "/api/cad/dxf/no-es-un-dxf.dxf",
        f"/api/cad/dxf/{archivo}.meta.json",
        f"/api/cad/dxf/{archivo.removesuffix('.dxf')}",
    ):
        assert client.get(ruta, headers=auth(token_a)).status_code == 404, ruta


def test_vinculo_dxf_registrado(client, escenario_ex10, dxf_dir):
    token = escenario_ex10.tokens["gestor"]
    archivo = subir_dxf(client, token, dxf_dir["vivienda"].read_bytes(), "vivienda.dxf").json()[
        "archivo"
    ]

    respuesta = _abrir_proyecto(client, token, archivo)
    assert respuesta.status_code == 200, respuesta.text
    plano = respuesta.json()["proyecto"]["plano"]
    assert plano["archivo"] == archivo
    assert plano["tipo"] == "application/dxf"
    assert plano["original"] == "vivienda.dxf"

    # El tipo lo deriva el servidor: un tipo falso del cliente se ignora.
    otro = client.post(
        "/api/proyectos",
        json={
            "nombre": "Otro",
            "plano": {"archivo": archivo, "tipo": "image/png", "original": "falso"},
        },
        headers=auth(token),
    )
    assert otro.status_code == 200
    assert otro.json()["proyecto"]["plano"]["tipo"] == "application/dxf"


def test_vinculo_dxf_no_registrado_404(client, escenario_ex10):
    respuesta = _abrir_proyecto(client, escenario_ex10.tokens["gestor"], f"{uuid.uuid4()}.dxf")
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "PLANO_NO_EXISTE"


def test_vinculo_dxf_ajeno_404(client, escenario_ex10, dxf_dir):
    archivo = subir_dxf(
        client,
        escenario_ex10.tokens["gestor"],
        dxf_dir["vivienda"].read_bytes(),
        "vivienda.dxf",
    ).json()["archivo"]
    respuesta = _abrir_proyecto(client, escenario_ex10.b_gestor_token, archivo)
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "PLANO_NO_EXISTE"


def test_subir_dxf_por_planos_sigue_415(client, escenario_ex10):
    respuesta = client.post(
        "/api/planos",
        content=b"0\nSECTION\n",
        headers={**auth(escenario_ex10.tokens["gestor"]), "X-Tipo": "application/dxf"},
    )
    assert respuesta.status_code == 415
    assert respuesta.json()["error"] == "TIPO_NO_ADMITIDO"


# ---------------------------------------------------------------------------
# Estado y refs de medición
# ---------------------------------------------------------------------------


def test_estado_cad(client, escenario_ex10, monkeypatch):
    monkeypatch.setenv("FREECAD_CMD", "/ruta/que/no/existe/freecadcmd")
    respuesta = client.get("/api/cad/estado", headers=auth(escenario_ex10.tokens["gestor"]))
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["dxf"]["ok"] is True
    assert cuerpo["dxf"]["ezdxf"]
    assert cuerpo["dxf"]["error"] is None
    assert cuerpo["dxf"]["dwg"] is False
    assert cuerpo["freecad"]["disponible"] is False
    assert "FreeCAD" in cuerpo["freecad"]["motor"]
    assert "configurado" not in cuerpo["freecad"]

    assert client.get("/api/cad/estado").status_code == 401


def test_health_informa_del_cad(client, monkeypatch):
    monkeypatch.setenv("FREECAD_CMD", "/ruta/que/no/existe/freecadcmd")
    cuerpo = client.get("/api/health").json()
    assert cuerpo["cad"]["freecad"]["disponible"] is False
    assert cuerpo["cad"]["dxf"]["ok"] is True


def test_mediciones_admiten_ref_estable(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    proyecto = client.post("/api/proyectos", json={"nombre": "Refs"}, headers=auth(token)).json()[
        "proyecto"
    ]
    items = [
        {
            "tipo": "recuento",
            "etiqueta": "Puerta",
            "puntos": [{"x": 10, "y": 10}],
            "ref": "archivo.dxf#blk:PUERTAS:PUERTA_82",
        }
    ]
    guardado = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={"proyecto": {"items": items}},
        headers=auth(token),
    )
    assert guardado.status_code == 200, guardado.text
    assert guardado.json()["items"][0]["ref"] == "archivo.dxf#blk:PUERTAS:PUERTA_82"

    leido = client.get(f"/api/proyectos/{proyecto['id']}", headers=auth(token)).json()
    assert leido["proyecto"]["items"][0]["ref"] == "archivo.dxf#blk:PUERTAS:PUERTA_82"

    duplicado = client.put(
        f"/api/proyectos/{proyecto['id']}",
        json={
            "proyecto": {
                "items": [
                    items[0],
                    {
                        "tipo": "recuento",
                        "etiqueta": "Otra",
                        "puntos": [{"x": 20, "y": 20}],
                        "ref": "archivo.dxf#blk:PUERTAS:PUERTA_82",
                    },
                ]
            }
        },
        headers=auth(token),
    )
    assert duplicado.status_code == 422
    assert duplicado.json()["error"] == "MEDICION_INVALIDA"


def test_ref_unico_por_asiento_proyecto(client, escenario_ex10):
    token = escenario_ex10.tokens["gestor"]
    primero = client.post("/api/proyectos", json={"nombre": "Uno"}, headers=auth(token)).json()[
        "proyecto"
    ]
    segundo = client.post("/api/proyectos", json={"nombre": "Dos"}, headers=auth(token)).json()[
        "proyecto"
    ]
    item = {
        "tipo": "recuento",
        "etiqueta": "P",
        "puntos": [{"x": 1, "y": 1}],
        "ref": "mismo-ref",
    }
    assert (
        client.put(
            f"/api/proyectos/{primero['id']}",
            json={"proyecto": {"items": [item]}},
            headers=auth(token),
        ).status_code
        == 200
    )
    # La misma ref en otro proyecto del asiento es válida.
    assert (
        client.put(
            f"/api/proyectos/{segundo['id']}",
            json={"proyecto": {"items": [item]}},
            headers=auth(token),
        ).status_code
        == 200
    )
