"""Hechos deterministas de las vistas de la mesa (EX-17).

El proyecto abierto lo lee el servidor con ``mesa.obtener`` (RLS) y lo pasa ya
resuelto; aquí no se acepta nada del navegador. Se conservan los cálculos del
sistema anterior (importe con desperdicio, partidas sin precio, duplicadas,
desperdicio que falta, comprobaciones y áreas anómalas).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from app.services.ia.hechos.comunes import (
    Opciones,
    euro,
    norm,
    num,
)

SUELEN_DESPERDICIO = re.compile(
    r"(muro|pared|fachada|cubierta|pavimento|solado|techo|guarnecido|"
    r"hormig[oó]n|azulejo|tela)",
    re.IGNORECASE,
)


def _proyecto(datos: Mapping[str, Any]) -> dict[str, Any] | None:
    proyecto = datos.get("proyecto")
    if not isinstance(proyecto, Mapping) or not isinstance(proyecto.get("items"), list):
        return None
    return dict(proyecto)


def _items(proyecto: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [item for item in proyecto.get("items") or [] if isinstance(item, Mapping)]


def _items_metros(proyecto: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        item
        for item in _items(proyecto)
        if item.get("cantidad") is None
        and isinstance(item.get("puntos"), list)
        and len(item["puntos"]) >= 2
    ]


def _sin_proyecto() -> dict[str, Any]:
    return {"resumen": ["No hay proyecto abierto en la mesa."], "datos": {}}


def hechos_mesa_med(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    items = _items(proyecto)
    dibujadas = _items_metros(proyecto)
    importe = sum(
        num(item.get("precio"))
        * (0 if item.get("cantidad") is None else num(item.get("cantidad")))
        * (1 + num(item.get("desperdicio")) / 100)
        for item in items
    )
    sin_precio = [
        {
            "etiqueta": item.get("etiqueta"),
            "cantidad": item.get("cantidad"),
            "unidad": item.get("unidad"),
        }
        for item in items
        if not num(item.get("precio"))
    ]
    sin_escala = 0 if proyecto.get("escala") else len(dibujadas)
    vistas: dict[str, bool] = {}
    duplicadas: list[str] = []
    for item in items:
        cantidad = item.get("cantidad")
        clave = (
            norm(item.get("etiqueta"))
            + "|"
            + ("geo" if cantidad is None else str(cantidad))
            + "|"
            + str(item.get("unidad") or "")
        )
        if vistas.get(clave):
            duplicadas.append(str(item.get("etiqueta")))
        vistas[clave] = True
    sin_desperdicio = [
        str(item.get("etiqueta"))
        for item in items
        if SUELEN_DESPERDICIO.search(str(item.get("etiqueta") or ""))
        and not num(item.get("desperdicio"))
    ]
    por_capitulo: dict[str, int] = {}
    for item in items:
        capitulo = item.get("capitulo") or "(sin capítulo)"
        por_capitulo[capitulo] = por_capitulo.get(capitulo, 0) + 1

    resumen = [
        f"{len(items)} partidas · {len(dibujadas)} dibujadas con geometría · "
        f"importe total {euro(importe)}"
        + ("" if proyecto.get("escala") else " · SIN ESCALA CALIBRADA (los importes en px no son metros)"),
        f"{len(sin_precio)} sin precio · {len(duplicadas)} posibles duplicadas · "
        f"{len(sin_desperdicio)} de construcción sin desperdicio"
        + (f" · {sin_escala} dibujadas antes de calibrar" if sin_escala else ""),
        (
            "Capítulos: "
            + " · ".join(f"{nombre} ({cantidad})" for nombre, cantidad in por_capitulo.items())
            if len(por_capitulo) > 1
            else "Todas las partidas en un solo bloque (sin capítulos)"
        ),
    ]
    return {
        "resumen": resumen,
        "datos": {
            "sinPrecio": sin_precio[:40],
            "duplicadas": list(dict.fromkeys(duplicadas))[:20],
            "sinDesperdicio": sin_desperdicio[:20],
            "importeTotal": round(importe, 2),
            "escalaMetrosPorPx": proyecto.get("escala"),
            "porCapitulo": por_capitulo,
            "partidas": [
                {
                    "id": str(item.get("id")),
                    "etiqueta": item.get("etiqueta"),
                    "tipo": item.get("tipo"),
                    "cantidad": item.get("cantidad"),
                    "unidad": item.get("unidad"),
                    "precio": num(item.get("precio")),
                    "desperdicio": num(item.get("desperdicio")),
                    "capitulo": item.get("capitulo"),
                    "origen": item.get("origen"),
                }
                for item in items[:80]
            ],
        },
    }


def hechos_mesa_escala(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    plano = proyecto.get("plano") if isinstance(proyecto.get("plano"), Mapping) else None
    archivo = str(plano.get("archivo") or "") if plano else ""
    es_dxf = archivo.lower().endswith(".dxf")
    escala = proyecto.get("escala")
    cm = escala * 100 if escala else None
    if escala:
        if cm is not None and cm < 100:
            medida = f"{cm:.2f} cm"
        else:
            medida = f"{escala:.3f} m"
        primera = (
            f"Escala calibrada: 1 px = {medida} "
            f"(sistema {proyecto.get('sistema') or 'm'})"
        )
    else:
        primera = "SIN calibrar: dibuja una cota conocida con E"
    segunda = (
        "Plano: "
        + (
            "DXF vectorial (la escala sale de las unidades del dibujo)"
            if es_dxf
            else str((plano or {}).get("tipo") or "—")
        )
        + (f" · zona climática {proyecto.get('zona')}" if proyecto.get("zona") else "")
    )
    return {
        "resumen": [primera, segunda],
        "datos": {
            "escalaMetrosPorPx": escala,
            "cmPorPx": cm,
            "sistema": proyecto.get("sistema") or "m",
            "esDxf": es_dxf,
            "zona": proyecto.get("zona") or None,
        },
    }


def hechos_mesa_comprobaciones(
    datos: Mapping[str, Any], opciones: Opciones
) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    comprobaciones = [
        c for c in proyecto.get("comprobaciones") or [] if isinstance(c, Mapping)
    ]
    por_resultado = {"CUMPLE": 0, "NO_CUMPLE": 0, "FALTAN_DATOS": 0}
    for comprobacion in comprobaciones:
        resultado = str(comprobacion.get("resultado") or "")
        por_resultado[resultado] = por_resultado.get(resultado, 0) + 1
    faltan = [
        c for c in comprobaciones if c.get("resultado") == "FALTAN_DATOS"
    ]
    resumen = [
        f"{len(comprobaciones)} comprobaciones registradas · "
        f"{por_resultado['CUMPLE']} cumplen · "
        f"{por_resultado['NO_CUMPLE']} no cumplen · "
        f"{por_resultado['FALTAN_DATOS']} con datos incompletos",
        (
            "Con FALTAN_DATOS: "
            + " · ".join(
                str(c.get("parametro") or c.get("titulo") or c.get("id"))
                for c in faltan[:6]
            )
            if faltan
            else "Ninguna pendiente de datos"
        ),
    ]
    return {
        "resumen": resumen,
        "datos": {
            "comprobaciones": [
                {
                    "parametro": c.get("parametro") or c.get("titulo"),
                    "resultado": c.get("resultado"),
                    "evidencia": [
                        {
                            "id": evidencia.get("id"),
                            "estado": evidencia.get("estado"),
                            "ref": evidencia.get("ref"),
                        }
                        for evidencia in c.get("evidencia") or []
                        if isinstance(evidencia, Mapping)
                    ],
                    "origen": c.get("origen"),
                    "revision": c.get("revision"),
                }
                for c in comprobaciones[-40:]
            ],
            "porResultado": por_resultado,
        },
    }


def hechos_mesa_ia(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    items = _items(proyecto)
    ia = [item for item in items if item.get("origen") == "ia"]
    flojas = [
        item
        for item in ia
        if 0 < num(item.get("confianza")) < 0.6
    ]
    areas = [
        item
        for item in ia
        if "m²" in str(item.get("unidad") or "")
        and (
            num(item.get("cantidad")) > 200
            or 0 < num(item.get("cantidad")) < 1
        )
    ]
    resumen = [
        f"{len(ia)} partidas de automedición IA · {len(flojas)} con confianza < 0,6 · "
        f"{len(areas)} con áreas fuera de rango (1–200 m²)"
    ]
    if not ia:
        resumen.append(
            "Sin automediciones: se puede lanzar desde la pestaña Automedir (la "
            "imagen del plano solo sale del servidor con tu clic)."
        )
    return {
        "resumen": resumen,
        "datos": {
            "automediciones": [
                {
                    "etiqueta": item.get("etiqueta"),
                    "cantidad": item.get("cantidad"),
                    "unidad": item.get("unidad"),
                    "confianza": num(item.get("confianza")) or None,
                }
                for item in ia[:40]
            ],
            "confianzaBaja": [item.get("etiqueta") for item in flojas],
            "areasAnomalas": [
                {"etiqueta": item.get("etiqueta"), "cantidad": item.get("cantidad")}
                for item in areas
            ],
        },
    }


def hechos_mesa_predim(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    zona = proyecto.get("zona")
    return {
        "resumen": [
            "Predimensionado orientativo"
            + (f" · zona climática {zona}" if zona else " (sin zona: los límites de huecos la exigen)")
            + f" · sistema {proyecto.get('sistema') or 'm'}",
            "Las calculadoras (viga, hueco, aislamiento) usan fórmulas de "
            "comprobación con límites orientativos: no sustituyen proyecto visado.",
        ],
        "datos": {
            "zona": zona or None,
            "sistema": proyecto.get("sistema") or "m",
            "partidas": len(_items(proyecto)),
        },
    }


def hechos_mesa_bcf(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    coordinaciones = [
        c for c in proyecto.get("coordinaciones") or [] if isinstance(c, Mapping)
    ]
    ultima = (
        " · última: "
        + str(coordinaciones[-1].get("nombre") or coordinaciones[-1].get("id") or "")
        if coordinaciones
        else ""
    )
    return {
        "resumen": [
            f"{len(coordinaciones)} pasadas de coordinación guardadas{ultima}",
            "Los choques se calculan contra el modelo IFC del proyecto en el "
            "sidecar BIM.",
        ],
        "datos": {
            "coordinaciones": [
                {
                    "nombre": c.get("nombre"),
                    "fecha": c.get("creadoEn") or c.get("fecha"),
                }
                for c in coordinaciones[-10:]
            ]
        },
    }


def hechos_mesa_cad(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    plano = proyecto.get("plano") if isinstance(proyecto.get("plano"), Mapping) else None
    es_dxf = bool(plano and str(plano.get("archivo") or "").lower().endswith(".dxf"))
    items = _items(proyecto)
    importadas = [item for item in items if item.get("origen") == "dxf"]
    freecad = [item for item in items if item.get("origen") == "freecad"]
    return {
        "resumen": [
            "Plano DXF vinculado a este proyecto."
            if es_dxf
            else "Este proyecto no tiene DXF vinculado.",
            f"{len(importadas)} partidas importadas del DXF · "
            f"{len(freecad)} partidas de volúmenes FreeCAD",
        ],
        "datos": {
            "esDxf": es_dxf,
            "importadasDXF": len(importadas),
            "partidasFreeCAD": len(freecad),
        },
    }


def hechos_mesa_terral(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    return {
        "resumen": [
            "El módulo normativo de la mesa (Terral) no está portado en este "
            "paquete (EX-19): no se consultan fuentes."
        ],
        "datos": {"zona": proyecto.get("zona") or None},
    }


def hechos_mesa_asistente(
    datos: Mapping[str, Any], opciones: Opciones
) -> dict[str, Any]:
    proyecto = _proyecto(datos)
    if proyecto is None:
        return _sin_proyecto()
    conversacion = proyecto.get("conversacion")
    mensajes = len(conversacion) if isinstance(conversacion, list) else 0
    return {
        "resumen": [f"{mensajes} mensajes en la conversación de la obra"],
        "datos": {},
    }


def hechos_mesa_ayuda(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    return {
        "resumen": [
            "Guía de la mesa de obra: medir, calibrar, presupuestar, comprobar, BIM."
        ],
        "datos": {},
    }
