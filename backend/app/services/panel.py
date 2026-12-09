"""Panel de la oficina (EX-08): hechos deterministas y carga con RLS.

La vista Panel del legacy y ``hechosPanel``/``hechos*`` de ``ia-skills.js`` son
la especificación. Aquí se re-derivan en Python puro:

* el panel **solo lee** las tablas de EX-04…EX-07; no crea tareas, no aplica
  propuestas y no escribe snapshots;
* el asiento nunca se recibe por parámetro: lo fija ``get_tenant_context`` y
  RLS filtra las filas de la sesión;
* todas las cifras (conteos, sumas, tramos, porcentajes y agrupaciones) salen
  de aquí; el navegador solo formatea;
* ``hoy`` es inyectable en las funciones puras (la ruta pasa ``datetime.now(UTC)``)
  para que los fixtures no dependan del día en que se ejecuten.

Decisiones fijadas con los tests:

* **Ponderado**: se redondea por ítem con la semántica de ``Math.round``
  (``floor(x + 0,5)``) y después se suma, como ``hechosEncargos``. La tarjeta
  de la vista sumaba en crudo y formateaba; se elige una sola cifra para que el
  panel y los hechos de EX-17 coincidan.
* **Tareas abiertas**: ``estado`` canónico (``hecha`` incluido) y el booleano
  histórico ``hecha``; una tarea abierta vence ``< hoy``, está en la semana si
  ``hoy <= vence <= hoy + 7`` y no tiene fecha si ``vence`` es nulo o inválido.
* **Cobros**: solo ``emitida``; los tramos y el ``>60`` de licencias se
  reutilizan de ``app.services.hechos_oficina`` sin duplicar sus fórmulas. El
  DSO es un hecho de EX-05 y no se recalcula aquí.
* **En obra sin acta**: se compara ``actas.fecha`` (no ``creado_en``); sin acta
  también entra y 30 días exactos no es incidencia.
* **Certificaciones por mes**: solo meses con datos, ascendentes y como máximo
  los 12 últimos; una fecha inválida no inventa un mes.
* **Indicadores**: ``parteDelDia``, ``riesgos`` y ``planSemanal`` exponen listas
  y conteos deterministas. No hay texto redactado, propuestas ni tareas nuevas:
  eso pertenece a las skills de EX-17.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.oficina import Cliente, Encargo, Expediente
from app.models.oficina_ex05 import Acta, Certificacion, Licencia
from app.models.oficina_ex06 import Tarea
from app.services.hechos_oficina import (
    TRAMOS,
    como_dict,
    hechos_certificaciones,
    tramites_atascados,
)

DIAS_SEMANA = 7
DIAS_ACTA = 30
TOPE_LISTA_PANEL = 6
TOPE_TAREAS = 15
TOPE_COBROS = 10
TOPE_ENCARGOS = 5
MESES_GRAFICO = 12
CENTIMO = Decimal("0.01")

ESTADOS_ENCARGO_VIVO = ("lead", "propuesta presentada")
ESTADO_ABIERTA = "pendiente"


# ---------------------------------------------------------------------------
# Helpers de fecha, importe y texto
# ---------------------------------------------------------------------------


def _fecha(valor: Any) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def _dias(valor: Any, hoy: date) -> int | None:
    fecha = _fecha(valor)
    return None if fecha is None else (hoy - fecha).days


def _importe(valor: Any) -> Decimal:
    if valor is None or valor == "":
        return Decimal("0")
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def _euros(valor: Any) -> float:
    """Normaliza a céntimos (mitad hacia arriba) para el JSON."""
    return float(_importe(valor).quantize(CENTIMO, rounding=ROUND_HALF_UP))


def _entero_js(valor: Decimal) -> int:
    """``Math.round`` de JavaScript: ``floor(x + 0,5)``."""
    return int((valor + Decimal("0.5")).to_integral_value(rounding=ROUND_FLOOR))


def _identificador(valor: Any) -> str | None:
    return None if valor is None else str(valor)


def _etiquetas(expedientes: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    etiquetas: dict[str, str] = {}
    for expediente in expedientes:
        identificador = _identificador(expediente.get("id"))
        if identificador is None:
            continue
        ref = expediente.get("ref") or "—"
        titulo = expediente.get("titulo") or ""
        etiquetas[identificador] = f"{ref} · {titulo}".strip()
    return etiquetas


def _con_expediente(fila: dict[str, Any], etiquetas: Mapping[str, str]) -> dict[str, Any]:
    fila["expediente"] = etiquetas.get(fila.get("expedienteId") or "")
    return fila


def _clave_vence(fila: Mapping[str, Any]) -> tuple[bool, str, str]:
    return (fila["vence"] is None, fila["vence"] or "", fila["id"] or "")


# ---------------------------------------------------------------------------
# Tareas
# ---------------------------------------------------------------------------


def _abierta(tarea: Mapping[str, Any]) -> bool:
    """Abierta si el estado canónico no es ``hecha`` y el booleano tampoco."""
    estado = tarea.get("estado")
    if estado is None:
        estado = "hecha" if tarea.get("hecha") else ESTADO_ABIERTA
    return estado != "hecha" and tarea.get("hecha") is not True


def _fila_tarea(
    tarea: Mapping[str, Any], hoy: date, etiquetas: Mapping[str, str]
) -> dict[str, Any]:
    fecha = _fecha(tarea.get("vence"))
    estado = tarea.get("estado")
    if not estado:
        estado = "hecha" if tarea.get("hecha") else ESTADO_ABIERTA
    fila = {
        "id": _identificador(tarea.get("id")),
        "titulo": "" if tarea.get("titulo") is None else str(tarea.get("titulo")),
        "vence": fecha.isoformat() if fecha else None,
        "estado": str(estado),
        "expedienteId": _identificador(tarea.get("expediente_id")),
        "vencida": bool(fecha is not None and fecha < hoy),
        "retrasoDias": None if fecha is None else (hoy - fecha).days,
    }
    etiqueta = etiquetas.get(fila["expedienteId"] or "")
    fila["expediente"] = etiqueta
    return fila


def hechos_tareas(
    tareas: Sequence[Mapping[str, Any]],
    hoy: date | None = None,
    etiquetas: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Tareas abiertas, vencidas, próximas 7 días y sin fecha."""
    hoy = hoy or datetime.now(UTC).date()
    etiquetas = etiquetas or {}

    filas = [_fila_tarea(tarea, hoy, etiquetas) for tarea in tareas if _abierta(tarea)]
    filas.sort(key=_clave_vence)

    vencidas = [fila for fila in filas if fila["vencida"]]
    proximas = [
        fila
        for fila in filas
        if fila["vence"] is not None
        and hoy <= date.fromisoformat(fila["vence"]) <= hoy + timedelta(days=DIAS_SEMANA)
    ]
    sin_fecha = [fila for fila in filas if fila["vence"] is None]
    en_curso = [fila for fila in filas if fila["estado"] == "en_curso"]

    return {
        "abiertas": filas,
        "vencidas": vencidas,
        "proximas7dias": proximas,
        "sinFecha": sin_fecha,
        "enCurso": en_curso,
        "lista": filas[:TOPE_LISTA_PANEL],
    }


# ---------------------------------------------------------------------------
# Certificaciones por mes
# ---------------------------------------------------------------------------


def certificaciones_por_mes(
    certificaciones: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Últimos 12 meses con datos, ascendentes, cobradas y emitidas separadas."""
    acumulado: dict[str, dict[str, Decimal]] = {}
    for certificacion in certificaciones:
        fecha = _fecha(certificacion.get("fecha"))
        if fecha is None:
            continue
        mes = f"{fecha.year:04d}-{fecha.month:02d}"
        cubo = acumulado.setdefault(mes, {"cobradas": Decimal("0"), "emitidas": Decimal("0")})
        estado = certificacion.get("estado")
        if estado == "cobrada":
            cubo["cobradas"] += _importe(certificacion.get("importe"))
        elif estado == "emitida":
            cubo["emitidas"] += _importe(certificacion.get("importe"))

    return [
        {
            "mes": mes,
            "cobradas": _euros(acumulado[mes]["cobradas"]),
            "emitidas": _euros(acumulado[mes]["emitidas"]),
        }
        for mes in sorted(acumulado)[-MESES_GRAFICO:]
    ]


# ---------------------------------------------------------------------------
# Encargos
# ---------------------------------------------------------------------------


def _fila_encargo(encargo: Mapping[str, Any], hoy: date) -> dict[str, Any]:
    importe = _importe(encargo.get("importe"))
    probabilidad = _importe(encargo.get("probabilidad"))
    return {
        "id": _identificador(encargo.get("id")),
        "titulo": "" if encargo.get("titulo") is None else str(encargo.get("titulo")),
        "cliente": encargo.get("cliente"),
        "tipo": encargo.get("tipo"),
        "estado": encargo.get("estado"),
        "importe": _euros(importe),
        "probabilidad": int(probabilidad),
        "ponderado": _entero_js(importe * probabilidad / Decimal(100)),
        "fecha": _fecha(encargo.get("fecha")).isoformat() if _fecha(encargo.get("fecha")) else None,
        "diasDesdeFecha": _dias(encargo.get("fecha"), hoy),
    }


def hechos_encargos(
    encargos: Sequence[Mapping[str, Any]],
    hoy: date | None = None,
) -> dict[str, Any]:
    """Encargos vivos, ponderado por ítem y tasa de éxito histórica."""
    hoy = hoy or datetime.now(UTC).date()
    vivos = [
        _fila_encargo(encargo, hoy)
        for encargo in encargos
        if encargo.get("estado") in ESTADOS_ENCARGO_VIVO
    ]
    vivos.sort(key=lambda fila: (-fila["ponderado"], fila["id"] or ""))

    ganados = sum(1 for encargo in encargos if encargo.get("estado") == "ganado")
    perdidos = sum(1 for encargo in encargos if encargo.get("estado") == "perdido")
    decididos = ganados + perdidos
    tasa = _entero_js(Decimal(ganados) * Decimal(100) / Decimal(decididos)) if decididos else None
    frios = [
        fila
        for fila in vivos
        if fila["estado"] == "propuesta presentada" and (fila["diasDesdeFecha"] or 0) > 30
    ]
    frios.sort(key=lambda fila: (-(fila["diasDesdeFecha"] or 0), fila["id"] or ""))

    return {
        "enJuego": vivos,
        "total": len(vivos),
        "ponderado": sum(fila["ponderado"] for fila in vivos),
        "ganados": ganados,
        "perdidos": perdidos,
        "tasaExito": tasa,
        "propuestasSinRespuesta30d": frios,
        "top": vivos[:TOPE_ENCARGOS],
    }


# ---------------------------------------------------------------------------
# Expedientes en obra sin acta
# ---------------------------------------------------------------------------


def hechos_expedientes(
    expedientes: Sequence[Mapping[str, Any]],
    actas: Sequence[Mapping[str, Any]],
    hoy: date | None = None,
) -> dict[str, Any]:
    """Expedientes en obra sin acta en los últimos 30 días.

    Se compara la ``fecha`` del acta, nunca ``creado_en``. Sin acta también es
    un hecho; 30 días exactos no lo es.
    """
    hoy = hoy or datetime.now(UTC).date()
    ultimas: dict[str, date] = {}
    for acta in actas:
        fecha = _fecha(acta.get("fecha"))
        identificador = _identificador(acta.get("expediente_id"))
        if fecha is None or identificador is None:
            continue
        if identificador not in ultimas or fecha > ultimas[identificador]:
            ultimas[identificador] = fecha

    filas: list[dict[str, Any]] = []
    for expediente in expedientes:
        if expediente.get("estado") != "en obra":
            continue
        identificador = _identificador(expediente.get("id"))
        if identificador is None:
            continue
        ultima = ultimas.get(identificador)
        dias = None if ultima is None else (hoy - ultima).days
        if dias is not None and dias <= DIAS_ACTA:
            continue
        filas.append(
            {
                "id": identificador,
                "ref": expediente.get("ref"),
                "titulo": expediente.get("titulo"),
                "estado": expediente.get("estado"),
                "diasDesdeUltimaActa": dias,
            }
        )

    filas.sort(
        key=lambda fila: (
            fila["diasDesdeUltimaActa"] is not None,
            -(fila["diasDesdeUltimaActa"] or 0),
            fila["id"] or "",
        )
    )
    return {"enObraSinActa30d": filas}


# ---------------------------------------------------------------------------
# Indicadores deterministas para las skills de EX-17
# ---------------------------------------------------------------------------


def _indicadores(panel: Mapping[str, Any], tareas: Mapping[str, Any], hoy: date) -> dict[str, Any]:
    cobros = panel["cobros"]
    encargos = panel["encargos"]
    en_obra = panel["enObraSinActa30d"]
    tareas_hoy = [fila for fila in tareas["abiertas"] if fila["vence"] == hoy.isoformat()]

    parte = {
        "hoy": hoy.isoformat(),
        "conteos": {
            "tareasVencidas": len(tareas["vencidas"]),
            "tareasHoy": len(tareas_hoy),
            "tareas7d": len(tareas["proximas7dias"]),
            "cobrosPendientes": cobros["emitidas"],
            "importePendiente": cobros["totalPendiente"],
            "tramitesAtascados": len(panel["tramitesAtascados"]),
            "encargosEnJuego": encargos["enJuego"],
            "ponderadoEnJuego": encargos["ponderado"],
        },
        "tareasHoy": tareas_hoy,
        "tareasVencidas": panel["tareasVencidas"],
        "cobrosPendientes": panel["cobrosPendientes"],
        "tramitesAtascados": panel["tramitesAtascados"],
        "encargosTop": panel["encargosTop"],
    }

    riesgos = {
        "conteos": {
            "tareasVencidas": len(tareas["vencidas"]),
            "tareas7d": len(tareas["proximas7dias"]),
            "cobrosMayor90": cobros["antiguedad"][">90"],
            "tramitesAtascados": len(panel["tramitesAtascados"]),
            "expedientesEnObraSinActa30d": len(en_obra),
            "propuestasSinRespuesta30d": len(encargos["propuestasSinRespuesta30d"]),
            "cargaAbierta": len(tareas["abiertas"]),
        },
        "tareasVencidas": panel["tareasVencidas"],
        "tareas7d": panel["tareas7d"],
        "cobrosPorTramo": cobros["antiguedad"],
        "tramitesAtascados": panel["tramitesAtascados"],
        "expedientesEnObraSinActa30d": en_obra,
        "propuestasSinRespuesta30d": encargos["propuestasSinRespuesta30d"],
    }

    semana = {
        "hoy": hoy.isoformat(),
        "desde": hoy.isoformat(),
        "hasta": (hoy + timedelta(days=DIAS_SEMANA)).isoformat(),
        "conteos": {
            "tareasVencidas": len(tareas["vencidas"]),
            "tareas7d": len(tareas["proximas7dias"]),
            "cobrosPendientes": cobros["emitidas"],
            "tramitesAtascados": len(panel["tramitesAtascados"]),
            "expedientesEnObraSinActa30d": len(en_obra),
        },
        "tareasVencidas": panel["tareasVencidas"],
        "tareas7d": panel["tareas7d"],
        "cobrosPendientes": panel["cobrosPendientes"],
        "tramitesAtascados": panel["tramitesAtascados"],
        "expedientesEnObraSinActa30d": en_obra,
    }

    return {"parteDelDia": parte, "riesgos": riesgos, "planSemanal": semana}


# ---------------------------------------------------------------------------
# Composición del panel
# ---------------------------------------------------------------------------


def hechos_panel(
    datos: Mapping[str, Sequence[Mapping[str, Any]]],
    hoy: date | None = None,
) -> dict[str, Any]:
    """Compone todos los hechos del panel a partir de las filas del asiento."""
    hoy = hoy or datetime.now(UTC).date()

    expedientes = list(datos.get("expedientes", []))
    clientes = list(datos.get("clientes", []))
    encargos_datos = list(datos.get("encargos", []))
    certificaciones = list(datos.get("certificaciones", []))
    tareas_datos = list(datos.get("tareas", []))
    licencias = list(datos.get("licencias", []))
    actas = list(datos.get("actas", []))
    etiquetas = _etiquetas(expedientes)

    tareas = hechos_tareas(tareas_datos, hoy, etiquetas)
    encargos = hechos_encargos(encargos_datos, hoy)
    certificaciones_hechos = hechos_certificaciones(certificaciones, hoy)
    pendientes = [_con_expediente(fila, etiquetas) for fila in certificaciones_hechos["pendientes"]]
    # ``hechos_oficina`` ordena por antigüedad con un sort estable; el panel
    # fija el desempate por id para que el orden no dependa del orden de carga.
    pendientes.sort(key=lambda fila: (-(fila["diasEmitida"] or 0), fila["id"] or ""))
    atascados = [_con_expediente(fila, etiquetas) for fila in tramites_atascados(licencias, hoy)]
    atascados.sort(key=lambda fila: (-(fila["diasDesdeSolicitud"] or 0), fila["id"] or ""))
    en_obra = hechos_expedientes(expedientes, actas, hoy)["enObraSinActa30d"]
    antiguedad = {tramo: _euros(certificaciones_hechos["antiguedad"][tramo]) for tramo in TRAMOS}
    total_pendiente = _euros(
        sum(
            (
                _importe(certificacion.get("importe"))
                for certificacion in certificaciones
                if certificacion.get("estado") == "emitida"
            ),
            Decimal("0"),
        )
    )

    panel: dict[str, Any] = {
        "hoy": hoy.isoformat(),
        "tarjetas": {
            "expedientes": len(expedientes),
            "enObra": sum(1 for expediente in expedientes if expediente.get("estado") == "en obra"),
            "clientes": len(clientes),
            "encargosEnJuego": encargos["total"],
            "ponderado": encargos["ponderado"],
        },
        "tareas": {
            "abiertas": len(tareas["abiertas"]),
            "vencidas": len(tareas["vencidas"]),
            "proximas7dias": len(tareas["proximas7dias"]),
            "sinFecha": len(tareas["sinFecha"]),
            "enCurso": len(tareas["enCurso"]),
            "lista": tareas["lista"],
        },
        "cobros": {
            "emitidas": len(pendientes),
            "totalPendiente": total_pendiente,
            "antiguedad": antiguedad,
        },
        "certificacionesPorMes": certificaciones_por_mes(certificaciones),
        "encargos": {
            "enJuego": encargos["total"],
            "ganados": encargos["ganados"],
            "perdidos": encargos["perdidos"],
            "tasaExito": encargos["tasaExito"],
            "ponderado": encargos["ponderado"],
            "propuestasSinRespuesta30d": encargos["propuestasSinRespuesta30d"],
        },
        "tareasVencidas": tareas["vencidas"][:TOPE_TAREAS],
        "tareas7d": tareas["proximas7dias"][:TOPE_TAREAS],
        "cobrosPendientes": pendientes[:TOPE_COBROS],
        "tramitesAtascados": atascados,
        "encargosTop": encargos["top"],
        "enObraSinActa30d": en_obra,
    }
    panel["indicadores"] = _indicadores(panel, tareas, hoy)
    return panel


# ---------------------------------------------------------------------------
# Carga con la sesión RLS
# ---------------------------------------------------------------------------


def _filas(db: Session, modelo, orden: tuple[Any, ...]) -> list[dict[str, Any]]:
    return [como_dict(fila) for fila in db.scalars(select(modelo).order_by(*orden))]


def cargar_panel(db: Session, ahora: datetime | None = None) -> dict[str, Any]:
    """Lee el asiento de la sesión (RLS) y compone el panel.

    Las consultas no reciben ``asiento_id``: lo pone ``get_tenant_context`` en
    la sesión y las políticas RLS limitan las filas. La respuesta no incluye
    ese campo.
    """
    ahora = ahora or datetime.now(UTC)
    if ahora.tzinfo is None:
        ahora = ahora.replace(tzinfo=UTC)
    ahora = ahora.astimezone(UTC)

    datos = {
        "clientes": _filas(db, Cliente, (Cliente.creado_en, Cliente.id)),
        "expedientes": _filas(db, Expediente, (Expediente.creado_en, Expediente.id)),
        "encargos": _filas(db, Encargo, (Encargo.creado_en, Encargo.id)),
        "certificaciones": _filas(
            db,
            Certificacion,
            (Certificacion.fecha, Certificacion.creado_en, Certificacion.id),
        ),
        "tareas": _filas(db, Tarea, (Tarea.creado_en, Tarea.id)),
        "licencias": _filas(db, Licencia, (Licencia.creado_en, Licencia.id)),
        "actas": _filas(db, Acta, (Acta.fecha, Acta.id)),
    }

    panel = hechos_panel(datos, ahora.date())
    panel["ok"] = True
    panel["generadoEn"] = ahora
    return panel
