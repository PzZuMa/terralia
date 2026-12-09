"""Motor económico del estudio (EX-13), en Python puro y persistencia.

El motor se re-deriva del contrato anterior, no se copia: ``economia-calculo``
(equipo y política), ``oficina-economia`` (ventas, presupuesto, tesorería,
honorarios, cronograma y productividad), ``server.js`` (semilla del plan,
honorarios y panel de precio) y ``hechos_oficina`` (DSO ya calculado, que se
reutiliza sin duplicar la fórmula).

Decisiones de redondeo, fijadas en ``test_economia.py``:

* ``N2``: un valor no numérico cuenta 0 (también ``None`` y booleanos).
* ``Math.round``: ``floor(x + 0,5)`` (mitad hacia arriba), como el panel.
* ``toFixed(n)``: cuantización decimal con ``ROUND_HALF_UP``; nunca se usa el
  redondeo bancario de Python.
* El dinero se calcula con ``Decimal`` y se expone como ``float`` en JSON; los
  importes de las propuestas se guardan en ``NUMERIC``.

Persistencia: documento, propuestas, política y foto del panel. El GET del
plan devuelve la semilla sin escribir; el primer PUT persiste. La foto del
panel se reemplaza en cada cálculo (una fila por asiento), no es histórico.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.economia_ex13 import (
    ESTADOS_PROPUESTA,
    Economia,
    PanelPrecio,
    PoliticaPrecio,
    PropuestaHonorarios,
)
from app.models.oficina_ex06 import Apunte
from app.models.oficina_ex07 import Hora
from app.models.user import User
from app.services.auditoria_usuario import marcar_actualizacion, marcar_creacion
from app.services.hechos_oficina import dso_certificaciones

CENTIMO = Decimal("0.01")
DECIMA = Decimal("0.1")
UNIDAD = Decimal("1")
MAX_DOCUMENTO_BYTES = 3 * 1024 * 1024
MESES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")
AVISO_SIN_EQUIPO = (
    "Sin equipo o sin horas productivas: configura Economía → Equipo."
)
AVISO_SIN_HORAS = "Sin horas planificadas todavía."
AVISO_BB_BAJO = "Beneficio bruto < 10%: por debajo se entra en pérdidas."
ESTADOS_LICITACION = {"lead", "propuesta presentada"}
FASES_TESORERIA_GASTOS = (
    "Alquiler",
    "Suministros",
    "Gestoría",
    "Cuotas colegiales",
    "Informática",
    "Material de oficina",
    "Publicidad y web",
    "Seguros",
    "Sueldos de socios",
    "Colaboradores externos",
    "Impuestos y amortización",
    "Varios",
)
FASES_TESORERIA_INGRESOS = (
    "Cliente principal",
    "Cliente 2",
    "Cliente 3",
    "Otros ingresos",
)


# ---------------------------------------------------------------------------
# Helpers numéricos del contrato
# ---------------------------------------------------------------------------


def n2(valor: Any) -> Decimal:
    """``N2`` del contrato: no numérico → 0."""
    if valor is None or isinstance(valor, bool):
        return Decimal("0")
    try:
        numero = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError):
        return Decimal("0")
    return numero if numero.is_finite() else Decimal("0")


def _to_fixed(valor: Decimal, quantum: Decimal) -> float:
    return float(valor.quantize(quantum, rounding=ROUND_HALF_UP))


def to_fixed2(valor: Decimal) -> float:
    return _to_fixed(valor, CENTIMO)


def to_fixed1(valor: Decimal) -> float:
    return _to_fixed(valor, DECIMA)


def to_fixed0(valor: Decimal) -> int:
    return int(valor.quantize(UNIDAD, rounding=ROUND_HALF_UP))


def redondeo_js(valor: Decimal) -> int:
    """``Math.round`` de JavaScript: ``floor(x + 0,5)``."""
    return int((valor + Decimal("0.5")).to_integral_value(rounding=ROUND_FLOOR))


def _num(valor: Any) -> float:
    return float(n2(valor))


def _mapa(valor: Any) -> Mapping[str, Any]:
    return valor if isinstance(valor, Mapping) else {}


def _lista(valor: Any) -> list[Any]:
    return list(valor) if isinstance(valor, (list, tuple)) else []


def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor)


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


# ---------------------------------------------------------------------------
# Equipo y política
# ---------------------------------------------------------------------------


def calcular_equipo(doc: Mapping[str, Any] | None) -> dict[str, Any]:
    documento = _mapa(doc)
    reglas = _mapa(documento.get("reglas"))
    ss_pct = n2(reglas.get("ssPct"))
    fraccion_raw = reglas.get("fraccionDGSocios")
    fraccion = n2(fraccion_raw) if fraccion_raw is not None else Decimal(1) / Decimal(3)

    filas: list[dict[str, Any]] = []
    for persona in _lista(documento.get("equipo")):
        if not isinstance(persona, Mapping):
            continue
        categoria = persona.get("categoria")
        bruto = n2(persona.get("brutoAnual"))
        bonificacion = n2(persona.get("bonificacion"))
        horas = n2(persona.get("horasAnio"))
        ss = Decimal("0") if categoria == "socio" else bruto * ss_pct
        coste = bruto + ss + bonificacion
        filas.append(
            {
                **dict(persona),
                "brutoAnual": float(bruto),
                "bonificacion": float(bonificacion),
                "horasAnio": float(horas),
                "ss": float(ss),
                "coste": float(coste),
                "horas": float(horas),
                "costeHora": to_fixed2(coste / horas) if horas else 0.0,
            }
        )

    socios = [fila for fila in filas if fila.get("categoria") == "socio"]
    colab = [fila for fila in filas if fila.get("categoria") == "colaborador"]
    admin = [fila for fila in filas if fila.get("categoria") == "admin"]

    coste_socios = sum((n2(fila["coste"]) for fila in socios), Decimal("0"))
    coste_colab = sum((n2(fila["coste"]) for fila in colab), Decimal("0"))
    coste_admin = sum((n2(fila["coste"]) for fila in admin), Decimal("0"))
    horas_socios = sum((n2(fila["horas"]) for fila in socios), Decimal("0"))
    horas_colab = sum((n2(fila["horas"]) for fila in colab), Decimal("0"))
    costes_directos = to_fixed2(
        coste_socios * (Decimal("1") - fraccion) + coste_colab
    )
    horas_directas = to_fixed0(
        horas_socios * (Decimal("1") - fraccion) + horas_colab
    )

    return {
        "filas": filas,
        "socios": socios,
        "colab": colab,
        "admin": admin,
        "costeSocios": float(coste_socios),
        "costeColab": float(coste_colab),
        "costeAdmin": float(coste_admin),
        "horasSocios": float(horas_socios),
        "horasColab": float(horas_colab),
        "costesDirectos": costes_directos,
        "horasDirectas": horas_directas,
        "costeHoraDirecto": (
            to_fixed2(Decimal(str(costes_directos)) / Decimal(horas_directas))
            if horas_directas
            else None
        ),
        "ssPct": float(ss_pct),
        "fraccionDGSocios": float(fraccion),
    }


def politica_desde(
    doc: Mapping[str, Any] | None, ce: Any, bb: Any
) -> dict[str, Any]:
    equipo = calcular_equipo(doc)
    coste_hora = equipo["costeHoraDirecto"]
    ce_d = n2(ce)
    bb_d = n2(bb)

    suelo = None
    minimo = None
    if coste_hora is not None:
        divisor_suelo = Decimal("1") - ce_d / Decimal("100")
        divisor_minimo = Decimal("1") - (ce_d + bb_d) / Decimal("100")
        if divisor_suelo > 0:
            suelo = to_fixed2(Decimal(str(coste_hora)) / divisor_suelo)
        if divisor_minimo > 0:
            minimo = to_fixed2(Decimal(str(coste_hora)) / divisor_minimo)

    resultado = {
        **equipo,
        "costeHora": coste_hora,
        "sueloHora": suelo,
        "minimoHora": minimo,
    }
    if coste_hora is None:
        resultado["aviso"] = AVISO_SIN_EQUIPO
    return resultado


# ---------------------------------------------------------------------------
# Ventas, presupuesto y tesorería
# ---------------------------------------------------------------------------


def calcular_ventas(doc: Mapping[str, Any] | None) -> dict[str, Any]:
    documento = _mapa(doc)
    filas: list[dict[str, Any]] = []
    for venta in _lista(documento.get("ventas")):
        if not isinstance(venta, Mapping):
            continue
        ponderado = n2(venta.get("enGestion")) * n2(venta.get("pctExito")) / Decimal(
            "100"
        )
        total = n2(venta.get("contratado")) + ponderado
        gastos = sum(
            (
                n2(venta.get(clave))
                for clave in (
                    "colabEstructuras",
                    "colabInstalaciones",
                    "colabMediciones",
                    "colabOtros",
                )
            ),
            Decimal("0"),
        )
        filas.append(
            {
                **dict(venta),
                "ponderado": float(ponderado),
                "total": float(total),
                "gastos": float(gastos),
                "neto": float(total - gastos),
            }
        )

    def suma(clave: str) -> float:
        return float(sum((n2(fila[clave]) for fila in filas), Decimal("0")))

    return {
        "filas": filas,
        "contratado": suma("contratado"),
        "ponderado": suma("ponderado"),
        "total": suma("total"),
        "gastos": suma("gastos"),
        "neto": suma("neto"),
    }


def calcular_presupuesto(doc: Mapping[str, Any] | None) -> dict[str, Any]:
    documento = _mapa(doc)
    cuentas = [
        dict(cuenta)
        for cuenta in _lista(documento.get("presupuesto"))
        if isinstance(cuenta, Mapping)
    ]

    def suma(grupo: str) -> Decimal:
        return sum(
            (
                n2(cuenta.get("importe"))
                for cuenta in cuentas
                if cuenta.get("grupo") == grupo
            ),
            Decimal("0"),
        )

    a, b, d = suma("A"), suma("B"), suma("D")
    c = a - b
    e = c - d

    def pct(valor: Decimal) -> float:
        return to_fixed1(Decimal("100") * valor / a) if a else 0.0

    return {
        "cuentas": cuentas,
        "A": float(a),
        "B": float(b),
        "C": float(c),
        "D": float(d),
        "E": float(e),
        "pctB": pct(b),
        "pctD": pct(d),
        "pctC": pct(c),
        "pctE": pct(e),
    }


def calcular_tesoreria(doc: Mapping[str, Any] | None) -> dict[str, Any]:
    documento = _mapa(doc)
    tesoreria = _mapa(documento.get("tesoreria"))
    gastos = [fila for fila in _lista(tesoreria.get("gastos")) if isinstance(fila, Mapping)]
    ingresos = [
        fila for fila in _lista(tesoreria.get("ingresos")) if isinstance(fila, Mapping)
    ]

    def fila12(filas: Sequence[Mapping[str, Any]], indice: int) -> Decimal:
        total = Decimal("0")
        for fila in filas:
            meses = _lista(fila.get("meses"))
            if indice < len(meses):
                total += n2(meses[indice])
        return total

    meses: list[dict[str, Any]] = []
    acumulado = Decimal("0")
    for indice, nombre in enumerate(MESES):
        gas = fila12(gastos, indice)
        ing = fila12(ingresos, indice)
        beneficio = ing - gas
        acumulado += beneficio
        meses.append(
            {
                "i": indice,
                "mes": nombre,
                "gas": float(gas),
                "ing": float(ing),
                "beneficio": float(beneficio),
                "acumulado": float(acumulado),
            }
        )

    total_gastos = sum((n2(mes["gas"]) for mes in meses), Decimal("0"))
    total_ingresos = sum((n2(mes["ing"]) for mes in meses), Decimal("0"))
    return {
        "meses": meses,
        "totalGastos": float(total_gastos),
        "totalIngresos": float(total_ingresos),
        "minimo": float(min((n2(mes["acumulado"]) for mes in meses), default=Decimal("0"))),
        "rojos": sum(1 for mes in meses if n2(mes["acumulado"]) < 0),
    }


# ---------------------------------------------------------------------------
# Honorarios y cronograma
# ---------------------------------------------------------------------------


def calcular_honorarios(doc: Mapping[str, Any] | None) -> dict[str, Any]:
    documento = _mapa(doc)
    honorarios = _mapa(documento.get("honorarios"))
    porcentajes = honorarios.get("porcentajes")
    if not isinstance(porcentajes, Mapping):
        porcentajes = {"cd": 40, "ce": 30, "bb": 30}

    fases: list[dict[str, Any]] = []
    for fase in _lista(honorarios.get("fases")):
        if not isinstance(fase, Mapping):
            continue
        lineas: list[dict[str, Any]] = []
        for linea in _lista(fase.get("lineas")):
            if not isinstance(linea, Mapping):
                continue
            semanas = (
                n2(linea.get("semanas"))
                if linea.get("semanas") is not None
                else n2(fase.get("semanas"))
            )
            dias_semana = n2(linea.get("diasSemana"))
            horas_dia = n2(linea.get("horasDia"))
            coste_hora = n2(linea.get("costeHora"))
            horas = semanas * dias_semana * horas_dia
            lineas.append(
                {
                    "rol": _texto(linea.get("rol")),
                    "semanas": float(semanas),
                    "diasSemana": float(dias_semana),
                    "horasDia": float(horas_dia),
                    "costeHora": float(coste_hora),
                    "horas": float(horas),
                    "coste": to_fixed2(horas * coste_hora),
                }
            )
        fases.append(
            {
                "nombre": _texto(fase.get("nombre")) or "fase",
                "semanas": float(n2(fase.get("semanas"))),
                "lineas": lineas,
                "horas": float(
                    sum((n2(linea["horas"]) for linea in lineas), Decimal("0"))
                ),
                "coste": to_fixed2(
                    sum((n2(linea["coste"]) for linea in lineas), Decimal("0"))
                ),
            }
        )

    ce = n2(porcentajes.get("ce"))
    bb = n2(porcentajes.get("bb"))
    cd = to_fixed2(sum((n2(fase["coste"]) for fase in fases), Decimal("0")))
    horas_totales = sum((n2(fase["horas"]) for fase in fases), Decimal("0"))
    divisor = Decimal("1") - (ce + bb) / Decimal("100")
    h = to_fixed2(Decimal(str(cd)) / divisor) if divisor > Decimal("0.05") else 0.0
    ce_e = to_fixed2(Decimal(str(h)) * ce / Decimal("100"))
    bb_e = to_fixed2(Decimal(str(h)) * bb / Decimal("100"))
    coste_hora_medio = (
        to_fixed2(Decimal(str(cd)) / horas_totales) if horas_totales else 0.0
    )

    avisos: list[str] = []
    if bb < 10:
        avisos.append(AVISO_BB_BAJO)
    if not horas_totales:
        avisos.append(AVISO_SIN_HORAS)

    return {
        "fases": fases,
        "horasTotales": float(horas_totales),
        "cd": cd,
        "h": h,
        "ceE": ce_e,
        "bbE": bb_e,
        "costeHoraMedio": coste_hora_medio,
        "suelo": to_fixed2(Decimal(str(h)) - Decimal(str(ce_e))),
        "colchon": (
            to_fixed1(Decimal(str(bb_e)) / Decimal(str(coste_hora_medio)))
            if coste_hora_medio
            else 0.0
        ),
        "avisos": avisos,
    }


def gantt_fases(
    doc: Mapping[str, Any] | None,
    inicio_anio: Any = None,
) -> dict[str, Any]:
    documento = _mapa(doc)
    fases = _lista(_mapa(documento.get("honorarios")).get("fases"))

    anyo = documento.get("anyo")
    try:
        anyo_numero = int(anyo)
    except (TypeError, ValueError):
        anyo_numero = datetime.now(UTC).year

    inicio = _fecha(inicio_anio)
    if inicio is None:
        inicio = date(anyo_numero, 1, 1)

    if not fases:
        return {
            "inicio": inicio.isoformat(),
            "filas": [],
            "totalSemanas": 0,
            "meses": 0,
            "aviso": "Sin fases planificadas en Honorarios.",
        }

    filas_base: list[dict[str, Any]] = []
    for fase in fases:
        if not isinstance(fase, Mapping):
            continue
        semanas = max(0, redondeo_js(n2(fase.get("semanas"))))
        filas_base.append(
            {"nombre": _texto(fase.get("nombre")) or "fase", "semanas": semanas}
        )

    total_semanas = sum(fila["semanas"] for fila in filas_base)
    filas: list[dict[str, Any]] = []
    cursor = 0
    for fila in filas_base:
        semanas = fila["semanas"]
        inicio_fase = inicio + timedelta(days=cursor * 7)
        fin_fase = (
            inicio + timedelta(days=(cursor + semanas) * 7 - 1)
            if semanas
            else inicio_fase
        )
        filas.append(
            {
                "nombre": fila["nombre"],
                "semanas": semanas,
                "inicioSem": cursor,
                "semanaInicio": cursor + 1,
                "semanaFin": cursor + semanas,
                "inicio": inicio_fase.isoformat(),
                "fin": fin_fase.isoformat(),
                "pctInicio": (
                    to_fixed2(Decimal(cursor) * 100 / Decimal(total_semanas))
                    if total_semanas
                    else 0.0
                ),
                "pctAncho": (
                    to_fixed2(Decimal(semanas) * 100 / Decimal(total_semanas))
                    if total_semanas
                    else 0.0
                ),
            }
        )
        cursor += semanas

    return {
        "inicio": inicio.isoformat(),
        "filas": filas,
        "totalSemanas": total_semanas,
        "meses": math.ceil(cursor / 4.33) if cursor else 0,
        "aviso": None,
    }


# ---------------------------------------------------------------------------
# Productividad
# ---------------------------------------------------------------------------


def kpi_productividad(
    doc: Mapping[str, Any] | None,
    apuntes: Sequence[Mapping[str, Any]] | None = None,
    anyo: int | None = None,
) -> dict[str, Any]:
    documento = _mapa(doc)
    equipo = calcular_equipo(documento)
    presupuesto = calcular_presupuesto(documento)
    tesoreria = calcular_tesoreria(documento)

    if anyo is None:
        try:
            anyo = int(documento.get("anyo"))
        except (TypeError, ValueError):
            anyo = datetime.now(UTC).year

    reales = Decimal("0")
    gastos_reales = Decimal("0")
    for apunte in apuntes or []:
        if not isinstance(apunte, Mapping):
            continue
        if not _texto(apunte.get("fecha")).startswith(str(anyo)):
            continue
        if apunte.get("tipo") == "ingreso":
            reales += n2(apunte.get("importe"))
        elif apunte.get("tipo") == "gasto":
            gastos_reales += n2(apunte.get("importe"))

    horas_totales = sum(
        (n2(fila["horas"]) for fila in equipo["filas"]), Decimal("0")
    )
    a = n2(presupuesto["A"])
    d = n2(presupuesto["D"])
    e = n2(presupuesto["E"])
    horas_directas = n2(equipo["horasDirectas"])

    return {
        "horasDirectas": equipo["horasDirectas"],
        "horasTotales": float(horas_totales),
        "costeHoraDirecto": equipo["costeHoraDirecto"],
        "planIngresos": presupuesto["A"],
        "planEstructura": presupuesto["D"],
        "estructuraPct": to_fixed1(Decimal("100") * d / a) if a > 0 else None,
        "margenPct": to_fixed1(Decimal("100") * e / a) if a > 0 else None,
        "reales": redondeo_js(reales),
        "gastosReales": redondeo_js(gastos_reales),
        "tesoreriaRojos": tesoreria["rojos"],
        "tesoreriaMinimo": tesoreria["minimo"],
        "ingresoPorHoraDirecta": (
            redondeo_js(a / horas_directas) if horas_directas > 0 else 0
        ),
    }


# ---------------------------------------------------------------------------
# Calculado completo del plan
# ---------------------------------------------------------------------------


def calculado_documento(
    documento: Mapping[str, Any] | None,
    apuntes: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    documento = _mapa(documento)
    return {
        "equipo": calcular_equipo(documento),
        "ventas": calcular_ventas(documento),
        "presupuesto": calcular_presupuesto(documento),
        "tesoreria": calcular_tesoreria(documento),
        "honorarios": calcular_honorarios(documento),
        "cronograma": gantt_fases(documento),
        "kpis": kpi_productividad(documento, apuntes),
    }


# ---------------------------------------------------------------------------
# Semilla del plan económico
# ---------------------------------------------------------------------------


def _cero12() -> list[int]:
    return [0] * 12


def semilla_economia(anyo: int | None = None) -> dict[str, Any]:
    anyo = anyo or datetime.now(UTC).year
    return {
        "anyo": anyo,
        "reglas": {"ssPct": 0.33, "fraccionDGSocios": 1 / 3},
        "equipo": [
            {
                "id": "p1",
                "rol": "Socio 1",
                "categoria": "socio",
                "brutoAnual": 0,
                "horasAnio": 1800,
                "bonificacion": 0,
            },
            {
                "id": "p2",
                "rol": "Socio 2",
                "categoria": "socio",
                "brutoAnual": 0,
                "horasAnio": 1800,
                "bonificacion": 0,
            },
            {
                "id": "p3",
                "rol": "Arquitecto responsable",
                "categoria": "colaborador",
                "brutoAnual": 0,
                "horasAnio": 1800,
                "bonificacion": 0,
            },
            {
                "id": "p4",
                "rol": "Arquitecto",
                "categoria": "colaborador",
                "brutoAnual": 0,
                "horasAnio": 1800,
                "bonificacion": 0,
            },
            {
                "id": "p5",
                "rol": "Estudiante en prácticas",
                "categoria": "colaborador",
                "brutoAnual": 0,
                "horasAnio": 500,
                "bonificacion": 0,
            },
            {
                "id": "p6",
                "rol": "Administración / dirección general",
                "categoria": "admin",
                "brutoAnual": 0,
                "horasAnio": 1800,
                "bonificacion": 0,
            },
        ],
        "ventas": [
            {
                "linea": linea,
                "nombre": "",
                "contratado": 0,
                "enGestion": 0,
                "pctExito": 50,
                "colabEstructuras": 0,
                "colabInstalaciones": 0,
                "colabMediciones": 0,
                "colabOtros": 0,
            }
            for linea in ("Proyectos", "Direcciones de obra", "Otros trabajos")
        ],
        "presupuesto": [
            {"grupo": "A", "cuenta": "705", "concepto": "Proyectos", "importe": 0},
            {
                "grupo": "A",
                "cuenta": "705",
                "concepto": "Direcciones de obra",
                "importe": 0,
            },
            {
                "grupo": "A",
                "cuenta": "705",
                "concepto": "Otros trabajos (informes, periciales…)",
                "importe": 0,
            },
            {
                "grupo": "B",
                "cuenta": "607",
                "concepto": "Colaboradores externos (estructuras/instalaciones)",
                "importe": 0,
            },
            {
                "grupo": "B",
                "cuenta": "607",
                "concepto": "Sueldos de socios (imputación)",
                "importe": 0,
            },
            {
                "grupo": "B",
                "cuenta": "607",
                "concepto": "Colaboradores internos",
                "importe": 0,
            },
            {
                "grupo": "B",
                "cuenta": "640",
                "concepto": "Sueldos y salarios de producción",
                "importe": 0,
            },
            {
                "grupo": "B",
                "cuenta": "642",
                "concepto": "Seguridad Social producción",
                "importe": 0,
            },
            {
                "grupo": "B",
                "cuenta": "629",
                "concepto": "Viajes imputables a proyecto",
                "importe": 0,
            },
            {
                "grupo": "B",
                "cuenta": "623",
                "concepto": "Visados y tasas de proyecto",
                "importe": 0,
            },
            {
                "grupo": "B",
                "cuenta": "—",
                "concepto": "Avales y garantías",
                "importe": 0,
            },
            {"grupo": "D", "cuenta": "621", "concepto": "Alquileres", "importe": 0},
            {
                "grupo": "D",
                "cuenta": "622",
                "concepto": "Reparación y mantenimiento",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "623",
                "concepto": "Gestorías y notarías",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "623",
                "concepto": "Cuotas colegiales",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "623",
                "concepto": "Informática y software",
                "importe": 0,
            },
            {"grupo": "D", "cuenta": "623", "concepto": "Asesoría", "importe": 0},
            {
                "grupo": "D",
                "cuenta": "625",
                "concepto": "Primas de seguro RC",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "625",
                "concepto": "Otros seguros",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "628",
                "concepto": "Telefonía e internet",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "628",
                "concepto": "Suministros (luz, agua…)",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "629",
                "concepto": "Material de oficina",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "629",
                "concepto": "Desplazamientos y viajes generales",
                "importe": 0,
            },
            {"grupo": "D", "cuenta": "629", "concepto": "Formación", "importe": 0},
            {
                "grupo": "D",
                "cuenta": "629",
                "concepto": "Publicidad y web",
                "importe": 0,
            },
            {"grupo": "D", "cuenta": "629", "concepto": "Varios", "importe": 0},
            {
                "grupo": "D",
                "cuenta": "631",
                "concepto": "Impuestos y tasas",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "640",
                "concepto": "Sueldos administración",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "642",
                "concepto": "Seguridad Social administración",
                "importe": 0,
            },
            {
                "grupo": "D",
                "cuenta": "681",
                "concepto": "Amortizaciones",
                "importe": 0,
            },
        ],
        "tesoreria": {
            "gastos": [
                {"nombre": nombre, "meses": _cero12()}
                for nombre in FASES_TESORERIA_GASTOS
            ],
            "ingresos": [
                {"nombre": nombre, "meses": _cero12()}
                for nombre in FASES_TESORERIA_INGRESOS
            ],
        },
        "honorarios": {
            "porcentajes": {"cd": 40, "ce": 30, "bb": 30},
            "fases": [
                {"nombre": "Estudios previos y visita", "semanas": 1, "lineas": []},
                {"nombre": "Anteproyecto", "semanas": 2, "lineas": []},
                {"nombre": "Proyecto básico", "semanas": 8, "lineas": []},
                {
                    "nombre": "Gestión y tramitación de licencia",
                    "semanas": 16,
                    "lineas": [],
                },
                {"nombre": "Proyecto de ejecución", "semanas": 16, "lineas": []},
                {"nombre": "Dirección de obra", "semanas": 52, "lineas": []},
                {"nombre": "Libro del edificio", "semanas": 2, "lineas": []},
            ],
        },
        "propuesta": {
            "exclusiones": (
                "Los honorarios no incluyen: IVA; visados colegiales; "
                "levantamiento de planos; ensayos de control de calidad; renders "
                "o maquetas; cualquier otro trabajo no especificado expresamente."
            ),
            "formaPago": (
                "Provisión de fondos a la firma (p. ej. 20%) y resto por fases "
                "certificadas, pagadero a 30 días de cada factura."
            ),
            "validez": "Un mes desde su fecha.",
            "observaciones": (
                "Las modificaciones posteriores a la aprobación del anteproyecto "
                "se facturan aparte."
            ),
        },
    }


# ---------------------------------------------------------------------------
# Persistencia del plan
# ---------------------------------------------------------------------------


def _validar_tamano(documento: Mapping[str, Any]) -> None:
    try:
        crudo = json.dumps(
            documento, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise ErrorApi(400, "ECONOMIA_INVALIDA") from None
    if len(crudo) > MAX_DOCUMENTO_BYTES:
        raise ErrorApi(
            413,
            "ECONOMIA_DEMASIADO_GRANDE",
            f"el documento pesa {round(len(crudo) / 1024)} KB; el máximo es 3072 KB",
        )


def validar_documento(documento: Any) -> dict[str, Any]:
    if not isinstance(documento, Mapping):
        raise ErrorApi(400, "ECONOMIA_INVALIDA")
    documento = dict(documento)
    _validar_tamano(documento)
    return documento


def leer_documento(db: Session, asiento_id: uuid.UUID) -> dict[str, Any] | None:
    registro = db.get(Economia, asiento_id)
    return dict(registro.documento) if registro is not None else None


def guardar_documento(
    db: Session,
    asiento_id: uuid.UUID,
    documento: Mapping[str, Any],
    usuario: User | None = None,
) -> dict[str, Any]:
    documento = dict(documento)
    registro = db.get(Economia, asiento_id)
    if registro is None:
        registro = Economia(asiento_id=asiento_id, documento=documento)
        marcar_creacion(registro, usuario)
        db.add(registro)
    else:
        registro.documento = documento
        registro.actualizado_en = utcnow()
        marcar_actualizacion(registro, usuario)
    db.commit()
    db.refresh(registro)
    return dict(registro.documento)


def metadatos_documento(db: Session, asiento_id: uuid.UUID) -> dict[str, Any] | None:
    """Autoría del plan guardado; ``None`` si todavía es la semilla."""
    registro = db.get(Economia, asiento_id)
    if registro is None:
        return None
    return {
        "creadoPorId": registro.creado_por_id,
        "creadoPor": registro.creado_por,
        "creadoEn": registro.creado_en,
        "actualizadoPorId": registro.actualizado_por_id,
        "actualizadoPor": registro.actualizado_por,
        "actualizadoEn": registro.actualizado_en,
    }


def documento_vigente(
    db: Session, asiento_id: uuid.UUID
) -> tuple[dict[str, Any], bool]:
    documento = leer_documento(db, asiento_id)
    if documento is None:
        return semilla_economia(), True
    return documento, False


def apuntes_del_asiento(db: Session) -> list[dict[str, Any]]:
    return [
        {
            "fecha": apunte.fecha,
            "tipo": apunte.tipo,
            "categoria": apunte.categoria,
            "importe": apunte.importe,
        }
        for apunte in db.scalars(select(Apunte))
    ]


def calculado_de(db: Session, documento: Mapping[str, Any] | None) -> dict[str, Any]:
    return calculado_documento(documento, apuntes_del_asiento(db))


# ---------------------------------------------------------------------------
# Política de precio
# ---------------------------------------------------------------------------


def leer_politica(db: Session, asiento_id: uuid.UUID) -> dict[str, Any] | None:
    registro = db.get(PoliticaPrecio, asiento_id)
    return dict(registro.documento) if registro is not None else None


def _clamp01(valor: Any) -> float:
    return max(0.0, min(1.0, float(n2(valor))))


def construir_politica(
    documento: Mapping[str, Any],
    entrada: Mapping[str, Any],
    aprobada_por: str,
) -> dict[str, Any]:
    documento = _mapa(documento)
    reglas = documento.get("reglas")
    reglas = dict(reglas) if isinstance(reglas, Mapping) else {
        "ssPct": 0.32,
        "fraccionDGSocios": 1 / 3,
    }

    preset = entrada.get("preset")
    if preset == "SI2":
        reglas["fraccionDGSocios"] = 0
    elif preset == "estándar":
        reglas["ssPct"] = 0.32
        reglas["fraccionDGSocios"] = 1 / 3
    if entrada.get("ssPct") is not None:
        reglas["ssPct"] = _clamp01(entrada["ssPct"])
    if entrada.get("fraccionDGSocios") is not None:
        reglas["fraccionDGSocios"] = _clamp01(entrada["fraccionDGSocios"])

    porcentajes = _mapa(_mapa(documento.get("honorarios")).get("porcentajes"))
    ce = (
        float(n2(entrada["ce"]))
        if entrada.get("ce") is not None
        else float(n2(porcentajes.get("ce", 30)))
    )
    bb = (
        float(n2(entrada["bb"]))
        if entrada.get("bb") is not None
        else float(n2(porcentajes.get("bb", 30)))
    )

    doc_con_reglas = {
        **documento,
        "reglas": reglas,
        "equipo": documento.get("equipo") or [],
    }
    calculo = politica_desde(doc_con_reglas, ce, bb)
    politica = {
        "t": utcnow().isoformat(),
        "aprobadaPor": aprobada_por,
        "metodoCosteHora": {
            "ssPct": float(calculo["ssPct"]),
            "fraccionDGSocios": float(calculo["fraccionDGSocios"]),
            "preset": preset or None,
        },
        "ce": ce,
        "bb": bb,
        "sueloHora": calculo["sueloHora"],
        "minimoHora": calculo["minimoHora"],
        "cuentaResultados": {
            "costeHoraDirecto": calculo["costeHoraDirecto"],
            "costesDirectos": calculo["costesDirectos"],
            "horasDirectas": calculo["horasDirectas"],
            "costeAdmin": calculo["costeAdmin"],
            "desglose": [
                {
                    "nombre": fila.get("nombre"),
                    "categoria": fila.get("categoria"),
                    "coste": redondeo_js(n2(fila.get("coste"))),
                    "horas": fila.get("horas"),
                    "costeHora": fila.get("costeHora"),
                }
                for fila in calculo["filas"]
            ],
        },
    }
    if "aviso" in calculo:
        politica["aviso"] = calculo["aviso"]
    return politica


def guardar_politica(
    db: Session,
    asiento_id: uuid.UUID,
    documento: Mapping[str, Any],
    aprobada_por: str,
    usuario: User | None = None,
) -> dict[str, Any]:
    documento = dict(documento)
    registro = db.get(PoliticaPrecio, asiento_id)
    if registro is None:
        registro = PoliticaPrecio(
            asiento_id=asiento_id,
            documento=documento,
            aprobada_por=aprobada_por,
            aprobada_por_id=usuario.id if usuario is not None else None,
        )
        marcar_actualizacion(registro, usuario)
        db.add(registro)
    else:
        registro.documento = documento
        registro.aprobada_por = aprobada_por
        registro.aprobada_por_id = usuario.id if usuario is not None else None
        registro.actualizado_en = utcnow()
        marcar_actualizacion(registro, usuario)
    db.commit()
    db.refresh(registro)
    return dict(registro.documento)


# ---------------------------------------------------------------------------
# Propuestas de honorarios
# ---------------------------------------------------------------------------


def _decimal_campo(valor: Any) -> Decimal:
    return n2(valor)


def _validar_propuesta(datos: Mapping[str, Any], *, parcial: bool) -> dict[str, Any]:
    campos = dict(datos)
    if "titulo" in campos:
        titulo = str(campos["titulo"] or "").strip()
        if not titulo:
            raise ErrorApi(400, "PROPUESTA_INVALIDA", "el título es obligatorio")
        campos["titulo"] = titulo
    elif not parcial:
        raise ErrorApi(400, "PROPUESTA_INVALIDA", "el título es obligatorio")

    if "estado" in campos and campos["estado"] not in ESTADOS_PROPUESTA:
        raise ErrorApi(
            400,
            "PROPUESTA_INVALIDA",
            "el estado debe ser borrador, presentada, aceptada o rechazada",
        )
    if "horas" in campos and campos["horas"] is not None and n2(campos["horas"]) < 0:
        raise ErrorApi(400, "PROPUESTA_INVALIDA", "las horas no pueden ser negativas")
    return campos


def _columnas_propuesta(campos: Mapping[str, Any]) -> dict[str, Any]:
    columnas: dict[str, Any] = {}
    for clave in (
        "titulo",
        "horas",
        "coste_directo",
        "honorarios",
        "coste_estructural",
        "beneficio_bruto",
        "suelo_negociacion",
        "estado",
    ):
        if clave not in campos:
            continue
        valor = campos[clave]
        if clave != "titulo" and clave != "estado":
            valor = _decimal_campo(valor)
        columnas[clave] = valor
    return columnas


def crear_propuesta(
    db: Session,
    asiento_id: uuid.UUID,
    datos: Mapping[str, Any],
    usuario: User | None = None,
) -> PropuestaHonorarios:
    campos = _validar_propuesta(datos, parcial=False)
    columnas = _columnas_propuesta(campos)
    registro = PropuestaHonorarios(asiento_id=asiento_id, **columnas)
    marcar_creacion(registro, usuario)
    db.add(registro)
    db.commit()
    db.refresh(registro)
    return registro


def listar_propuestas(db: Session) -> list[PropuestaHonorarios]:
    return list(
        db.scalars(
            select(PropuestaHonorarios).order_by(
                PropuestaHonorarios.creado_en.desc(),
                PropuestaHonorarios.id,
            )
        )
    )


def actualizar_propuesta(
    db: Session,
    propuesta_id: uuid.UUID,
    datos: Mapping[str, Any],
    usuario: User | None = None,
) -> PropuestaHonorarios:
    registro = db.get(PropuestaHonorarios, propuesta_id)
    if registro is None:
        raise ErrorApi(404, "PROPUESTA_NO_EXISTE")
    campos = _validar_propuesta(datos, parcial=True)
    for clave, valor in _columnas_propuesta(campos).items():
        setattr(registro, clave, valor)
    registro.actualizado_en = utcnow()
    marcar_actualizacion(registro, usuario)
    db.commit()
    db.refresh(registro)
    return registro


def borrar_propuesta(db: Session, propuesta_id: uuid.UUID) -> uuid.UUID:
    registro = db.get(PropuestaHonorarios, propuesta_id)
    if registro is None:
        raise ErrorApi(404, "PROPUESTA_NO_EXISTE")
    db.delete(registro)
    db.commit()
    return propuesta_id


# ---------------------------------------------------------------------------
# Panel de precio
# ---------------------------------------------------------------------------


def _minutos(valor: Any) -> Decimal:
    return n2(valor)


def panel_precio(
    *,
    documento: Mapping[str, Any] | None,
    politica: Mapping[str, Any] | None,
    horas: Sequence[Mapping[str, Any]] = (),
    certificaciones: Sequence[Mapping[str, Any]] = (),
    expedientes: Sequence[Mapping[str, Any]] = (),
    clientes: Sequence[Mapping[str, Any]] = (),
    encargos: Sequence[Mapping[str, Any]] = (),
    apuntes: Sequence[Mapping[str, Any]] = (),
    hoy: date | None = None,
) -> dict[str, Any]:
    """Panel de precio y carga, derivado de las tablas del asiento.

    ``politica`` puede ser ``None``: entonces el coste/hora sale del plan y el
    semáforo queda apagado (no se inventa un mínimo). El DSO se delega en
    ``hechos_oficina.dso_certificaciones``.
    """
    hoy = hoy or datetime.now(UTC).date()
    documento = _mapa(documento)
    equipo = calcular_equipo(documento)

    coste_hora: float | None = None
    suelo_hora = None
    minimo_hora = None
    if isinstance(politica, Mapping):
        cuenta = _mapa(politica.get("cuentaResultados"))
        for clave in ("costeHoraDirecto", "costeHora"):
            if cuenta.get(clave) is not None:
                coste_hora = to_fixed2(n2(cuenta[clave]))
                break
        if politica.get("sueloHora") is not None:
            suelo_hora = to_fixed2(n2(politica["sueloHora"]))
        if politica.get("minimoHora") is not None:
            minimo_hora = to_fixed2(n2(politica["minimoHora"]))
    if coste_hora is None:
        coste_hora = equipo["costeHoraDirecto"]

    minutos_directos = sum(
        (_minutos(hora.get("minutos")) for hora in horas if hora.get("tipo") == "directa"),
        Decimal("0"),
    )
    horas_directas = minutos_directos / Decimal("60")
    facturado = sum(
        (
            n2(certificacion.get("importe"))
            for certificacion in certificaciones
            if certificacion.get("estado") == "cobrada"
        ),
        Decimal("0"),
    )
    hora_cobrada = (
        to_fixed2(facturado / horas_directas) if horas_directas > 0 else None
    )

    cargas: dict[str, dict[str, int]] = {}
    for hora in horas:
        usuario = _texto(hora.get("usuario")) or "_"
        cubo = cargas.setdefault(usuario, {"directas": 0, "estructurales": 0})
        minutos = int(_minutos(hora.get("minutos")))
        if hora.get("tipo") == "estructural":
            cubo["estructurales"] += minutos
        else:
            cubo["directas"] += minutos

    minutos_estructurales = sum(
        (
            _minutos(hora.get("minutos"))
            for hora in horas
            if hora.get("tipo") == "estructural"
        ),
        Decimal("0"),
    )
    coste_administracion = (
        redondeo_js(minutos_estructurales / Decimal("60") * Decimal(str(coste_hora)))
        if coste_hora is not None
        else None
    )

    horas_medicion = sum(
        (
            _minutos(hora.get("minutos"))
            for hora in horas
            if re.search(r"medici|presupuesto", _texto(hora.get("fase")), re.IGNORECASE)
        ),
        Decimal("0"),
    )

    # Concentración de cartera: cobradas de los últimos 365 días por cliente.
    desde = hoy - timedelta(days=365)
    facturacion: dict[str, Decimal] = {}
    expedientes_por_id = {
        _texto(expediente.get("id")): expediente for expediente in expedientes
    }
    clientes_por_id = {_texto(cliente.get("id")): cliente for cliente in clientes}
    for certificacion in certificaciones:
        if certificacion.get("estado") != "cobrada":
            continue
        fecha = _fecha(certificacion.get("fecha"))
        if fecha is None or fecha < desde:
            continue
        expediente = expedientes_por_id.get(_texto(certificacion.get("expediente_id")))
        cliente = (
            clientes_por_id.get(_texto(expediente.get("cliente_id")))
            if expediente is not None
            else None
        )
        nombre = _texto(cliente.get("nombre")) if cliente is not None else "_otros"
        facturacion[nombre] = facturacion.get(nombre, Decimal("0")) + n2(
            certificacion.get("importe")
        )
    total_facturado = sum(facturacion.values(), Decimal("0"))
    concentracion = [
        {
            "cliente": cliente,
            "importe": float(importe),
            "pct": (
                to_fixed1(Decimal("100") * importe / total_facturado)
                if total_facturado > 0
                else None
            ),
        }
        for cliente, importe in facturacion.items()
    ]
    concentracion.sort(key=lambda fila: (-(fila["importe"] or 0), fila["cliente"]))
    alerta_concentracion = [
        fila for fila in concentracion if fila["pct"] is not None and fila["pct"] > 25
    ]

    dso = dso_certificaciones(certificaciones)

    provision_impagos = sum(
        (
            n2(certificacion.get("importe"))
            for certificacion in certificaciones
            if certificacion.get("estado") == "emitida"
            and _fecha(certificacion.get("fecha")) is not None
            and (hoy - _fecha(certificacion.get("fecha"))).days > 30
        ),
        Decimal("0"),
    )

    coste_licitacion = []
    for encargo in encargos:
        if encargo.get("estado") not in ESTADOS_LICITACION:
            continue
        horas_estimadas = n2(encargo.get("horas_estimadas"))
        if horas_estimadas == 0:
            horas_estimadas = Decimal("20")
        coste = (
            redondeo_js(horas_estimadas * Decimal(str(coste_hora)))
            if coste_hora is not None
            else None
        )
        importe = n2(encargo.get("importe"))
        coste_licitacion.append(
            {
                "titulo": encargo.get("titulo"),
                "horasEstimadas": float(horas_estimadas),
                "coste": coste,
                "importe": float(importe),
                "compensa": coste is not None and importe > coste,
            }
        )

    try:
        anyo = int(documento.get("anyo"))
    except (TypeError, ValueError):
        anyo = hoy.year
    plan_vs_real = []
    # El Apunte nuevo (EX-06) no tiene el campo ``grupo`` del legacy: el real
    # se empareja por ``categoria`` con el ``concepto`` de la cuenta. Queda
    # fijado en test y documentado en el handoff.
    for partida in _lista(documento.get("presupuesto")):
        if not isinstance(partida, Mapping):
            continue
        concepto = partida.get("concepto") or partida.get("grupo")
        real = sum(
            (
                n2(apunte.get("importe"))
                for apunte in apuntes
                if _texto(apunte.get("fecha")).startswith(str(anyo))
                and apunte.get("categoria") == partida.get("concepto")
            ),
            Decimal("0"),
        )
        previsto = n2(partida.get("importe"))
        plan_vs_real.append(
            {
                "partida": concepto,
                "previsto": float(previsto),
                "real": redondeo_js(real),
                "desviacion": (
                    to_fixed1((real - previsto) * 100 / previsto)
                    if previsto
                    else None
                ),
            }
        )

    minutos_por_expediente: dict[str, Decimal] = {}
    for hora in horas:
        clave = _texto(hora.get("expediente_id"))
        if clave:
            minutos_por_expediente[clave] = minutos_por_expediente.get(
                clave, Decimal("0")
            ) + _minutos(hora.get("minutos"))

    previstas_vs_consumidas: dict[str, dict[str, Any]] = {}
    for expediente in expedientes:
        clave_horas = _texto(expediente.get("id"))
        consumidas = (
            minutos_por_expediente.get(clave_horas, Decimal("0")) / Decimal("60")
        )
        previstas_raw = expediente.get("horas_previstas")
        previstas = (
            to_fixed2(n2(previstas_raw)) if previstas_raw is not None else None
        )
        if previstas is None and consumidas <= 0:
            continue
        desviacion = None
        aviso = None
        if previstas:
            desviacion = to_fixed1(
                (consumidas - Decimal(str(previstas)))
                * 100
                / Decimal(str(previstas))
            )
            if consumidas >= Decimal(str(previstas)):
                aviso = "100%"
            elif consumidas >= Decimal(str(previstas)) * Decimal("0.8"):
                aviso = "80%"
        previstas_vs_consumidas[_texto(expediente.get("ref")) or clave_horas] = {
            "previstas": previstas,
            "consumidas": to_fixed1(consumidas),
            "desviacionPct": desviacion,
            "aviso": aviso,
        }

    semaforo = None
    if hora_cobrada and minimo_hora is not None:
        if minimo_hora is not None and hora_cobrada >= minimo_hora:
            semaforo = "verde"
        elif suelo_hora is not None and hora_cobrada >= suelo_hora:
            semaforo = "ámbar"
        else:
            semaforo = "rojo"

    return {
        "horaCobrada": hora_cobrada,
        "sueloHora": suelo_hora,
        "minimoHora": minimo_hora,
        "semaforo": semaforo,
        "cargasSocio": cargas,
        "costeAdministracion": coste_administracion,
        "horasMedicion": int(horas_medicion),
        "concentracion": concentracion,
        "alertaConcentracion": alerta_concentracion,
        "dso": dso,
        "provisionImpagos": float(provision_impagos),
        "costeLicitacion": coste_licitacion,
        "planVsReal": plan_vs_real,
        "previstasVsConsumidas": previstas_vs_consumidas,
    }


def calcular_y_guardar_panel(
    db: Session,
    asiento_id: uuid.UUID,
    hoy: date | None = None,
) -> tuple[dict[str, Any], datetime]:
    from app.models.oficina import Cliente, Encargo, Expediente
    from app.models.oficina_ex05 import Certificacion

    documento, _ = documento_vigente(db, asiento_id)
    politica = leer_politica(db, asiento_id)

    def como_dict(registro) -> dict[str, Any]:
        return {
            columna.name: getattr(registro, columna.name)
            for columna in registro.__table__.columns
        }

    panel = panel_precio(
        documento=documento,
        politica=politica,
        horas=[como_dict(fila) for fila in db.scalars(select(Hora))],
        certificaciones=[
            como_dict(fila) for fila in db.scalars(select(Certificacion))
        ],
        expedientes=[como_dict(fila) for fila in db.scalars(select(Expediente))],
        clientes=[como_dict(fila) for fila in db.scalars(select(Cliente))],
        encargos=[como_dict(fila) for fila in db.scalars(select(Encargo))],
        apuntes=apuntes_del_asiento(db),
        hoy=hoy,
    )

    calculado_en = datetime.now(UTC)
    registro = db.get(PanelPrecio, asiento_id)
    if registro is None:
        db.add(
            PanelPrecio(
                asiento_id=asiento_id,
                documento=panel,
                calculado_en=calculado_en,
            )
        )
    else:
        registro.documento = panel
        registro.calculado_en = calculado_en
    db.commit()
    return panel, calculado_en
