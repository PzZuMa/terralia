"""EX-04 · importación idempotente desde las colecciones JSON de oficina.

El repo no contiene datos reales (``data/`` está vacío); el contrato se prueba
con un fixture sintético que reproduce las formas del legacy: ids UUID,
``creadoEn`` ISO con ``Z``, importes numéricos, referencias entre colecciones,
dos clientes con el mismo nombre en distinto caso y HTML almacenado.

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
    Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex04.py"
)
_spec = importlib.util.spec_from_file_location("legacy_ex04", _RUTA_SCRIPT)
_modulo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modulo)
importar = _modulo.importar

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "oficina_ex04"
ASIENTO = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeefff1")
CODIGO = "IMP-A"


@pytest.fixture
def asiento_destino():
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
                VALUES (CAST(:id AS uuid), :codigo, 'Importación', true, now(), now())
                """
            ),
            {"id": str(ASIENTO), "codigo": CODIGO},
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
    assert resultado["colecciones"]["clientes"] == {
        "leidos": 2,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    assert resultado["colecciones"]["expedientes"]["leidos"] == 2
    assert resultado["colecciones"]["encargos"]["leidos"] == 1
    assert resultado["totales"] == {
        "leidos": 5,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    assert len(resultado["checksum"]) == 64
    int(resultado["checksum"], 16)

    for tabla in ("clientes", "expedientes", "encargos"):
        assert _contar(tabla) == 0, "el dry-run no debe escribir"


def test_apply_mapea_json_a_tablas_y_conserva_referencias(asiento_destino):
    resultado = importar(FIXTURE, CODIGO, aplicar=True)

    assert resultado["colecciones"]["clientes"]["insertados"] == 2
    assert resultado["colecciones"]["expedientes"]["insertados"] == 2
    assert resultado["colecciones"]["encargos"]["insertados"] == 1
    assert resultado["totales"]["insertados"] == 5
    assert _contar("clientes") == 2
    assert _contar("expedientes") == 2
    assert _contar("encargos") == 1

    cliente = _fila("clientes", "c0000000-0000-4000-8000-000000000001")
    assert cliente["asiento_id"] == ASIENTO
    assert cliente["nombre"] == "Comunidad Mar 3"
    assert cliente["nif"] == "B-12345678"
    assert cliente["notas"] == "<b>Cliente histórico</b>"
    assert cliente["creado_en"].isoformat().startswith("2026-01-01T10:00:00")

    # Dos clientes con el mismo nombre en distinto caso: el legacy los permite.
    with engine.connect() as connection:
        nombres = [
            fila[0]
            for fila in connection.execute(
                text("SELECT nombre FROM clientes ORDER BY creado_en")
            )
        ]
    assert nombres == ["Comunidad Mar 3", "comunidad mar 3"]

    expediente = _fila("expedientes", "e0000000-0000-4000-8000-000000000001")
    assert expediente["cliente_id"] == uuid.UUID(
        "c0000000-0000-4000-8000-000000000001"
    )
    assert expediente["honorarios"] == 20000
    assert expediente["municipio"] == "Vélez-Málaga"
    assert expediente["estado"] == "en obra"
    assert expediente["creado_en"].isoformat().startswith("2026-01-03T11:00:00")

    sin_cliente = _fila("expedientes", "e0000000-0000-4000-8000-000000000002")
    assert sin_cliente["cliente_id"] is None
    assert sin_cliente["honorarios"] == 1500.5

    encargo = _fila("encargos", "f0000000-0000-4000-8000-000000000001")
    assert encargo["titulo"] == "Concurso escuela"
    assert encargo["probabilidad"] == 30
    assert encargo["importe"] == 10000.5
    assert encargo["fecha"].isoformat() == "2026-02-01"


def test_importacion_es_idempotente_y_checksum_estable(asiento_destino):
    primero = importar(FIXTURE, CODIGO, aplicar=False)
    segundo = importar(FIXTURE, CODIGO, aplicar=False)
    assert primero["checksum"] == segundo["checksum"]

    aplicado = importar(FIXTURE, CODIGO, aplicar=True)
    assert aplicado["checksum"] == primero["checksum"]
    assert aplicado["totales"]["insertados"] == 5

    repetido = importar(FIXTURE, CODIGO, aplicar=True)
    assert repetido["totales"] == {
        "leidos": 5,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 5,
        "invalidos": 0,
    }
    for tabla in ("clientes", "expedientes", "encargos"):
        assert _contar(tabla) == (2 if tabla != "encargos" else 1)


def test_origen_inexistente_es_error(asiento_destino, tmp_path):
    with pytest.raises(FileNotFoundError):
        importar(tmp_path / "no-existe", CODIGO, aplicar=False)


def test_asiento_inexistente_es_error(tmp_path):
    (tmp_path / "clientes.json").write_text(json.dumps([]), encoding="utf-8")
    (tmp_path / "expedientes.json").write_text(json.dumps([]), encoding="utf-8")
    (tmp_path / "encargos.json").write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(ValueError, match="asiento"):
        importar(tmp_path, "NO-EXISTE", aplicar=False)
