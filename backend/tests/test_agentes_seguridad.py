"""EX-21 · Seguridad, RLS, contrato, auditoría y secretos de los agentes.

No repite el comportamiento funcional de ``test_agentes.py``: aquí se prueba
que el token no filtra nada, que los cuerpos son cerrados, que la RLS aísla,
que la revocación es inmediata, que el ámbito no amplía el rol, que la entrada
inválida no llega al proveedor y que cada llamada deja traza en ``agentes_uso``.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from agentes_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    agente_auth,
    agente_peticion,
)
from sqlalchemy import text

from app.database.base import engine


def _ledger() -> list[dict]:
    with engine.begin() as connection:
        filas = connection.execute(
            text(
                "SELECT evento, metodo, ruta, estado, modulo, actor_id, payload "
                "FROM auditoria_eventos ORDER BY seq"
            )
        ).mappings()
    return [dict(fila) for fila in filas]


def _uso_agentes() -> list[dict]:
    with engine.begin() as connection:
        filas = connection.execute(
            text(
                "SELECT agente_id, asiento_id, metodo, ruta, estado, ok, error, "
                "llm, propuestas FROM agentes_uso ORDER BY creado_en, id"
            )
        ).mappings()
    return [dict(fila) for fila in filas]


def _fila_agente(agente_id: uuid.UUID) -> dict:
    with engine.begin() as connection:
        return dict(
            connection.execute(
                text("SELECT * FROM agentes WHERE id = :id"), {"id": str(agente_id)}
            )
            .mappings()
            .one()
        )


def test_token_hash_y_sal_fuera_de_respuestas_cabeceras_logs_ledger_y_uso(
    client, escenario_agentes, llm_agentes, caplog
):
    caplog.set_level("INFO")
    agente = escenario_agentes.panel
    fila = _fila_agente(agente.id)

    respuestas = []
    respuestas.append(
        client.get("/api/agentes/yo", headers=agente_auth(agente))
    )
    respuestas.append(
        client.get("/api/agentes/skills", headers=agente_auth(agente))
    )
    respuestas.append(
        client.post(
            "/api/agentes/skill",
            json={"vista": "Panel", "skill": "parte-dia"},
            headers=agente_auth(agente),
        )
    )

    textos = [respuesta.text for respuesta in respuestas]
    cabeceras = " ".join(
        f"{clave}: {valor}"
        for respuesta in respuestas
        for clave, valor in respuesta.headers.items()
    )
    for secreto in (agente.token, fila["hash"], fila["sal"]):
        assert secreto not in " ".join(textos)
        assert secreto not in cabeceras
        assert secreto not in caplog.text
        assert secreto not in json.dumps(_ledger(), default=str)
        assert secreto not in json.dumps(_uso_agentes(), default=str)


def test_cuerpos_cerrados_topes_y_codigos(client, escenario_agentes):
    agente = escenario_agentes.panel

    extra = client.post(
        "/api/agentes/skill",
        json={"vista": "Panel", "skill": "parte-dia", "extra": 1},
        headers=agente_auth(agente),
    )
    assert extra.status_code == 422
    assert extra.json()["error"] == "AGENTE_INVALIDO"

    ilegible = client.post(
        "/api/agentes/skill",
        content=b"{no es json",
        headers={**agente_auth(agente), "Content-Type": "application/json"},
    )
    assert ilegible.status_code == 422
    assert ilegible.json()["error"] == "AGENTE_INVALIDO"

    enorme = client.post(
        "/api/agentes/skill",
        content=json.dumps(
            {"vista": "Panel", "skill": "parte-dia", "entrada": "x" * 20000}
        ).encode(),
        headers={**agente_auth(agente), "Content-Type": "application/json"},
    )
    assert enorme.status_code == 413
    assert enorme.json()["error"] == "AGENTE_DEMASIADO_GRANDE"

    for ruta in (
        "/api/agentes",
        "/api/agentes/desconocida",
        "/api/agentes/skill/extra",
    ):
        respuesta = client.get(ruta, headers=agente_auth(agente))
        assert respuesta.status_code == 404
        assert respuesta.json()["error"] == "RUTA_AGENTE_INVALIDA"

    # No hay rutas de alta/revocación por HTTP: el CLI es el camino sancionado.
    for metodo in ("post", "put", "patch", "delete"):
        respuesta = getattr(client, metodo)(
            "/api/agentes/yo", headers=agente_auth(agente)
        )
        assert respuesta.status_code == 404
        assert respuesta.json()["error"] == "RUTA_AGENTE_INVALIDA"


def test_query_asiento_ignorada(client, escenario_agentes):
    respuesta = client.get(
        f"/api/agentes/proyectos?asiento={ASIENTO_B}",
        headers=agente_auth(escenario_agentes.obra),
    )
    assert respuesta.status_code == 200
    ids = {proyecto["id"] for proyecto in respuesta.json()["proyectos"]}
    assert escenario_agentes.proyecto_a in ids
    assert escenario_agentes.proyecto_b not in ids

    yo = client.get(
        f"/api/agentes/yo?asiento={ASIENTO_B}",
        headers=agente_auth(escenario_agentes.obra),
    )
    assert yo.json()["agente"]["asiento"] == "ORG-A"


def test_rls_entre_asientos(client, escenario_agentes):
    # Genera una llamada de cada asiento para que ``agentes_uso`` tenga filas.
    agente_peticion(client, escenario_agentes.obra, "GET", "/api/agentes/yo")
    agente_peticion(client, escenario_agentes.b, "GET", "/api/agentes/yo")

    def _contar(asiento_id: uuid.UUID) -> tuple[int, int]:
        with engine.begin() as connection:
            connection.exec_driver_sql("SET LOCAL ROLE terralia_app")
            connection.execute(
                text("SELECT set_config('app.asiento', :asiento, true)"),
                {"asiento": str(asiento_id)},
            )
            agentes = connection.execute(text("SELECT count(*) FROM agentes")).scalar()
            usos = connection.execute(
                text("SELECT count(*) FROM agentes_uso")
            ).scalar()
        return int(agentes), int(usos)

    agentes_a, usos_a = _contar(ASIENTO_A)
    agentes_b, usos_b = _contar(ASIENTO_B)
    assert agentes_a >= 1
    assert agentes_b == 1
    assert usos_a >= 1
    assert usos_b == 1

    # El propietario (CLI/tests) sí ve ambos asientos.
    with engine.begin() as connection:
        total = connection.execute(text("SELECT count(*) FROM agentes")).scalar()
    assert total == agentes_a + agentes_b


def test_revocacion_inmediata(client, escenario_agentes):
    from app.database.base import SessionLocal
    from app.services.agentes import tokens as agentes_tokens

    agente = escenario_agentes.captar
    assert client.get("/api/agentes/yo", headers=agente_auth(agente)).status_code == 200
    with SessionLocal() as db:
        agentes_tokens.revocar(db, agente.id)
    respuesta = client.get("/api/agentes/yo", headers=agente_auth(agente))
    assert respuesta.status_code == 401
    assert respuesta.json()["error"] == "TOKEN_INVALIDO"


def test_ambito_no_amplia_rol(client, escenario_agentes):
    casos = (
        (escenario_agentes.datos, "DatosEstudio", "sintesis-diagnostico", "SOLO_ESTUDIO_TITULAR"),
        (escenario_agentes.vigilancia, "Vigilancia", "seguimiento-diagnosticos", "SOLO_ESTUDIO_TITULAR"),
        (escenario_agentes.economia, "Economia", "lectura-plan", "ROL_SIN_ACCESO"),
    )
    for agente, vista, skill, codigo in casos:
        respuesta = client.post(
            "/api/agentes/skill",
            json={"vista": vista, "skill": skill},
            headers=agente_auth(agente),
        )
        assert respuesta.status_code == 403, (vista, respuesta.text)
        assert respuesta.json()["error"] == codigo

    # ``Trazas`` no está vetada por rol: el ámbito explícito sí la concede.
    trazas = agente_peticion(
        client,
        escenario_agentes.trazas,
        "POST",
        "/api/agentes/skill",
        {"vista": "Trazas", "skill": "auditoria-actividad"},
    )
    assert trazas["ok"] is True


def test_entrada_invalida_no_llama_al_llm(client, escenario_agentes, llm_agentes):
    falso = llm_agentes
    falso.reiniciar()
    agente = escenario_agentes.panel

    casos = (
        ({"vista": "NoExiste", "skill": "parte-dia"}, 404, "VISTA_INVALIDA"),
        ({"vista": "Panel", "skill": "no-existe"}, 404, "SKILL_INVALIDA"),
        ({"vista": "Trazas", "skill": "auditoria-actividad"}, 403, "FUERA_DE_AMBITO"),
        ({"vista": "Panel", "skill": "parte-dia", "extra": 1}, 422, "AGENTE_INVALIDO"),
    )
    for cuerpo, estado, codigo in casos:
        respuesta = client.post(
            "/api/agentes/skill", json=cuerpo, headers=agente_auth(agente)
        )
        assert respuesta.status_code == estado, (cuerpo, respuesta.text)
        assert respuesta.json()["error"] == codigo

    assert falso.peticiones == []


def test_auditoria_post_y_agentes_uso_cubre_get_y_post(
    client, escenario_agentes, llm_agentes
):
    agente = escenario_agentes.panel
    agente_peticion(client, agente, "GET", "/api/agentes/yo")
    agente_peticion(
        client,
        agente,
        "POST",
        "/api/agentes/skill",
        {"vista": "Panel", "skill": "parte-dia"},
    )

    # El ledger audita el POST con el módulo ``agentes`` resuelto por contrato.
    filas = [
        fila
        for fila in _ledger()
        if fila["ruta"] == "/api/agentes/skill"
    ]
    assert {fila["evento"] for fila in filas} >= {"intent", "result"}
    assert all(fila["modulo"] == "agentes" for fila in filas)
    assert all(fila["actor_id"] is None for fila in filas)
    assert all(
        agente.token not in json.dumps(fila["payload"], default=str) for fila in filas
    )

    # ``agentes_uso`` es la traza por llamada (GET y POST) con la identidad.
    usos = _uso_agentes()
    rutas = {(uso["metodo"], uso["ruta"]) for uso in usos}
    assert ("GET", "/api/agentes/yo") in rutas
    assert ("POST", "/api/agentes/skill") in rutas
    assert all(str(uso["agente_id"]) == str(agente.id) for uso in usos)
    assert all(str(uso["asiento_id"]) == str(ASIENTO_A) for uso in usos)


def test_contrato_agentes_resuelto_antes_de_plataforma(client, escenario_agentes):
    from app.core.contratos import recargar_contratos, resolver_modulo

    recargar_contratos()
    agente = resolver_modulo("/api/agentes/yo")
    assert agente.id == "agentes"
    assert agente.prefijos_ruta == ("/api/agentes",)
    assert agente.autonomia == 1
    assert agente.gate_humano_borrado is False
    assert resolver_modulo("/api/agentes/skill").id == "agentes"
    assert resolver_modulo("/api/agentesx").id == "plataforma"
    assert resolver_modulo("/api/otra-cosa").id == "plataforma"

    with engine.begin() as connection:
        ordenes = dict(
            connection.execute(
                text(
                    "SELECT id, orden FROM modulos_contrato "
                    "WHERE id IN ('agentes', 'plataforma')"
                )
            ).all()
        )
    assert ordenes["agentes"] < ordenes["plataforma"]


def test_ultimo_uso_como_maximo_una_vez_por_minuto(client, escenario_agentes):
    agente = escenario_agentes.panel
    agente_peticion(client, agente, "GET", "/api/agentes/yo")
    primero = _fila_agente(agente.id)["ultimo_uso"]
    assert primero is not None

    agente_peticion(client, agente, "GET", "/api/agentes/yo")
    assert _fila_agente(agente.id)["ultimo_uso"] == primero

    antiguo = datetime.now(UTC) - timedelta(minutes=2)
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE agentes SET ultimo_uso = :ts WHERE id = :id"),
            {"ts": antiguo, "id": str(agente.id)},
        )
    agente_peticion(client, agente, "GET", "/api/agentes/yo")
    assert _fila_agente(agente.id)["ultimo_uso"] > antiguo


def test_agente_no_escribe_en_las_colecciones_de_oficina(
    client, escenario_agentes, llm_agentes
):
    agente = escenario_agentes.panel
    with engine.begin() as connection:
        antes = connection.execute(text("SELECT count(*) FROM tareas")).scalar()

    respuesta = agente_peticion(
        client,
        agente,
        "POST",
        "/api/agentes/skill",
        {"vista": "Panel", "skill": "plan-semana"},
    )
    assert respuesta["aBandeja"] >= 1

    with engine.begin() as connection:
        despues = connection.execute(text("SELECT count(*) FROM tareas")).scalar()
        propuestas = connection.execute(
            text("SELECT count(*) FROM org_bandeja WHERE estado = 'pendiente'")
        ).scalar()
    assert despues == antes
    assert propuestas >= 1


def test_cache_control_y_www_authenticate(client, escenario_agentes):
    respuesta = client.get("/api/agentes/yo", headers=agente_auth(escenario_agentes.panel))
    assert respuesta.headers.get("cache-control") == "no-store"

    sin_token = client.get("/api/agentes/yo")
    assert sin_token.status_code == 401
    assert sin_token.headers.get("www-authenticate") == "Bearer"
