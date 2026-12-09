"""EX-07 · importación idempotente de horas y diario de obra.

El repo no contiene datos reales (``data/`` está vacío); el contrato se prueba
con un fixture sintético que reproduce las formas del legacy: ids UUID, fechas
ISO con ``Z``, horas con un ``usuarioId`` viejo que **no** se mapea a usuarios
nuevos (se conserva la etiqueta ``usuario``), entradas de diario con fotos
dataURL y fotos inválidas.

Decisiones fijadas aquí:

* las filas históricas de horas y diario conservan ``usuario`` y dejan
  ``usuario_id`` nulo; no se inventan usuarios;
* ``expedienteId`` se valida contra los expedientes ya importados (EX-04 debe
  ir antes); una referencia desconocida descarta la fila y se informa;
* las fotos dataURL se extraen a disco con el mismo servicio que usa la API y
  se registran en ``diario_adjuntos``; una foto inválida se omite y se informa,
  sin perder la entrada;
* dry-run por defecto, checksum de recuentos e ids y segundo pase sin cambios.

La importación real de los datos del estudio es EX-23: este script solo deja el
mecanismo probado, sin tocar ``data/`` ni ``.env``.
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
    Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex07.py"
)
_spec = importlib.util.spec_from_file_location("legacy_ex07", _RUTA_SCRIPT)
_modulo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modulo)
importar = _modulo.importar

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "oficina_ex07"
ASIENTO = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeefff7")
CODIGO = "IMP-E7"

EXPEDIENTE_1 = "e0000000-0000-4000-8000-000000000201"
EXPEDIENTE_2 = "e0000000-0000-4000-8000-000000000202"


@pytest.fixture
def asiento_destino():
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
                VALUES (CAST(:id AS uuid), :codigo, 'Importación EX-07', true, now(), now())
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


@pytest.fixture
def adjuntos(tmp_path, monkeypatch):
    destino = tmp_path / "adjuntos"
    monkeypatch.setenv("DIARIO_ADJUNTOS_DIR", str(destino))
    return destino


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


def _ficheros(base) -> list:
    return [ruta for ruta in base.rglob("*") if ruta.is_file()] if base.exists() else []


def test_dry_run_no_escribe_y_devuelve_recuentos_y_checksum(
    asiento_destino, adjuntos
):
    resultado = importar(FIXTURE, CODIGO, aplicar=False)

    assert resultado["aplicar"] is False
    assert resultado["asiento"] == CODIGO
    assert resultado["colecciones"]["horas"] == {
        "leidos": 4,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 2,
    }
    assert resultado["colecciones"]["diarioobra"] == {
        "leidos": 4,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 2,
        "adjuntos": 2,
        "adjuntos_invalidos": 1,
    }
    assert resultado["totales"] == {
        "leidos": 8,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 4,
        "adjuntos": 2,
        "adjuntos_invalidos": 1,
    }
    assert len(resultado["checksum"]) == 64
    int(resultado["checksum"], 16)

    for tabla in ("horas", "diario_obra", "diario_adjuntos"):
        assert _contar(tabla) == 0, "el dry-run no debe escribir"
    assert _ficheros(adjuntos) == []


def test_apply_mapea_json_a_tablas_y_extrae_fotos(asiento_destino, adjuntos):
    resultado = importar(FIXTURE, CODIGO, aplicar=True)

    assert resultado["colecciones"]["horas"]["insertados"] == 2
    assert resultado["colecciones"]["horas"]["invalidos"] == 2
    assert resultado["colecciones"]["diarioobra"]["insertados"] == 2
    assert resultado["colecciones"]["diarioobra"]["invalidos"] == 2
    assert resultado["totales"]["insertados"] == 4

    # Horas: usuario histórico conservado, usuario_id nulo, normalización.
    hora = _fila("horas", "f1000000-0000-4000-8000-000000000001")
    assert hora["asiento_id"] == ASIENTO
    assert hora["usuario_id"] is None
    assert hora["usuario"] == "Socio Histórico"
    assert hora["expediente_id"] == uuid.UUID(EXPEDIENTE_1)
    assert hora["fase"] == "medición"
    assert hora["tipo"] == "directa"
    assert hora["minutos"] == 90
    assert hora["nota"] == "Visita de obra"
    assert hora["t"].isoformat().startswith("2026-03-01T09:00:00")

    estructural = _fila("horas", "f1000000-0000-4000-8000-000000000002")
    assert estructural["usuario_id"] is None
    assert estructural["expediente_id"] is None
    assert estructural["fase"] == "general"
    assert estructural["tipo"] == "estructural"
    assert estructural["minutos"] == 1
    assert estructural["nota"] == ""

    # Diario: la entrada con una foto inválida se conserva y guarda las válidas.
    entrada = _fila("diario_obra", "d1000000-0000-4000-8000-000000000001")
    assert entrada["asiento_id"] == ASIENTO
    assert entrada["usuario_id"] is None
    assert entrada["usuario"] == "Socio Histórico"
    assert entrada["tipo"] == "visita"
    assert entrada["texto"] == "Cubierta al 80%, fontanero sin venir"
    assert entrada["expediente_id"] == uuid.UUID(EXPEDIENTE_1)
    assert entrada["origen"] == "diario"
    assert entrada["fecha"].isoformat().startswith("2026-03-02T10:00:00")
    assert entrada["creado_en"].isoformat().startswith("2026-03-02T10:00:00")
    assert entrada["actualizado_en"].isoformat().startswith("2026-03-02T10:05:00")

    segunda = _fila("diario_obra", "d1000000-0000-4000-8000-000000000002")
    assert segunda["expediente_id"] is None
    assert segunda["fecha"].isoformat().startswith("2026-03-03T08:00:00")

    with engine.connect() as connection:
        adjuntos_db = [
            dict(fila)
            for fila in connection.execute(
                text(
                    "SELECT * FROM diario_adjuntos "
                    "WHERE diario_id = CAST(:id AS uuid) ORDER BY nombre"
                ),
                {"id": "d1000000-0000-4000-8000-000000000001"},
            ).mappings()
        ]
    assert len(adjuntos_db) == 2
    assert {fila["nombre"] for fila in adjuntos_db} == {"obra-1.jpg", "obra-2.png"}
    assert {fila["mime"] for fila in adjuntos_db} == {"image/jpeg", "image/png"}
    assert all(fila["asiento_id"] == ASIENTO for fila in adjuntos_db)
    assert all(fila["bytes"] > 0 for fila in adjuntos_db)
    # La ruta es relativa y no contiene el nombre del cliente.
    assert all(not Path(fila["ruta"]).is_absolute() for fila in adjuntos_db)
    assert all(
        Path(fila["ruta"]).name not in {"obra-1.jpg", "obra-2.png"}
        for fila in adjuntos_db
    )

    ficheros = _ficheros(adjuntos)
    assert len(ficheros) == 2
    assert all(adjuntos in ruta.parents for ruta in ficheros)


def test_importacion_es_idempotente_y_checksum_estable(asiento_destino, adjuntos):
    primero = importar(FIXTURE, CODIGO, aplicar=False)
    segundo = importar(FIXTURE, CODIGO, aplicar=False)
    assert primero["checksum"] == segundo["checksum"]

    aplicado = importar(FIXTURE, CODIGO, aplicar=True)
    assert aplicado["checksum"] == primero["checksum"]
    assert aplicado["totales"]["insertados"] == 4
    ficheros = _ficheros(adjuntos)
    assert len(ficheros) == 2

    repetido = importar(FIXTURE, CODIGO, aplicar=True)
    assert repetido["checksum"] == primero["checksum"]
    assert repetido["colecciones"]["horas"]["sin_cambios"] == 2
    assert repetido["colecciones"]["diarioobra"]["sin_cambios"] == 2
    assert repetido["totales"] == {
        "leidos": 8,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 4,
        "invalidos": 4,
        "adjuntos": 2,
        "adjuntos_invalidos": 1,
    }
    # No se duplican adjuntos ni ficheros en el segundo pase.
    assert _contar("horas") == 2
    assert _contar("diario_obra") == 2
    assert _contar("diario_adjuntos") == 2
    assert _ficheros(adjuntos) == ficheros


def test_origen_sin_ficheros_es_valido(asiento_destino, adjuntos, tmp_path):
    resultado = importar(tmp_path, CODIGO, aplicar=False)
    assert resultado["colecciones"]["horas"]["leidos"] == 0
    assert resultado["colecciones"]["diarioobra"]["leidos"] == 0
    assert resultado["totales"] == {
        "leidos": 0,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
        "adjuntos": 0,
        "adjuntos_invalidos": 0,
    }


def test_cli_en_dry_run(asiento_destino, adjuntos, capsys):
    codigo = _modulo.main(["--origen", str(FIXTURE), "--asiento", CODIGO])
    assert codigo == 0
    salida = json.loads(capsys.readouterr().out)
    assert salida["aplicar"] is False
    assert salida["totales"]["leidos"] == 8
    assert _contar("horas") == 0
    assert _ficheros(adjuntos) == []


def test_origen_inexistente_es_error(asiento_destino, adjuntos, tmp_path):
    with pytest.raises(FileNotFoundError):
        importar(tmp_path / "no-existe", CODIGO, aplicar=False)


def test_asiento_inexistente_es_error(tmp_path, adjuntos):
    for nombre in ("horas", "diarioobra"):
        (tmp_path / f"{nombre}.json").write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(ValueError, match="asiento"):
        importar(tmp_path, "NO-EXISTE", aplicar=False)
