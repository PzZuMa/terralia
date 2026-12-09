"""EX-05 · importación idempotente de las colecciones de oficina.

El repo no contiene datos reales (``data/`` está vacío); el contrato se prueba
con un fixture sintético que reproduce las formas del legacy: ids UUID,
``creadoEn`` ISO con ``Z``, importes numéricos, referencias a expedientes y el
documento de acta de evaluación con consultas y pronunciamiento.

La importación real de los datos del estudio es EX-23: este script solo deja
el mecanismo probado, en dry-run por defecto y sin tocar ``data/``.
"""

from __future__ import annotations

import importlib.util
import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from app.database.base import engine

# ``scripts/import`` contiene una palabra reservada de Python: se carga el
# módulo por ruta en lugar de usar una sentencia ``import``.
_RUTA_SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex05.py"
)
_spec = importlib.util.spec_from_file_location("legacy_ex05", _RUTA_SCRIPT)
_modulo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modulo)
importar = _modulo.importar

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "oficina_ex05"
ASIENTO = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeefff5")
CODIGO = "IMP-E5"

EXPEDIENTE_1 = "e0000000-0000-4000-8000-000000000101"
EXPEDIENTE_2 = "e0000000-0000-4000-8000-000000000102"


@pytest.fixture
def asiento_destino():
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
                VALUES (CAST(:id AS uuid), :codigo, 'Importación EX-05', true, now(), now())
                """
            ),
            {"id": str(ASIENTO), "codigo": CODIGO},
        )
        for expediente in (EXPEDIENTE_1, EXPEDIENTE_2):
            connection.execute(
                text(
                    """
                    INSERT INTO expedientes (
                        id, asiento_id, ref, titulo, creado_en, actualizado_en
                    )
                    VALUES (
                        CAST(:id AS uuid), CAST(:asiento AS uuid), :ref, :ref, now(), now()
                    )
                    """
                ),
                {"id": expediente, "asiento": str(ASIENTO), "ref": expediente[-3:]},
            )
    return ASIENTO


def _contar(tabla: str) -> int:
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {tabla}")).scalar_one()


def _fila(tabla: str, item_id: str) -> dict:
    with engine.connect() as connection:
        return dict(
            connection.execute(
                text(f"SELECT * FROM {tabla} WHERE id = CAST(:id AS uuid)"),
                {"id": item_id},
            )
            .mappings()
            .one()
        )


def test_dry_run_no_escribe_y_devuelve_recuentos_y_checksum(asiento_destino):
    resultado = importar(FIXTURE, CODIGO, aplicar=False)

    assert resultado["aplicar"] is False
    assert resultado["asiento"] == CODIGO
    assert resultado["colecciones"]["ordenes"] == {
        "leidos": 2,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    assert resultado["colecciones"]["certificaciones"]["leidos"] == 3
    assert resultado["colecciones"]["certificaciones"]["invalidos"] == 1
    assert resultado["colecciones"]["actas"]["leidos"] == 2
    assert resultado["colecciones"]["actas"]["invalidos"] == 1
    assert resultado["colecciones"]["licencias"]["leidos"] == 2
    assert resultado["colecciones"]["licencias"]["invalidos"] == 1
    assert resultado["totales"] == {
        "leidos": 9,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 3,
    }
    assert resultado["acta_evaluacion"]["leidos"] == 2
    assert len(resultado["checksum"]) == 64
    int(resultado["checksum"], 16)

    for tabla in (
        "ordenes",
        "certificaciones",
        "actas",
        "licencias",
        "acta_evaluaciones",
        "acta_evaluacion_pronunciamientos",
    ):
        assert _contar(tabla) == 0, "el dry-run no debe escribir"


def test_apply_mapea_json_a_tablas(asiento_destino):
    resultado = importar(FIXTURE, CODIGO, aplicar=True)

    assert resultado["colecciones"]["ordenes"]["insertados"] == 2
    assert resultado["colecciones"]["certificaciones"]["insertados"] == 2
    assert resultado["colecciones"]["actas"]["insertados"] == 1
    assert resultado["colecciones"]["licencias"]["insertados"] == 1
    assert resultado["totales"]["insertados"] == 6
    assert resultado["totales"]["invalidos"] == 3

    orden = _fila("ordenes", "a0000000-0000-4000-8000-000000000002")
    assert orden["asiento_id"] == ASIENTO
    assert orden["expediente_id"] == uuid.UUID(EXPEDIENTE_2)
    assert orden["fecha"].isoformat() == "2026-03-02"
    assert orden["tipo"] is None
    assert orden["descripcion"] == "Orden sin tipo"
    assert orden["creado_en"].isoformat().startswith("2026-03-02T09:00:00")

    certificacion = _fila(
        "certificaciones", "c0000000-0000-4000-8000-000000000001"
    )
    assert certificacion["expediente_id"] == uuid.UUID(EXPEDIENTE_1)
    assert certificacion["numero"] == "1"
    assert certificacion["importe"] == 3000
    assert certificacion["estado"] == "cobrada"
    assert certificacion["fecha_emision"].isoformat() == "2026-04-01"
    assert certificacion["fecha_cobro"].isoformat() == "2026-05-01"

    # Duplicado de número dentro del mismo expediente: el legacy lo permitía.
    duplicada = _fila(
        "certificaciones", "c0000000-0000-4000-8000-000000000002"
    )
    assert duplicada["numero"] == "1"
    assert duplicada["importe"] == 1000.5
    assert duplicada["fecha_cobro"] is None

    acta = _fila("actas", "b0000000-0000-4000-8000-000000000001")
    assert acta["expediente_id"] == uuid.UUID(EXPEDIENTE_1)
    assert acta["resumen"] == "Acta válida"
    assert acta["participantes"] == "Dirección, contratista"

    licencia = _fila("licencias", "d0000000-0000-4000-8000-000000000001")
    assert licencia["expediente_id"] == uuid.UUID(EXPEDIENTE_2)
    assert licencia["tramite"] == "obra menor"
    assert licencia["fecha_solicitud"].isoformat() == "2026-07-01"
    assert licencia["ref_expediente"] == "LIC-7"

    assert _contar("acta_evaluaciones") == 2
    assert _contar("acta_evaluacion_pronunciamientos") == 1
    consulta = _fila("acta_evaluaciones", "f0000000-0000-4000-8000-000000000001")
    assert consulta["asiento_id"] == ASIENTO
    assert consulta["usuario"] == "Socio"
    assert consulta["pregunta"] == "¿Qué DSO tenemos?"
    assert consulta["respuesta"] == "18 días"
    assert consulta["fuentes"] == ["informe"]
    assert consulta["valoracion"] == 4
    assert consulta["minutos_ahorrados"] == 15

    with engine.connect() as connection:
        pronunciamiento = dict(
            connection.execute(
                text(
                    "SELECT * FROM acta_evaluacion_pronunciamientos "
                    "WHERE asiento_id = CAST(:asiento AS uuid)"
                ),
                {"asiento": str(ASIENTO)},
            )
            .mappings()
            .one()
        )
    assert pronunciamiento["decision"] == "GO CON AJUSTES"
    assert pronunciamiento["por"] == "Socio"


def test_importacion_es_idempotente_y_checksum_estable(asiento_destino):
    primero = importar(FIXTURE, CODIGO, aplicar=False)
    segundo = importar(FIXTURE, CODIGO, aplicar=False)
    assert primero["checksum"] == segundo["checksum"]

    aplicado = importar(FIXTURE, CODIGO, aplicar=True)
    assert aplicado["checksum"] == primero["checksum"]
    assert aplicado["totales"]["insertados"] == 6

    repetido = importar(FIXTURE, CODIGO, aplicar=True)
    assert repetido["totales"] == {
        "leidos": 9,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 6,
        "invalidos": 3,
    }
    assert repetido["acta_evaluacion"]["insertados"] == 0
    assert repetido["acta_evaluacion"]["sin_cambios"] == 2
    assert repetido["acta_evaluacion"]["pronunciamiento"] == "sin_cambios"

    assert _contar("ordenes") == 2
    assert _contar("certificaciones") == 2
    assert _contar("actas") == 1
    assert _contar("licencias") == 1
    assert _contar("acta_evaluaciones") == 2
    assert _contar("acta_evaluacion_pronunciamientos") == 1


def test_origen_sin_acta_evaluacion_es_valido(asiento_destino, tmp_path):
    for nombre in ("ordenes", "certificaciones", "actas", "licencias"):
        (tmp_path / f"{nombre}.json").write_text(json.dumps([]), encoding="utf-8")

    resultado = importar(tmp_path, CODIGO, aplicar=False)
    assert resultado["acta_evaluacion"] == {
        "leidos": 0,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
        "pronunciamiento": "sin_documento",
    }


def test_cli_en_dry_run(asiento_destino, capsys):
    codigo = _modulo.main(
        ["--origen", str(FIXTURE), "--asiento", CODIGO]
    )
    assert codigo == 0
    salida = json.loads(capsys.readouterr().out)
    assert salida["aplicar"] is False
    assert salida["totales"]["leidos"] == 9
    assert _contar("ordenes") == 0


def test_origen_inexistente_es_error(asiento_destino, tmp_path):
    with pytest.raises(FileNotFoundError):
        importar(tmp_path / "no-existe", CODIGO, aplicar=False)


def test_asiento_inexistente_es_error(tmp_path):
    for nombre in ("ordenes", "certificaciones", "actas", "licencias"):
        (tmp_path / f"{nombre}.json").write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(ValueError, match="asiento"):
        importar(tmp_path, "NO-EXISTE", aplicar=False)
