"""EX-09 · importación idempotente de estudio, códigos, respuestas y accesos.

El repo no contiene datos reales (``data/`` no se toca); el contrato se prueba
con el fixture sintético ``fixtures/oficina_ex09`` que reproduce las formas del
sistema anterior: ``estudio.json`` por asiento, ``codigos-diagnostico.json`` y
``codigos-formulario2.json``, respuestas por código, el archivo
``*.respuestas-*.json`` de las rondas archivadas, respuestas del Formulario 2,
los JSONL de accesos y un ``trazas.jsonl`` que debe ignorarse.

Decisiones fijadas aquí:

* dry-run por defecto y checksum de recuentos e identificadores;
* upsert idempotente: el segundo pase no inserta ni reescribe;
* los accesos históricos se importan en este paquete con ``origen='importado'``
  y conservan su marca de tiempo, para no mezclarlos con los nuevos
  (``origen='api'``); la importación real sigue siendo EX-23;
* ``oficina/trazas.jsonl`` **no** se importa: el ledger de EX-02 lo sustituye;
* el asiento debe existir (EX-04 ya importado); no se inventan asientos.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from app.database.base import engine

_RUTA_SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex09.py"
)
_spec = importlib.util.spec_from_file_location("legacy_ex09", _RUTA_SCRIPT)
_modulo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modulo)
importar = _modulo.importar

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "oficina_ex09"
ASIENTO = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeefff9")
CODIGO_ASIENTO = "IMP-E9"
CODIGO_DIAG = "DIAG-IMP-1111"
CODIGO_DIAG_B = "DIAG-IMP-2222"
CODIGO_DIAG_ADMIN = "DIAG-IMP-ADMIN"
CODIGO_F2 = "F2-IMP-1111"


@pytest.fixture
def asiento_destino():
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
                VALUES (CAST(:id AS uuid), :codigo, 'Importación EX-09', true, now(), now())
                """
            ),
            {"id": str(ASIENTO), "codigo": CODIGO_ASIENTO},
        )
    return ASIENTO


def _contar(tabla: str, where: str = "", parametros: dict | None = None) -> int:
    with engine.connect() as connection:
        consulta = f"SELECT count(*) FROM {tabla}"
        if where:
            consulta += f" WHERE {where}"
        return connection.execute(text(consulta), parametros or {}).scalar_one()


def _filas(tabla: str, where: str = "", parametros: dict | None = None) -> list[dict]:
    with engine.connect() as connection:
        consulta = f"SELECT * FROM {tabla}"
        if where:
            consulta += f" WHERE {where}"
        return [
            dict(fila)
            for fila in connection.execute(text(consulta), parametros or {}).mappings()
        ]


def test_dry_run_no_escribe_y_devuelve_recuentos_y_checksum(asiento_destino):
    resultado = importar(FIXTURE, CODIGO_ASIENTO, aplicar=False)

    assert resultado["aplicar"] is False
    assert resultado["asiento"] == CODIGO_ASIENTO
    assert resultado["colecciones"]["estudio"] == {
        "leidos": 1,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    assert resultado["colecciones"]["codigos_diagnostico"]["leidos"] == 2
    assert resultado["colecciones"]["codigos_formulario2"]["leidos"] == 1
    assert resultado["colecciones"]["diagnostico"] == {
        "leidos": 3,
        "vigentes": 2,
        "archivadas": 1,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    assert resultado["colecciones"]["formulario2"]["leidos"] == 1
    assert resultado["colecciones"]["accesos"] == {
        "leidos": 3,
        "diagnostico": 2,
        "formulario2": 1,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    assert resultado["totales"]["leidos"] == 11
    assert resultado["totales"]["insertados"] == 0
    assert len(resultado["checksum"]) == 64
    int(resultado["checksum"], 16)
    assert "trazas" not in json.dumps(resultado["colecciones"])

    for tabla in (
        "estudio_datos",
        "diagnostico_codigos",
        "formulario2_codigos",
        "diagnostico_respuestas",
        "formulario2_respuestas",
        "formulario_accesos",
    ):
        assert _contar(tabla) == 0, f"el dry-run no debe escribir en {tabla}"


def test_apply_mapea_estudio_codigos_respuestas_y_accesos(asiento_destino):
    resultado = importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    assert resultado["totales"]["insertados"] == 11
    assert resultado["totales"]["invalidos"] == 0

    estudio = _filas("estudio_datos")[0]
    assert estudio["asiento_id"] == ASIENTO
    assert estudio["nombre"] == "Estudio Importado"
    assert estudio["cif"] == "B99999999"
    assert estudio["poliza_rc"] == "RC-IMP / 2027"
    assert estudio["iban"] == "ES11 1111 1111 1111 1111 1111"

    codigos = {
        fila["codigo"]: fila
        for fila in _filas("diagnostico_codigos")
    }
    assert set(codigos) == {CODIGO_DIAG, CODIGO_DIAG_ADMIN}
    assert codigos[CODIGO_DIAG_ADMIN]["rol"] == "admin"
    assert codigos[CODIGO_DIAG]["empresa"] == "Import Alfa"
    assert _contar("formulario2_codigos") == 1

    vigentes = _filas("diagnostico_respuestas", "archivada = false")
    assert {fila["codigo"] for fila in vigentes} == {CODIGO_DIAG, CODIGO_DIAG_B}
    archivadas = _filas("diagnostico_respuestas", "archivada = true")
    assert len(archivadas) == 1
    assert archivadas[0]["codigo"] == CODIGO_DIAG
    assert archivadas[0]["ronda"] >= 1
    assert archivadas[0]["datos"]["empresa"]["personas"] == 2

    f2 = _filas("formulario2_respuestas")
    assert len(f2) == 1
    assert f2[0]["codigo"] == CODIGO_F2
    assert f2[0]["datos"]["socios"]["retribucionObjetivo"] == 40000

    accesos = _filas("formulario_accesos")
    assert len(accesos) == 3
    assert {fila["origen"] for fila in accesos} == {"importado"}
    fallido = [fila for fila in accesos if not fila["ok"]]
    assert len(fallido) == 1
    assert fallido[0]["formulario"] == "diagnostico"
    assert fallido[0]["empresa"] is None
    # El histórico conserva su t (no se reescribe con la fecha de importación).
    assert fallido[0]["t"].year == 2026
    assert fallido[0]["t"].month == 1


def test_segundo_pase_es_idempotente(asiento_destino):
    primero = importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    segundo = importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)

    assert primero["checksum"] == segundo["checksum"]
    assert segundo["totales"]["insertados"] == 0
    assert segundo["totales"]["actualizados"] == 0
    assert segundo["totales"]["sin_cambios"] == primero["totales"]["insertados"]

    assert _contar("estudio_datos") == 1
    assert _contar("diagnostico_codigos") == 2
    assert _contar("formulario2_codigos") == 1
    assert _contar("diagnostico_respuestas") == 3
    assert _contar("formulario2_respuestas") == 1
    assert _contar("formulario_accesos") == 3


def test_los_accesos_importados_no_se_mezclan_con_los_nuevos(client, asiento_destino):
    importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    login = client.post(
        "/api/diagnostico/login", json={"codigo": CODIGO_DIAG}
    )
    assert login.status_code == 200, login.text

    importados = _filas(
        "formulario_accesos", "origen = 'importado'"
    )
    nuevos = _filas("formulario_accesos", "origen = 'api'")
    assert len(importados) == 3
    assert len(nuevos) == 1
    assert nuevos[0]["codigo"] == CODIGO_DIAG


def test_las_trazas_del_legacy_no_se_importan(asiento_destino):
    assert (FIXTURE / "oficina" / "trazas.jsonl").exists()
    resultado = importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    assert "trazas" not in resultado["colecciones"]
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT count(*) FROM auditoria_eventos")).scalar_one()
            == 0
        )


def test_filas_invalidas_se_informan_sin_tumbar_la_importacion(
    asiento_destino, tmp_path
):
    copia = tmp_path / "datos"
    shutil.copytree(FIXTURE, copia)
    (copia / "codigos-diagnostico.json").write_text(
        json.dumps(
            {
                "codigos": [
                    {"codigo": CODIGO_DIAG, "empresa": "Alfa", "rol": "empresa"},
                    {"empresa": "Sin código", "rol": "empresa"},
                    {"codigo": "", "empresa": "Vacío"},
                ]
            }
        ),
        encoding="utf-8",
    )
    (copia / "diagnostico" / "ROTO.json").write_text("{no es json", encoding="utf-8")

    resultado = importar(copia, CODIGO_ASIENTO, aplicar=False)
    assert resultado["colecciones"]["codigos_diagnostico"]["leidos"] == 3
    assert resultado["colecciones"]["codigos_diagnostico"]["invalidos"] == 2
    assert resultado["colecciones"]["diagnostico"]["invalidos"] >= 1


def test_asiento_inexistente_falla():
    with pytest.raises(ValueError):
        importar(FIXTURE, "NO-EXISTE", aplicar=False)


def test_cli_en_dry_run(asiento_destino):
    completado = subprocess.run(
        [
            sys.executable,
            str(_RUTA_SCRIPT),
            "--origen",
            str(FIXTURE),
            "--asiento",
            CODIGO_ASIENTO,
        ],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True,
        text=True,
        check=True,
    )
    resultado = json.loads(completado.stdout)
    assert resultado["aplicar"] is False
    assert resultado["asiento"] == CODIGO_ASIENTO
    assert resultado["totales"]["leidos"] == 11
    assert _contar("estudio_datos") == 0
