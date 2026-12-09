"""Contrato de la organización virtual (EX-20).

Porta la especificación ejecutable del sistema anterior (organización y
estrés) a la pila nueva. El ciclo se ejecuta en proceso (decisión del paquete:
sin Arq/Redis) con el lock y la cola en PostgreSQL; el contrato de Grok se
prueba con el servidor xAI falso de ``organizacion_soporte``.

Este módulo importa los servicios de forma perezosa para que la fase roja
pueda recolectarse y los fallos se vean como rutas 404 / tablas ausentes.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from organizacion_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    CLAVE_XAI,
    MODELO_XAI,
    auth,
    peticion,
)

# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


@contextmanager
def sesion(asiento_id: uuid.UUID = ASIENTO_A):
    from app.database.base import SessionLocal
    from app.database.rls import apply_tenant_context

    db = SessionLocal()
    try:
        apply_tenant_context(db, asiento_id)
        yield db
    finally:
        db.close()


def _runner():
    from app.services.organizacion import runner

    return runner


def _servicio():
    from app.services.organizacion import servicio

    return servicio


def _bandeja():
    from app.services.organizacion import bandeja

    return bandeja


def _aprendizaje():
    from app.services.organizacion import aprendizaje

    return aprendizaje


def _modelos():
    from app.models import organizacion_ex20

    return organizacion_ex20


def _usuario(db, escenario):
    from app.models.user import User

    return db.get(User, escenario.a_gestor_id)


def ejecutar(escenario, *, ahora=None, forzar=True, departamento=None, max_llamadas=None):
    with sesion() as db:
        return _runner().ejecutar_ciclo_sincrono(
            db,
            ASIENTO_A,
            _usuario(db, escenario),
            forzar=forzar,
            solo_departamento=departamento,
            ahora=ahora,
            max_llamadas=max_llamadas,
        )


def resumen_api(client, escenario, token=None):
    return peticion(
        client,
        token or escenario.tokens["gestor"],
        "GET",
        "/api/organizacion",
    )


def claves(informe):
    return [
        tarea["clave"]
        for departamento in informe["departamentos"]
        for tarea in departamento["tareas"]
    ]


# ---------------------------------------------------------------------------
# Departamentos y ciclo
# ---------------------------------------------------------------------------


def test_diez_departamentos_verificados(client, escenario_org, grok_configurado):
    cuerpo = resumen_api(client, escenario_org)
    assert [departamento["id"] for departamento in cuerpo["departamentos"]] == [
        "secretaria",
        "gestion",
        "contable",
        "oportunidades",
        "proyectos",
        "normativa",
        "investigacion",
        "observatorio",
        "prensa",
        "oficina-bim",
    ]
    assert cuerpo["motor"]["grok"] is True
    assert cuerpo["motor"]["modelo"] == MODELO_XAI
    assert cuerpo["estado"]["ultimoCiclo"] is None
    assert cuerpo["estado"]["enCurso"] is None
    assert cuerpo["bandeja"] == []
    assert cuerpo["ciclos"] == []


def test_ciclo_completo_boletin_fuentes_y_dedupe(client, escenario_org, grok_configurado):
    informe = ejecutar(escenario_org, ahora=datetime(2026, 10, 9, 8, 0, tzinfo=UTC))
    assert len(informe["departamentos"]) == 10
    assert informe["errores"] == 0, [
        tarea
        for departamento in informe["departamentos"]
        for tarea in departamento["tareas"]
        if tarea.get("error")
    ]
    assert "Boletín simulado" in informe["texto"]
    assert informe["investigacion"] is True
    assert informe["motor"] == {"proveedor": "xai", "modelo": MODELO_XAI}

    proyectos = next(d for d in informe["departamentos"] if d["id"] == "proyectos")
    assert proyectos["tareas"]
    assert all(tarea["refId"] == escenario_org.ids["expediente"] for tarea in proyectos["tareas"])

    peticiones = grok_configurado.servidor.peticiones
    prensa = [
        peticion
        for peticion in peticiones
        if "noticias" in str(peticion.json.get("input")).lower() and peticion.json.get("tools")
    ]
    assert prensa, "la investigación de prensa no llegó a xAI"
    consulta = str(prensa[0].json.get("input"))
    assert "Promociones Sur SL" in consulta
    assert "Juan Particular" not in consulta
    assert "x_search" in [t["type"] for t in prensa[0].json["tools"]]

    tecnica = next(
        tarea
        for departamento in informe["departamentos"]
        if departamento["id"] == "investigacion"
        for tarea in departamento["tareas"]
        if tarea["tipo"] == "investigacion"
    )
    assert tecnica["sinFuentes"] is True
    assert tecnica["fuentes"] == []

    cuerpo = resumen_api(client, escenario_org)
    assert cuerpo["estado"]["enCurso"] is None
    assert cuerpo["estado"]["ultimoCiclo"]["id"] == informe["id"]
    assert cuerpo["boletin"]["texto"] == informe["texto"]
    assert len(cuerpo["ciclos"]) == 1

    leads = [b for b in cuerpo["bandeja"] if b["col"] == "encargos"]
    assert [lead["item"]["titulo"] for lead in leads] == ["Concurso escuela Vélez"]
    assert "importe" not in leads[0]["item"]
    assert leads[0]["item"]["estado"] == "lead"
    assert all(
        b["item"]["titulo"] != "Llamar a la propiedad"
        for b in cuerpo["bandeja"]
        if b["col"] == "tareas"
    )
    titulos = [
        b["col"] + "|" + (b["item"].get("titulo") or b["item"].get("tramite") or "")
        for b in cuerpo["bandeja"]
        if b["estado"] == "pendiente"
    ]
    assert len(set(titulos)) == len(titulos), titulos


def test_cadencias_segundo_ciclo_diaria_y_semanal(escenario_org, grok_configurado):
    ejecutar(
        escenario_org,
        ahora=datetime(2026, 10, 9, 8, 0, tzinfo=UTC),
        forzar=True,
    )
    segundo = ejecutar(
        escenario_org,
        ahora=datetime(2026, 10, 9, 10, 0, tzinfo=UTC),
        forzar=False,
    )
    assert claves(segundo) == ["secretaria:Panel/parte-dia"]

    dia_siguiente = ejecutar(
        escenario_org,
        ahora=datetime(2026, 10, 10, 8, 0, tzinfo=UTC),
        forzar=False,
    )
    assert "prensa:inv/prensa" in claves(dia_siguiente)
    assert "observatorio:inv/mercado" not in claves(dia_siguiente)


def test_bandeja_aplicar_crea_registro_con_origen_y_descartar_no(
    client, escenario_org, grok_configurado
):
    from sqlalchemy import select

    from app.core.errores import ErrorApi
    from app.models.oficina import Encargo

    ejecutar(escenario_org, ahora=datetime(2026, 10, 9, 8, 0, tzinfo=UTC))
    cuerpo = resumen_api(client, escenario_org)
    lead = next(
        b for b in cuerpo["bandeja"] if b["col"] == "encargos" and b["estado"] == "pendiente"
    )

    with sesion() as db:
        aplicada = _bandeja().decidir(db, ASIENTO_A, lead["id"], "aplicar", "Fernando")
        assert aplicada["estado"] == "aplicada"
        assert aplicada["registroId"]
        encargo = db.scalar(select(Encargo).where(Encargo.titulo == "Concurso escuela Vélez"))
        assert encargo is not None
        assert encargo.origen == "organizacion:oportunidades"
        with pytest.raises(ErrorApi) as error:
            _bandeja().decidir(db, ASIENTO_A, lead["id"], "aplicar", "Fernando")
        assert error.value.status_code == 409
        assert error.value.codigo == "PROPUESTA_YA_DECIDIDA"

        otra = next(
            b for b in _servicio().resumen(db, ASIENTO_A)["bandeja"] if b["estado"] == "pendiente"
        )
        descartada = _bandeja().decidir(db, ASIENTO_A, otra["id"], "descartar", None)
        assert descartada["estado"] == "descartada"
        assert descartada["registroId"] is None


def test_dos_decisiones_concurrentes_solo_una_aplica(escenario_org, sin_grok):
    from app.core.errores import ErrorApi

    with sesion() as db:
        _bandeja().encolar_externo(
            db,
            ASIENTO_A,
            {"agente": "agente"},
            "tareas",
            [{"titulo": "propuesta-concurrente"}],
        )
        propuesta = next(
            fila
            for fila in _servicio().resumen(db, ASIENTO_A)["bandeja"]
            if fila["item"].get("titulo") == "propuesta-concurrente"
        )

    def decidir():
        with sesion() as db:
            try:
                return _bandeja().decidir(db, ASIENTO_A, propuesta["id"], "aplicar", "X")
            except ErrorApi as error:
                return error

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(lambda _: decidir(), range(2)))

    exitos = [resultado for resultado in resultados if isinstance(resultado, dict)]
    errores = [resultado for resultado in resultados if isinstance(resultado, ErrorApi)]
    assert len(exitos) == 1
    assert len(errores) == 1
    assert errores[0].codigo == "PROPUESTA_YA_DECIDIDA"


def test_presupuesto_agotado_aplaza_y_no_marca_ejecutado(escenario_org, grok_configurado):
    grok_configurado.configurar(ORG_MAX_LLAMADAS="3")
    informe = ejecutar(
        escenario_org,
        ahora=datetime(2026, 10, 11, 8, 0, tzinfo=UTC),
        max_llamadas=3,
    )
    tareas = [
        tarea for departamento in informe["departamentos"] for tarea in departamento["tareas"]
    ]
    aplazadas = [tarea for tarea in tareas if tarea.get("aplazada")]
    assert aplazadas
    assert all(tarea["error"] == "PRESUPUESTO_AGOTADO" for tarea in aplazadas)
    assert informe["llamadas"] == 3

    with sesion() as db:
        from app.models import organizacion_ex20

        estado = db.get(organizacion_ex20.OrgEstado, ASIENTO_A)
        assert estado is not None
        for tarea in aplazadas:
            assert tarea["clave"] not in estado.ultimas


def test_sin_grok_investigaciones_omitidas_y_skills_solo_hechos(escenario_org, sin_grok):
    informe = ejecutar(escenario_org, ahora=datetime(2026, 10, 12, 8, 0, tzinfo=UTC))
    tareas = [
        tarea for departamento in informe["departamentos"] for tarea in departamento["tareas"]
    ]
    investigaciones = [tarea for tarea in tareas if tarea["tipo"] == "investigacion"]
    assert investigaciones
    assert all(tarea["error"] == "SIN_GROK" for tarea in investigaciones)
    assert all(tarea.get("ok") is not True for tarea in investigaciones)
    skills = [tarea for tarea in tareas if tarea["tipo"] == "skill"]
    assert skills
    assert all(tarea["ok"] and tarea["llm"] is False for tarea in skills)
    assert informe["llamadas"] == 0
    assert informe["texto"]


def test_respaldo_llm_sin_grok_usa_skills_y_omite_investigaciones(
    escenario_org, llm_configurado, monkeypatch
):
    for nombre in ("XAI_API_KEY", "XAI_BASE_URL", "XAI_MODEL"):
        monkeypatch.delenv(nombre, raising=False)
    monkeypatch.setenv("ORG_MAX_LLAMADAS", "100")

    informe = ejecutar(
        escenario_org,
        ahora=datetime(2026, 10, 12, 9, 0, tzinfo=UTC),
        departamento="secretaria",
        forzar=True,
    )
    skills = [
        tarea
        for departamento in informe["departamentos"]
        for tarea in departamento["tareas"]
        if tarea["tipo"] == "skill"
    ]
    assert skills and all(tarea["ok"] and tarea["llm"] is True for tarea in skills)
    assert informe["motor"]["proveedor"] == "openai"
    assert informe["investigacion"] is False

    prensa = ejecutar(
        escenario_org,
        ahora=datetime(2026, 10, 12, 9, 30, tzinfo=UTC),
        departamento="prensa",
        forzar=True,
    )
    tarea = next(
        tarea
        for departamento in prensa["departamentos"]
        for tarea in departamento["tareas"]
        if tarea["tipo"] == "investigacion"
    )
    assert tarea["error"] == "SIN_GROK"


def test_fallo_del_proveedor_cuenta_errores_y_no_deja_ciclo_en_curso(
    client, escenario_org, grok_configurado
):
    grok_configurado.servidor.estado = 503
    informe = ejecutar(
        escenario_org,
        ahora=datetime(2026, 10, 13, 8, 0, tzinfo=UTC),
        departamento="prensa",
    )
    assert informe["errores"] >= 1
    cuerpo = resumen_api(client, escenario_org)
    assert cuerpo["estado"]["enCurso"] is None
    with sesion() as db:
        from app.models import organizacion_ex20

        activos = db.query(organizacion_ex20.OrgCiclo).filter_by(estado="en_curso").all()
        assert activos == []


def test_lock_dos_ciclos_del_mismo_asiento(client, escenario_org, sin_grok):
    with sesion() as db:
        ciclo_id = _runner().preparar_ciclo(
            db,
            ASIENTO_A,
            _usuario(db, escenario_org),
            forzar=True,
            departamento=None,
        )
    respuesta = peticion(
        client,
        escenario_org.tokens["gestor"],
        "POST",
        "/api/organizacion/ciclo",
        {"forzar": True},
        estado=409,
    )
    assert respuesta["error"] == "CICLO_EN_CURSO"
    with sesion() as db:
        _runner().cancelar_ciclo(db, ASIENTO_A, ciclo_id)


# ---------------------------------------------------------------------------
# Bandeja, concurrencia y retención
# ---------------------------------------------------------------------------


def test_encolar_externo_veinte_escritores_sin_perder_nada(escenario_org, sin_grok):
    def escritor(indice: int) -> None:
        with sesion() as db:
            _bandeja().encolar_externo(
                db,
                ASIENTO_A,
                {"agente": "agente-test"},
                "tareas",
                [{"titulo": f"externa-{indice}"}],
            )

    with ThreadPoolExecutor(max_workers=20) as pool:
        list(pool.map(escritor, range(20)))

    with sesion() as db:
        filas = _servicio().resumen(db, ASIENTO_A)["bandeja"]
        assert (
            len([b for b in filas if str(b["item"].get("titulo", "")).startswith("externa-")]) == 20
        )
        antes = len(filas)
        _bandeja().encolar_externo(
            db,
            ASIENTO_A,
            {"agente": "agente-test"},
            "tareas",
            [{"titulo": "externa-0"}],
        )
        assert len(_servicio().resumen(db, ASIENTO_A)["bandeja"]) == antes

    with sesion(ASIENTO_B) as db:
        assert _servicio().resumen(db, ASIENTO_B)["bandeja"] == []


def test_bandeja_de_doscientas_resumen_recorta_metricas_completas_y_decidir(
    escenario_org, sin_grok
):
    from app.models import organizacion_ex20

    ahora = datetime.now(UTC)
    with sesion() as db:
        filas = []
        for indice in range(200):
            estado = (
                "pendiente" if indice >= 100 else ("descartada" if indice % 3 == 0 else "aplicada")
            )
            filas.append(
                organizacion_ex20.OrgBandeja(
                    id=uuid.uuid4(),
                    asiento_id=ASIENTO_A,
                    departamento="dir",
                    origen={"vista": "Panel", "skill": "parte-dia"},
                    col="tareas",
                    item={"titulo": f"masiva-{indice}"},
                    clave_dedupe=f"masiva-{indice}",
                    estado=estado,
                    decidido_en=None if estado == "pendiente" else ahora,
                    creado_en=ahora - timedelta(minutes=200 - indice),
                )
            )
        db.add_all(filas)
        db.commit()
        elegida = filas[150].id

    with sesion() as db:
        resumen = _servicio().resumen(db, ASIENTO_A)
        assert len(resumen["bandeja"]) <= 150
        metricas = _servicio().metricas(db, ASIENTO_A)
        fila = next(x for x in metricas["skills"] if x["skill"] == "Panel/parte-dia")
        assert fila["generadas"] == 200
        _bandeja().decidir(db, ASIENTO_A, str(elegida), "aplicar", "Fernando")

    with sesion() as db:
        from sqlalchemy import select

        from app.models.oficina_ex06 import Tarea

        assert db.scalar(select(Tarea).where(Tarea.titulo == "masiva-150")) is not None


# ---------------------------------------------------------------------------
# Aprendizaje y cadencia humana
# ---------------------------------------------------------------------------


def test_ajustar_cadencia_pasos_topes_traza_y_ciclo_la_obedece(escenario_org, sin_grok):
    from app.core.errores import ErrorApi
    from app.models import organizacion_ex20

    with sesion() as db:
        resultado = _servicio().ajustar_cadencia(
            db, ASIENTO_A, "Panel/riesgos", "bajar", "Fernando", None
        )
        assert resultado["a"] == "semanal"
        repetido = _servicio().ajustar_cadencia(
            db, ASIENTO_A, "Panel/riesgos", "bajar", "Fernando", None
        )
        assert repetido["sinCambio"] is True
        assert (
            _servicio().ajustar_cadencia(db, ASIENTO_A, "Panel/riesgos", "subir", "Fernando", None)[
                "a"
            ]
            == "diaria"
        )
        assert (
            _servicio().ajustar_cadencia(db, ASIENTO_A, "Panel/riesgos", "subir", "Fernando", None)[
                "a"
            ]
            == "ciclo"
        )
        assert (
            _servicio().ajustar_cadencia(db, ASIENTO_A, "Panel/riesgos", "subir", "Fernando", None)[
                "sinCambio"
            ]
            is True
        )
        assert (
            _servicio().ajustar_cadencia(db, ASIENTO_A, "Panel/riesgos", "bajar", "Fernando", None)[
                "a"
            ]
            == "diaria"
        )
        with pytest.raises(ErrorApi) as no_existe:
            _servicio().ajustar_cadencia(db, ASIENTO_A, "Vista/noexiste", "subir", "X", None)
        assert no_existe.value.status_code == 404
        assert no_existe.value.codigo == "TAREA_NO_EXISTE"
        with pytest.raises(ErrorApi) as direccion:
            _servicio().ajustar_cadencia(db, ASIENTO_A, "Panel/riesgos", "lateral", "X", None)
        assert direccion.value.status_code == 400
        assert direccion.value.codigo == "DIRECCION_INVALIDA"

        estado = db.get(organizacion_ex20.OrgEstado, ASIENTO_A)
        assert estado.historial_cadencia
        assert any(
            entrada.get("quien") == "Fernando" and entrada.get("clave") == "Panel/riesgos"
            for entrada in estado.historial_cadencia
        )

        # Deja riesgos en semanal y marca hoy: el ciclo no debe ejecutarlo.
        _servicio().ajustar_cadencia(db, ASIENTO_A, "Panel/riesgos", "bajar", "F", None)
        estado = db.get(organizacion_ex20.OrgEstado, ASIENTO_A)
        estado.ultimas = {
            **(estado.ultimas or {}),
            "gestion:Panel/riesgos": datetime.now(UTC).isoformat(),
        }
        db.commit()

    informe = ejecutar(escenario_org, forzar=False)
    gestion = next(d for d in informe["departamentos"] if d["id"] == "gestion")
    assert all(tarea.get("skill") != "riesgos" for tarea in gestion["tareas"])


def test_estado_corrupto_se_regenera(escenario_org, sin_grok):
    from app.models import organizacion_ex20

    with sesion() as db:
        estado = db.get(organizacion_ex20.OrgEstado, ASIENTO_A)
        if estado is None:
            estado = organizacion_ex20.OrgEstado(asiento_id=ASIENTO_A)
            db.add(estado)
        # El CHECK de JSONB impide el JSON malformado del fichero legacy; la
        # corrupción posible en la base es semántica y debe regenerarse.
        estado.ajustes = {"Panel/riesgos": "cada-luna", "123": "diaria"}
        estado.ultimas = {"gestion:Panel/riesgos": 123, "otra": {"x": True}}
        estado.historial_cadencia = [{"raro": True}]
        db.commit()

    with sesion() as db:
        ajustes, ultimas, _historial = _servicio().leer_estado(db, ASIENTO_A)
        assert ajustes == {}
        assert ultimas == {}
        estado = db.get(organizacion_ex20.OrgEstado, ASIENTO_A)
        assert estado.ajustes == {}
        assert estado.ultimas == {}
        assert estado.historial_cadencia == [{"raro": True}]

    informe = ejecutar(escenario_org)
    assert informe["texto"]
    with sesion() as db:
        estado = db.get(organizacion_ex20.OrgEstado, ASIENTO_A)
        assert estado.ajustes == {}
        assert estado.ultimas
        assert all(isinstance(valor, str) for valor in estado.ultimas.values())


def test_aprender_estrella_ruido_y_umbral_de_tres_decisiones():
    aprendizaje = _aprendizaje()
    filas = []
    filas.extend(("email-cliente", "aplicada", 1) for _ in range(9))
    filas.append(("email-cliente", "descartada", 1))
    filas.extend(("informe-largo", "aplicada", 1) for _ in range(2))
    filas.extend(("informe-largo", "descartada", 1) for _ in range(9))

    por_skill = {}
    for skill, estado, dias in filas:
        clave = "Organizacion/" + skill
        fila = por_skill.setdefault(
            clave,
            {
                "generadas": 0,
                "aplicadas": 0,
                "descartadas": 0,
                "pendientes": 0,
                "dias": [],
                "dec30": {"si": 0, "no": 0},
                "dec60": {"si": 0, "no": 0},
            },
        )
        fila["generadas"] += 1
        if estado == "aplicada":
            fila["aplicadas"] += 1
            fila["dec30"]["si"] += 1
            fila["dias"].append(dias)
        else:
            fila["descartadas"] += 1
            fila["dec30"]["no"] += 1

    aprendizajes = aprendizaje.aprender(por_skill)
    estrella = next(x for x in aprendizajes if x["tipo"] == "estrella")
    ruido = next(x for x in aprendizajes if x["tipo"] == "ruido")
    assert estrella["skill"].endswith("email-cliente")
    assert estrella["evidencia"]["tasa"] == 90
    assert ruido["skill"].endswith("informe-largo")
    assert ruido["evidencia"]["tasa"] == 18.2

    poco = {
        "v/x": {
            "generadas": 3,
            "aplicadas": 3,
            "descartadas": 0,
            "pendientes": 0,
            "dias": [],
            "dec30": {"si": 3, "no": 0},
            "dec60": {"si": 0, "no": 0},
        }
    }
    assert aprendizaje.aprender(poco) == []


def test_aprender_deriva_atasco_y_lento():
    aprendizaje = _aprendizaje()
    por_skill = {
        "v/boletin": {
            "generadas": 20,
            "aplicadas": 4,
            "descartadas": 6,
            "pendientes": 0,
            "dias": [1] * 10,
            "dec30": {"si": 1, "no": 4},
            "dec60": {"si": 4, "no": 1},
        },
        "v/seguimiento": {
            "generadas": 12,
            "aplicadas": 0,
            "descartadas": 0,
            "pendientes": 12,
            "dias": [],
            "dec30": {"si": 0, "no": 0},
            "dec60": {"si": 0, "no": 0},
        },
        "v/plantilla": {
            "generadas": 12,
            "aplicadas": 6,
            "descartadas": 6,
            "pendientes": 0,
            "dias": [10] * 10,
            "dec30": {"si": 3, "no": 3},
            "dec60": {"si": 3, "no": 3},
        },
    }
    aprendizajes = aprendizaje.aprender(por_skill)
    empeora = next(x for x in aprendizajes if x["tipo"] == "empeora")
    assert empeora["skill"] == "v/boletin"
    assert empeora["evidencia"]["tasa30"] == 20
    assert empeora["evidencia"]["tasa60"] == 80
    assert any(x["tipo"] == "atasco" and x["evidencia"]["pendientes"] == 12 for x in aprendizajes)
    assert any(x["tipo"] == "lento" and x["evidencia"]["diasMedios"] == 10 for x in aprendizajes)

    estable = aprendizaje.aprender(
        {
            "v/ok": {
                "generadas": 12,
                "aplicadas": 7,
                "descartadas": 5,
                "pendientes": 0,
                "dias": [],
                "dec30": {"si": 2, "no": 3},
                "dec60": {"si": 2, "no": 2},
            }
        }
    )
    assert not any(x["tipo"] in ("mejora", "empeora") for x in estable)


def test_progreso_de_arranque_en_frio(escenario_org, sin_grok):
    from app.models import organizacion_ex20

    ahora = datetime.now(UTC)
    with sesion() as db:
        for indice in range(3):
            db.add(
                organizacion_ex20.OrgBandeja(
                    id=uuid.uuid4(),
                    asiento_id=ASIENTO_A,
                    departamento="dir",
                    origen={"vista": "Panel", "skill": "parte-dia"},
                    col="tareas",
                    item={"titulo": f"fria-{indice}"},
                    clave_dedupe=f"fria-{indice}",
                    estado="aplicada",
                    decidido_en=ahora,
                )
            )
        db.commit()
        metricas = _servicio().metricas(db, ASIENTO_A)
    assert metricas["progreso"]["decididas"] == 3
    assert metricas["progreso"]["objetivo"] == 10
    assert "3" in metricas["progreso"]["texto"]


# ---------------------------------------------------------------------------
# BIM, boletín, detalle, uso y copiloto
# ---------------------------------------------------------------------------


def test_oficina_bim_revisa_una_mesa_real(escenario_org, grok_configurado):
    informe = ejecutar(
        escenario_org,
        ahora=datetime(2026, 10, 14, 8, 0, tzinfo=UTC),
        departamento="oficina-bim",
    )
    bim = next(d for d in informe["departamentos"] if d["id"] == "oficina-bim")
    revision = next(t for t in bim["tareas"] if t.get("skill") == "revisar-partidas")
    assert revision["ok"] is True
    assert any("2 sin precio" in hecho for hecho in revision["hechos"])
    peticiones = [p.json for p in grok_configurado.servidor.peticiones]
    assert any("Muro fachada" in str(peticion) for peticion in peticiones)


def test_boletin_pdf_reutiliza_el_contrato_de_ex15(client, escenario_org):
    from app.services import pdf

    html = pdf.construir_boletin_html(
        pdf.BoletinDatos(
            fecha=datetime(2026, 10, 9, tzinfo=UTC).date(),
            texto="## Titulares\n- Boletín simulado",
            motor=MODELO_XAI,
        )
    )
    assert "Boletín" in html
    assert "Boletín simulado" in html

    respuesta = client.post(
        "/api/pdf",
        json={
            "documento": "boletin",
            "fecha": "2026-10-09",
            "texto": "## Titulares\n- Boletín simulado",
            "motor": {"modelo": MODELO_XAI},
        },
        headers=auth(escenario_org.tokens["gestor"]),
    )
    assert respuesta.status_code in (200, 501), respuesta.text
    if respuesta.status_code == 200:
        assert respuesta.headers["content-type"] == "application/pdf"
        assert respuesta.content.startswith(b"%PDF")


def test_detalle_de_ciclo_y_codigos(client, escenario_org, grok_configurado):
    informe = ejecutar(escenario_org, ahora=datetime(2026, 10, 9, 8, 0, tzinfo=UTC))
    detalle = peticion(
        client,
        escenario_org.tokens["gestor"],
        "GET",
        f"/api/organizacion/ciclos/{informe['id']}",
    )
    assert detalle["ciclo"]["id"] == informe["id"]
    assert detalle["ciclo"]["propuestas"] == informe["propuestas"]

    malo = peticion(
        client,
        escenario_org.tokens["gestor"],
        "GET",
        "/api/organizacion/ciclos/no-es-un-id",
        estado=400,
    )
    assert malo["error"] == "ID_INVALIDO"
    inexistente = peticion(
        client,
        escenario_org.tokens["gestor"],
        "GET",
        f"/api/organizacion/ciclos/{uuid.uuid4()}",
        estado=404,
    )
    assert inexistente["error"] == "CICLO_NO_EXISTE"


def test_ia_uso_incluye_organizacion_con_conteos_reales(client, escenario_org, grok_configurado):
    informe = ejecutar(escenario_org, ahora=datetime(2026, 10, 9, 8, 0, tzinfo=UTC))
    cuerpo = peticion(client, escenario_org.tokens["gestor"], "GET", "/api/ia-uso")
    funcion = next(f for f in cuerpo["funciones"] if f["clave"] == "organizacion")
    assert funcion["eventos"] == 1
    assert funcion["llm"] == 1
    assert funcion["propuestas"] == informe["propuestas"]
    assert funcion["errores"] == informe["errores"]
    # La descripción puede nombrar la variable; lo que nunca sale es su valor.
    assert CLAVE_XAI not in str(cuerpo)


def test_copiloto_organizacion_devuelve_hechos_reales(client, escenario_org, sin_grok):
    ejecutar(escenario_org, ahora=datetime(2026, 10, 9, 8, 0, tzinfo=UTC))
    respuesta = client.post(
        "/api/ia/skill",
        json={"vista": "Organizacion", "skill": "explicar-boletin"},
        headers=auth(escenario_org.tokens["gestor"]),
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["llm"] is False
    assert any("departamento" in hecho.lower() for hecho in cuerpo["hechos"])
    assert "no está portada" not in (cuerpo["aviso"] or "")
