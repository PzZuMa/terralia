"""EX-08 · Panel de la oficina: hechos deterministas y contrato de la ruta.

La vista Panel del sistema anterior (``oficina.js``) y ``hechosPanel``
(``ia-skills.js``) son la especificación ejecutable. Se re-derivan:

* tarjetas: expedientes, en obra, clientes, encargos en juego (``lead`` y
  ``propuesta presentada``) y ponderado. El ponderado se fija **redondeando por
  ítem** como ``hechosEncargos`` (``Math.round``), no sumando en crudo como la
  tarjeta de la vista, para que todas las cifras del panel y los hechos de
  EX-17 sean la misma;
* tareas: abiertas, vencidas (``vence < hoy``), próximas 7 días
  (``hoy <= vence <= hoy + 7``), sin fecha y lista de 6 ordenada por vencimiento
  con las sin fecha al final;
* cobros: certificaciones ``emitida``, total y tramos 0-30/31-60/61-90/>90
  reutilizando ``hechos_oficina``, y lista de 10 por antigüedad descendente;
* trámites atascados: licencias vivas con más de 60 días exactos;
* expedientes en obra sin acta en los últimos 30 días (comparando ``actas.fecha``);
* certificaciones por mes: solo los últimos 12 meses con datos, ascendentes;
* tops de ``hechosPanel``: tareas 15, cobros 10, encargos 5, trámites todos;
* indicadores deterministas ``parteDelDia``, ``riesgos`` y ``planSemanal`` sin
  texto redactado ni propuestas (los consumirá EX-17);
* asiento vacío a cero sin división por cero; ``tasaExito`` es ``None``;
* ``hoy`` inyectable (UTC en la ruta), orden estable en empates y números JSON.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from oficina_soporte import auth, contar, filas_ledger

from app.services.panel import (
    certificaciones_por_mes,
    hechos_encargos,
    hechos_expedientes,
    hechos_panel,
    hechos_tareas,
)

HOY = date(2026, 10, 22)
AHORA = datetime(2026, 10, 22, 12, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Fixtures en Python puro (nombres de columna del modelo)
# ---------------------------------------------------------------------------


def _tarea(
    identificador: str,
    *,
    dias: int | None = None,
    estado: str | None = "pendiente",
    hecha: bool = False,
    titulo: str | None = None,
) -> dict:
    return {
        "id": identificador,
        "titulo": titulo or f"Tarea {identificador}",
        "vence": None if dias is None else HOY + timedelta(days=dias),
        "estado": estado,
        "hecha": hecha,
        "expediente_id": None,
        "notas": None,
    }


def _encargo(
    identificador: str,
    *,
    estado: str,
    importe: str | float = 0,
    probabilidad: int = 0,
    dias: int | None = None,
) -> dict:
    return {
        "id": identificador,
        "titulo": f"Encargo {identificador}",
        "cliente": "Cliente",
        "tipo": "encargo directo",
        "estado": estado,
        "importe": importe,
        "probabilidad": probabilidad,
        "fecha": None if dias is None else HOY - timedelta(days=dias),
    }


def _certificacion(
    identificador: str,
    *,
    fecha: date | str | None,
    importe: str | float,
    estado: str = "emitida",
    numero: str | None = None,
) -> dict:
    return {
        "id": identificador,
        "numero": numero or identificador,
        "fecha": fecha,
        "expediente_id": None,
        "importe": importe,
        "estado": estado,
        "concepto": None,
        "fecha_emision": None,
        "fecha_cobro": None,
    }


def _licencia(
    identificador: str,
    *,
    estado: str | None,
    dias: int | None,
) -> dict:
    return {
        "id": identificador,
        "expediente_id": None,
        "tramite": f"Trámite {identificador}",
        "organismo": "Ayuntamiento",
        "fecha_solicitud": None if dias is None else HOY - timedelta(days=dias),
        "ref_expediente": None,
        "estado": estado,
        "notas": None,
    }


def _expediente(
    identificador: str,
    *,
    ref: str | None = None,
    estado: str | None,
    titulo: str | None = None,
) -> dict:
    return {
        "id": identificador,
        "ref": ref or identificador,
        "titulo": titulo or f"Expediente {identificador}",
        "estado": estado,
        "cliente_id": None,
    }


def _acta(identificador: str, *, expediente_id: str, fecha: date) -> dict:
    return {
        "id": identificador,
        "expediente_id": expediente_id,
        "fecha": fecha,
        "tipo": "seguimiento",
        "resumen": "Acta",
    }


def _datos(**extra) -> dict:
    base = {
        "expedientes": [],
        "clientes": [],
        "encargos": [],
        "certificaciones": [],
        "tareas": [],
        "licencias": [],
        "actas": [],
    }
    base.update(extra)
    return base


def _claves(diccionario):
    for clave, valor in diccionario.items():
        yield clave
        if isinstance(valor, dict):
            yield from _claves(valor)
        elif isinstance(valor, list):
            for elemento in valor:
                if isinstance(elemento, dict):
                    yield from _claves(elemento)


# ---------------------------------------------------------------------------
# Encargos y ponderado
# ---------------------------------------------------------------------------


def test_ponderado_redondea_por_item_antes_de_sumar():
    hechos = hechos_encargos(
        [
            _encargo("ganado", estado="ganado", importe="10000.00", probabilidad=100),
            _encargo("lead", estado="lead", importe="1000.50", probabilidad=33),
            _encargo(
                "propuesta",
                estado="propuesta presentada",
                importe="2000.00",
                probabilidad=50,
            ),
            _encargo("perdido", estado="perdido", importe="10000.00", probabilidad=100),
            _encargo("borrador", estado="borrador", importe="9999.00", probabilidad=99),
        ],
        HOY,
    )

    # 1000,50 × 33 / 100 = 330,165 → Math.round = 330; 2000 × 50 % = 1000.
    assert hechos["ponderado"] == 1330
    assert hechos["total"] == 2
    assert hechos["ganados"] == 1
    assert hechos["perdidos"] == 1
    assert hechos["tasaExito"] == 50
    assert [fila["id"] for fila in hechos["top"]] == ["propuesta", "lead"]
    assert [fila["ponderado"] for fila in hechos["top"]] == [1000, 330]
    assert hechos["top"][1]["importe"] == 1000.5
    assert hechos["top"][1]["probabilidad"] == 33


def test_ponderado_no_mezcla_la_suma_cruda_de_la_vista():
    # La vista sumaba 10,50 × 50 % dos veces = 10,50 y formateaba. El hecho
    # redondea cada ítem a euros enteros (5 + 5) y suma 10: una sola cifra.
    hechos = hechos_encargos(
        [
            _encargo("a", estado="lead", importe="10.50", probabilidad=50),
            _encargo("b", estado="lead", importe="10.50", probabilidad=50),
        ],
        HOY,
    )
    assert hechos["ponderado"] == 10


def test_tasa_exito_es_none_sin_ganados_ni_perdidos():
    hechos = hechos_encargos([_encargo("lead", estado="lead", importe="10", probabilidad=50)], HOY)
    assert hechos["tasaExito"] is None
    assert hechos["ganados"] == 0
    assert hechos["perdidos"] == 0


def test_propuestas_presentadas_hace_mas_de_treinta_dias():
    hechos = hechos_encargos(
        [
            _encargo(
                "fria",
                estado="propuesta presentada",
                importe="100",
                probabilidad=50,
                dias=31,
            ),
            _encargo(
                "limite",
                estado="propuesta presentada",
                importe="100",
                probabilidad=50,
                dias=30,
            ),
            _encargo("sin-fecha", estado="propuesta presentada", importe="100"),
            _encargo("lead-viejo", estado="lead", importe="100", dias=90),
        ],
        HOY,
    )
    assert [fila["id"] for fila in hechos["propuestasSinRespuesta30d"]] == ["fria"]
    por_id = {fila["id"]: fila for fila in hechos["enJuego"]}
    assert por_id["sin-fecha"]["diasDesdeFecha"] is None


# ---------------------------------------------------------------------------
# Tareas
# ---------------------------------------------------------------------------


def test_tareas_abiertas_vencidas_proximas_y_sin_fecha():
    hechos = hechos_tareas(
        [
            _tarea("vencida-2", dias=-2),
            _tarea("hoy", dias=0),
            _tarea("siete", dias=7),
            _tarea("ocho", dias=8),
            _tarea("sin-fecha", dias=None),
            _tarea("hecha-bool", dias=-5, estado=None, hecha=True),
            _tarea("hecha-estado", dias=-5, estado="hecha"),
            _tarea("en-curso", dias=3, estado="en_curso"),
        ],
        HOY,
    )

    assert len(hechos["abiertas"]) == 6
    assert [fila["id"] for fila in hechos["vencidas"]] == ["vencida-2"]
    assert [fila["id"] for fila in hechos["proximas7dias"]] == [
        "hoy",
        "en-curso",
        "siete",
    ]
    assert [fila["id"] for fila in hechos["sinFecha"]] == ["sin-fecha"]
    assert [fila["id"] for fila in hechos["enCurso"]] == ["en-curso"]

    por_id = {fila["id"]: fila for fila in hechos["abiertas"]}
    assert por_id["vencida-2"]["vencida"] is True
    assert por_id["vencida-2"]["retrasoDias"] == 2
    assert por_id["hoy"]["vencida"] is False
    assert por_id["hoy"]["retrasoDias"] == 0
    assert por_id["en-curso"]["retrasoDias"] == -3
    assert por_id["sin-fecha"]["retrasoDias"] is None
    assert por_id["sin-fecha"]["estado"] == "pendiente"


def test_lista_del_panel_son_seis_ordenadas_y_sin_fecha_al_final():
    tareas = [
        _tarea("cinco", dias=5),
        _tarea("uno", dias=1),
        _tarea("tres", dias=3),
        _tarea("dos", dias=2),
        _tarea("cuatro", dias=4),
        _tarea("hoy", dias=0),
        _tarea("vencida", dias=-1),
        _tarea("sin-fecha", dias=None),
    ]
    hechos = hechos_tareas(tareas, HOY)
    assert [fila["id"] for fila in hechos["lista"]] == [
        "vencida",
        "hoy",
        "uno",
        "dos",
        "tres",
        "cuatro",
    ]
    assert hechos["lista"][0]["vencida"] is True

    solo_tres = hechos_tareas(tareas[:3] + [_tarea(f"n{i}") for i in range(5)], HOY)
    assert [fila["id"] for fila in solo_tres["lista"]] == [
        "uno",
        "tres",
        "cinco",
        "n0",
        "n1",
        "n2",
    ]


def test_tops_de_tareas_quince_y_orden_estable_por_id():
    vencidas = [_tarea(f"v{i:02d}", dias=-i - 1) for i in range(16)]
    proximas = [_tarea(f"p{i:02d}", dias=i % 7) for i in range(16)]
    panel = hechos_panel(_datos(tareas=vencidas + proximas), HOY)

    assert len(panel["tareasVencidas"]) == 15
    assert len(panel["tareas7d"]) == 15
    assert [fila["id"] for fila in panel["tareasVencidas"][:3]] == ["v15", "v14", "v13"]
    # Empate de fecha: orden por id ascendente, no por el orden de entrada.
    empate = hechos_tareas([_tarea("b", dias=-1), _tarea("a", dias=-1)], HOY)
    assert [fila["id"] for fila in empate["vencidas"]] == ["a", "b"]


def test_indicadores_cuentan_todo_aunque_las_listas_se_recorten():
    tareas = [_tarea(f"v{i:02d}", dias=-i - 1) for i in range(20)]
    certificaciones = [
        _certificacion(f"c{i:02d}", fecha=HOY - timedelta(days=i + 1), importe="10.00")
        for i in range(12)
    ]
    panel = hechos_panel(_datos(tareas=tareas, certificaciones=certificaciones), HOY)

    assert len(panel["tareasVencidas"]) == 15
    assert len(panel["cobrosPendientes"]) == 10
    assert panel["indicadores"]["parteDelDia"]["conteos"]["tareasVencidas"] == 20
    assert panel["indicadores"]["parteDelDia"]["conteos"]["cobrosPendientes"] == 12
    assert panel["indicadores"]["riesgos"]["conteos"]["tareasVencidas"] == 20
    assert panel["indicadores"]["planSemanal"]["conteos"]["cobrosPendientes"] == 12


# ---------------------------------------------------------------------------
# Certificaciones por mes
# ---------------------------------------------------------------------------


def test_certificaciones_por_mes_agrupa_suma_y_ordena():
    meses = certificaciones_por_mes(
        [
            _certificacion("mar-cob", fecha=date(2026, 3, 10), importe="1000.00", estado="cobrada"),
            _certificacion("mar-emi", fecha=date(2026, 3, 20), importe="500.50"),
            _certificacion("abr-emi", fecha=date(2026, 4, 1), importe="250.00"),
            _certificacion("nov-cob", fecha=date(2025, 11, 1), importe="100.00", estado="cobrada"),
            _certificacion("otro", fecha=date(2026, 3, 25), importe="999.00", estado="borrador"),
            _certificacion("invalida", fecha="2026-13-01", importe="999.00"),
            _certificacion("sin-fecha", fecha=None, importe="999.00"),
        ]
    )

    assert meses == [
        {"mes": "2025-11", "cobradas": 100.0, "emitidas": 0.0},
        {"mes": "2026-03", "cobradas": 1000.0, "emitidas": 500.5},
        {"mes": "2026-04", "cobradas": 0.0, "emitidas": 250.0},
    ]


def test_certificaciones_por_mes_solo_los_ultimos_doce_con_datos():
    certificaciones = [
        _certificacion(
            f"m{indice:02d}",
            fecha=date(2025, 1, 1) + timedelta(days=31 * indice),
            importe="10.00",
        )
        for indice in range(14)
    ]
    meses = certificaciones_por_mes(certificaciones)
    assert len(meses) == 12
    assert meses[0]["mes"] == "2025-03"
    assert meses[-1]["mes"] == "2026-02"


# ---------------------------------------------------------------------------
# Cobros
# ---------------------------------------------------------------------------


def test_cobros_emitidas_tramos_y_fixture_al_centimo():
    certificaciones = [
        _certificacion("30", fecha=HOY - timedelta(days=30), importe="10.10"),
        _certificacion("31", fecha=HOY - timedelta(days=31), importe="20.20"),
        _certificacion("60", fecha=HOY - timedelta(days=60), importe="30.30"),
        _certificacion("61", fecha=HOY - timedelta(days=61), importe="40.40"),
        _certificacion("90", fecha=HOY - timedelta(days=90), importe="50.50"),
        _certificacion("91", fecha=HOY - timedelta(days=91), importe="60.60"),
        _certificacion(
            "cobrada", fecha=HOY - timedelta(days=200), importe="999.99", estado="cobrada"
        ),
    ]
    panel = hechos_panel(_datos(certificaciones=certificaciones), HOY)

    assert panel["cobros"]["emitidas"] == 6
    assert panel["cobros"]["totalPendiente"] == pytest.approx(212.10, abs=1e-9)
    assert panel["cobros"]["antiguedad"] == {
        "0-30": pytest.approx(10.10),
        "31-60": pytest.approx(50.50),
        "61-90": pytest.approx(90.90),
        ">90": pytest.approx(60.60),
    }
    assert [fila["id"] for fila in panel["cobrosPendientes"]] == [
        "91",
        "90",
        "61",
        "60",
        "31",
        "30",
    ]


def test_cobros_pendientes_top_diez_y_empate_por_id():
    certificaciones = [
        _certificacion(f"c{i:02d}", fecha=HOY - timedelta(days=i + 1), importe="100.00")
        for i in range(11)
    ]
    # Dos con la misma antigüedad: el orden estable desempata por id.
    certificaciones.append(_certificacion("c00b", fecha=HOY - timedelta(days=10), importe="100.00"))
    panel = hechos_panel(_datos(certificaciones=certificaciones), HOY)

    assert len(panel["cobrosPendientes"]) == 10
    assert panel["cobrosPendientes"][0]["id"] == "c10"
    assert panel["cobrosPendientes"][1]["id"] == "c00b"
    assert panel["cobrosPendientes"][2]["id"] == "c09"
    assert panel["cobrosPendientes"][-1]["diasEmitida"] == 3
    assert panel["cobros"]["totalPendiente"] == pytest.approx(1200.00)


# ---------------------------------------------------------------------------
# Trámites atascados
# ---------------------------------------------------------------------------


def test_tramites_atascados_solo_vivos_con_mas_de_sesenta_dias():
    licencias = [
        _licencia("61", estado="presentada", dias=61),
        _licencia("subsanacion", estado="subsanación", dias=61),
        _licencia("60", estado="presentada", dias=60),
        _licencia("concedida", estado="concedida", dias=100),
        _licencia("sin-fecha", estado="presentada", dias=None),
        _licencia("sin-estado", estado=None, dias=100),
    ]
    panel = hechos_panel(_datos(licencias=licencias), HOY)

    assert {fila["id"] for fila in panel["tramitesAtascados"]} == {
        "61",
        "subsanacion",
    }
    por_id = {fila["id"]: fila for fila in panel["tramitesAtascados"]}
    assert por_id["61"]["diasDesdeSolicitud"] == 61
    assert por_id["subsanacion"]["estado"] == "subsanación"


# ---------------------------------------------------------------------------
# Expedientes en obra sin acta
# ---------------------------------------------------------------------------


def test_en_obra_sin_acta_usa_la_fecha_del_acta_y_treinta_dias_exactos():
    expedientes = [
        _expediente("sin-acta", estado="en obra"),
        _expediente("acta-31", estado="en obra"),
        _expediente("acta-30", estado="en obra"),
        _expediente("acta-hoy", estado="en obra"),
        _expediente("terminado", estado="terminado"),
        _expediente("obra-antigua", estado="en obra"),
    ]
    actas = [
        _acta("a1", expediente_id="acta-31", fecha=HOY - timedelta(days=31)),
        _acta("a2", expediente_id="acta-30", fecha=HOY - timedelta(days=30)),
        _acta("a3", expediente_id="acta-hoy", fecha=HOY),
        # El acta se creó hoy pero su fecha es de hace 45 días: cuenta la fecha.
        _acta("a4", expediente_id="obra-antigua", fecha=HOY - timedelta(days=45)),
        _acta("a5", expediente_id="obra-antigua", fecha=HOY - timedelta(days=80)),
    ]
    hechos = hechos_expedientes(expedientes, actas, HOY)

    assert [fila["id"] for fila in hechos["enObraSinActa30d"]] == [
        "sin-acta",
        "obra-antigua",
        "acta-31",
    ]
    por_id = {fila["id"]: fila for fila in hechos["enObraSinActa30d"]}
    assert por_id["sin-acta"]["diasDesdeUltimaActa"] is None
    assert por_id["obra-antigua"]["diasDesdeUltimaActa"] == 45
    assert por_id["acta-31"]["diasDesdeUltimaActa"] == 31


# ---------------------------------------------------------------------------
# Indicadores deterministas
# ---------------------------------------------------------------------------


def test_indicadores_parte_del_dia_riesgos_y_plan_semanal():
    datos = _datos(
        expedientes=[
            _expediente("e1", estado="en obra"),
            _expediente("e2", estado="terminado"),
        ],
        clientes=[{"id": "cli"}],
        encargos=[
            _encargo("lead", estado="lead", importe="1000", probabilidad=50),
        ],
        certificaciones=[
            _certificacion("c1", fecha=HOY - timedelta(days=95), importe="700.00"),
        ],
        tareas=[
            _tarea("vencida", dias=-2),
            _tarea("hoy", dias=0),
            _tarea("semana", dias=7),
            _tarea("sin-fecha"),
        ],
        licencias=[_licencia("lic", estado="presentada", dias=61)],
    )
    panel = hechos_panel(datos, HOY)
    indicadores = panel["indicadores"]

    assert set(indicadores) == {"parteDelDia", "riesgos", "planSemanal"}

    parte = indicadores["parteDelDia"]
    assert parte["conteos"] == {
        "tareasVencidas": 1,
        "tareasHoy": 1,
        "tareas7d": 2,
        "cobrosPendientes": 1,
        "importePendiente": pytest.approx(700.00),
        "tramitesAtascados": 1,
        "encargosEnJuego": 1,
        "ponderadoEnJuego": 500,
    }
    assert [fila["id"] for fila in parte["tareasHoy"]] == ["hoy"]
    assert [fila["id"] for fila in parte["tareasVencidas"]] == ["vencida"]

    riesgos = indicadores["riesgos"]
    assert riesgos["conteos"]["tareasVencidas"] == 1
    assert riesgos["conteos"]["tareas7d"] == 2
    assert riesgos["conteos"]["cobrosMayor90"] == pytest.approx(700.00)
    assert riesgos["conteos"]["tramitesAtascados"] == 1
    assert riesgos["conteos"]["expedientesEnObraSinActa30d"] == 1
    assert riesgos["conteos"]["cargaAbierta"] == 4
    assert [fila["id"] for fila in riesgos["expedientesEnObraSinActa30d"]] == ["e1"]

    semana = indicadores["planSemanal"]
    assert semana["hoy"] == HOY.isoformat()
    assert semana["desde"] == HOY.isoformat()
    assert semana["hasta"] == (HOY + timedelta(days=7)).isoformat()
    assert semana["conteos"] == {
        "tareasVencidas": 1,
        "tareas7d": 2,
        "cobrosPendientes": 1,
        "tramitesAtascados": 1,
        "expedientesEnObraSinActa30d": 1,
    }


def test_indicadores_no_contienen_texto_generado_ni_propuestas():
    panel = hechos_panel(_datos(), HOY)
    prohibidas = {
        "texto",
        "resumen",
        "redaccion",
        "redacción",
        "propuesta",
        "propuestas",
        "mensaje",
        "instruccion",
        "instrucción",
        "instrucciones",
        "explicacion",
        "explicación",
        "recomendacion",
        "recomendación",
        "sugerencia",
        "origen",
    }
    claves = set(_claves(panel["indicadores"]))
    assert claves.isdisjoint(prohibidas), claves & prohibidas


# ---------------------------------------------------------------------------
# Asiento vacío, inyección de hoy y orden
# ---------------------------------------------------------------------------


def test_asiento_vacio_todo_a_cero_sin_none_inesperado():
    panel = hechos_panel(_datos(), HOY)

    assert panel["tarjetas"] == {
        "expedientes": 0,
        "enObra": 0,
        "clientes": 0,
        "encargosEnJuego": 0,
        "ponderado": 0,
    }
    assert panel["tareas"] == {
        "abiertas": 0,
        "vencidas": 0,
        "proximas7dias": 0,
        "sinFecha": 0,
        "enCurso": 0,
        "lista": [],
    }
    assert panel["cobros"] == {
        "emitidas": 0,
        "totalPendiente": 0.0,
        "antiguedad": {"0-30": 0.0, "31-60": 0.0, "61-90": 0.0, ">90": 0.0},
    }
    assert panel["certificacionesPorMes"] == []
    assert panel["encargos"] == {
        "enJuego": 0,
        "ganados": 0,
        "perdidos": 0,
        "tasaExito": None,
        "ponderado": 0,
        "propuestasSinRespuesta30d": [],
    }
    for clave in (
        "tareasVencidas",
        "tareas7d",
        "cobrosPendientes",
        "tramitesAtascados",
        "encargosTop",
        "enObraSinActa30d",
    ):
        assert panel[clave] == []
    assert panel["indicadores"]["parteDelDia"]["conteos"]["importePendiente"] == 0.0
    assert panel["indicadores"]["riesgos"]["conteos"]["cobrosMayor90"] == 0.0


def test_hoy_es_inyectable_y_no_depende_del_dia_del_sistema():
    datos = _datos(
        tareas=[_tarea("hoy", dias=0), _tarea("siete", dias=7)],
        certificaciones=[
            _certificacion("c", fecha=HOY, importe="100.00"),
        ],
    )
    mismo_dia = hechos_panel(datos, HOY)
    assert mismo_dia["tareas"]["vencidas"] == 0
    assert mismo_dia["tareas"]["proximas7dias"] == 2

    dia_siguiente = hechos_panel(datos, HOY + timedelta(days=1))
    assert [fila["id"] for fila in dia_siguiente["tareasVencidas"]] == ["hoy"]
    assert [fila["id"] for fila in dia_siguiente["tareas7d"]] == ["siete"]
    assert dia_siguiente["cobros"]["antiguedad"]["0-30"] == pytest.approx(100.00)


# ---------------------------------------------------------------------------
# API: contrato completo sobre las tablas de EX-04…EX-07
# ---------------------------------------------------------------------------


def _crear(client, token: str, coleccion: str, item: dict) -> dict:
    respuesta = client.post(f"/api/oficina/{coleccion}", json={"item": item}, headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]


def _panel(client, token: str, ruta: str = "/api/panel", params: dict | None = None):
    return client.get(ruta, headers=auth(token), params=params)


def _sembrar_panel(client, token: str, hoy: date) -> dict[str, dict]:
    cliente = _crear(client, token, "clientes", {"nombre": "Cliente panel"})
    en_obra = _crear(
        client,
        token,
        "expedientes",
        {
            "ref": "2026-PANEL-1",
            "titulo": "Obra en marcha",
            "estado": "en obra",
            "clienteId": cliente["id"],
        },
    )
    _crear(
        client,
        token,
        "expedientes",
        {"ref": "2026-PANEL-2", "titulo": "Obra terminada", "estado": "terminado"},
    )
    _crear(
        client,
        token,
        "expedientes",
        {"ref": "2026-PANEL-3", "titulo": "Sin estado"},
    )
    encargo_lead = _crear(
        client,
        token,
        "encargos",
        {"titulo": "Lead panel", "estado": "lead", "importe": 1000.50, "probabilidad": 33},
    )
    encargo_propuesta = _crear(
        client,
        token,
        "encargos",
        {
            "titulo": "Propuesta panel",
            "estado": "propuesta presentada",
            "importe": 2000,
            "probabilidad": 50,
        },
    )
    _crear(
        client,
        token,
        "encargos",
        {"titulo": "Ganado panel", "estado": "ganado", "importe": 10000, "probabilidad": 100},
    )
    _crear(
        client,
        token,
        "encargos",
        {"titulo": "Perdido panel", "estado": "perdido", "importe": 10000, "probabilidad": 100},
    )

    tarea_vencida = _crear(
        client,
        token,
        "tareas",
        {
            "titulo": "Tarea vencida panel",
            "vence": (hoy - timedelta(days=3)).isoformat(),
            "estado": "pendiente",
        },
    )
    _crear(
        client,
        token,
        "tareas",
        {"titulo": "Tarea de hoy panel", "vence": hoy.isoformat(), "estado": "pendiente"},
    )
    _crear(
        client,
        token,
        "tareas",
        {
            "titulo": "Tarea de la semana panel",
            "vence": (hoy + timedelta(days=5)).isoformat(),
            "estado": "en_curso",
        },
    )
    _crear(
        client,
        token,
        "tareas",
        {"titulo": "Tarea sin fecha panel", "estado": "pendiente"},
    )
    _crear(
        client,
        token,
        "tareas",
        {
            "titulo": "Tarea hecha panel",
            "vence": (hoy - timedelta(days=9)).isoformat(),
            "estado": "hecha",
        },
    )

    emitida_hoy = _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "P-1",
            "fecha": hoy.isoformat(),
            "importe": 100.10,
            "estado": "emitida",
            "expedienteId": en_obra["id"],
        },
    )
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "P-2",
            "fecha": (hoy - timedelta(days=45)).isoformat(),
            "importe": 500.50,
            "estado": "emitida",
            "expedienteId": en_obra["id"],
        },
    )
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "P-3",
            "fecha": (hoy - timedelta(days=95)).isoformat(),
            "importe": 1000.00,
            "estado": "emitida",
            "expedienteId": en_obra["id"],
        },
    )
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "P-4",
            "fecha": hoy.isoformat(),
            "importe": 700.00,
            "estado": "cobrada",
            "expedienteId": en_obra["id"],
        },
    )

    atascada = _crear(
        client,
        token,
        "licencias",
        {
            "expedienteId": en_obra["id"],
            "tramite": "Licencia panel",
            "estado": "presentada",
            "fechaSolicitud": (hoy - timedelta(days=61)).isoformat(),
        },
    )
    _crear(
        client,
        token,
        "licencias",
        {
            "expedienteId": en_obra["id"],
            "tramite": "Licencia al límite",
            "estado": "presentada",
            "fechaSolicitud": (hoy - timedelta(days=60)).isoformat(),
        },
    )
    _crear(
        client,
        token,
        "licencias",
        {
            "expedienteId": en_obra["id"],
            "tramite": "Licencia concedida",
            "estado": "concedida",
            "fechaSolicitud": (hoy - timedelta(days=100)).isoformat(),
        },
    )
    _crear(
        client,
        token,
        "actas",
        {
            "fecha": (hoy - timedelta(days=31)).isoformat(),
            "expedienteId": en_obra["id"],
            "tipo": "seguimiento",
            "resumen": "Acta de seguimiento",
        },
    )

    return {
        "cliente": cliente,
        "en_obra": en_obra,
        "encargo_lead": encargo_lead,
        "encargo_propuesta": encargo_propuesta,
        "tarea_vencida": tarea_vencida,
        "emitida_hoy": emitida_hoy,
        "atascada": atascada,
    }


def test_ruta_panel_devuelve_todas_las_tarjetas_y_hechos_al_centimo(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    hoy = datetime.now(UTC).date()
    ids = _sembrar_panel(client, token, hoy)

    respuesta = _panel(client, token)
    assert respuesta.status_code == 200, respuesta.text
    panel = respuesta.json()

    assert panel["ok"] is True
    assert panel["hoy"] == hoy.isoformat()
    assert panel["tarjetas"] == {
        "expedientes": 3,
        "enObra": 1,
        "clientes": 1,
        "encargosEnJuego": 2,
        "ponderado": 1330,
    }

    # 1000,50 × 33 / 100 → 330,165 → 330; 2000 × 50 % → 1000.
    assert [fila["id"] for fila in panel["encargosTop"]] == [
        ids["encargo_propuesta"]["id"],
        ids["encargo_lead"]["id"],
    ]
    assert panel["encargos"]["tasaExito"] == 50
    assert panel["encargos"]["ganados"] == 1
    assert panel["encargos"]["perdidos"] == 1

    assert panel["tareas"]["abiertas"] == 4
    assert panel["tareas"]["vencidas"] == 1
    assert panel["tareas"]["proximas7dias"] == 2
    assert panel["tareas"]["sinFecha"] == 1
    assert panel["tareas"]["lista"][0]["id"] == ids["tarea_vencida"]["id"]
    assert panel["tareas"]["lista"][0]["vencida"] is True
    assert panel["tareas"]["lista"][-1]["vence"] is None

    assert panel["cobros"]["emitidas"] == 3
    assert panel["cobros"]["totalPendiente"] == pytest.approx(1600.60, abs=1e-9)
    assert panel["cobros"]["antiguedad"] == {
        "0-30": pytest.approx(100.10),
        "31-60": pytest.approx(500.50),
        "61-90": pytest.approx(0.0),
        ">90": pytest.approx(1000.00),
    }
    assert [fila["numero"] for fila in panel["cobrosPendientes"]] == ["P-3", "P-2", "P-1"]
    assert panel["cobrosPendientes"][0]["expediente"] == "2026-PANEL-1 · Obra en marcha"

    mes_actual = datetime.now(UTC).strftime("%Y-%m")
    por_mes = {fila["mes"]: fila for fila in panel["certificacionesPorMes"]}
    assert por_mes[mes_actual]["cobradas"] == pytest.approx(700.00)
    assert por_mes[mes_actual]["emitidas"] == pytest.approx(100.10)

    assert [fila["id"] for fila in panel["tramitesAtascados"]] == [ids["atascada"]["id"]]
    assert panel["tramitesAtascados"][0]["diasDesdeSolicitud"] == 61

    assert [fila["id"] for fila in panel["enObraSinActa30d"]] == [ids["en_obra"]["id"]]
    assert panel["enObraSinActa30d"][0]["diasDesdeUltimaActa"] == 31


def test_ruta_panel_numeros_json_no_cadenas_y_sin_asiento(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    _sembrar_panel(client, token, datetime.now(UTC).date())
    panel = _panel(client, token).json()

    for valor in panel["tarjetas"].values():
        assert isinstance(valor, (int, float)) and not isinstance(valor, bool)

    assert isinstance(panel["cobros"]["totalPendiente"], float)
    for valor in panel["cobros"]["antiguedad"].values():
        assert isinstance(valor, float)
    for fila in panel["cobrosPendientes"]:
        assert isinstance(fila["importe"], (int, float))
        assert isinstance(fila["diasEmitida"], int)
    for fila in panel["encargosTop"]:
        assert isinstance(fila["importe"], (int, float))
        assert isinstance(fila["ponderado"], int)
        assert isinstance(fila["probabilidad"], int)
    for fila in panel["certificacionesPorMes"]:
        assert isinstance(fila["cobradas"], float)
        assert isinstance(fila["emitidas"], float)

    crudo = json.dumps(panel)
    assert "asiento_id" not in crudo
    assert "asientoId" not in crudo


def test_alias_api_estado_devuelve_el_mismo_cuerpo(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    _sembrar_panel(client, token, datetime.now(UTC).date())

    panel = _panel(client, token, "/api/panel")
    estado = _panel(client, token, "/api/estado")

    assert panel.status_code == 200
    assert estado.status_code == 200
    assert panel.json()["tarjetas"] == estado.json()["tarjetas"]
    assert panel.json()["tareas"] == estado.json()["tareas"]
    assert panel.json()["encargosTop"] == estado.json()["encargosTop"]
    assert set(panel.json()) == set(estado.json())


def test_ruta_panel_es_solo_get_y_no_escribe(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    _sembrar_panel(client, token, datetime.now(UTC).date())
    antes = {
        tabla: contar(tabla)
        for tabla in (
            "expedientes",
            "clientes",
            "encargos",
            "tareas",
            "certificaciones",
            "licencias",
            "actas",
        )
    }

    for ruta in ("/api/panel", "/api/estado"):
        for metodo in ("post", "put", "patch", "delete"):
            respuesta = getattr(client, metodo)(ruta, headers=auth(token))
            assert respuesta.status_code in (404, 405), (ruta, metodo, respuesta.text)
    assert {
        tabla: contar(tabla)
        for tabla in (
            "expedientes",
            "clientes",
            "encargos",
            "tareas",
            "certificaciones",
            "licencias",
            "actas",
        )
    } == antes


def test_panel_deja_economia_a_ex13_y_la_ia_a_ex17(
    client, escenario_oficina, sin_llm
):
    token = escenario_oficina.a_gestor_token
    # EX-13 implementa el panel y la política de precio; EX-17 aporta las
    # skills. El panel de EX-08 no duplica ninguna de las dos cosas.
    assert client.get("/api/panel-precio", headers=auth(token)).status_code == 200
    assert client.get("/api/politica-precio", headers=auth(token)).status_code == 200
    respuesta = client.post(
        "/api/ia/skill",
        json={"vista": "Panel", "skill": "parte-dia"},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["llm"] is False
    assert respuesta.json()["aviso"]


def test_panel_get_no_escribe_en_el_ledger(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    _sembrar_panel(client, token, datetime.now(UTC).date())
    antes = len(filas_ledger())

    assert _panel(client, token).status_code == 200
    assert _panel(client, token, "/api/estado").status_code == 200
    assert len(filas_ledger()) == antes
