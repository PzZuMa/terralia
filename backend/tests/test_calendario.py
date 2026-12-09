"""Especificación ejecutable de EX-06 · Calendario ICS de vencimientos.

Derivación clean-room de ``/api/calendario.ics`` del sistema anterior:

* Ruta **sin sesión**: la clave (``?k=``) resuelve el asiento; desconocida o
  revocada → 401 ``CLAVE_INVALIDA``. La ruta sigue resolviendo ``plataforma``
  en el contrato (no se añade al módulo ``oficina``) y no se audita: es una
  lectura.
* Eventos exactos, en este orden de colecciones:
  * tareas con ``vence`` → evento en esa fecha, ``SUMMARY: Tarea: <titulo>`` y
    ``DESCRIPTION`` = ``estado`` o ``pendiente``;
  * licencias con ``fechaSolicitud`` → +60 días, ``Licencia 60d: <tramite>``;
  * certificaciones ``emitida`` con ``fecha`` → +30 días,
    ``Reclamar cert. <numero>``, ``Pendiente de cobro``;
  * encargos ``lead`` con ``fecha`` → +14 días, ``Seguir encargo: <titulo>``,
    ``Lead sin respuesta``.
* Formato RFC 5545: líneas CRLF, ``DTSTAMP`` UTC, ``DTSTART;VALUE=DATE``,
  ``SUMMARY``/``DESCRIPTION`` saneados (``,`` y ``;`` → espacio, recorte a 70)
  y UID ``terr-t/l/c/e<i>@terralia`` con el índice de la lista filtrada.
* Cabeceras: ``text/calendar; charset=utf-8``, descarga ``terralia.ics`` y
  ``Cache-Control: no-store``.
* Las claves se gestionan por seed/SQL (el legacy no tenía rutas de alta ni
  revocación): la tabla ``calendario`` es un registro global sin RLS.
"""

from __future__ import annotations

import re
import uuid

import pytest
from oficina_soporte import ASIENTO_A, ASIENTO_B, auth
from sqlalchemy import text

from app.core.contratos import resolver_modulo
from app.database.base import engine

CLAVE_A = "clave-asiento-a-0001"
CLAVE_B = "clave-asiento-b-0001"
CLAVE_REVOCADA = "clave-revocada-0001"

STAMP = re.compile(r"^DTSTAMP:\d{8}T\d{6}Z$")


def _insertar_clave(asiento_id: uuid.UUID, clave: str, revocada: bool) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO calendario (
                    id, asiento_id, clave, revocada, creado_en, actualizado_en
                )
                VALUES (
                    CAST(:id AS uuid), CAST(:asiento AS uuid), :clave, :revocada,
                    now(), now()
                )
                """
            ),
            {
                "id": str(uuid.uuid4()),
                "asiento": str(asiento_id),
                "clave": clave,
                "revocada": revocada,
            },
        )


@pytest.fixture
def claves(escenario_oficina):
    _insertar_clave(ASIENTO_A, CLAVE_A, False)
    _insertar_clave(ASIENTO_B, CLAVE_B, False)
    _insertar_clave(ASIENTO_A, CLAVE_REVOCADA, True)
    return escenario_oficina


def _crear(client, token: str, coleccion: str, item: dict):
    return client.post(
        f"/api/oficina/{coleccion}", json={"item": item}, headers=auth(token)
    )


def _ics(client, clave: str):
    return client.get("/api/calendario.ics", params={"k": clave})


def _lineas(cuerpo: str) -> list[str]:
    assert "\n\n" not in cuerpo, "el ICS no debe tener líneas vacías"
    assert "\r\n" in cuerpo
    # CRLF estricto: ningún salto suelto.
    assert re.search(r"(?<!\r)\n", cuerpo) is None
    return cuerpo.split("\r\n")


def _vevents(lineas: list[str]) -> list[list[str]]:
    bloques: list[list[str]] = []
    actual: list[str] | None = None
    for linea in lineas:
        if linea == "BEGIN:VEVENT":
            actual = []
        elif linea == "END:VEVENT":
            assert actual is not None
            bloques.append(actual)
            actual = None
        elif actual is not None:
            actual.append(linea)
    return bloques


def _sembrar_eventos(client, escenario) -> None:
    token_a = escenario.a_gestor_token
    token_b = escenario.b_gestor_token

    _crear(
        client,
        token_a,
        "tareas",
        {"titulo": "Revisar cimentación", "vence": "2026-09-01", "estado": "en_curso"},
    )
    # Tarea sin estado: DESCRIPTION cae a «pendiente» (lectura del legacy).
    _crear(
        client, token_a, "tareas", {"titulo": "Sin estado", "vence": "2026-09-02"}
    )
    # Tarea sin vence: no genera evento.
    _crear(client, token_a, "tareas", {"titulo": "Sin fecha"})

    expediente = _crear(
        client, token_a, "expedientes", {"ref": "2026-901", "titulo": "Base ICS"}
    ).json()["item"]

    _crear(
        client,
        token_a,
        "licencias",
        {
            "expedienteId": expediente["id"],
            "tramite": "obra menor",
            "fechaSolicitud": "2026-07-01",
            "estado": "presentada",
        },
    )
    # Licencia sin fecha de solicitud: no genera evento.
    _crear(
        client,
        token_a,
        "licencias",
        {"expedienteId": expediente["id"], "tramite": "sin fecha"},
    )

    _crear(
        client,
        token_a,
        "certificaciones",
        {
            "numero": "1",
            "fecha": "2026-04-01",
            "expedienteId": expediente["id"],
            "estado": "emitida",
        },
    )
    # Cobrada: no se reclama.
    _crear(
        client,
        token_a,
        "certificaciones",
        {
            "numero": "2",
            "fecha": "2026-04-02",
            "expedienteId": expediente["id"],
            "estado": "cobrada",
        },
    )

    _crear(
        client,
        token_a,
        "encargos",
        {"titulo": "Concurso escuela", "fecha": "2026-01-15", "estado": "lead"},
    )
    # Ganado: ya no se sigue.
    _crear(
        client,
        token_a,
        "encargos",
        {"titulo": "Ganado", "fecha": "2026-01-16", "estado": "ganado"},
    )

    # Ruido del otro asiento: no puede aparecer en el ICS de A.
    _crear(
        client,
        token_b,
        "tareas",
        {"titulo": "SECRETO-B", "vence": "2026-12-31", "estado": "pendiente"},
    )


def test_calendario_deriva_los_eventos_exactos(client, claves):
    _sembrar_eventos(client, claves)
    respuesta = _ics(client, CLAVE_A)
    assert respuesta.status_code == 200, respuesta.text

    assert respuesta.headers["content-type"] == "text/calendar; charset=utf-8"
    assert respuesta.headers["content-disposition"] == 'attachment; filename="terralia.ics"'
    assert respuesta.headers["cache-control"] == "no-store"

    lineas = _lineas(respuesta.text)
    assert lineas[0] == "BEGIN:VCALENDAR"
    assert lineas[1] == "VERSION:2.0"
    assert lineas[2] == "PRODID:-//TerralIA//ES"
    assert lineas[3] == "CALSCALE:GREGORIAN"
    assert lineas[-2] == "END:VCALENDAR"
    assert lineas[-1] == ""

    eventos = _vevents(lineas)
    assert len(eventos) == 5, eventos

    assert eventos[0][0] == "UID:terr-t0@terralia"
    assert STAMP.match(eventos[0][1])
    assert eventos[0][2] == "DTSTART;VALUE=DATE:20260901"
    assert eventos[0][3] == "SUMMARY:Tarea: Revisar cimentación"
    assert eventos[0][4] == "DESCRIPTION:en_curso"

    assert eventos[1][0] == "UID:terr-t1@terralia"
    assert eventos[1][2] == "DTSTART;VALUE=DATE:20260902"
    assert eventos[1][3] == "SUMMARY:Tarea: Sin estado"
    assert eventos[1][4] == "DESCRIPTION:pendiente"

    assert eventos[2][0] == "UID:terr-l0@terralia"
    assert eventos[2][2] == "DTSTART;VALUE=DATE:20260830"  # 2026-07-01 + 60
    assert eventos[2][3] == "SUMMARY:Licencia 60d: obra menor"
    assert eventos[2][4] == "DESCRIPTION:presentada"

    assert eventos[3][0] == "UID:terr-c0@terralia"
    assert eventos[3][2] == "DTSTART;VALUE=DATE:20260501"  # 2026-04-01 + 30
    assert eventos[3][3] == "SUMMARY:Reclamar cert. 1"
    assert eventos[3][4] == "DESCRIPTION:Pendiente de cobro"

    # El encargo lead cierra la lista (UID terr-e0).
    assert eventos[4][0] == "UID:terr-e0@terralia"
    assert eventos[4][2] == "DTSTART;VALUE=DATE:20260129"  # 2026-01-15 + 14
    assert eventos[4][3] == "SUMMARY:Seguir encargo: Concurso escuela"
    assert eventos[4][4] == "DESCRIPTION:Lead sin respuesta"


def test_calendario_incluye_el_encargo_lead(client, claves):
    _crear(
        client,
        claves.a_gestor_token,
        "encargos",
        {"titulo": "Seguir este", "fecha": "2026-01-15", "estado": "lead"},
    )
    eventos = _vevents(_lineas(_ics(client, CLAVE_A).text))
    assert len(eventos) == 1
    assert eventos[0][0] == "UID:terr-e0@terralia"
    assert eventos[0][2] == "DTSTART;VALUE=DATE:20260129"  # 2026-01-15 + 14
    assert eventos[0][3] == "SUMMARY:Seguir encargo: Seguir este"
    assert eventos[0][4] == "DESCRIPTION:Lead sin respuesta"


def test_calendario_sanea_y_recorta(client, claves):
    titulo = "A; B, C " + "T" * 100
    _crear(
        client,
        claves.a_gestor_token,
        "tareas",
        {"titulo": titulo, "vence": "2026-09-01", "estado": "x;y,z"},
    )
    eventos = _vevents(_lineas(_ics(client, CLAVE_A).text))
    assert len(eventos) == 1
    # El saneado y el recorte se aplican al texto completo del SUMMARY
    # («Tarea: <titulo>»), como en el legacy.
    saneado = ("Tarea: " + titulo).replace(";", " ").replace(",", " ")[:70]
    assert eventos[0][3] == "SUMMARY:" + saneado
    assert len(eventos[0][3]) == len("SUMMARY:") + 70
    assert eventos[0][4] == "DESCRIPTION:x y z"


def test_calendario_solo_los_eventos_del_asiento_de_la_clave(client, claves):
    _sembrar_eventos(client, claves)

    propio_b = _vevents(_lineas(_ics(client, CLAVE_B).text))
    assert len(propio_b) == 1
    assert propio_b[0][3] == "SUMMARY:Tarea: SECRETO-B"
    assert "SECRETO-B" not in _ics(client, CLAVE_A).text
    assert "Revisar cimentación" not in _ics(client, CLAVE_B).text


def test_calendario_clave_invalida_o_revocada(client, claves):
    for clave in ("", "no-existe", CLAVE_REVOCADA):
        respuesta = _ics(client, clave)
        assert respuesta.status_code == 401, clave
        assert respuesta.json() == {"ok": False, "error": "CLAVE_INVALIDA"}

    # Sin parámetro k tampoco hay asiento.
    respuesta = client.get("/api/calendario.ics")
    assert respuesta.status_code == 401
    assert respuesta.json() == {"ok": False, "error": "CLAVE_INVALIDA"}


def test_calendario_no_requiere_sesion(client, claves):
    # Ni cabecera de sesión ni cookie: la clave es la credencial.
    assert _ics(client, CLAVE_A).status_code == 200


def test_calendario_no_se_audita(client, claves):
    from oficina_soporte import filas_ledger

    antes = len(filas_ledger())
    assert _ics(client, CLAVE_A).status_code == 200
    assert _ics(client, "no-existe").status_code == 401
    assert len(filas_ledger()) == antes


def test_calendario_resuelve_plataforma_en_el_contrato():
    # Ruta sin sesión: se queda en plataforma (gate false), no en oficina.
    assert resolver_modulo("/api/calendario.ics").id == "plataforma"
    assert resolver_modulo("/api/backlog").id == "oficina"
