"""Seguridad y transparencia de la organización (EX-20).

Cubre 401/403, matriz de roles, RLS entre asientos, ``?asiento=`` ignorada,
cuerpos cerrados y límites, códigos estables, lock, auditoría de mutaciones
(no de GET) y el requisito de que la clave y la URL de xAI no salgan en
respuestas, cabeceras, logs, ledger ni ``org_uso``.
"""

from __future__ import annotations

import json
import time
import uuid

from organizacion_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    CLAVE_XAI,
    auth,
    peticion,
)
from sqlalchemy import select, text

# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


def _sesion(asiento_id=ASIENTO_A):
    from contextlib import contextmanager

    from app.database.base import SessionLocal
    from app.database.rls import apply_tenant_context

    @contextmanager
    def abrir():
        db = SessionLocal()
        try:
            apply_tenant_context(db, asiento_id)
            yield db
        finally:
            db.close()

    return abrir()


def _esperar_ciclo(client, token: str, timeout: float = 10.0) -> dict:
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        cuerpo = peticion(client, token, "GET", "/api/organizacion")
        if cuerpo["estado"]["enCurso"] is None and cuerpo["ciclos"]:
            return cuerpo
        time.sleep(0.05)
    raise AssertionError("el ciclo no terminó a tiempo")


def _ledger() -> list[dict]:
    from app.database.base import engine

    with engine.begin() as connection:
        filas = connection.execute(
            text(
                "SELECT evento, metodo, ruta, estado, modulo, payload "
                "FROM auditoria_eventos ORDER BY seq"
            )
        ).mappings()
    return [dict(fila) for fila in filas]


def _org_uso() -> list[str]:
    from app.models import organizacion_ex20

    with _sesion() as db:
        filas = db.scalars(select(organizacion_ex20.OrgUso)).all()
    return [
        json.dumps(
            {column.name: getattr(fila, column.name) for column in fila.__table__.columns},
            default=str,
        )
        for fila in filas
    ]


def _proposal(client, token: str) -> dict:
    from app.services.organizacion import bandeja

    with _sesion() as db:
        bandeja.encolar_externo(
            db,
            ASIENTO_A,
            {"agente": "agente-seguridad"},
            "tareas",
            [{"titulo": f"propuesta-{uuid.uuid4()}"}],
        )
    return peticion(client, token, "GET", "/api/organizacion")["bandeja"][0]


# ---------------------------------------------------------------------------
# Autenticación y permisos
# ---------------------------------------------------------------------------


def test_sin_sesion_401(client, escenario_org):
    assert client.get("/api/organizacion").status_code == 401
    for ruta, cuerpo in (
        ("/api/organizacion/ciclo", {}),
        ("/api/organizacion/cadencia", {"clave": "Panel/riesgos", "direccion": "subir"}),
        (f"/api/organizacion/bandeja/{uuid.uuid4()}", {"accion": "aplicar"}),
    ):
        assert client.post(ruta, json=cuerpo).status_code == 401


def test_plataforma_sin_asiento_403(client, escenario_org):
    respuesta = client.get("/api/organizacion", headers=auth(escenario_org.plataforma_token))
    assert respuesta.status_code == 403


def test_matriz_de_roles(client, escenario_org, sin_grok):
    for rol in ("gestor", "estudio", "socio", "tecnico", "delineante", "operator"):
        assert (
            client.get("/api/organizacion", headers=auth(escenario_org.tokens[rol])).status_code
            == 200
        ), rol

    for rol in ("socio", "tecnico", "delineante", "operator"):
        respuesta = client.post(
            "/api/organizacion/ciclo",
            json={"departamento": "secretaria"},
            headers=auth(escenario_org.tokens[rol]),
        )
        assert respuesta.status_code == 403, (rol, respuesta.text)
        assert respuesta.json()["error"] == "SOLO_ESTUDIO_TITULAR"

    for rol in ("gestor", "estudio"):
        respuesta = client.post(
            "/api/organizacion/ciclo",
            json={"departamento": "secretaria"},
            headers=auth(escenario_org.tokens[rol]),
        )
        assert respuesta.status_code == 202, (rol, respuesta.text)
        _esperar_ciclo(client, escenario_org.tokens[rol])

    for rol in ("socio", "tecnico", "delineante", "operator"):
        respuesta = client.post(
            "/api/organizacion/cadencia",
            json={"clave": "Panel/riesgos", "direccion": "bajar"},
            headers=auth(escenario_org.tokens[rol]),
        )
        assert respuesta.status_code == 403, rol

    for rol in ("gestor", "estudio"):
        respuesta = client.post(
            "/api/organizacion/cadencia",
            json={"clave": "Panel/riesgos", "direccion": "bajar"},
            headers=auth(escenario_org.tokens[rol]),
        )
        assert respuesta.status_code == 200, (rol, respuesta.text)

    for rol in ("gestor", "estudio", "socio", "tecnico", "delineante", "operator"):
        propuesta = _proposal(client, escenario_org.tokens["gestor"])
        respuesta = client.post(
            f"/api/organizacion/bandeja/{propuesta['id']}",
            json={"accion": "descartar"},
            headers=auth(escenario_org.tokens[rol]),
        )
        assert respuesta.status_code == 200, (rol, respuesta.text)


def test_permitir_pilotos_solo_lanza_ciclos(client, escenario_org, sin_grok, monkeypatch):
    monkeypatch.setenv("ORG_PERMITIR_PILOTOS", "1")
    respuesta = client.post(
        "/api/organizacion/ciclo",
        json={"departamento": "secretaria"},
        headers=auth(escenario_org.tokens["operator"]),
    )
    assert respuesta.status_code == 202, respuesta.text
    _esperar_ciclo(client, escenario_org.tokens["operator"])
    # La cadencia sigue siendo solo del titular.
    respuesta = client.post(
        "/api/organizacion/cadencia",
        json={"clave": "Panel/riesgos", "direccion": "bajar"},
        headers=auth(escenario_org.tokens["operator"]),
    )
    assert respuesta.status_code == 403


# ---------------------------------------------------------------------------
# RLS y query ignorada
# ---------------------------------------------------------------------------


def test_rls_entre_asientos(client, escenario_org, sin_grok):
    from app.models.user import User
    from app.services.organizacion import bandeja, runner

    with _sesion() as db:
        usuario = db.get(User, escenario_org.a_gestor_id)
        ciclo_a = runner.preparar_ciclo(db, ASIENTO_A, usuario, forzar=True, departamento=None)
        bandeja.encolar_externo(db, ASIENTO_A, {"agente": "a"}, "tareas", [{"titulo": "solo-A"}])
        runner.cancelar_ciclo(db, ASIENTO_A, ciclo_a)

    cuerpo_b = peticion(client, escenario_org.b_gestor_token, "GET", "/api/organizacion")
    assert str(ciclo_a) not in cuerpo_b["ciclos"]
    assert cuerpo_b["bandeja"] == []
    assert (
        peticion(
            client,
            escenario_org.b_gestor_token,
            "GET",
            f"/api/organizacion/ciclos/{ciclo_a}",
            estado=404,
        )["error"]
        == "CICLO_NO_EXISTE"
    )


def test_query_asiento_ignorada(client, escenario_org, sin_grok):
    from app.services.organizacion import bandeja

    with _sesion() as db:
        bandeja.encolar_externo(db, ASIENTO_A, {"agente": "a"}, "tareas", [{"titulo": "de-A"}])
    with _sesion(ASIENTO_B) as db:
        bandeja.encolar_externo(db, ASIENTO_B, {"agente": "b"}, "tareas", [{"titulo": "de-B"}])

    cuerpo = peticion(
        client,
        escenario_org.tokens["gestor"],
        "GET",
        f"/api/organizacion?asiento={ASIENTO_B}",
    )
    titulos = [fila["item"]["titulo"] for fila in cuerpo["bandeja"]]
    assert "de-A" in titulos
    assert "de-B" not in titulos


# ---------------------------------------------------------------------------
# Cuerpos, límites y códigos estables
# ---------------------------------------------------------------------------


def test_cuerpos_cerrados_campos_libres_422(client, escenario_org):
    for ruta, cuerpo in (
        ("/api/organizacion/ciclo", {"forzar": True, "extra": 1}),
        (
            "/api/organizacion/cadencia",
            {"clave": "Panel/riesgos", "direccion": "subir", "extra": 1},
        ),
        (
            f"/api/organizacion/bandeja/{uuid.uuid4()}",
            {"accion": "aplicar", "extra": 1},
        ),
    ):
        respuesta = client.post(ruta, json=cuerpo, headers=auth(escenario_org.tokens["gestor"]))
        assert respuesta.status_code == 422, (ruta, respuesta.text)
        assert respuesta.json()["error"] == "ORGANIZACION_INVALIDA"


def test_limite_de_cuerpo_413(client, escenario_org):
    grande = json.dumps({"forzar": True, "relleno": "x" * 70000}).encode()
    respuesta = client.post(
        "/api/organizacion/ciclo",
        content=grande,
        headers={
            **auth(escenario_org.tokens["gestor"]),
            "content-type": "application/json",
        },
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "ORGANIZACION_DEMASIADO_GRANDE"


def test_codigos_400_404_409(client, escenario_org, sin_grok):
    gestor = escenario_org.tokens["gestor"]

    respuesta = client.post(
        "/api/organizacion/ciclo",
        json={"departamento": "inexistente"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "DEPARTAMENTO_INVALIDO"

    respuesta = client.post(
        "/api/organizacion/cadencia",
        json={"clave": "Panel/riesgos", "direccion": "lateral"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "DIRECCION_INVALIDA"

    respuesta = client.post(
        "/api/organizacion/cadencia",
        json={"clave": "Vista/noexiste", "direccion": "subir"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "TAREA_NO_EXISTE"

    propuesta = _proposal(client, gestor)
    respuesta = client.post(
        f"/api/organizacion/bandeja/{propuesta['id']}",
        json={"accion": "destruir"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "ACCION_INVALIDA"
    respuesta = client.post(
        "/api/organizacion/bandeja/no-es-un-uuid",
        json={"accion": "aplicar"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "ID_INVALIDO"
    respuesta = client.post(
        f"/api/organizacion/bandeja/{uuid.uuid4()}",
        json={"accion": "aplicar"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 404
    assert respuesta.json()["error"] == "PROPUESTA_NO_EXISTE"

    assert (
        peticion(client, gestor, "GET", "/api/organizacion/no-existe", estado=404)["error"]
        == "RUTA_ORGANIZACION_INVALIDA"
    )

    # Doble decisión.
    respuesta = client.post(
        f"/api/organizacion/bandeja/{propuesta['id']}",
        json={"accion": "descartar"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 200
    respuesta = client.post(
        f"/api/organizacion/bandeja/{propuesta['id']}",
        json={"accion": "descartar"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 409
    assert respuesta.json()["error"] == "PROPUESTA_YA_DECIDIDA"


def test_propuesta_invalidada_409(client, escenario_org, sin_grok):
    from app.services.organizacion import bandeja

    expediente_id = escenario_org.ids["expediente"]
    with _sesion() as db:
        # ``licencias`` exige expediente: al borrarlo la propuesta deja de ser
        # válida (una tarea sin expediente seguiría siendo válida).
        bandeja.encolar_externo(
            db,
            ASIENTO_A,
            {"agente": "agente"},
            "licencias",
            [{"tramite": f"licencia-{uuid.uuid4()}", "expedienteId": expediente_id}],
        )
    propuesta = peticion(client, escenario_org.tokens["gestor"], "GET", "/api/organizacion")[
        "bandeja"
    ][0]
    peticion(
        client,
        escenario_org.tokens["gestor"],
        "DELETE",
        f"/api/oficina/expedientes/{expediente_id}",
        cabeceras={"X-Confirmar": "SI"},
    )
    respuesta = client.post(
        f"/api/organizacion/bandeja/{propuesta['id']}",
        json={"accion": "aplicar"},
        headers=auth(escenario_org.tokens["gestor"]),
    )
    assert respuesta.status_code == 409
    assert respuesta.json()["error"] == "PROPUESTA_YA_NO_VALIDA"


def test_lock_y_ciclo_en_curso(client, escenario_org, sin_grok):
    from app.models.user import User
    from app.services.organizacion import runner

    with _sesion() as db:
        ciclo_id = runner.preparar_ciclo(
            db, ASIENTO_A, db.get(User, escenario_org.a_gestor_id), forzar=True, departamento=None
        )
    cuerpo = peticion(client, escenario_org.tokens["gestor"], "GET", "/api/organizacion")
    assert cuerpo["estado"]["enCurso"]["id"] == str(ciclo_id)
    respuesta = client.post(
        "/api/organizacion/ciclo",
        json={"forzar": True},
        headers=auth(escenario_org.tokens["gestor"]),
    )
    assert respuesta.status_code == 409
    assert respuesta.json()["error"] == "CICLO_EN_CURSO"
    with _sesion() as db:
        runner.cancelar_ciclo(db, ASIENTO_A, ciclo_id)


# ---------------------------------------------------------------------------
# Transparencia: secretos y auditoría
# ---------------------------------------------------------------------------


def test_clave_y_url_xai_fuera_de_respuestas_logs_ledger_y_org_uso(
    client, escenario_org, grok_configurado, caplog
):
    # INFO: los logs DEBUG de httpx incluyen la URL de la petición y no
    # forman parte de lo que escribe la aplicación.
    caplog.set_level("INFO")
    respuesta = client.post(
        "/api/organizacion/ciclo",
        json={"departamento": "prensa"},
        headers=auth(escenario_org.tokens["gestor"]),
    )
    assert respuesta.status_code == 202
    _esperar_ciclo(client, escenario_org.tokens["gestor"])

    base = grok_configurado.servidor.base_url
    cuerpo = peticion(client, escenario_org.tokens["gestor"], "GET", "/api/organizacion")
    serializado = json.dumps(cuerpo)
    assert CLAVE_XAI not in serializado
    assert base not in serializado

    assert CLAVE_XAI not in caplog.text
    assert base not in caplog.text

    assert CLAVE_XAI not in json.dumps(_ledger(), default=str)
    assert base not in json.dumps(_ledger(), default=str)
    assert CLAVE_XAI not in " ".join(_org_uso())
    assert base not in " ".join(_org_uso())

    cabeceras = " ".join(f"{k}: {v}" for k, v in respuesta.headers.items())
    assert CLAVE_XAI not in cabeceras
    assert base not in cabeceras


def test_auditoria_de_post_si_y_de_get_no(client, escenario_org, sin_grok):
    gestor = escenario_org.tokens["gestor"]
    antes = len(_ledger())
    peticion(client, gestor, "GET", "/api/organizacion")
    despues_get = len(_ledger())
    assert despues_get == antes

    respuesta = client.post(
        "/api/organizacion/ciclo",
        json={"departamento": "secretaria"},
        headers=auth(gestor),
    )
    assert respuesta.status_code == 202
    _esperar_ciclo(client, gestor)

    filas = [fila for fila in _ledger() if fila["ruta"] == "/api/organizacion/ciclo"]
    assert {fila["evento"] for fila in filas} >= {"intent", "result"}
    assert all(fila["modulo"] == "organizacion" for fila in filas)
    resultado = next(fila for fila in filas if fila["evento"] == "result")
    assert resultado["estado"] == 202
    assert set(resultado["payload"]) == {"duracion_ms"}

    peticion(client, gestor, "GET", "/api/organizacion")
    assert len(_ledger()) == despues_get + len(filas)


def test_entrada_invalida_no_llama_a_xai(client, escenario_org, grok_configurado):
    falso = grok_configurado.servidor
    falso.reiniciar()
    respuesta = client.post(
        "/api/organizacion/ciclo",
        json={"departamento": "inexistente"},
        headers=auth(escenario_org.tokens["gestor"]),
    )
    assert respuesta.status_code == 400
    respuesta = client.post(
        "/api/organizacion/ciclo",
        json={"forzar": True, "extra": 1},
        headers=auth(escenario_org.tokens["gestor"]),
    )
    assert respuesta.status_code == 422
    assert falso.peticiones == []
