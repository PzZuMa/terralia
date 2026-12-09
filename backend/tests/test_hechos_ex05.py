"""EX-05 · hechos deterministas en Python puro (sin LLM, sin base de datos).

Los datos de entrada usan los nombres de columna del modelo (``fecha_solicitud``,
``fecha_emision``, ``fecha_cobro``) para que el servicio sea independiente de la
capa HTTP. El legacy calculaba estos hechos en JavaScript; aquí se re-derivan
de sus fixtures:

* ``>60 días`` exactos: 60 no está atascado, 61 sí; solo cuentan ``presentada``
  y ``subsanación``;
* antigüedad de cobros por tramos 0-30 / 31-60 / 61-90 / >90 sobre ``emitida``;
* DSO medio de las cobradas desde ``fechaEmision`` (o ``fecha`` si falta) hasta
  ``fechaCobro``, redondeado como ``Math.round`` (mitad hacia arriba). El
  fixture sellado 30/15/10 da 18.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.services.hechos_oficina import (
    antiguedad_cobros,
    dso_certificaciones,
    hechos_certificaciones,
    hechos_licencias,
    tramites_atascados,
)

HOY = date(2026, 10, 21)


def _licencia(
    identificador: str,
    *,
    dias: int | None,
    estado: str | None = "presentada",
    tramite: str = "obra menor",
    organismo: str | None = "Ayuntamiento",
    ref_expediente: str | None = "LIC-1",
) -> dict:
    return {
        "id": identificador,
        "expediente_id": "exp-1",
        "tramite": tramite,
        "organismo": organismo,
        "fecha_solicitud": None if dias is None else HOY - timedelta(days=dias),
        "ref_expediente": ref_expediente,
        "estado": estado,
        "notas": None,
    }


def _certificacion(
    identificador: str,
    *,
    dias: int,
    importe: float | str = 100,
    estado: str = "emitida",
    numero: str = "1",
    expediente_id: str = "exp-1",
    dias_cobro: int | None = None,
    sin_fecha_emision: bool = False,
) -> dict:
    fecha = HOY - timedelta(days=dias)
    return {
        "id": identificador,
        "numero": numero,
        "fecha": fecha,
        "expediente_id": expediente_id,
        "importe": Decimal(str(importe)),
        "estado": estado,
        "concepto": None,
        "fecha_emision": None if sin_fecha_emision else fecha,
        "fecha_cobro": (
            None if dias_cobro is None else HOY - timedelta(days=dias_cobro)
        ),
    }


# ---------------------------------------------------------------------------
# Licencias: >60 días
# ---------------------------------------------------------------------------


def test_tramite_atascado_solo_con_mas_de_sesenta_dias():
    licencias = [
        _licencia("60", dias=60),
        _licencia("61", dias=61),
        _licencia("subsanacion", dias=61, estado="subsanación"),
        _licencia("concedida", dias=100, estado="concedida"),
        _licencia("denegada", dias=100, estado="denegada"),
        _licencia("pendiente", dias=100, estado="pendiente de presentar"),
        _licencia("sin-fecha", dias=None),
        _licencia("sin-estado", dias=61, estado=None),
    ]

    atascadas = tramites_atascados(licencias, hoy=HOY)
    assert {fila["id"] for fila in atascadas} == {"61", "subsanacion"}

    hechos = hechos_licencias(licencias, hoy=HOY)
    assert hechos["resumen"] == {
        "total": 8,
        "enCurso": 4,
        "subsanacion": 1,
        "atascadas": 2,
    }
    por_id = {fila["id"]: fila for fila in hechos["tramites"]}
    assert por_id["60"]["diasDesdeSolicitud"] == 60
    assert por_id["60"]["atascada"] is False
    assert por_id["61"]["diasDesdeSolicitud"] == 61
    assert por_id["61"]["atascada"] is True
    assert por_id["concedida"]["atascada"] is False
    assert por_id["sin-fecha"]["diasDesdeSolicitud"] is None
    assert por_id["sin-fecha"]["atascada"] is False
    assert por_id["sin-estado"]["estado"] == "pendiente de presentar"
    assert por_id["61"]["expedienteId"] == "exp-1"
    assert por_id["61"]["refExpediente"] == "LIC-1"


def test_licencias_sin_registros():
    hechos = hechos_licencias([], hoy=HOY)
    assert hechos["tramites"] == []
    assert hechos["atascadas"] == []
    assert hechos["resumen"] == {
        "total": 0,
        "enCurso": 0,
        "subsanacion": 0,
        "atascadas": 0,
    }


# ---------------------------------------------------------------------------
# Certificaciones: tramos de antigüedad
# ---------------------------------------------------------------------------


def test_antiguedad_por_tramos_en_los_limites():
    certificaciones = [
        _certificacion("0", dias=0, importe=10),
        _certificacion("30", dias=30, importe=20),
        _certificacion("31", dias=31, importe=30),
        _certificacion("60", dias=60, importe=40),
        _certificacion("61", dias=61, importe=50),
        _certificacion("90", dias=90, importe=60),
        _certificacion("91", dias=91, importe=70),
        _certificacion("cobrada", dias=200, importe=999, estado="cobrada"),
        _certificacion("borrador", dias=200, importe=999, estado="borrador"),
    ]

    assert antiguedad_cobros(certificaciones, hoy=HOY) == {
        "0-30": 30.0,
        "31-60": 70.0,
        "61-90": 110.0,
        ">90": 70.0,
    }

    hechos = hechos_certificaciones(certificaciones, hoy=HOY)
    assert hechos["antiguedad"] == {
        "0-30": 30.0,
        "31-60": 70.0,
        "61-90": 110.0,
        ">90": 70.0,
    }
    assert {fila["id"] for fila in hechos["pendientes"]} == {
        "0",
        "30",
        "31",
        "60",
        "61",
        "90",
        "91",
    }
    assert hechos["importePorEstado"]["emitida"] == 280.0
    assert hechos["importePorEstado"]["cobrada"] == 999.0


def test_certificaciones_sin_fecha_o_importe_no_rompen():
    hechos = hechos_certificaciones(
        [
            _certificacion("sin-fecha", dias=0, importe=10) | {"fecha": None},
            _certificacion("sin-importe", dias=10, importe=10) | {"importe": None},
        ],
        hoy=HOY,
    )
    # La fila sin fecha cae en 0-30 (mismo defecto que el legacy) y suma su
    # importe; la que no tiene importe suma 0.
    assert hechos["antiguedad"]["0-30"] == 10.0
    assert len(hechos["pendientes"]) == 2


# ---------------------------------------------------------------------------
# DSO
# ---------------------------------------------------------------------------


def test_dso_fixture_sellado_30_15_10_da_18():
    certificaciones = [
        _certificacion("1", dias=30, estado="cobrada", dias_cobro=0),
        _certificacion("2", dias=15, estado="cobrada", dias_cobro=0),
        _certificacion("3", dias=10, estado="cobrada", dias_cobro=0),
        _certificacion("emitida", dias=10, estado="emitida"),
        _certificacion("sin-cobro", dias=50, estado="cobrada"),
    ]
    assert dso_certificaciones(certificaciones) == 18
    hechos = hechos_certificaciones(certificaciones, hoy=HOY)
    assert hechos["dso"] == 18
    assert hechos["dsoCobradas"] == 3


def test_dso_usa_fecha_si_falta_fecha_emision_y_no_baja_de_cero():
    certificaciones = [
        # Sin fechaEmision: se usa la fecha de la certificación (30 días).
        _certificacion(
            "sin-emision",
            dias=30,
            estado="cobrada",
            dias_cobro=0,
            sin_fecha_emision=True,
        ),
        # Cobro anterior a la emisión: el legacy lo acota a 0.
        _certificacion("negativo", dias=0, estado="cobrada", dias_cobro=10),
    ]
    assert dso_certificaciones(certificaciones) == 15


def test_dso_redondea_la_mitad_hacia_arriba_como_math_round():
    certificaciones = [
        _certificacion("0", dias=0, estado="cobrada", dias_cobro=0),
        _certificacion("1", dias=1, estado="cobrada", dias_cobro=0),
    ]
    # Media de 0 y 1 = 0,5 → 1 (Math.round), no 0 (redondeo bancario).
    assert dso_certificaciones(certificaciones) == 1


def test_dso_sin_cobradas_es_none():
    assert dso_certificaciones([]) is None
    assert dso_certificaciones([_certificacion("e", dias=10)]) is None


# ---------------------------------------------------------------------------
# Numeración duplicada
# ---------------------------------------------------------------------------


def test_numeracion_duplicada_por_expediente():
    certificaciones = [
        _certificacion("1", dias=10, numero="1", expediente_id="exp-1"),
        _certificacion("2", dias=10, numero="1", expediente_id="exp-1"),
        _certificacion("3", dias=10, numero="1", expediente_id="exp-2"),
        _certificacion("4", dias=10, numero=" 2 ", expediente_id="exp-1"),
        _certificacion("5", dias=10, numero="2", expediente_id="exp-1"),
    ]
    duplicadas = hechos_certificaciones(certificaciones, hoy=HOY)[
        "numeracionDuplicada"
    ]
    assert {(fila["numero"], fila["expedienteId"]) for fila in duplicadas} == {
        ("1", "exp-1"),
        ("2", "exp-1"),
    }
