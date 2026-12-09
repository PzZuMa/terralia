"""EX-13 · especificación ejecutable del motor económico y sus endpoints.

Se fija aquí, antes de implementar, todo lo derivado de la fuente anterior:

* el **dataset dorado** (37,50 / 50 / 57,69) al céntimo, incluido ``ssPct=0``,
  el equipo vacío y la regla del tercio de los socios;
* honorarios ``H = CD / (1 − CE − BB)`` con sus avisos y el 400
  ``PORCENTAJES_INVALIDOS``;
* la semilla del plan (equipo, ventas, cuentas A/B/D, tesorería a 12 meses,
  honorarios con 7 fases y propuesta) y las fórmulas derivadas de ventas,
  presupuesto, tesorería, cronograma y productividad;
* el panel de precio (hora cobrada, semáforo, DSO, concentración, provisión,
  coste de licitación, plan vs real y previstas vs consumidas);
* la persistencia del plan (GET sin mutar; PUT guarda y recalcula) y las
  propuestas de honorarios.

Los valores esperados viven también en ``economia_dorada.py`` como dato de
contrato reutilizable.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from economia_dorada import (
    DOCUMENTO_CALCULO,
    EQUIPO_DORADO,
    HONORARIOS_EJEMPLO,
    VALORES_DORADOS,
    VALORES_HONORARIOS,
)
from ex05_soporte import auth

from app.services.economia import (
    calcular_equipo,
    calcular_honorarios,
    calcular_presupuesto,
    calcular_tesoreria,
    calcular_ventas,
    gantt_fases,
    kpi_productividad,
    panel_precio,
    politica_desde,
    semilla_economia,
)

SEMILLA_HOY = datetime.now(UTC)


# ---------------------------------------------------------------------------
# Helpers de siembra por la API
# ---------------------------------------------------------------------------


def _crear(client, token: str, coleccion: str, item: dict) -> dict:
    respuesta = client.post(
        f"/api/oficina/{coleccion}", json={"item": item}, headers=auth(token)
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]


def _put_plan(client, token: str, documento: dict) -> dict:
    respuesta = client.put(
        "/api/economia", json={"economia": documento}, headers=auth(token)
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def _iso(dias: int) -> str:
    return (datetime.now(UTC).date() - timedelta(days=dias)).isoformat()


def _crear_hora(client, token: str, minutos: int, **campos) -> dict:
    respuesta = client.post(
        "/api/horas",
        json={"minutos": minutos, **campos},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["hora"]


# ---------------------------------------------------------------------------
# Motor puro: equipo dorado
# ---------------------------------------------------------------------------


def test_equipo_dorado_sale_al_centimo():
    equipo = calcular_equipo(EQUIPO_DORADO)

    assert equipo["costeSocios"] == VALORES_DORADOS["costeSocios"]
    assert equipo["costeColab"] == VALORES_DORADOS["costeColab"]
    assert equipo["costeAdmin"] == VALORES_DORADOS["costeAdmin"]
    assert equipo["costesDirectos"] == VALORES_DORADOS["costesDirectos"]
    assert equipo["horasDirectas"] == VALORES_DORADOS["horasDirectas"]
    assert equipo["costeHoraDirecto"] == VALORES_DORADOS["costeHoraDirecto"]

    # El tercio de los socios queda fuera del coste y de las horas directas.
    assert equipo["socios"][0]["horas"] == 1200
    assert equipo["socios"][0]["coste"] == 60000
    assert equipo["socios"][0]["ss"] == 0
    assert equipo["colab"][0]["ss"] == 10500
    assert equipo["colab"][0]["coste"] == 42500
    assert equipo["admin"][0]["coste"] == 32400

    politica = politica_desde(EQUIPO_DORADO, 25, 10)
    assert politica["sueloHora"] == VALORES_DORADOS["sueloHora"]
    assert politica["minimoHora"] == VALORES_DORADOS["minimoHora"]
    assert "aviso" not in politica


def test_ss_pct_cero_se_respeta_y_equipo_vacio_avisa_sin_inventar():
    equipo0 = calcular_equipo(
        {"reglas": {"ssPct": 0}, "equipo": EQUIPO_DORADO["equipo"]}
    )
    # 0 es un valor, no un campo ausente.
    assert equipo0["costeColab"] == 32000
    assert equipo0["colab"][0]["ss"] == 0

    vacio = calcular_equipo({"reglas": {}, "equipo": []})
    assert vacio["costeHoraDirecto"] is None

    politica = politica_desde({"equipo": []}, 25, 10)
    assert politica["sueloHora"] is None
    assert politica["minimoHora"] is None
    assert politica["aviso"]


def test_no_numericos_cuentan_cero_y_el_redondeo_es_el_del_contrato():
    equipo = calcular_equipo(
        {
            "reglas": {"ssPct": "no-numérico"},
            "equipo": [
                {
                    "categoria": "colaborador",
                    "brutoAnual": "30000",
                    "bonificacion": None,
                    "horasAnio": "1400",
                },
                {
                    "categoria": "colaborador",
                    "brutoAnual": 1,
                    "bonificacion": 0,
                    "horasAnio": 3,
                },
            ],
        }
    )
    # 30000·0 SS + 0 bono; 1/3 = 0,33 €/h con dos decimales.
    assert equipo["filas"][0]["ss"] == 0
    assert equipo["filas"][0]["coste"] == 30000.0
    assert equipo["costeColab"] == 30001.0
    assert equipo["filas"][1]["costeHora"] == 0.33


# ---------------------------------------------------------------------------
# Honorarios
# ---------------------------------------------------------------------------


def test_honorarios_del_contrato_y_sus_avisos():
    resultado = calcular_honorarios({"honorarios": HONORARIOS_EJEMPLO})
    assert resultado["cd"] == VALORES_HONORARIOS["cd"]
    assert resultado["h"] == VALORES_HONORARIOS["h"]
    assert resultado["ceE"] == VALORES_HONORARIOS["ceE"]
    assert resultado["bbE"] == VALORES_HONORARIOS["bbE"]
    assert resultado["horasTotales"] == VALORES_HONORARIOS["horasTotales"]
    assert resultado["costeHoraMedio"] == VALORES_HONORARIOS["costeHoraMedio"]
    assert resultado["suelo"] == VALORES_HONORARIOS["sueloNegociacion"]
    assert resultado["colchon"] == VALORES_HONORARIOS["horasColchon"]
    assert resultado["avisos"] == []

    # BB < 10 % avisa; sin horas también.
    flaco = calcular_honorarios(
        {
            "honorarios": {
                "porcentajes": {"cd": 40, "ce": 30, "bb": 5},
                "fases": HONORARIOS_EJEMPLO["fases"],
            }
        }
    )
    assert any("10%" in aviso for aviso in flaco["avisos"])

    sin_horas = calcular_honorarios(
        {"honorarios": {"porcentajes": {"ce": 30, "bb": 30}}}
    )
    assert sin_horas["h"] == 0
    assert any("Sin horas" in aviso for aviso in sin_horas["avisos"])


def test_endpoint_honorarios_calcula_y_rechaza_porcentajes_invalidos(
    client, escenario_ex05
):
    headers = auth(escenario_ex05.a_gestor_token)
    respuesta = client.post(
        "/api/economia/honorarios", json=HONORARIOS_EJEMPLO, headers=headers
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["fases"][0]["nombre"] == "Proyecto"
    assert cuerpo["fases"][0]["lineas"][0]["horas"] == 400
    assert cuerpo["fases"][0]["lineas"][0]["coste"] == 8000
    assert cuerpo["resumen"] == {
        "horasTotales": 400.0,
        "costeDirecto": 8000.0,
        "honorarios": 20000.0,
        "costeEstructural": 6000.0,
        "beneficioBruto": 6000.0,
        "costeHoraMedio": 20.0,
        "sueloNegociacion": 14000.0,
        "horasColchon": 300.0,
    }
    assert cuerpo["avisos"] == []

    invalido = client.post(
        "/api/economia/honorarios",
        json={
            "porcentajes": {"cd": 40, "ce": 50, "bb": 45},
            "fases": [],
        },
        headers=headers,
    )
    assert invalido.status_code == 400
    assert invalido.json() == {
        "ok": False,
        "error": "PORCENTAJES_INVALIDOS",
        "detalle": "CE+BB debe quedar por debajo de 95%.",
    }

    # Justo en el límite también se rechaza.
    limite = client.post(
        "/api/economia/honorarios",
        json={"porcentajes": {"ce": 50, "bb": 45}, "fases": []},
        headers=headers,
    )
    assert limite.status_code == 400
    assert limite.json()["error"] == "PORCENTAJES_INVALIDOS"


# ---------------------------------------------------------------------------
# Ventas, presupuesto, tesorería, cronograma y KPI
# ---------------------------------------------------------------------------


def test_ventas_presupuesto_y_tesoreria_derivados():
    ventas = calcular_ventas(DOCUMENTO_CALCULO)
    assert ventas["contratado"] == 10000.0
    assert ventas["ponderado"] == 2000.0
    assert ventas["total"] == 12000.0
    assert ventas["gastos"] == 500.0
    assert ventas["neto"] == 11500.0

    presupuesto = calcular_presupuesto(DOCUMENTO_CALCULO)
    assert presupuesto["A"] == 43000.0
    assert presupuesto["B"] == 10000.0
    assert presupuesto["C"] == 33000.0
    assert presupuesto["D"] == 24060.0
    assert presupuesto["E"] == 8940.0
    assert presupuesto["pctB"] == 23.3
    assert presupuesto["pctD"] == 56.0
    assert presupuesto["pctC"] == 76.7
    assert presupuesto["pctE"] == 20.8

    tesoreria = calcular_tesoreria(DOCUMENTO_CALCULO)
    assert len(tesoreria["meses"]) == 12
    assert tesoreria["totalGastos"] == 1000.0
    assert tesoreria["totalIngresos"] == 5000.0
    assert tesoreria["minimo"] == -1000.0
    assert tesoreria["rojos"] == 5
    assert tesoreria["meses"][0]["beneficio"] == -1000.0
    assert tesoreria["meses"][5]["beneficio"] == 5000.0
    assert tesoreria["meses"][11]["acumulado"] == 4000.0


def test_cronograma_encadenado_desde_el_uno_de_enero():
    cronograma = gantt_fases(
        {
            "anyo": 2026,
            "honorarios": {
                "fases": [
                    {"nombre": "A", "semanas": 2},
                    {"nombre": "B", "semanas": 16},
                ]
            },
        }
    )
    assert cronograma["inicio"] == "2026-01-01"
    assert cronograma["totalSemanas"] == 18
    assert cronograma["meses"] == 5
    assert cronograma["filas"][0]["inicioSem"] == 0
    assert cronograma["filas"][1]["inicioSem"] == 2
    assert cronograma["filas"][1]["semanaInicio"] == 3
    assert cronograma["filas"][1]["semanaFin"] == 18
    assert cronograma["filas"][0]["pctInicio"] == 0.0
    assert cronograma["filas"][0]["pctAncho"] == 11.11

    vacio = gantt_fases({"honorarios": {"fases": []}})
    assert vacio["filas"] == []
    assert vacio["totalSemanas"] == 0
    assert vacio["aviso"]


def test_kpi_productividad_derivado_sin_objetivos_inventados():
    kpi = kpi_productividad(
        DOCUMENTO_CALCULO,
        apuntes=[
            {"tipo": "ingreso", "fecha": "2026-02-01", "importe": 5000},
            {"tipo": "gasto", "fecha": "2026-03-01", "importe": 1200},
            {"tipo": "ingreso", "fecha": "2025-12-31", "importe": 9999},
        ],
    )
    assert kpi["horasDirectas"] == 2200
    assert kpi["horasTotales"] == 4200
    assert kpi["costeHoraDirecto"] == 37.5
    assert kpi["estructuraPct"] == 56.0
    assert kpi["margenPct"] == 20.8
    assert kpi["reales"] == 5000
    assert kpi["gastosReales"] == 1200
    assert kpi["tesoreriaRojos"] == 5
    assert kpi["tesoreriaMinimo"] == -1000.0
    assert kpi["ingresoPorHoraDirecta"] == 20
    assert kpi["planIngresos"] == 43000.0
    assert kpi["planEstructura"] == 24060.0


# ---------------------------------------------------------------------------
# Plan económico: semilla, GET sin mutar y PUT persistente
# ---------------------------------------------------------------------------


def test_semilla_del_plan_es_la_del_contrato():
    semilla = semilla_economia(2026)
    assert semilla["anyo"] == 2026
    assert semilla["reglas"] == {"ssPct": 0.33, "fraccionDGSocios": 1 / 3}
    assert [fila["rol"] for fila in semilla["equipo"]] == [
        "Socio 1",
        "Socio 2",
        "Arquitecto responsable",
        "Arquitecto",
        "Estudiante en prácticas",
        "Administración / dirección general",
    ]
    assert [fila["categoria"] for fila in semilla["equipo"]] == [
        "socio",
        "socio",
        "colaborador",
        "colaborador",
        "colaborador",
        "admin",
    ]
    assert [fila["horasAnio"] for fila in semilla["equipo"]] == [
        1800,
        1800,
        1800,
        1800,
        500,
        1800,
    ]
    assert [fila["linea"] for fila in semilla["ventas"]] == [
        "Proyectos",
        "Direcciones de obra",
        "Otros trabajos",
    ]
    grupos = [fila["grupo"] for fila in semilla["presupuesto"]]
    assert grupos.count("A") == 3
    assert grupos.count("B") == 8
    assert grupos.count("D") == 19
    assert semilla["presupuesto"][0] == {
        "grupo": "A",
        "cuenta": "705",
        "concepto": "Proyectos",
        "importe": 0,
    }
    assert semilla["presupuesto"][-1]["concepto"] == "Amortizaciones"
    assert len(semilla["tesoreria"]["gastos"]) == 12
    assert len(semilla["tesoreria"]["ingresos"]) == 4
    assert len(semilla["honorarios"]["fases"]) == 7
    assert semilla["honorarios"]["porcentajes"] == {"cd": 40, "ce": 30, "bb": 30}
    assert [fase["semanas"] for fase in semilla["honorarios"]["fases"]] == [
        1,
        2,
        8,
        16,
        16,
        52,
        2,
    ]
    assert set(semilla["propuesta"]) == {
        "exclusiones",
        "formaPago",
        "validez",
        "observaciones",
    }


def test_get_del_plan_devuelve_la_semilla_sin_persistir(client, escenario_ex05):
    from oficina_soporte import contar

    headers = auth(escenario_ex05.a_gestor_token)
    respuesta = client.get("/api/economia", headers=headers)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert cuerpo["sembrado"] is True
    assert cuerpo["economia"]["anyo"] == datetime.now(UTC).year
    assert len(cuerpo["economia"]["equipo"]) == 6
    assert cuerpo["calculado"]["equipo"]["costeHoraDirecto"] == 0.0
    assert cuerpo["calculado"]["cronograma"]["totalSemanas"] == 97
    assert cuerpo["calculado"]["tesoreria"]["rojos"] == 0
    assert cuerpo["calculado"]["tesoreria"]["minimo"] == 0.0
    # El GET no escribe: la semilla se persiste en el primer PUT.
    assert contar("economia") == 0


def test_put_del_plan_guarda_reemplaza_y_recalcula(client, escenario_ex05):
    from oficina_soporte import contar

    headers = auth(escenario_ex05.a_gestor_token)
    guardado = _put_plan(client, escenario_ex05.a_gestor_token, DOCUMENTO_CALCULO)
    assert guardado["sembrado"] is False
    assert guardado["economia"] == DOCUMENTO_CALCULO
    assert guardado["calculado"]["ventas"]["neto"] == 11500.0
    assert guardado["calculado"]["presupuesto"]["E"] == 8940.0
    assert contar("economia") == 1

    leido = client.get("/api/economia", headers=headers).json()
    assert leido["sembrado"] is False
    assert leido["economia"] == DOCUMENTO_CALCULO
    assert leido["calculado"] == guardado["calculado"]

    # El PUT reemplaza el documento entero, como el contrato anterior.
    reemplazo = {"anyo": 2026, "equipo": []}
    _put_plan(client, escenario_ex05.a_gestor_token, reemplazo)
    assert client.get("/api/economia", headers=headers).json()["economia"] == reemplazo
    assert contar("economia") == 1

    # El asiento B no ve el documento de A.
    b = client.get(
        "/api/economia", headers=auth(escenario_ex05.b_gestor_token)
    ).json()
    assert b["sembrado"] is True
    assert b["economia"] != reemplazo


def test_put_del_plan_invalido_responde_economia_invalida(client, escenario_ex05):
    headers = auth(escenario_ex05.a_gestor_token)
    for cuerpo in ({}, {"economia": []}, {"economia": "texto"}, {"economia": None}):
        respuesta = client.put("/api/economia", json=cuerpo, headers=headers)
        assert respuesta.status_code == 400, (cuerpo, respuesta.text)
        assert respuesta.json() == {"ok": False, "error": "ECONOMIA_INVALIDA"}


# ---------------------------------------------------------------------------
# Panel de precio
# ---------------------------------------------------------------------------


def _sembrar_panel(client, token: str) -> dict:
    _put_plan(client, token, DOCUMENTO_CALCULO)
    politica = client.post(
        "/api/politica-precio",
        json={"ssPct": 0.35, "fraccionDGSocios": 1 / 3, "ce": 25, "bb": 10},
        headers=auth(token),
    )
    assert politica.status_code == 200, politica.text
    assert politica.json()["politicaPrecio"]["sueloHora"] == 50.0
    assert politica.json()["politicaPrecio"]["minimoHora"] == 57.69

    cliente = _crear(client, token, "clientes", {"nombre": "Cliente Panel"})
    e1 = _crear(
        client,
        token,
        "expedientes",
        {
            "ref": "PANEL-1",
            "titulo": "Obra panel 1",
            "estado": "en obra",
            "clienteId": cliente["id"],
            "horasPrevistas": 10,
        },
    )
    e2 = _crear(
        client,
        token,
        "expedientes",
        {
            "ref": "PANEL-2",
            "titulo": "Obra panel 2",
            "estado": "en obra",
            "clienteId": cliente["id"],
            "horasPrevistas": 1.25,
        },
    )
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "1",
            "fecha": _iso(60),
            "expedienteId": e1["id"],
            "importe": 10000,
            "estado": "cobrada",
            "fechaEmision": _iso(60),
            "fechaCobro": _iso(30),
        },
    )
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "2",
            "fecha": _iso(45),
            "expedienteId": e1["id"],
            "importe": 5000,
            "estado": "emitida",
            "fechaEmision": _iso(45),
        },
    )
    # 16 h directas: 600 + 300 en E1, 60 en E2; 2 h estructurales.
    _crear_hora(client, token, 600, expedienteId=e1["id"], fase="obra")
    _crear_hora(client, token, 300, expedienteId=e1["id"], fase="mediciones")
    _crear_hora(client, token, 60, expedienteId=e2["id"], fase="obra")
    _crear_hora(client, token, 120, tipo="estructural", fase="oficina")
    _crear(
        client,
        token,
        "encargos",
        {
            "titulo": "Licitación panel",
            "estado": "lead",
            "importe": 1000,
            "probabilidad": 50,
            "horasEstimadas": 10,
        },
    )
    _crear(
        client,
        token,
        "apuntes",
        {
            "fecha": date.today().isoformat(),
            "tipo": "ingreso",
            "categoria": "Proyectos",
            "concepto": "Factura panel",
            "importe": 5000,
        },
    )
    return {"e1": e1, "e2": e2, "cliente": cliente}


def test_panel_de_precio_con_dso_de_treinta_dias(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    sembrado = _sembrar_panel(client, token)

    respuesta = client.get("/api/panel-precio", headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    panel = respuesta.json()

    assert panel["horaCobrada"] == 625.0
    assert panel["sueloHora"] == 50.0
    assert panel["minimoHora"] == 57.69
    assert panel["semaforo"] == "verde"
    assert panel["dso"] == 30
    assert panel["provisionImpagos"] == 5000.0
    assert panel["costeAdministracion"] == 75
    assert panel["horasMedicion"] == 300

    assert panel["cargasSocio"]["gestor-ex05"] == {
        "directas": 960,
        "estructurales": 120,
    }
    assert panel["concentracion"] == [
        {"cliente": "Cliente Panel", "importe": 10000.0, "pct": 100.0}
    ]
    assert panel["alertaConcentracion"][0]["cliente"] == "Cliente Panel"

    licitacion = panel["costeLicitacion"][0]
    assert licitacion["titulo"] == "Licitación panel"
    assert licitacion["horasEstimadas"] == 10.0
    assert licitacion["coste"] == 375
    assert licitacion["importe"] == 1000.0
    assert licitacion["compensa"] is True

    previstas = panel["previstasVsConsumidas"]
    assert previstas["PANEL-1"] == {
        "previstas": 10.0,
        "consumidas": 15.0,
        "desviacionPct": 50.0,
        "aviso": "100%",
    }
    assert previstas["PANEL-2"] == {
        "previstas": 1.25,
        "consumidas": 1.0,
        "desviacionPct": -20.0,
        "aviso": "80%",
    }

    proyectos = next(
        fila for fila in panel["planVsReal"] if fila["partida"] == "Proyectos"
    )
    assert proyectos["previsto"] == 43000.0
    assert proyectos["real"] == 5000
    assert proyectos["desviacion"] == -88.4

    # La última foto se guarda una sola vez por asiento.
    from oficina_soporte import contar

    assert contar("panel_precio") == 1
    segunda = client.get("/api/panel-precio", headers=auth(token)).json()
    assert segunda["dso"] == 30
    assert contar("panel_precio") == 1
    assert sembrado["e1"]["horasPrevistas"] == 10


def test_panel_precio_puro_no_depende_de_la_persistencia():
    panel = panel_precio(
        documento=DOCUMENTO_CALCULO,
        politica=None,
        horas=[],
        certificaciones=[],
        expedientes=[],
        clientes=[],
        encargos=[],
        apuntes=[],
        hoy=date(2026, 10, 22),
    )
    assert panel["horaCobrada"] is None
    assert panel["dso"] is None
    assert panel["semaforo"] is None
    # Sin política se usa el coste/hora del plan; sin horas estructurales el
    # coste de administración es 0 (no se inventa).
    assert panel["costeAdministracion"] == 0
    assert panel["concentracion"] == []
    assert panel["provisionImpagos"] == 0.0
    assert panel["previstasVsConsumidas"] == {}


# ---------------------------------------------------------------------------
# Propuestas de honorarios
# ---------------------------------------------------------------------------


def test_propuestas_crud_con_gate_humano(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    headers = auth(token)
    item = {
        "titulo": "Propuesta 400 h",
        "horas": 400,
        "costeDirecto": 8000,
        "honorarios": 20000,
        "costeEstructural": 6000,
        "beneficioBruto": 6000,
        "sueloNegociacion": 14000,
        "estado": "borrador",
    }
    creada = client.post(
        "/api/economia/honorarios/propuestas", json={"item": item}, headers=headers
    )
    assert creada.status_code == 200, creada.text
    propuesta = creada.json()["propuesta"]
    assert propuesta["titulo"] == item["titulo"]
    assert propuesta["estado"] == "borrador"
    assert propuesta["honorarios"] == 20000.0

    listado = client.get(
        "/api/economia/honorarios/propuestas", headers=headers
    ).json()
    assert [fila["id"] for fila in listado["propuestas"]] == [propuesta["id"]]

    editada = client.put(
        f"/api/economia/honorarios/propuestas/{propuesta['id']}",
        json={"item": {"estado": "presentada", "titulo": "Propuesta revisada"}},
        headers=headers,
    )
    assert editada.status_code == 200, editada.text
    assert editada.json()["propuesta"]["estado"] == "presentada"
    assert editada.json()["propuesta"]["titulo"] == "Propuesta revisada"
    assert editada.json()["propuesta"]["honorarios"] == 20000.0

    # Sin cabecera de confirmación el gate humano (EX-03) responde 428.
    sin_gate = client.delete(
        f"/api/economia/honorarios/propuestas/{propuesta['id']}", headers=headers
    )
    assert sin_gate.status_code == 428
    assert sin_gate.json()["error"] == "HUMAN_GATE_CONFIRMACION"
    assert sin_gate.json()["modulo"] == "economia"

    borrada = client.delete(
        f"/api/economia/honorarios/propuestas/{propuesta['id']}",
        headers={**headers, "X-Confirmar": "SI"},
    )
    assert borrada.status_code == 200, borrada.text
    assert borrada.json()["borrado"] == propuesta["id"]
    assert (
        client.get("/api/economia/honorarios/propuestas", headers=headers).json()[
            "propuestas"
        ]
        == []
    )

    inexistente = client.put(
        "/api/economia/honorarios/propuestas/00000000-0000-4000-8000-000000000000",
        json={"item": {"titulo": "x"}},
        headers=headers,
    )
    assert inexistente.status_code == 404
    assert inexistente.json()["error"] == "PROPUESTA_NO_EXISTE"


def test_propuesta_invalida_no_se_guarda(client, escenario_ex05):
    headers = auth(escenario_ex05.a_gestor_token)
    for item in (
        {"titulo": "   "},
        {"titulo": "x", "estado": "inventado"},
        {"titulo": "x", "horas": "muchas"},
    ):
        respuesta = client.post(
            "/api/economia/honorarios/propuestas",
            json={"item": item},
            headers=headers,
        )
        assert respuesta.status_code in (400, 422), (item, respuesta.text)
        if respuesta.status_code == 400:
            assert respuesta.json()["ok"] is False

    from oficina_soporte import contar

    assert contar("honorarios") == 0
