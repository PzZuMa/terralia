"""Hechos deterministas de las vistas de oficina (EX-17).

Funções puras: reciben listas de diccionarios ya leídas con RLS en
``ejecutar.cargar_datos`` y devuelven ``{resumen: [...], datos: {...}}``. No
tocan la base, no llaman al LLM y conservan los cálculos y redondeos del
sistema anterior (tramos de cobro, >60 días, ponderado, margen, tesorería…).

Los nombres de los campos de entrada son los de las columnas
(``expediente_id``, ``fecha_solicitud``…) y los de salida los del contrato
JSON del legacy (``expedienteId``, ``diasEmitida``…), que es lo que consume el
prompt y el frontend.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import timedelta
from typing import Any

from app.services.ia.hechos.comunes import (
    Opciones,
    dias,
    euro,
    fecha,
    norm,
    num,
    recorta,
    redondeo_js,
    ref_expediente,
)

TRAMOS = ("0-30", "31-60", "61-90", ">90")
ESTADOS_VIVOS = ("presentada", "subsanación")
DIAS_ATASCO = 60
SUELEN_DESPERDICIO = re.compile(
    r"(muro|pared|fachada|cubierta|pavimento|solado|techo|guarnecido|"
    r"hormig[oó]n|azulejo|tela)",
    re.IGNORECASE,
)


def _lista(datos: Mapping[str, Any], clave: str) -> list[dict[str, Any]]:
    valor = datos.get(clave)
    return list(valor) if isinstance(valor, list) else []


def _mapa(datos: Mapping[str, Any], clave: str) -> dict[str, Any]:
    valor = datos.get(clave)
    return dict(valor) if isinstance(valor, Mapping) else {}


# ---------------------------------------------------------------------------
# Tareas
# ---------------------------------------------------------------------------


def _abierta(tarea: Mapping[str, Any]) -> bool:
    estado = tarea.get("estado") or "pendiente"
    return estado != "hecha" and tarea.get("hecha") is not True


def _fila_tarea(tarea: Mapping[str, Any], opciones: Opciones, expedientes) -> dict[str, Any]:
    vence = fecha(tarea.get("vence"))
    return {
        "titulo": tarea.get("titulo"),
        "vence": vence.isoformat() if vence else None,
        "estado": tarea.get("estado") or "pendiente",
        "expediente": ref_expediente(expedientes, tarea.get("expediente_id")),
        "retrasoDias": (opciones.hoy - vence).days if vence else None,
    }


def hechos_tareas(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    expedientes = _lista(datos, "expedientes")
    abiertas = [tarea for tarea in _lista(datos, "tareas") if _abierta(tarea)]
    vencidas = [
        tarea
        for tarea in abiertas
        if (vence := fecha(tarea.get("vence"))) is not None and vence < opciones.hoy
    ]
    semana = [
        tarea
        for tarea in abiertas
        if (vence := fecha(tarea.get("vence"))) is not None
        and vence >= opciones.hoy
        and (vence - opciones.hoy).days <= 7
    ]
    sin_fecha = [tarea for tarea in abiertas if fecha(tarea.get("vence")) is None]
    en_curso = [tarea for tarea in abiertas if tarea.get("estado") == "en_curso"]
    return {
        "resumen": [
            f"{len(abiertas)} tareas abiertas · {len(vencidas)} vencidas · "
            f"{len(semana)} vencen en 7 días · {len(sin_fecha)} sin fecha"
        ],
        "datos": {
            "vencidas": [_fila_tarea(t, opciones, expedientes) for t in vencidas],
            "proximas7dias": [_fila_tarea(t, opciones, expedientes) for t in semana],
            "sinFecha": [_fila_tarea(t, opciones, expedientes) for t in sin_fecha],
            "enCurso": [_fila_tarea(t, opciones, expedientes) for t in en_curso],
        },
    }


# ---------------------------------------------------------------------------
# Certificaciones
# ---------------------------------------------------------------------------


def _tramo(dias_valor: int | None) -> str:
    if dias_valor is None or dias_valor <= 30:
        return "0-30"
    if dias_valor <= 60:
        return "31-60"
    if dias_valor <= 90:
        return "61-90"
    return ">90"


def hechos_certificaciones(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    expedientes = _lista(datos, "expedientes")
    certificaciones = _lista(datos, "certificaciones")
    pendientes = [c for c in certificaciones if c.get("estado") == "emitida"]
    tramos = {tramo: 0.0 for tramo in TRAMOS}
    filas: list[dict[str, Any]] = []
    for certificacion in pendientes:
        dias_emitida = dias(certificacion.get("fecha"), opciones.hoy)
        tramo = _tramo(dias_emitida)
        importe = num(certificacion.get("importe"))
        tramos[tramo] += importe
        filas.append(
            {
                "numero": certificacion.get("numero"),
                "fecha": fecha(certificacion.get("fecha")),
                "importe": importe,
                "diasEmitida": dias_emitida,
                "tramo": tramo,
                "expediente": ref_expediente(
                    expedientes, certificacion.get("expediente_id")
                ),
            }
        )
    filas.sort(key=lambda fila: fila["diasEmitida"] or 0, reverse=True)
    for fila in filas:
        if fila["fecha"] is not None:
            fila["fecha"] = fila["fecha"].isoformat()

    por_estado: dict[str, float] = {}
    for certificacion in certificaciones:
        estado = certificacion.get("estado") or "sin estado"
        por_estado[estado] = por_estado.get(estado, 0.0) + num(
            certificacion.get("importe")
        )

    vistas: set[tuple[str, str]] = set()
    duplicadas: list[dict[str, Any]] = []
    for certificacion in certificaciones:
        clave = (
            str(certificacion.get("expediente_id") or ""),
            str(certificacion.get("numero") or "").strip(),
        )
        if clave in vistas:
            duplicadas.append(
                {
                    "numero": certificacion.get("numero"),
                    "expediente": ref_expediente(
                        expedientes, certificacion.get("expediente_id")
                    ),
                }
            )
        else:
            vistas.add(clave)

    total = sum(num(c.get("importe")) for c in pendientes)
    resumen = [
        f"Pendiente de cobro: {euro(total)} en {len(pendientes)} certificaciones emitidas",
        "Antigüedad: "
        + " · ".join(f"{tramo} d {euro(tramos[tramo])}" for tramo in TRAMOS),
    ]
    if duplicadas:
        resumen.append(
            f"{len(duplicadas)} numeraciones repetidas dentro del mismo expediente"
        )
    return {
        "resumen": resumen,
        "datos": {
            "pendientes": filas,
            "importePorEstado": por_estado,
            "antiguedad": tramos,
            "numeracionDuplicada": duplicadas,
        },
    }


# ---------------------------------------------------------------------------
# Licencias
# ---------------------------------------------------------------------------


def hechos_licencias(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    expedientes = _lista(datos, "expedientes")
    filas = []
    for licencia in _lista(datos, "licencias"):
        filas.append(
            {
                "tramite": licencia.get("tramite"),
                "organismo": licencia.get("organismo"),
                "estado": licencia.get("estado") or "pendiente de presentar",
                "fechaSolicitud": (
                    fecha(licencia.get("fecha_solicitud")).isoformat()
                    if fecha(licencia.get("fecha_solicitud"))
                    else None
                ),
                "diasDesdeSolicitud": dias(
                    licencia.get("fecha_solicitud"), opciones.hoy
                ),
                "refOrganismo": licencia.get("ref_expediente"),
                "expediente": ref_expediente(expedientes, licencia.get("expediente_id")),
            }
        )
    vivas = [fila for fila in filas if fila["estado"] in ESTADOS_VIVOS]
    atascadas = [
        fila for fila in vivas if (fila["diasDesdeSolicitud"] or 0) > DIAS_ATASCO
    ]
    return {
        "resumen": [
            f"{len(filas)} trámites · {len(vivas)} en curso · "
            f"{sum(1 for f in filas if f['estado'] == 'subsanación')} en subsanación · "
            f"{len(atascadas)} con más de 60 días desde la solicitud"
        ],
        "datos": {"tramites": filas, "atascadas": atascadas},
    }


# ---------------------------------------------------------------------------
# Encargos
# ---------------------------------------------------------------------------


def hechos_encargos(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    encargos = _lista(datos, "encargos")
    vivos = []
    for encargo in encargos:
        if encargo.get("estado") not in ("lead", "propuesta presentada"):
            continue
        importe = num(encargo.get("importe"))
        probabilidad = num(encargo.get("probabilidad"))
        vivos.append(
            {
                "titulo": encargo.get("titulo"),
                "cliente": encargo.get("cliente"),
                "tipo": encargo.get("tipo"),
                "estado": encargo.get("estado"),
                "importe": importe,
                "probabilidad": probabilidad,
                "ponderado": redondeo_js(importe * probabilidad / 100),
                "fecha": fecha(encargo.get("fecha")).isoformat()
                if fecha(encargo.get("fecha"))
                else None,
                "diasDesdeFecha": dias(encargo.get("fecha"), opciones.hoy),
            }
        )
    vivos.sort(key=lambda fila: fila["ponderado"], reverse=True)
    ganados = sum(1 for encargo in encargos if encargo.get("estado") == "ganado")
    perdidos = sum(1 for encargo in encargos if encargo.get("estado") == "perdido")
    decididos = ganados + perdidos
    tasa = redondeo_js(ganados / decididos * 100) if decididos else None
    ponderado = sum(fila["ponderado"] for fila in vivos)
    frios = [
        fila
        for fila in vivos
        if fila["estado"] == "propuesta presentada"
        and (fila["diasDesdeFecha"] or 0) > 30
    ]
    resumen = [
        f"{len(vivos)} encargos en juego · ponderado {euro(ponderado)} · "
        f"tasa de éxito histórica {f'{tasa}%' if tasa is not None else 'sin datos'} "
        f"({ganados} ganados / {perdidos} perdidos)"
    ]
    if frios:
        resumen.append(
            f"{len(frios)} propuestas presentadas hace más de 30 días sin "
            "respuesta registrada"
        )
    return {
        "resumen": resumen,
        "datos": {
            "enJuego": vivos,
            "propuestasSinRespuesta30d": frios,
            "tasaExito": tasa,
        },
    }


# ---------------------------------------------------------------------------
# Expedientes
# ---------------------------------------------------------------------------


def ficha_expediente(
    datos: Mapping[str, Any], expediente: Mapping[str, Any], opciones: Opciones
) -> dict[str, Any]:
    expediente_id = str(expediente.get("id"))

    def de(coleccion: str) -> list[dict[str, Any]]:
        return [
            fila
            for fila in _lista(datos, coleccion)
            if str(fila.get("expediente_id")) == expediente_id
        ]

    certificaciones = de("certificaciones")
    cobrado = sum(
        num(c.get("importe")) for c in certificaciones if c.get("estado") == "cobrada"
    )
    emitido = sum(
        num(c.get("importe")) for c in certificaciones if c.get("estado") == "emitida"
    )
    apuntes = de("apuntes")
    gastos = sum(num(a.get("importe")) for a in apuntes if a.get("tipo") == "gasto")
    ingresos_apuntes = sum(
        num(a.get("importe")) for a in apuntes if a.get("tipo") == "ingreso"
    )
    ordenes = sorted(de("ordenes"), key=lambda fila: str(fila.get("fecha") or ""))
    actas = sorted(de("actas"), key=lambda fila: str(fila.get("fecha") or ""))
    tareas_abiertas = [tarea for tarea in de("tareas") if _abierta(tarea)]
    cliente = next(
        (
            c
            for c in _lista(datos, "clientes")
            if str(c.get("id")) == str(expediente.get("cliente_id"))
        ),
        None,
    )
    honorarios = num(expediente.get("honorarios"))
    return {
        "ref": expediente.get("ref"),
        "titulo": expediente.get("titulo"),
        "cliente": cliente.get("nombre") if cliente else None,
        "tipo": expediente.get("tipo"),
        "estado": expediente.get("estado"),
        "municipio": expediente.get("municipio"),
        "direccion": expediente.get("direccion"),
        "honorariosPactados": honorarios,
        "certificadoCobrado": cobrado,
        "certificadoPendiente": emitido,
        "pctFacturado": (
            redondeo_js((cobrado + emitido) / honorarios * 100)
            if honorarios
            else None
        ),
        "gastosImputados": gastos,
        "margenActual": cobrado + ingresos_apuntes - gastos,
        "ordenes": [
            {
                "fecha": fecha(o.get("fecha")).isoformat() if fecha(o.get("fecha")) else None,
                "tipo": o.get("tipo"),
                "descripcion": recorta(o.get("descripcion"), 300),
            }
            for o in ordenes
        ],
        "actas": [
            {
                "fecha": fecha(a.get("fecha")).isoformat() if fecha(a.get("fecha")) else None,
                "tipo": a.get("tipo"),
                "resumen": recorta(a.get("resumen"), 300),
            }
            for a in actas
        ],
        "licencias": [
            {
                "tramite": licencia.get("tramite"),
                "estado": licencia.get("estado"),
                "diasDesdeSolicitud": dias(
                    licencia.get("fecha_solicitud"), opciones.hoy
                ),
            }
            for licencia in de("licencias")
        ],
        "tareasAbiertas": [
            {
                "titulo": tarea.get("titulo"),
                "vence": fecha(tarea.get("vence")).isoformat()
                if fecha(tarea.get("vence"))
                else None,
                "estado": tarea.get("estado") or "pendiente",
            }
            for tarea in tareas_abiertas
        ],
        "diasDesdeUltimaOrden": (
            dias(ordenes[-1].get("fecha"), opciones.hoy) if ordenes else None
        ),
        "diasDesdeUltimaActa": (
            dias(actas[-1].get("fecha"), opciones.hoy) if actas else None
        ),
    }


def hechos_expedientes(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    expedientes = _lista(datos, "expedientes")
    if opciones.ref_id:
        expediente = next(
            (e for e in expedientes if str(e.get("id")) == opciones.ref_id), None
        )
        if expediente is None:
            return {"resumen": ["Expediente no encontrado en este asiento."], "datos": {}}
        ficha = ficha_expediente(datos, expediente, opciones)
        facturado = (
            f"{ficha['pctFacturado']}%"
            if ficha["pctFacturado"] is not None
            else "—"
        )
        return {
            "resumen": [
                f"{ficha['ref']} · {ficha['titulo']} — "
                f"{ficha['estado'] or 'sin estado'} · cliente {ficha['cliente'] or '—'}",
                f"Honorarios {euro(ficha['honorariosPactados'])} · "
                f"cobrado {euro(ficha['certificadoCobrado'])} · "
                f"pendiente {euro(ficha['certificadoPendiente'])} · "
                f"facturado {facturado} · "
                f"gastos {euro(ficha['gastosImputados'])} · "
                f"margen actual {euro(ficha['margenActual'])}",
                f"{len(ficha['tareasAbiertas'])} tareas abiertas · "
                f"{len(ficha['ordenes'])} órdenes · {len(ficha['actas'])} actas · "
                f"{len(ficha['licencias'])} trámites",
            ],
            "datos": {"expediente": ficha},
        }

    por_estado: dict[str, int] = {}
    for expediente in expedientes:
        estado = expediente.get("estado") or "sin estado"
        por_estado[estado] = por_estado.get(estado, 0) + 1
    fichas = [
        ficha_expediente(datos, expediente, opciones)
        for expediente in expedientes
        if expediente.get("estado") != "archivado"
    ]
    en_obra_sin_acta = [
        ficha
        for ficha in fichas
        if ficha.get("estado") == "en obra"
        and (ficha.get("diasDesdeUltimaActa") is None or ficha["diasDesdeUltimaActa"] > 30)
    ]
    resumen = [
        f"{len(expedientes)} expedientes · "
        + " · ".join(f"{cantidad} {estado}" for estado, cantidad in por_estado.items())
    ]
    if en_obra_sin_acta:
        resumen.append(
            f"{len(en_obra_sin_acta)} expedientes en obra sin acta en los últimos "
            "30 días"
        )
    return {
        "resumen": resumen,
        "datos": {
            "activos": [
                {
                    "ref": ficha["ref"],
                    "titulo": ficha["titulo"],
                    "estado": ficha["estado"],
                    "cliente": ficha["cliente"],
                    "pctFacturado": ficha["pctFacturado"],
                    "tareasAbiertas": len(ficha["tareasAbiertas"]),
                    "diasDesdeUltimaActa": ficha["diasDesdeUltimaActa"],
                }
                for ficha in fichas
            ],
            "enObraSinActa30d": [ficha["ref"] for ficha in en_obra_sin_acta],
        },
    }


# ---------------------------------------------------------------------------
# Órdenes y actas
# ---------------------------------------------------------------------------


def hechos_ordenes(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    expedientes = _lista(datos, "expedientes")
    ordenes = _lista(datos, "ordenes")
    base = (
        [o for o in ordenes if str(o.get("expediente_id")) == opciones.ref_id]
        if opciones.ref_id
        else ordenes
    )
    por_expediente: dict[str, list[dict[str, Any]]] = {}
    for orden in base:
        clave = str(orden.get("expediente_id"))
        por_expediente.setdefault(clave, []).append(orden)

    incoherencias: list[str] = []
    for expediente in expedientes:
        if opciones.ref_id and str(expediente.get("id")) != opciones.ref_id:
            continue
        tipos = [o.get("tipo") for o in por_expediente.get(str(expediente.get("id")), [])]
        if expediente.get("estado") == "en obra" and "inicio de obra" not in tipos:
            incoherencias.append(
                f"{expediente.get('ref')}: en obra sin orden de «inicio de obra»"
            )
        if "obra terminada" in tipos and expediente.get("estado") == "en obra":
            incoherencias.append(
                f"{expediente.get('ref')}: tiene orden «obra terminada» pero sigue "
                "«en obra»"
            )
        if (
            "suspensión" in tipos
            and "reanudación" not in tipos
            and expediente.get("estado") == "en obra"
        ):
            incoherencias.append(
                f"{expediente.get('ref')}: suspendida sin orden de reanudación"
            )

    filas = [
        {
            "fecha": fecha(o.get("fecha")).isoformat() if fecha(o.get("fecha")) else None,
            "tipo": o.get("tipo"),
            "expediente": ref_expediente(expedientes, o.get("expediente_id")),
            "descripcion": recorta(o.get("descripcion"), 400),
        }
        for o in base
    ]
    filas.sort(key=lambda fila: str(fila["fecha"] or ""), reverse=True)
    return {
        "resumen": [f"{len(base)} órdenes registradas", *incoherencias],
        "datos": {"ordenes": filas[:40], "incoherencias": incoherencias},
    }


def hechos_actas(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    expedientes = _lista(datos, "expedientes")
    actas = _lista(datos, "actas")
    base = (
        [a for a in actas if str(a.get("expediente_id")) == opciones.ref_id]
        if opciones.ref_id
        else actas
    )
    por_tipo: dict[str, int] = {}
    for acta in base:
        tipo = acta.get("tipo") or "otra"
        por_tipo[tipo] = por_tipo.get(tipo, 0) + 1
    detalle = " · ".join(f"{cantidad} {tipo}" for tipo, cantidad in por_tipo.items())
    filas = [
        {
            "fecha": fecha(a.get("fecha")).isoformat() if fecha(a.get("fecha")) else None,
            "tipo": a.get("tipo"),
            "participantes": a.get("participantes"),
            "expediente": ref_expediente(expedientes, a.get("expediente_id")),
            "resumen": recorta(a.get("resumen"), 600),
        }
        for a in base
    ]
    filas.sort(key=lambda fila: str(fila["fecha"] or ""), reverse=True)
    return {
        "resumen": [f"{len(base)} actas · " + (detalle or "sin actas")],
        "datos": {"actas": filas[:25]},
    }


# ---------------------------------------------------------------------------
# Clientes
# ---------------------------------------------------------------------------


def hechos_clientes(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    clientes = _lista(datos, "clientes")
    expedientes = _lista(datos, "expedientes")
    certificaciones = _lista(datos, "certificaciones")

    filas = []
    for cliente in clientes:
        propios = [
            e for e in expedientes if str(e.get("cliente_id")) == str(cliente.get("id"))
        ]
        ids = {str(expediente.get("id")) for expediente in propios}
        certs = [
            c for c in certificaciones if str(c.get("expediente_id")) in ids
        ]
        faltan = [campo for campo in ("nif", "email", "telefono") if not cliente.get(campo)]
        filas.append(
            {
                "id": str(cliente.get("id")),
                "nombre": cliente.get("nombre"),
                "contacto": cliente.get("contacto"),
                "expedientes": [
                    f"{e.get('ref')} ({e.get('estado') or '—'})" for e in propios
                ],
                "honorariosPactados": sum(num(e.get("honorarios")) for e in propios),
                "cobrado": sum(
                    num(c.get("importe")) for c in certs if c.get("estado") == "cobrada"
                ),
                "pendienteCobro": sum(
                    num(c.get("importe")) for c in certs if c.get("estado") == "emitida"
                ),
                "camposQueFaltan": faltan,
                "notas": recorta(cliente.get("notas"), 400),
            }
        )

    duplicados: list[str] = []
    vistos: dict[str, str] = {}
    for cliente in clientes:
        claves = [norm(cliente.get("nombre"))]
        if cliente.get("nif"):
            claves.append("nif:" + norm(cliente.get("nif")))
        for clave in filter(None, claves):
            previo = vistos.get(clave)
            if previo and previo != str(cliente.get("id")):
                otro = next(
                    (c for c in clientes if str(c.get("id")) == previo), None
                )
                if otro is not None:
                    duplicados.append(f"{cliente.get('nombre')} ↔ {otro.get('nombre')}")
            vistos[clave] = str(cliente.get("id"))
    duplicados = list(dict.fromkeys(duplicados))

    if opciones.ref_id:
        fila = next((f for f in filas if f["id"] == opciones.ref_id), None)
        if fila is None:
            return {"resumen": ["Cliente no encontrado en este asiento."], "datos": {}}
        resumen = [
            f"{fila['nombre']}: {len(fila['expedientes'])} expedientes · "
            f"honorarios {euro(fila['honorariosPactados'])} · "
            f"cobrado {euro(fila['cobrado'])} · "
            f"pendiente {euro(fila['pendienteCobro'])}"
        ]
        if fila["camposQueFaltan"]:
            resumen.append("Faltan: " + ", ".join(fila["camposQueFaltan"]))
        return {"resumen": resumen, "datos": {"cliente": fila}}

    incompletos = [fila for fila in filas if fila["camposQueFaltan"]]
    return {
        "resumen": [
            f"{len(filas)} clientes · {len(incompletos)} con datos de contacto "
            f"incompletos · {len(duplicados)} posibles duplicados"
        ],
        "datos": {
            "clientes": [
                {clave: valor for clave, valor in fila.items() if clave != "id"}
                for fila in filas
            ],
            "posiblesDuplicados": duplicados,
        },
    }


# ---------------------------------------------------------------------------
# Peritaciones, honorarios y economía
# ---------------------------------------------------------------------------


def hechos_peritaciones(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    peritaciones = _lista(datos, "peritaciones")
    if opciones.ref_id:
        peritacion = next(
            (p for p in peritaciones if str(p.get("id")) == opciones.ref_id), None
        )
        if peritacion is None:
            return {"resumen": ["Peritación no encontrada."], "datos": {}}
        faltan = [
            campo
            for campo in ("elemento", "hipotesis", "hallazgos", "causa")
            if not peritacion.get(campo)
        ]
        resumen = [
            f"{peritacion.get('tipo') or 'peritación'} · "
            f"{peritacion.get('cliente') or '—'} · "
            f"{peritacion.get('estado') or 'borrador'}"
        ]
        if faltan:
            resumen.append("Campos vacíos: " + ", ".join(faltan))
        return {
            "resumen": resumen,
            "datos": {
                "peritacion": {
                    "fecha": fecha(peritacion.get("fecha")).isoformat()
                    if fecha(peritacion.get("fecha"))
                    else None,
                    "tipo": peritacion.get("tipo"),
                    "cliente": peritacion.get("cliente"),
                    "expediente": ref_expediente(
                        _lista(datos, "expedientes"), peritacion.get("expediente_id")
                    ),
                    "elemento": peritacion.get("elemento"),
                    "hipotesis": peritacion.get("hipotesis"),
                    "hallazgos": peritacion.get("hallazgos"),
                    "causa": peritacion.get("causa"),
                    "estado": peritacion.get("estado"),
                }
            },
        }

    por_estado: dict[str, int] = {}
    for peritacion in peritaciones:
        estado = peritacion.get("estado") or "borrador"
        por_estado[estado] = por_estado.get(estado, 0) + 1
    detalle = " · ".join(f"{cantidad} {estado}" for estado, cantidad in por_estado.items())
    return {
        "resumen": [f"{len(peritaciones)} dictámenes · " + (detalle or "ninguno")],
        "datos": {
            "peritaciones": [
                {
                    "fecha": fecha(p.get("fecha")).isoformat()
                    if fecha(p.get("fecha"))
                    else None,
                    "tipo": p.get("tipo"),
                    "cliente": p.get("cliente"),
                    "elemento": p.get("elemento"),
                    "estado": p.get("estado"),
                    "diasAbierta": dias(p.get("fecha"), opciones.hoy),
                }
                for p in peritaciones
            ]
        },
    }


def hechos_honorarios(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    propuestas = _lista(datos, "honorarios")
    filas = []
    for propuesta in propuestas:
        if opciones.ref_id and str(propuesta.get("id")) != opciones.ref_id:
            continue
        honorarios = num(propuesta.get("honorarios"))
        beneficio = num(propuesta.get("beneficio_bruto"))
        horas = num(propuesta.get("horas"))
        filas.append(
            {
                "titulo": propuesta.get("titulo"),
                "estado": propuesta.get("estado") or "borrador",
                "horas": horas,
                "costeDirecto": num(propuesta.get("coste_directo")),
                "honorarios": honorarios,
                "costeEstructural": num(propuesta.get("coste_estructural")),
                "beneficioBruto": beneficio,
                "beneficioPct": redondeo_js(beneficio / honorarios * 1000) / 10
                if honorarios
                else None,
                "sueloNegociacion": num(propuesta.get("suelo_negociacion")),
                "eurHora": redondeo_js(honorarios / horas) if horas else None,
            }
        )
    flojas = [
        fila
        for fila in filas
        if fila["beneficioPct"] is not None and fila["beneficioPct"] < 10
    ]
    aceptadas = sum(
        1 for propuesta in propuestas if propuesta.get("estado") == "aceptada"
    )
    rechazadas = sum(
        1 for propuesta in propuestas if propuesta.get("estado") == "rechazada"
    )
    resumen = [
        f"{len(filas)} propuestas · {aceptadas} aceptadas / {rechazadas} rechazadas"
    ]
    if flojas:
        resumen.append(
            f"{len(flojas)} con beneficio bruto < 10% (zona de pérdidas según el "
            "modelo del plan económico)"
        )
    return {
        "resumen": resumen,
        "datos": {"propuestas": filas, "beneficioBajo": [f["titulo"] for f in flojas]},
    }


def hechos_economia(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    economia = _mapa(datos, "economia")
    presupuesto = economia.get("presupuesto")
    presupuesto = presupuesto if isinstance(presupuesto, list) else []

    def suma(grupo: str) -> float:
        return sum(
            num(partida.get("importe"))
            for partida in presupuesto
            if partida.get("grupo") == grupo
        )

    a = suma("A")
    b = suma("B")
    d = suma("D")
    c = a - b
    e = c - d
    reglas = economia.get("reglas") if isinstance(economia.get("reglas"), Mapping) else {}
    ss = num(reglas.get("ssPct")) or 0.33
    equipo = economia.get("equipo") if isinstance(economia.get("equipo"), list) else []
    coste_equipo = sum(
        num(persona.get("brutoAnual")) * (1 + ss) + num(persona.get("bonificacion"))
        for persona in equipo
    )
    horas_equipo = sum(num(persona.get("horasAnio")) for persona in equipo)

    tesoreria = economia.get("tesoreria") if isinstance(economia.get("tesoreria"), Mapping) else {}

    def mes(filas: Any, indice: int) -> float:
        if not isinstance(filas, list):
            return 0.0
        total = 0.0
        for fila in filas:
            meses = fila.get("meses") if isinstance(fila, Mapping) else None
            if isinstance(meses, list) and indice < len(meses):
                total += num(meses[indice])
        return total

    acumulado = 0.0
    flujo = []
    for indice in range(12):
        ingresos = mes(tesoreria.get("ingresos"), indice)
        gastos = mes(tesoreria.get("gastos"), indice)
        acumulado += ingresos - gastos
        flujo.append(
            {
                "mes": indice + 1,
                "ingresos": ingresos,
                "gastos": gastos,
                "saldoAcumulado": acumulado,
            }
        )
    negativos = [fila["mes"] for fila in flujo if fila["saldoAcumulado"] < 0]

    anyo_actual = str(opciones.hoy.year)
    anyo_plan = str(economia.get("anyo") or anyo_actual)
    apuntes_anyo = [
        apunte
        for apunte in _lista(datos, "apuntes")
        if str(apunte.get("fecha") or "").startswith(anyo_actual)
    ]
    por_categoria: dict[str, float] = {}
    for apunte in apuntes_anyo:
        clave = f"{apunte.get('tipo')}:{apunte.get('categoria') or 'otros'}"
        por_categoria[clave] = por_categoria.get(clave, 0.0) + num(
            apunte.get("importe")
        )
    ingresos_reales = sum(
        num(apunte.get("importe"))
        for apunte in apuntes_anyo
        if apunte.get("tipo") == "ingreso"
    )
    gastos_reales = sum(
        num(apunte.get("importe"))
        for apunte in apuntes_anyo
        if apunte.get("tipo") == "gasto"
    )

    ventas = []
    for venta in economia.get("ventas") if isinstance(economia.get("ventas"), list) else []:
        contratado = num(venta.get("contratado"))
        en_gestion = num(venta.get("enGestion"))
        ventas.append(
            {
                "linea": venta.get("linea"),
                "contratado": contratado,
                "enGestion": en_gestion,
                "pctExito": num(venta.get("pctExito")),
                "previsto": contratado + redondeo_js(en_gestion * num(venta.get("pctExito")) / 100),
            }
        )

    horas_texto = (
        str(int(horas_equipo))
        if float(horas_equipo).is_integer()
        else str(horas_equipo)
    )
    resumen = [
        f"Plan {anyo_plan}: ingresos {euro(a)} · "
        f"coste directo {euro(b)} · margen bruto {euro(c)} · estructura {euro(d)} · "
        f"margen neto {euro(e)}",
        f"Real {anyo_actual} (apuntes): ingresos {euro(ingresos_reales)} · "
        f"gastos {euro(gastos_reales)} · balance "
        f"{euro(ingresos_reales - gastos_reales)}",
        f"Coste anual del equipo {euro(coste_equipo)} · {horas_texto} h/año → "
        + (f"{euro(coste_equipo / horas_equipo)}/h" if horas_equipo else "—"),
    ]
    if negativos:
        resumen.append(
            "Tesorería con saldo acumulado negativo en los meses: "
            + ", ".join(str(mes_numero) for mes_numero in negativos)
        )
    return {
        "resumen": resumen,
        "datos": {
            "plan": {
                "ingresos": a,
                "costeDirecto": b,
                "margenBruto": c,
                "estructura": d,
                "margenNeto": e,
                "margenNetoPct": redondeo_js(e / a * 1000) / 10 if a else None,
            },
            "realAnyo": {
                "ingresos": ingresos_reales,
                "gastos": gastos_reales,
                "porCategoria": por_categoria,
            },
            "equipo": {"coste": redondeo_js(coste_equipo), "horas": horas_equipo},
            "ventas": ventas,
            "tesoreria": flujo,
            "mesesSaldoNegativo": negativos,
        },
    }


# ---------------------------------------------------------------------------
# Lecciones, estudio, trazas, diario, horas y uso
# ---------------------------------------------------------------------------


def hechos_lecciones(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    lecciones = _lista(datos, "lecciones")
    por_ambito: dict[str, int] = {}
    for leccion in lecciones:
        ambito = leccion.get("ambito") or "sin ámbito"
        por_ambito[ambito] = por_ambito.get(ambito, 0) + 1
    pendientes = [leccion for leccion in lecciones if not leccion.get("aplicada")]
    detalle = " · ".join(f"{cantidad} {ambito}" for ambito, cantidad in por_ambito.items())
    return {
        "resumen": [
            f"{len(lecciones)} lecciones · {len(pendientes)} sin aplicar"
            + (f" · {detalle}" if detalle else "")
        ],
        "datos": {
            "lecciones": [
                {
                    "fecha": fecha(leccion.get("fecha")).isoformat()
                    if fecha(leccion.get("fecha"))
                    else None,
                    "ambito": leccion.get("ambito"),
                    "titulo": leccion.get("titulo"),
                    "detalle": recorta(leccion.get("detalle"), 500),
                    "aplicada": bool(leccion.get("aplicada")),
                    "expediente": ref_expediente(
                        _lista(datos, "expedientes"), leccion.get("expediente_id")
                    ),
                }
                for leccion in lecciones
            ]
        },
    }


def hechos_estudio(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    estudio = _mapa(datos, "estudio")
    campos = (
        "nombre",
        "cif",
        "direccion",
        "telefono",
        "email",
        "colegiado",
        "polizaRc",
        "iban",
    )
    faltan = [campo for campo in campos if not estudio.get(campo)]
    rc: dict[str, Any] | None = None
    coincidencia = re.search(
        r"(\d{4})-(\d{2})-(\d{2})|(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})",
        str(estudio.get("polizaRc") or ""),
    )
    if coincidencia:
        if coincidencia.group(1):
            iso = f"{coincidencia.group(1)}-{coincidencia.group(2)}-{coincidencia.group(3)}"
        else:
            iso = (
                f"{coincidencia.group(6)}-"
                f"{int(coincidencia.group(5)):02d}-"
                f"{int(coincidencia.group(4)):02d}"
            )
        if fecha(iso):
            rc = {"vencimiento": iso, "diasParaVencer": -dias(iso, opciones.hoy)}
    resumen_faltan = (
        f"Faltan {len(faltan)} datos del estudio: {', '.join(faltan)}"
        if faltan
        else "Datos del estudio completos"
    )
    resumen_rc = (
        (
            f"Póliza RC VENCIDA hace {-rc['diasParaVencer']} días"
            if rc["diasParaVencer"] < 0
            else f"Póliza RC vence en {rc['diasParaVencer']} días"
        )
        if rc
        else "No se reconoce fecha de vencimiento en la póliza RC"
    )
    return {
        "resumen": [resumen_faltan, resumen_rc],
        "datos": {
            "camposQueFaltan": faltan,
            "polizaRc": rc,
            "municipios": list(
                dict.fromkeys(
                    expediente.get("municipio")
                    for expediente in _lista(datos, "expedientes")
                    if expediente.get("municipio")
                )
            ),
        },
    }


def hechos_trazas(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    trazas = _lista(datos, "trazas")
    por_accion: dict[str, int] = {}
    por_dia: dict[str, int] = {}
    for traza in trazas:
        accion = traza.get("accion") or traza.get("metodo") or ""
        coleccion = traza.get("col") or traza.get("coleccion") or traza.get("modulo")
        por_accion[f"{accion}:{coleccion}"] = (
            por_accion.get(f"{accion}:{coleccion}", 0) + 1
        )
        dia = str(traza.get("t") or "")[:10]
        por_dia[dia] = por_dia.get(dia, 0) + 1
    borrados = [traza for traza in trazas if (traza.get("accion") or traza.get("metodo")) == "DELETE"]
    rafagas = [
        f"{dia}: {cantidad} operaciones"
        for dia, cantidad in por_dia.items()
        if cantidad >= 40
    ]
    resumen = [f"{len(trazas)} trazas recientes · {len(borrados)} borrados"]
    if rafagas:
        resumen.append("Días con actividad anómala (≥40 ops): " + " · ".join(rafagas))
    return {
        "resumen": resumen,
        "datos": {
            "porAccion": por_accion,
            "porDia": por_dia,
            "borradosRecientes": [
                {
                    "t": traza.get("t"),
                    "col": traza.get("col") or traza.get("coleccion"),
                    "id": traza.get("id"),
                }
                for traza in borrados[:30]
            ],
        },
    }


def hechos_uso_ia(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    uso = _mapa(datos, "usoIA")
    vistas = uso.get("vistas") if isinstance(uso.get("vistas"), Mapping) else {}
    funciones = uso.get("funciones") if isinstance(uso.get("funciones"), Mapping) else {}
    total = sum(
        num(cubo.get("eventos")) for cubo in funciones.values() if isinstance(cubo, Mapping)
    )
    if vistas:
        detalle = " · ".join(f"{vista}: {cantidad}" for vista, cantidad in vistas.items())
    else:
        detalle = "sin eventos"
    return {
        "resumen": [f"Uso de IA de este asiento — {detalle}"],
        "datos": {"usoPorFuncion": dict(vistas), "funciones": funciones, "total": total},
    }


def hechos_diario(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    entradas = _lista(datos, "diarioobra")
    inicio_semana = opciones.hoy - timedelta(days=opciones.hoy.weekday())
    semana = [
        entrada
        for entrada in entradas
        if str(entrada.get("fecha") or "")[:10] >= inicio_semana.isoformat()
    ]
    return {
        "resumen": [
            f"{len(entradas)} entradas totales · {len(semana)} esta semana · "
            f"{sum(1 for e in semana if e.get('tipo') == 'incidencia')} incidencias"
        ],
        "datos": {
            "entradas": [
                {
                    "fecha": str(entrada.get("fecha") or "")[:10],
                    "tipo": entrada.get("tipo"),
                    "texto": recorta(entrada.get("texto"), 500),
                    "expediente": ref_expediente(
                        _lista(datos, "expedientes"), entrada.get("expediente_id")
                    ),
                }
                for entrada in entradas[-30:]
            ]
        },
    }


def hechos_horas(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    horas = _lista(datos, "horas")
    directas = [hora for hora in horas if hora.get("tipo") == "directa"]
    estructurales = [hora for hora in horas if hora.get("tipo") == "estructural"]
    total_minutos = sum(num(hora.get("minutos")) for hora in horas)
    por_expediente: dict[str, float] = {}
    for hora in directas:
        clave = str(hora.get("expediente_id") or "_sin")
        por_expediente[clave] = por_expediente.get(clave, 0) + num(hora.get("minutos"))
    return {
        "resumen": [
            f"{len(horas)} registros · {redondeo_js(total_minutos / 60)}h total · "
            f"{redondeo_js(sum(num(h.get('minutos')) for h in directas) / 60)}h directas · "
            f"{redondeo_js(sum(num(h.get('minutos')) for h in estructurales) / 60)}h estructurales"
        ],
        "datos": {
            "horas": [
                {
                    "t": str(hora.get("t") or ""),
                    "tipo": hora.get("tipo"),
                    "minutos": num(hora.get("minutos")),
                    "fase": hora.get("fase"),
                    "nota": recorta(hora.get("nota"), 300),
                    "expediente": ref_expediente(
                        _lista(datos, "expedientes"), hora.get("expediente_id")
                    ),
                }
                for hora in horas[-20:]
            ],
            "porExpediente": por_expediente,
            "previstasVsConsumidas": datos.get("previstasVsConsumidas"),
        },
    }


def hechos_panel_precio(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    politica = _mapa(datos, "politicaPrecio")
    panel = _mapa(datos, "panelPrecio")
    resumen = [
        (
            f"Suelo: {politica.get('sueloHora')} €/h · "
            f"Mínimo: {politica.get('minimoHora')} €/h"
            if politica.get("sueloHora")
            else "Sin política de precio guardada"
        ),
        (
            f"Hora cobrada: {panel.get('horaCobrada')} €/h "
            f"({panel.get('semaforo') or '?'})"
            if panel.get("horaCobrada")
            else "Sin horas imputadas"
        ),
        f"DSO: {panel.get('dso')} días" if panel.get("dso") is not None else "DSO: sin datos",
    ]
    alerta = panel.get("alertaConcentracion")
    if isinstance(alerta, list) and alerta:
        resumen.append(
            "⚠ Concentración >25%: "
            + ", ".join(str(cliente.get("cliente")) for cliente in alerta)
        )
    return {
        "resumen": resumen,
        "datos": {"politicaPrecio": politica, "panelPrecio": panel},
    }


def hechos_normativa(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    return {
        "resumen": [
            "No pude verificar: el módulo normativo (Terral/UrbaLex) no está "
            "portado en este paquete (EX-19)."
        ],
        "datos": {},
    }


def hechos_organizacion(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    """Hechos reales de la organización (EX-20).

    ``ejecutar.cargar_datos`` inyecta en ``datos["organizacion"]`` el resumen
    con RLS: departamentos, estado del último ciclo, boletín, bandeja pendiente
    y aprendizajes. Nunca se llama al proveedor para inventar este estado.
    """
    organizacion = datos.get("organizacion")
    if not isinstance(organizacion, Mapping):
        return {
            "resumen": [
                "La organización todavía no tiene estado: ejecuta un ciclo o "
                "consulta la pestaña Organización."
            ],
            "datos": {},
        }
    departamentos = [
        departamento
        for departamento in organizacion.get("departamentos") or []
        if isinstance(departamento, Mapping)
    ]
    estado = organizacion.get("estado") if isinstance(organizacion.get("estado"), Mapping) else {}
    bandeja = [
        propuesta
        for propuesta in organizacion.get("bandeja") or []
        if isinstance(propuesta, Mapping) and propuesta.get("estado") == "pendiente"
    ]
    aprendizajes = [
        aprendizaje
        for aprendizaje in organizacion.get("aprendizajes") or []
        if isinstance(aprendizaje, Mapping)
    ]
    ultimo = estado.get("ultimoCiclo") if isinstance(estado.get("ultimoCiclo"), Mapping) else None
    en_curso = estado.get("enCurso") if isinstance(estado.get("enCurso"), Mapping) else None
    boletin = organizacion.get("boletin") if isinstance(organizacion.get("boletin"), Mapping) else None

    resumen = [
        f"{len(departamentos)} departamentos · {len(bandeja)} propuestas pendientes de aprobar"
    ]
    if ultimo is not None:
        resumen.append(
            "Último ciclo: "
            f"{ultimo.get('llamadas', 0)} llamadas · "
            f"{ultimo.get('propuestas', 0)} propuestas · "
            f"{ultimo.get('errores', 0)} errores"
        )
    else:
        resumen.append("Aún sin ciclos: ejecuta uno desde la pestaña Organización.")
    if en_curso is not None:
        resumen.append(f"Ciclo en curso desde {en_curso.get('inicio') or '—'}")
    if boletin and boletin.get("texto"):
        resumen.append("Hay boletín de dirección del último ciclo.")
    if aprendizajes:
        resumen.append(f"{len(aprendizajes)} aprendizajes de decisiones reales.")

    return {
        "resumen": resumen,
        "datos": {
            "departamentos": departamentos,
            "estado": dict(estado),
            "boletin": dict(boletin) if boletin else None,
            "bandeja": bandeja[:50],
            "aprendizajes": aprendizajes[:12],
        },
    }


def hechos_vacio(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    return {"resumen": [], "datos": {}}


def hechos_vigilancia(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    if not opciones.interno:
        return {"resumen": ["Solo disponible para el estudio titular."], "datos": {}}
    diagnosticos = _lista(datos, "diagnosticos")
    casi_completos = sum(
        1 for diagnostico in diagnosticos if num(diagnostico.get("secciones")) >= 6
    )
    return {
        "resumen": [
            f"{len(diagnosticos)} diagnósticos de empresa · {casi_completos} casi "
            "completos (≥6 secciones)"
        ],
        "datos": {"diagnosticos": diagnosticos},
    }


def hechos_panel(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    tareas = hechos_tareas(datos, opciones)
    certificaciones = hechos_certificaciones(datos, opciones)
    licencias = hechos_licencias(datos, opciones)
    encargos = hechos_encargos(datos, opciones)
    expedientes = hechos_expedientes(datos, Opciones(hoy=opciones.hoy, interno=opciones.interno))
    estudio = hechos_estudio(datos, opciones) if opciones.interno else None
    resumen = [
        *tareas["resumen"],
        *certificaciones["resumen"][:1],
        *licencias["resumen"],
        *encargos["resumen"][:1],
        *expedientes["resumen"],
    ]
    if estudio is not None:
        resumen.append(estudio["resumen"][1])
    return {
        "resumen": resumen,
        "datos": {
            "tareasVencidas": tareas["datos"]["vencidas"][:15],
            "tareas7d": tareas["datos"]["proximas7dias"][:15],
            "cobrosPendientes": certificaciones["datos"]["pendientes"][:10],
            "tramitesAtascados": licencias["datos"]["atascadas"],
            "encargosTop": encargos["datos"]["enJuego"][:5],
            "enObraSinActa30d": expedientes["datos"].get("enObraSinActa30d", []),
            "polizaRc": estudio["datos"].get("polizaRc") if estudio else None,
        },
    }
