#!/usr/bin/env python3
"""Genera un modelo BIM desde las mediciones de la mesa (EX-11).

Lo ejecuta ``freecadcmd`` en un proceso aparte; nunca se enlaza FreeCAD con la
API ni con el navegador. El contrato de entrada/salida viaja por entorno
(``freecadcmd`` interpreta los argumentos posicionales como documentos):

* ``OBRA_FC_ENTRADA``: JSON ``{nombre, escala, items, parametros}``.
* ``OBRA_FC_SALIDA``: directorio donde se escriben ``modelo.ifc``,
  ``modelo.FCStd`` e ``informe.json``.
* ``OBRA_FC_PARAM``: parámetros ya validados por el servidor
  (``grosor_muro_m``, ``altura_muro_m``, ``canto_losa_m``).

Mapeo declarado (v1):

* ``longitud``/``lon`` → un ``IfcWall`` por segmento (grosor × altura).
* ``area`` → ``IfcSlab`` extruida con el polígono medido (canto).
* ``recuento`` → un ``IfcBuildingElementProxy`` por punto.

Coordenadas: ``metros = px × escala``; el eje Y del lienzo crece hacia abajo y
se invierte. Las partidas sin geometría se cuentan en ``sin_geometria`` y no
entran en el modelo.
"""

from __future__ import annotations

import json
import math
import os
import sys
import traceback

GROSOR_MURO = 0.30
ALTURA_MURO = 3.00
CANTO_LOSA = 0.30
MAX_MEMORIA_MB = 2048

informe = {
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
}


def _limitar_memoria() -> None:
    """Límite blando de memoria si el sistema operativo lo permite."""
    try:
        import resource

        limite = int(os.environ.get("OBRA_FC_MEMORIA_MB", MAX_MEMORIA_MB)) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limite, limite))
    except Exception:  # noqa: BLE001
        pass


def _fatal(mensaje: str) -> None:
    informe["ok"] = False
    informe["error"] = mensaje
    try:
        with open(
            os.path.join(os.environ["OBRA_FC_SALIDA"], "informe.json"),
            "w",
            encoding="utf-8",
        ) as fichero:
            json.dump(informe, fichero, ensure_ascii=False, indent=1)
    except Exception:  # noqa: BLE001
        pass
    sys.stderr.write("FREECAD_FATAL: " + mensaje + "\n")
    sys.exit(1)


def _parametros(peticion: dict) -> None:
    global GROSOR_MURO, ALTURA_MURO, CANTO_LOSA
    crudo = os.environ.get("OBRA_FC_PARAM")
    datos = None
    if crudo:
        try:
            datos = json.loads(crudo)
        except Exception:  # noqa: BLE001
            raise ValueError("OBRA_FC_PARAM no es JSON válido") from None
    elif isinstance(peticion.get("parametros"), dict):
        datos = peticion["parametros"]
    if not datos:
        return

    def rango(clave: str, defecto: float, minimo: float, maximo: float) -> float:
        try:
            valor = float(datos.get(clave, defecto))
        except Exception:  # noqa: BLE001
            raise ValueError(f"parámetro {clave} no numérico") from None
        if not (minimo <= valor <= maximo):
            raise ValueError(
                f"parámetro {clave} fuera de rango [{minimo}, {maximo}]"
            )
        return valor

    GROSOR_MURO = rango("grosor_muro_m", GROSOR_MURO, 0.02, 2.0)
    ALTURA_MURO = rango("altura_muro_m", ALTURA_MURO, 0.1, 30.0)
    CANTO_LOSA = rango("canto_losa_m", CANTO_LOSA, 0.02, 2.0)


def _xy(punto) -> tuple[float, float]:
    if isinstance(punto, dict):
        return float(punto["x"]), float(punto["y"])
    return float(punto[0]), float(punto[1])


def _a_metros(punto, escala: float) -> tuple[float, float]:
    x, y = _xy(punto)
    return x * escala, -y * escala


def _area_poligono(puntos: list[tuple[float, float]]) -> float:
    total = 0.0
    for indice, (x1, y1) in enumerate(puntos):
        x2, y2 = puntos[(indice + 1) % len(puntos)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def _generar() -> None:
    _limitar_memoria()
    with open(os.environ["OBRA_FC_ENTRADA"], encoding="utf-8") as fichero:
        peticion = json.load(fichero)
    escala = float(peticion["escala"])
    if not (escala > 0):
        _fatal("escala no positiva")
    _parametros(peticion)

    items = peticion.get("items") or []
    con_puntos = [
        item
        for item in items
        if isinstance(item.get("puntos"), list) and len(item["puntos"]) >= 2
    ]
    informe["sin_geometria"] = len(items) - len(con_puntos)
    if informe["sin_geometria"]:
        informe["avisos"].append(
            f"{informe['sin_geometria']} partida(s) sin geometría dibujada "
            "(BC3/IFC) quedan fuera del modelo"
        )

    import ifcopenshell
    import ifcopenshell.api.aggregate
    import ifcopenshell.api.context
    import ifcopenshell.api.geometry
    import ifcopenshell.api.project
    import ifcopenshell.api.root
    import ifcopenshell.api.unit

    api = ifcopenshell.api
    try:
        modelo = api.project.create_file(version="IFC4")
    except TypeError:
        modelo = api.project.create_file()
    proyecto = api.root.create_entity(
        modelo,
        ifc_class="IfcProject",
        name=(peticion.get("nombre") or "Terral.IA")[:120],
    )
    metro = api.unit.add_si_unit(modelo, unit_type="LENGTHUNIT")
    metro_cuadrado = api.unit.add_si_unit(modelo, unit_type="AREAUNIT")
    api.unit.assign_unit(modelo, units=[metro, metro_cuadrado])
    contexto = api.context.add_context(modelo, context_type="Model")
    cuerpo = api.context.add_context(
        modelo,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=contexto,
    )
    solar = api.root.create_entity(modelo, ifc_class="IfcSite", name="Solar")
    edificio = api.root.create_entity(modelo, ifc_class="IfcBuilding", name="Edificio")
    planta = api.root.create_entity(
        modelo, ifc_class="IfcBuildingStorey", name="Planta baja"
    )
    for padre, hijos in (
        (proyecto, [solar]),
        (solar, [edificio]),
        (edificio, [planta]),
    ):
        api.aggregate.assign_object(modelo, products=hijos, relating_object=padre)

    def matriz(x: float, y: float, angulo: float) -> list[list[float]]:
        coseno, seno = math.cos(angulo), math.sin(angulo)
        return [
            [coseno, -seno, 0.0, x],
            [seno, coseno, 0.0, y],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]

    def representacion_muro(longitud: float):
        try:
            return api.geometry.add_wall_representation(
                modelo,
                context=cuerpo,
                thickness=GROSOR_MURO,
                length=longitud,
                height=ALTURA_MURO,
            )
        except TypeError:
            return api.geometry.add_wall_representation(
                modelo, context=cuerpo, length=longitud, height=ALTURA_MURO
            )

    for item in con_puntos:
        tipo = item.get("tipo")
        etiqueta = (item.get("etiqueta") or tipo or "Partida")[:60]
        if tipo in ("lon", "longitud"):
            puntos = [_a_metros(punto, escala) for punto in item["puntos"]]
            for indice in range(len(puntos) - 1):
                (ax, ay), (bx, by) = puntos[indice], puntos[indice + 1]
                longitud = math.hypot(bx - ax, by - ay)
                if longitud < 1e-6:
                    continue
                muro = api.root.create_entity(
                    modelo,
                    ifc_class="IfcWall",
                    name=f"{etiqueta} · tramo {indice + 1}",
                )
                api.aggregate.assign_object(
                    modelo, products=[muro], relating_object=planta
                )
                api.geometry.edit_object_placement(
                    modelo,
                    product=muro,
                    matrix=matriz(ax, ay, math.atan2(by - ay, bx - ax)),
                )
                api.geometry.assign_representation(
                    modelo,
                    product=muro,
                    representation=representacion_muro(longitud),
                )
                informe["segmentos"] += 1
                informe["ml_muros"] += longitud
            informe["muros"] += 1
        elif tipo == "area":
            puntos = [_a_metros(punto, escala) for punto in item["puntos"]]
            if len(puntos) < 3:
                informe["avisos"].append(
                    f"área «{etiqueta}» con menos de 3 puntos: omitida"
                )
                continue
            lista = modelo.create_entity(
                "IfcCartesianPointList2D",
                CoordList=[(round(x, 6), round(y, 6)) for x, y in puntos],
            )
            perfil = modelo.create_entity(
                "IfcArbitraryClosedProfileDef",
                ProfileType="AREA",
                OuterCurve=modelo.create_entity(
                    "IfcIndexedPolyCurve", Points=lista
                ),
            )
            eje = modelo.create_entity(
                "IfcAxis2Placement3D",
                Location=modelo.create_entity(
                    "IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)
                ),
            )
            direccion = modelo.create_entity(
                "IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)
            )
            solido = modelo.create_entity(
                "IfcExtrudedAreaSolid",
                SweptArea=perfil,
                Position=eje,
                ExtrudedDirection=direccion,
                Depth=CANTO_LOSA,
            )
            losa = api.root.create_entity(
                modelo, ifc_class="IfcSlab", name=etiqueta
            )
            api.aggregate.assign_object(
                modelo, products=[losa], relating_object=planta
            )
            api.geometry.edit_object_placement(modelo, product=losa)
            representacion = modelo.create_entity(
                "IfcShapeRepresentation",
                ContextOfItems=cuerpo,
                RepresentationIdentifier="Body",
                RepresentationType="SweptSolid",
                Items=[solido],
            )
            api.geometry.assign_representation(
                modelo, product=losa, representation=representacion
            )
            informe["losas"] += 1
            informe["m2_losas"] += _area_poligono(puntos)
        elif tipo == "recuento":
            for indice, punto in enumerate(item["puntos"]):
                x, y = _a_metros(punto, escala)
                marcador = api.root.create_entity(
                    modelo,
                    ifc_class="IfcBuildingElementProxy",
                    name=f"{etiqueta} · {indice + 1}",
                )
                api.aggregate.assign_object(
                    modelo, products=[marcador], relating_object=planta
                )
                api.geometry.edit_object_placement(
                    modelo, product=marcador, matrix=matriz(x, y, 0.0)
                )
                informe["marcadores"] += 1
        else:
            informe["avisos"].append(
                f"tipo «{tipo}» ({etiqueta}) sin mapeo BIM v1"
            )

    modelo.write(os.path.join(os.environ["OBRA_FC_SALIDA"], "modelo.ifc"))

    # FCStd: la misma geometría en milímetros.
    import FreeCAD
    import Part

    documento = FreeCAD.newDocument("TerralIA")
    documento.Label = (peticion.get("nombre") or "Terral.IA")[:80]
    grupo_muros = documento.addObject("App::DocumentObjectGroup", "Muros")
    grupo_losas = documento.addObject("App::DocumentObjectGroup", "Losas")
    grupo_marcadores = documento.addObject("App::DocumentObjectGroup", "Marcadores")
    for item in con_puntos:
        tipo = item.get("tipo")
        etiqueta = (item.get("etiqueta") or tipo or "Partida")[:60]
        if tipo in ("lon", "longitud"):
            puntos = [_a_metros(punto, escala) for punto in item["puntos"]]
            for indice in range(len(puntos) - 1):
                (ax, ay), (bx, by) = puntos[indice], puntos[indice + 1]
                dx, dy = bx - ax, by - ay
                longitud = math.hypot(dx, dy)
                if longitud < 1e-6:
                    continue
                caja = documento.addObject(
                    "Part::Box", f"{etiqueta} {indice + 1:02d}"[:60]
                )
                caja.Length = longitud * 1000
                caja.Width = GROSOR_MURO * 1000
                caja.Height = ALTURA_MURO * 1000
                caja.Placement = FreeCAD.Placement(
                    FreeCAD.Vector(ax * 1000, ay * 1000, 0),
                    FreeCAD.Rotation(
                        FreeCAD.Vector(0, 0, 1),
                        math.degrees(math.atan2(dy, dx)),
                    ),
                )
                grupo_muros.addObject(caja)
                documento.recompute()
                informe["volumen_muros_m3"] += caja.Shape.Volume / 1e9
        elif tipo == "area":
            puntos = [_a_metros(punto, escala) for punto in item["puntos"]]
            if len(puntos) < 3:
                continue
            poligono = [FreeCAD.Vector(x * 1000, y * 1000, 0) for x, y in puntos]
            cara = Part.Face(Part.makePolygon(poligono + [poligono[0]]))
            objeto = documento.addObject("Part::Feature", etiqueta[:60])
            objeto.Shape = cara.extrude(
                FreeCAD.Vector(0, 0, CANTO_LOSA * 1000)
            )
            grupo_losas.addObject(objeto)
            documento.recompute()
            informe["losas_detalle"].append(
                {
                    "id": str(item.get("id") or (informe["losas"] + 1)),
                    "etiqueta": etiqueta,
                    "area_m2": round(cara.Area / 1e6, 4),
                    "volumen_m3": round(objeto.Shape.Volume / 1e9, 4),
                }
            )
        elif tipo == "recuento":
            for indice, punto in enumerate(item["puntos"]):
                x, y = _a_metros(punto, escala)
                vertice = documento.addObject(
                    "Part::Feature", f"{etiqueta} {indice + 1:02d}"[:60]
                )
                vertice.Shape = Part.Vertex(
                    FreeCAD.Vector(x * 1000, y * 1000, 0)
                )
                grupo_marcadores.addObject(vertice)
    documento.recompute()
    documento.saveAs(os.path.join(os.environ["OBRA_FC_SALIDA"], "modelo.FCStd"))

    informe["ok"] = True
    informe["ml_muros"] = round(informe["ml_muros"], 3)
    informe["m2_losas"] = round(informe["m2_losas"], 3)
    informe["volumen_muros_m3"] = round(informe["volumen_muros_m3"], 4)
    informe["parametros"] = {
        "grosor_muro_m": GROSOR_MURO,
        "altura_muro_m": ALTURA_MURO,
        "canto_losa_m": CANTO_LOSA,
    }
    informe["ficheros"] = ["modelo.ifc", "modelo.FCStd"]
    with open(
        os.path.join(os.environ["OBRA_FC_SALIDA"], "informe.json"),
        "w",
        encoding="utf-8",
    ) as fichero:
        json.dump(informe, fichero, ensure_ascii=False, indent=1)
    print(
        f"FREECAD_OK segmentos={informe['segmentos']} "
        f"losas={informe['losas']} marcadores={informe['marcadores']}"
    )


if __name__ == "__main__":
    try:
        _generar()
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        _fatal(str(exc)[:300])
