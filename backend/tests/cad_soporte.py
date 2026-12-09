"""Soporte de los tests de EX-11 (CAD: DXF y FreeCAD).

Los DXF se generan con ezdxf reproduciendo el fixture sancionado por el
contrato: ``vivienda_mm.dxf`` (R2018, ``$INSUNITS=4``, Salón 12 m², Cocina
7,5 m², muros de 20 m + dos semicírculos, tres PUERTA_82 y una cota) y
``sin_unidades.dxf`` (R12, recinto Local de 5×4 unidades). Los datos del
contrato se transcriben aquí; no se lee nada del árbol de referencia.

También construye un ``freecadcmd`` falso para probar la cola, el timeout y
las descargas sin FreeCAD real. El binario falso escribe el informe con los
mismos campos del contrato, pero **no** valida la generación IFC/FCStd real.
"""

from __future__ import annotations

import json
import os
import stat
import textwrap
from pathlib import Path

import ezdxf
import pytest

CAPAS = ("RECINTOS", "MUROS", "PUERTAS", "TEXTOS", "COTAS")


def escribir_vivienda_mm(destino: Path) -> Path:
    """Fixture sancionado: R2018 en milímetros con dos recintos rotulados."""
    ruta = destino / "vivienda_mm.dxf"
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = 4
    for nombre, color in (
        ("RECINTOS", 3),
        ("MUROS", 7),
        ("PUERTAS", 1),
        ("TEXTOS", 2),
        ("COTAS", 4),
    ):
        doc.layers.add(nombre, color=color)
    msp = doc.modelspace()
    msp.add_lwpolyline(
        [(0, 0), (4000, 0), (4000, 3000), (0, 3000)],
        close=True,
        dxfattribs={"layer": "RECINTOS"},
    )
    msp.add_text("Salón", height=250, dxfattribs={"layer": "TEXTOS"}).set_placement(
        (1500, 1500)
    )
    msp.add_lwpolyline(
        [(4000, 0), (7000, 0), (7000, 2500), (4000, 2500)],
        close=True,
        dxfattribs={"layer": "RECINTOS"},
    )
    msp.add_mtext(
        "Cocina",
        dxfattribs={"layer": "TEXTOS", "char_height": 200, "insert": (5200, 1200)},
    )
    for a, b in (
        ((0, -200), (7000, -200)),
        ((0, 3200), (7000, 3200)),
        ((-200, 0), (-200, 3000)),
        ((7200, 0), (7200, 3000)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "MUROS"})
    msp.add_arc((2000, 4000), 500, 0, 180, dxfattribs={"layer": "MUROS"})
    msp.add_lwpolyline(
        [(8000, 0, 0, 0, 1), (9000, 0)],
        format="xyseb",
        dxfattribs={"layer": "MUROS"},
    )
    bloque = doc.blocks.new("PUERTA_82")
    bloque.add_line((0, 0), (820, 0))
    bloque.add_arc((0, 0), 820, 0, 90)
    for x in (1000, 3000, 5000):
        msp.add_blockref("PUERTA_82", (x, 0), dxfattribs={"layer": "PUERTAS"})
    msp.add_linear_dim(
        base=(0, -800), p1=(0, 0), p2=(7000, 0), dxfattribs={"layer": "COTAS"}
    ).render()
    doc.saveas(ruta)
    return ruta


def escribir_sin_unidades(destino: Path) -> Path:
    """Fixture sancionado: R12 sin ``$INSUNITS`` con un recinto Local 5×4."""
    ruta = destino / "sin_unidades.dxf"
    doc = ezdxf.new("R12")
    msp = doc.modelspace()
    msp.add_polyline2d([(0, 0), (5, 0), (5, 4), (0, 4)], close=True)
    msp.add_text("Local", dxfattribs={"insert": (2, 2), "height": 0.3})
    doc.saveas(ruta)
    return ruta


def escribir_extra(destino: Path) -> Path:
    """Caso de borde: capa «0», bloques ``_``, textos y curvas aplanadas.

    * el recinto tiene dos textos dentro: gana el más alto;
    * el bloque ``BLOQUE_A`` contiene una línea en la capa «0»: al explotar el
      INSERT sobre ``CERO`` la línea hereda esa capa;
    * el bloque ``_FLECHA`` no se cuenta como bloque;
    * la polilínea con *bulge* y el círculo se aplanan en varios segmentos;
    * la polilínea abierta no genera recinto.
    """
    ruta = destino / "extra.dxf"
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = 4
    for nombre, color in (
        ("RECINTOS", 3),
        ("TEXTOS", 2),
        ("MUROS", 7),
        ("CERO", 5),
        ("BLOQUES", 1),
        ("COTAS", 4),
    ):
        doc.layers.add(nombre, color=color)
    msp = doc.modelspace()

    msp.add_lwpolyline(
        [(0, 0), (2000, 0), (2000, 2000), (0, 2000)],
        close=True,
        dxfattribs={"layer": "RECINTOS"},
    )
    msp.add_text("Pequeño", height=100, dxfattribs={"layer": "TEXTOS"}).set_placement(
        (500, 500)
    )
    msp.add_text("Sala Grande", height=400, dxfattribs={"layer": "TEXTOS"}).set_placement(
        (1000, 1000)
    )

    msp.add_lwpolyline(
        [(3000, 0), (4000, 0), (4000, 1000)],
        close=False,
        dxfattribs={"layer": "MUROS"},
    )
    msp.add_lwpolyline(
        [(5000, 0, 0, 0, 1), (6000, 0)],
        format="xyseb",
        dxfattribs={"layer": "MUROS"},
    )
    msp.add_circle((7000, 1000), 500, dxfattribs={"layer": "MUROS"})

    bloque = doc.blocks.new("BLOQUE_A")
    bloque.add_line((0, 0), (1000, 0))
    msp.add_blockref("BLOQUE_A", (0, 3000), dxfattribs={"layer": "CERO"})
    msp.add_blockref("BLOQUE_A", (2000, 3000), dxfattribs={"layer": "BLOQUES"})

    flecha = doc.blocks.new("_FLECHA")
    flecha.add_line((0, 0), (10, 0))
    msp.add_blockref("_FLECHA", (3000, 3000), dxfattribs={"layer": "BLOQUES"})

    msp.add_linear_dim(
        base=(0, -500), p1=(0, 0), p2=(2000, 0), dxfattribs={"layer": "COTAS"}
    ).render()
    doc.saveas(ruta)
    return ruta


def escribir_vacio(destino: Path) -> Path:
    ruta = destino / "vacio.dxf"
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = 4
    doc.saveas(ruta)
    return ruta


def escribir_ilegible(destino: Path) -> Path:
    ruta = destino / "ilegible.dxf"
    ruta.write_bytes(
        b"0\nSECTION\n2\nENTITIES\n0\nLINE\n8\nX\n10\nabc\n20\n0\n"
        b"0\nENDSEC\n0\nEOF\n"
    )
    return ruta


@pytest.fixture
def planos_dir(tmp_path, monkeypatch):
    destino = tmp_path / "planos"
    destino.mkdir()
    monkeypatch.setenv("PLANOS_DIR", str(destino))
    return destino


@pytest.fixture
def freecad_dir(tmp_path, monkeypatch):
    destino = tmp_path / "freecad"
    destino.mkdir()
    monkeypatch.setenv("FREECAD_DIR", str(destino))
    monkeypatch.delenv("FREECAD_CMD", raising=False)
    return destino


@pytest.fixture
def dxf_dir(tmp_path) -> dict[str, Path]:
    destino = tmp_path / "dxf"
    destino.mkdir()
    return {
        "vivienda": escribir_vivienda_mm(destino),
        "sin_unidades": escribir_sin_unidades(destino),
        "extra": escribir_extra(destino),
        "vacio": escribir_vacio(destino),
        "ilegible": escribir_ilegible(destino),
    }


def crear_freecad_falso(
    ruta: Path,
    *,
    modo: str = "ok",
    dormir: float = 0.0,
) -> Path:
    """Binario falso con el mismo protocolo de entorno que ``freecadcmd``.

    ``modo``: ``ok`` (informe y artefactos), ``fallo`` (informe de error y
    salida 1), ``sin_informe`` (salida 1 sin escribir nada) o ``dormir``.
    """
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env python3
            import json, math, os, sys, time

            MODO = {modo!r}
            DORMIR = {dormir!r}
            if DORMIR:
                time.sleep(DORMIR)

            entrada = os.environ["OBRA_FC_ENTRADA"]
            salida = os.environ["OBRA_FC_SALIDA"]
            os.makedirs(salida, exist_ok=True)
            with open(entrada, encoding="utf-8") as fh:
                peticion = json.load(fh)
            parametros = json.loads(os.environ.get("OBRA_FC_PARAM") or "{{}}")
            escala = float(peticion["escala"])
            items = peticion.get("items") or []

            def xy(p):
                if isinstance(p, dict):
                    return (float(p["x"]), float(p["y"]))
                return (float(p[0]), float(p[1]))

            def area(pts):
                s = 0.0
                for i in range(len(pts)):
                    x1, y1 = pts[i]
                    x2, y2 = pts[(i + 1) % len(pts)]
                    s += x1 * y2 - x2 * y1
                return abs(s) / 2.0

            informe = {{
                "ok": False,
                "muros": 0,
                "segmentos": 0,
                "ml_muros": 0.0,
                "losas": 0,
                "m2_losas": 0.0,
                "marcadores": 0,
                "sin_geometria": 0,
                "avisos": [],
                "volumen_muros_m3": 0.0,
                "losas_detalle": [],
                "parametros": parametros,
                "items_recibidos": len(items),
            }}
            if MODO == "fallo":
                informe["error"] = "fallo simulado"
                with open(os.path.join(salida, "informe.json"), "w", encoding="utf-8") as fh:
                    json.dump(informe, fh)
                sys.exit(1)
            if MODO == "sin_informe":
                sys.exit(1)

            con_puntos = [i for i in items if isinstance(i.get("puntos"), list) and len(i["puntos"]) >= 2]
            informe["sin_geometria"] = len(items) - len(con_puntos)
            for item in con_puntos:
                tipo = item.get("tipo")
                etiqueta = (item.get("etiqueta") or tipo or "Partida")[:60]
                pts = [xy(p) for p in item["puntos"]]
                if tipo in ("lon", "longitud"):
                    for i in range(len(pts) - 1):
                        lon = math.dist(pts[i], pts[i + 1]) * escala
                        if lon >= 1e-6:
                            informe["segmentos"] += 1
                            informe["ml_muros"] += lon
                    informe["muros"] += 1
                elif tipo == "area" and len(pts) >= 3:
                    metros = [(x * escala, -y * escala) for x, y in pts]
                    a = area(metros)
                    informe["losas"] += 1
                    informe["m2_losas"] += a
                    informe["losas_detalle"].append(
                        {{
                            "id": str(item.get("id") or informe["losas"]),
                            "etiqueta": etiqueta,
                            "area_m2": round(a, 4),
                            "volumen_m3": round(a * float(parametros.get("canto_losa_m", 0.3)), 4),
                        }}
                    )
                elif tipo == "recuento":
                    informe["marcadores"] += len(pts)

            grosor = float(parametros.get("grosor_muro_m", 0.3))
            altura = float(parametros.get("altura_muro_m", 3.0))
            informe["volumen_muros_m3"] = round(informe["ml_muros"] * grosor * altura, 4)
            informe["ml_muros"] = round(informe["ml_muros"], 3)
            informe["m2_losas"] = round(informe["m2_losas"], 3)
            informe["ok"] = True
            with open(os.path.join(salida, "informe.json"), "w", encoding="utf-8") as fh:
                json.dump(informe, fh)
            with open(os.path.join(salida, "modelo.ifc"), "w", encoding="utf-8") as fh:
                fh.write("ISO-10303-21;\\nHEADER;\\nENDSEC;\\nDATA;\\n#1=IFCWALL('x');\\nENDSEC;\\nEND-ISO-10303-21;\\n")
            with open(os.path.join(salida, "modelo.FCStd"), "wb") as fh:
                fh.write(b"PK\\x03\\x04FCStd falso")
            sys.exit(0)
            """
        ),
        encoding="utf-8",
    )
    ruta.chmod(ruta.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return ruta


def leer_informe(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8"))


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def subir_dxf(
    client,
    token: str,
    contenido: bytes,
    nombre: str = "vivienda.dxf",
    unidades: str | None = None,
):
    cabeceras = {**auth(token), "X-Nombre": nombre}
    if unidades:
        cabeceras["X-Unidades"] = unidades
    return client.post("/api/cad/dxf", content=contenido, headers=cabeceras)


def ruta_entorno(nombre: str, defecto: str) -> str:
    return os.environ.get(nombre) or defecto
