"""EX-11 · importación idempotente de DXF y su vínculo al proyecto.

El fixture sintético ``fixtures/cad_ex11`` contiene un DXF válido y su meta,
un DXF roto, un DXF de otro asiento, un huérfano y proyectos de dos asientos.
La importación:

* solo lee DXF **referenciados** por proyectos del asiento;
* registra el binario en ``planos`` con nombre UUID estable y ``cad_dxf`` con
  las unidades del meta (forzadas) o ``$INSUNITS``;
* remapea el ``plano`` del proyecto ya importado por EX-10;
* informa los inválidos y deja el proyecto sin plano;
* es idempotente (segundo pase sin cambios) y tiene checksum estable.
"""

from __future__ import annotations

import hashlib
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

RUTA_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex11.py"
_spec = importlib.util.spec_from_file_location("legacy_ex11", RUTA_SCRIPT)
_modulo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modulo)
importar = _modulo.importar

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "cad_ex11"
ASIENTO = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddee11")
CODIGO = "IMP-E11"

PROYECTO_VALIDO = uuid.UUID("11111111-1111-4111-8111-111111111111")
PROYECTO_ROTO = uuid.UUID("22222222-2222-4222-8222-222222222222")
PROYECTO_AJENO = uuid.UUID("33333333-3333-4333-8333-333333333333")
PROYECTO_SIN_PLANO = uuid.UUID("44444444-4444-4444-8444-444444444444")


@pytest.fixture
def escenario_import(tmp_path, monkeypatch):
    destino = tmp_path / "planos"
    destino.mkdir()
    monkeypatch.setenv("PLANOS_DIR", str(destino))
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at) "
                "VALUES (:id, :codigo, 'Importación EX-11', true, now(), now())"
            ),
            {"id": ASIENTO, "codigo": CODIGO},
        )
        for proyecto_id, nombre in (
            (PROYECTO_VALIDO, "Vivienda importada"),
            (PROYECTO_ROTO, "Proyecto con DXF roto"),
            (PROYECTO_AJENO, "Proyecto con DXF ajeno"),
            (PROYECTO_SIN_PLANO, "Proyecto sin plano"),
        ):
            connection.execute(
                text(
                    "INSERT INTO proyectos "
                    "(id, asiento_id, nombre, sistema, pagina, zona, comprobaciones, "
                    "conversacion, coordinaciones, creado_en, actualizado_en) "
                    "VALUES (:id, :asiento, :nombre, 'm', 1, '', '[]'::jsonb, "
                    "'[]'::jsonb, '[]'::jsonb, now(), now())"
                ),
                {"id": proyecto_id, "asiento": ASIENTO, "nombre": nombre},
            )
    return destino


def _contar(tabla: str) -> int:
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {tabla}")).scalar_one()


def _plano_del_proyecto(proyecto_id: uuid.UUID):
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT plano_id FROM proyectos WHERE id = :id"),
            {"id": proyecto_id},
        ).scalar_one()


def test_dry_run_no_escribe(escenario_import):
    resultado = importar(FIXTURE, CODIGO, aplicar=False)
    assert resultado["aplicar"] is False
    assert resultado["colecciones"]["planos"]["leidos"] == 3
    assert resultado["colecciones"]["planos"]["insertados"] == 0
    assert _contar("planos") == 0
    assert _contar("cad_dxf") == 0
    assert _plano_del_proyecto(PROYECTO_VALIDO) is None


def test_apply_importa_vincula_e_informa(escenario_import):
    resultado = importar(FIXTURE, CODIGO, aplicar=True)
    planos = resultado["colecciones"]["planos"]
    assert planos["leidos"] == 3
    assert planos["insertados"] == 1
    assert planos["invalidos"] == 1
    assert planos["ignorados"] == 2  # ajeno (meta de otro asiento) + huérfano
    assert _contar("planos") == 1
    assert _contar("cad_dxf") == 1

    with engine.connect() as connection:
        fila = (
            connection.execute(
                text(
                    "SELECT p.id, p.archivo, p.tipo, p.original, p.bytes, p.sha256, "
                    "c.unidades, c.unidades_indicadas, c.geometria "
                    "FROM planos p JOIN cad_dxf c ON c.plano_id = p.id"
                )
            )
            .mappings()
            .one()
        )
    assert fila["tipo"] == "application/dxf"
    assert fila["original"] == "vivienda.dxf"
    assert fila["sha256"] == hashlib.sha256(
        (FIXTURE / "planos" / "vivienda.dxf").read_bytes()
    ).hexdigest()
    assert fila["bytes"] == (FIXTURE / "planos" / "vivienda.dxf").stat().st_size
    assert fila["unidades"]["nombre"] == "mm"
    assert fila["unidades_indicadas"] is None
    assert len(fila["geometria"]["recintos"]) == 2
    assert (escenario_import / fila["archivo"]).is_file()

    assert _plano_del_proyecto(PROYECTO_VALIDO) == fila["id"]
    assert _plano_del_proyecto(PROYECTO_ROTO) is None
    assert _plano_del_proyecto(PROYECTO_AJENO) is None
    assert _plano_del_proyecto(PROYECTO_SIN_PLANO) is None


def test_segundo_pase_es_idempotente(escenario_import):
    primero = importar(FIXTURE, CODIGO, aplicar=True)
    segundo = importar(FIXTURE, CODIGO, aplicar=True)
    assert segundo["checksum"] == primero["checksum"]
    assert segundo["colecciones"]["planos"]["insertados"] == 0
    assert segundo["colecciones"]["planos"]["sin_cambios"] == 1
    assert _contar("planos") == 1
    assert _contar("cad_dxf") == 1
    assert _plano_del_proyecto(PROYECTO_VALIDO) is not None


def test_unidades_forzadas_del_meta(tmp_path, escenario_import):
    copia = tmp_path / "origen"
    shutil.copytree(FIXTURE, copia)
    meta = copia / "planos" / "vivienda.dxf.meta.json"
    datos = json.loads(meta.read_text(encoding="utf-8"))
    datos["unidadesIndicadas"] = "m"
    meta.write_text(json.dumps(datos), encoding="utf-8")

    importar(copia, CODIGO, aplicar=True)
    with engine.connect() as connection:
        unidades = connection.execute(
            text("SELECT unidades, unidades_indicadas FROM cad_dxf")
        ).one()
    assert unidades[0]["nombre"] == "m"
    assert unidades[0]["origen"] == "indicada"
    assert unidades[1] == "m"


def test_proyecto_no_importado_se_informa(tmp_path, escenario_import):
    copia = tmp_path / "origen"
    shutil.copytree(FIXTURE, copia)
    extra = uuid.UUID("66666666-6666-4666-8666-666666666666")
    (copia / "proyectos" / f"{extra}.json").write_text(
        json.dumps(
            {
                "id": str(extra),
                "asiento": CODIGO,
                "nombre": "Proyecto aún no importado",
                "items": [],
                "plano": {"archivo": "vivienda.dxf"},
            }
        ),
        encoding="utf-8",
    )
    resultado = importar(copia, CODIGO, aplicar=True)
    assert resultado["colecciones"]["proyectos"]["sin_importar"] == 1
    # El plano se registra una sola vez y se vincula al proyecto que sí existe.
    assert _contar("planos") == 1
    assert _contar("cad_dxf") == 1
    assert _plano_del_proyecto(PROYECTO_VALIDO) is not None


def test_cli_dry_run(escenario_import):
    backend = Path(__file__).resolve().parents[1]
    proceso = subprocess.run(
        [
            sys.executable,
            str(RUTA_SCRIPT),
            "--origen",
            str(FIXTURE),
            "--asiento",
            CODIGO,
        ],
        cwd=backend,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert proceso.returncode == 0, proceso.stderr
    salida = json.loads(proceso.stdout)
    assert salida["aplicar"] is False
    assert salida["colecciones"]["planos"]["leidos"] == 3
    assert _contar("planos") == 0
