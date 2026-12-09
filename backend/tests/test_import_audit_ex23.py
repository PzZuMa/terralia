"""EX-23 · re-encadenado del ``audit.jsonl`` histórico al ledger de Postgres.

La cadena se verifica primero con el algoritmo **legacy**
(``sha256(prev_hash || JSON.stringify(obj, Object.keys(obj).sort()))``). Si
está rota se aborta con ``roto_en`` y no se escribe nada: el orquestador hace
ese preflight antes de importar cualquier colección.

Decisiones fijadas aquí:

* se importan solo eventos ``intent``/``result`` con método auditable; el
  resto (login, snapshots, ciclos de organización, métodos ``LOGIN``/``BUCLE``)
  se excluye con recuento y motivo, sin ampliar el contrato del ledger;
* el ``ts`` original se conserva; ``asiento`` se resuelve a UUID y ``usuario``
  a ``actor_id`` (si no se resuelven, el valor original queda en ``payload``);
* el resto de campos legacy se conserva en ``payload`` con ``origen``,
  ``seq_legacy`` y ``hash_legacy``;
* la cadena nueva arranca del head actual (no de ``GENESIS`` si ya hay
  eventos), usa el advisory lock y es idempotente por ``request_id``
  determinista (``uuid5`` del hash legacy);
* un segundo pase no duplica y un fallo de la transacción no deja media
  cadena;
* el manifiesto y la CLI no vuelcan payloads, correos ni contenido.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from import_ex23_soporte import (
    ACTOR_EMAIL,
    ACTOR_ID,
    ASIENTO,
    CODIGO,
    contar,
    filas,
)

from app.core import auditoria

RUTA_AUDIT = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "import"
    / "legacy_ex23_audit.py"
)
_spec_audit = importlib.util.spec_from_file_location("legacy_ex23_audit", RUTA_AUDIT)
_audit = importlib.util.module_from_spec(_spec_audit)
_spec_audit.loader.exec_module(_audit)

RUTA_ORQUESTADOR = (
    Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex23.py"
)
_spec_orq = importlib.util.spec_from_file_location("legacy_ex23", RUTA_ORQUESTADOR)
_orq = importlib.util.module_from_spec(_spec_orq)
_spec_orq.loader.exec_module(_orq)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "import_ex23"
FICHERO_VALIDO = FIXTURE / "audit" / "audit.jsonl"
FICHERO_ROTO = FIXTURE / "audit_roto" / "audit.jsonl"

MAPEABLES = 13
EXCLUIDOS = {
    "evento_no_auditable": 4,
    "metodo_no_auditable": 1,
    "ruta_invalida": 1,
}


@pytest.fixture
def escenario(escenario_import_ex23):
    return escenario_import_ex23


def _eventos() -> list[dict]:
    return filas("auditoria_eventos", "true ORDER BY seq")


def test_cadena_legacy_valida_y_rota():
    lineas = _audit.cargar_lineas(FICHERO_VALIDO)
    assert len(lineas) == 19
    assert _audit.verificar_cadena_legacy(lineas) == {"ok": True, "eventos": 19}

    rotas = _audit.cargar_lineas(FICHERO_ROTO)
    resultado = _audit.verificar_cadena_legacy(rotas)
    assert resultado["ok"] is False
    assert resultado["roto_en"] == 10


def test_canonico_legacy_reproduce_el_hash_de_la_fixture():
    primera = json.loads(_audit.cargar_lineas(FICHERO_VALIDO)[0])
    base = dict(primera)
    base.pop("prev_hash")
    base.pop("event_hash")
    assert _audit.canonico_legacy(base) == (
        '{"asiento":"IMP-E23","contrato":"1.4.0","evento":"intent",'
        '"metodo":"POST","modulo":"oficina",'
        '"ruta":"/api/oficina/clientes?asiento=IMP-E23",'
        '"ts":"2026-04-01T07:00:00.000Z"}'
    )


def test_dry_run_verifica_y_no_escribe(escenario):
    resultado = _audit.importar_auditoria(FIXTURE, CODIGO, aplicar=False)

    assert resultado["ok"] is True
    assert resultado["aplicar"] is False
    assert resultado["leidos"] == 19
    assert resultado["mapeables"] == MAPEABLES
    assert resultado["insertados"] == 0
    assert resultado["a_importar"] == MAPEABLES
    assert resultado["ya_importados"] == 0
    assert resultado["excluidos"] == EXCLUIDOS
    assert resultado["cadena_legacy"] == {"ok": True, "eventos": 19}
    assert contar("auditoria_eventos") == 0


def test_apply_reencadena_desde_genesis_y_resuelve_identidades(escenario):
    resultado = _audit.importar_auditoria(FIXTURE, CODIGO, aplicar=True)

    assert resultado["insertados"] == MAPEABLES
    assert resultado["a_importar"] == 0
    assert contar("auditoria_eventos") == MAPEABLES
    assert auditoria.verificar_cadena()["ok"] is True

    eventos = _eventos()
    assert len(eventos) == MAPEABLES
    primera = eventos[0]
    lineas = _audit.cargar_lineas(FICHERO_VALIDO)
    hash_legacy = json.loads(lineas[0])["event_hash"]
    assert primera["ts"] == datetime(2026, 4, 1, 7, 0, tzinfo=UTC)
    assert primera["prev_hash"] == "GENESIS"
    assert primera["evento"] == "intent"
    assert primera["metodo"] == "POST"
    assert primera["estado"] is None
    assert primera["asiento_id"] == ASIENTO
    assert primera["actor_id"] is None
    assert primera["modulo"] == "oficina"
    assert primera["payload"]["origen"] == "audit.jsonl"
    assert primera["payload"]["seq_legacy"] == 1
    assert primera["payload"]["hash_legacy"] == hash_legacy
    assert primera["payload"]["contrato"] == "1.4.0"

    # El evento PUT resuelve el usuario por correo y conserva el asiento.
    put = next(evento for evento in eventos if evento["metodo"] == "PUT")
    assert put["actor_id"] == ACTOR_ID
    assert put["asiento_id"] == ASIENTO
    assert put["evento"] == "result"
    assert put["estado"] == 200
    assert "usuario" not in put["payload"]

    # Un asiento desconocido no se inventa: UUID nulo y original en payload.
    desconocido = next(
        evento
        for evento in eventos
        if evento["payload"].get("asiento_legacy") == "IMP-DESCONOCIDO"
    )
    assert desconocido["asiento_id"] is None

    # Un usuario desconocido deja actor nulo y el correo original en payload.
    sin_usuario = next(
        evento
        for evento in eventos
        if evento["payload"].get("usuario") == "desconocido@example.test"
    )
    assert sin_usuario["actor_id"] is None

    # Los campos que no son columnas del contrato se conservan en payload.
    agente = next(evento for evento in eventos if "agente" in evento["payload"])
    assert agente["payload"]["agente"] == "11111111-1111-4111-8111-111111111111"
    assert agente["payload"]["contrato"] == "1.0.0"

    # Solo entran eventos y métodos del contrato; los demás se excluyeron.
    assert {evento["evento"] for evento in eventos} == {"intent", "result"}
    assert {evento["metodo"] for evento in eventos} <= {
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
    }
    serializado = json.dumps([evento["payload"] for evento in eventos])
    assert "snapshot" not in serializado
    assert "ciclo_organizacion" not in serializado
    assert "acceso_login" not in serializado
    assert "contenido sintético del snapshot" not in serializado


def test_segundo_pase_no_duplica(escenario):
    primero = _audit.importar_auditoria(FIXTURE, CODIGO, aplicar=True)
    segundo = _audit.importar_auditoria(FIXTURE, CODIGO, aplicar=True)

    assert primero["insertados"] == MAPEABLES
    assert segundo["insertados"] == 0
    assert segundo["ya_importados"] == MAPEABLES
    assert segundo["a_importar"] == 0
    assert contar("auditoria_eventos") == MAPEABLES
    assert auditoria.verificar_cadena()["ok"] is True


def test_encadena_desde_el_head_existente_sin_reescribirlo(escenario):
    existente = auditoria.append_evento(
        evento="intent",
        request_id=uuid.uuid4(),
        metodo="POST",
        ruta="/api/prueba-ex23",
        asiento_id=ASIENTO,
    )
    assert contar("auditoria_eventos") == 1

    _audit.importar_auditoria(FIXTURE, CODIGO, aplicar=True)

    assert contar("auditoria_eventos") == 1 + MAPEABLES
    eventos = _eventos()
    assert eventos[0]["event_hash"] == existente
    primero_historico = next(
        evento
        for evento in eventos
        if evento["payload"].get("origen") == "audit.jsonl"
    )
    assert primero_historico["prev_hash"] == existente
    assert auditoria.verificar_cadena()["ok"] is True
    assert auditoria.verificar_cadena(1)["ok"] is True


def test_cadena_rota_aborta_sin_escribir(escenario):
    with pytest.raises(_audit.CadenaLegacyRota) as error:
        _audit.importar_auditoria(
            FIXTURE,
            CODIGO,
            aplicar=True,
            fichero=FICHERO_ROTO,
        )
    assert error.value.roto_en == 10
    assert contar("auditoria_eventos") == 0


def test_sin_fichero_es_error(escenario, tmp_path):
    with pytest.raises(FileNotFoundError):
        _audit.importar_auditoria(tmp_path, CODIGO, aplicar=False)


def test_preflight_roto_del_orquestador_no_escribe_ninguna_coleccion(
    escenario, tmp_path
):
    import shutil

    origen = tmp_path / "data-roto"
    shutil.copytree(FIXTURE, origen)
    shutil.copyfile(origen / "audit_roto" / "audit.jsonl", origen / "audit" / "audit.jsonl")

    with pytest.raises(_audit.CadenaLegacyRota) as error:
        _orq.importar(
            origen,
            CODIGO,
            aplicar=True,
            con_auditoria=True,
        )
    assert error.value.roto_en == 10
    assert contar("clientes", "asiento_id = :a", {"a": ASIENTO}) == 0
    assert contar("proyectos", "asiento_id = :a", {"a": ASIENTO}) == 0
    assert contar("auditoria_eventos") == 0


def test_cli_audit_no_filtra_correos_ni_payloads(escenario):
    import os

    entorno = dict(os.environ)
    entorno.update(
        {
            "PLANOS_DIR": str(escenario["planos"]),
            "FREECAD_DIR": str(escenario["freecad"]),
            "DIARIO_ADJUNTOS_DIR": str(escenario["diario"]),
        }
    )
    proceso = subprocess.run(
        [
            sys.executable,
            str(RUTA_ORQUESTADOR),
            "--origen",
            str(FIXTURE),
            "--asiento",
            CODIGO,
            "--audit",
        ],
        capture_output=True,
        text=True,
        env=entorno,
        timeout=180,
    )
    assert proceso.returncode == 0, proceso.stderr
    resultado = json.loads(proceso.stdout)
    assert resultado["auditoria"]["leidos"] == 19
    assert resultado["auditoria"]["mapeables"] == MAPEABLES
    assert resultado["auditoria"]["insertados"] == 0
    assert ACTOR_EMAIL not in proceso.stdout
    assert ACTOR_EMAIL not in proceso.stderr
    assert "contenido sintético del snapshot" not in proceso.stdout
    assert "PIN_SECRETO_NO_IMPRIMIR" not in proceso.stdout
    assert "TOKEN_SECRETO_NO_IMPRIMIR" not in proceso.stdout
    assert contar("auditoria_eventos") == 0
