"""EX-06 · importación idempotente de tareas, lecciones, peritaciones y apuntes.

El repo no contiene datos reales (``data/`` está vacío); el contrato se prueba
con un fixture sintético que reproduce las formas del legacy: ids UUID,
``creadoEn`` ISO con ``Z``, importes numéricos, referencias a expedientes, el
documento por asiento ``backlog.json`` y el ``calendario.json`` global con una
entrada por asiento.

Decisiones fijadas aquí:

* ``tareas`` preserva el dato crudo (``hecha`` sin ``estado``): la
  normalización de lectura es del API, no de la importación.
* ``backlog.json`` se modela como documento del asiento; ``calendario.json`` es
  global y se importa solo la entrada del asiento pedido. Si faltan, la
  importación sigue siendo válida y lo informa.
* ``expedienteId`` se valida contra los expedientes ya importados (EX-04 debe
  ir antes); una referencia desconocida descarta la fila y se informa.

La importación real de los datos del estudio es EX-23: este script solo deja el
mecanismo probado, en dry-run por defecto y sin tocar ``data/``.
"""

from __future__ import annotations

import importlib.util
import json
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import text

from app.database.base import engine

# ``scripts/import`` contiene una palabra reservada de Python: se carga el
# módulo por ruta en lugar de usar una sentencia ``import``.
_RUTA_SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex06.py"
)
_spec = importlib.util.spec_from_file_location("legacy_ex06", _RUTA_SCRIPT)
_modulo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modulo)
importar = _modulo.importar

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "oficina_ex06"
ASIENTO = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeefff6")
CODIGO = "IMP-E6"

EXPEDIENTE_1 = "e0000000-0000-4000-8000-000000000201"
EXPEDIENTE_2 = "e0000000-0000-4000-8000-000000000202"

COLECCIONES = ("tareas", "lecciones", "peritaciones", "apuntes")


@pytest.fixture
def asiento_destino():
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
                VALUES (CAST(:id AS uuid), :codigo, 'Importación EX-06', true, now(), now())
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
    assert resultado["colecciones"]["tareas"] == {
        "leidos": 4,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 2,
    }
    assert resultado["colecciones"]["lecciones"]["leidos"] == 3
    assert resultado["colecciones"]["lecciones"]["invalidos"] == 1
    assert resultado["colecciones"]["peritaciones"]["leidos"] == 3
    assert resultado["colecciones"]["peritaciones"]["invalidos"] == 1
    assert resultado["colecciones"]["apuntes"]["leidos"] == 3
    assert resultado["colecciones"]["apuntes"]["invalidos"] == 1
    assert resultado["totales"] == {
        "leidos": 13,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 5,
    }
    assert resultado["backlog"] == {
        "leidos": 2,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    assert resultado["calendario"] == {
        "leidos": 1,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
        "estado": "ok",
    }
    assert len(resultado["checksum"]) == 64
    int(resultado["checksum"], 16)

    for tabla in (*COLECCIONES, "backlog", "calendario"):
        assert _contar(tabla) == 0, "el dry-run no debe escribir"


def test_apply_mapea_json_a_tablas(asiento_destino):
    resultado = importar(FIXTURE, CODIGO, aplicar=True)

    assert resultado["colecciones"]["tareas"]["insertados"] == 2
    assert resultado["colecciones"]["lecciones"]["insertados"] == 2
    assert resultado["colecciones"]["peritaciones"]["insertados"] == 2
    assert resultado["colecciones"]["apuntes"]["insertados"] == 2
    assert resultado["totales"]["insertados"] == 8
    assert resultado["totales"]["invalidos"] == 5

    # El dato crudo se preserva: hecha=true sin estado se normaliza al leer.
    antigua = _fila("tareas", "a1000000-0000-4000-8000-000000000001")
    assert antigua["asiento_id"] == ASIENTO
    assert antigua["titulo"] == "Tarea antigua hecha"
    assert antigua["estado"] is None
    assert antigua["hecha"] is True
    assert antigua["vence"] is None
    assert antigua["creado_en"].isoformat().startswith("2026-01-10T08:00:00")

    en_curso = _fila("tareas", "a1000000-0000-4000-8000-000000000002")
    assert en_curso["vence"].isoformat() == "2026-09-01"
    assert en_curso["estado"] == "en_curso"
    assert en_curso["hecha"] is False
    assert en_curso["expediente_id"] == uuid.UUID(EXPEDIENTE_1)
    assert en_curso["actualizado_en"].isoformat().startswith("2026-02-01T10:30:00")

    leccion = _fila("lecciones", "b1000000-0000-4000-8000-000000000001")
    assert leccion["fecha"].isoformat() == "2026-01-04"
    assert leccion["titulo"] == "Verificar replanteo antes de cimentar"
    assert leccion["detalle"] == "El replanteo se hizo tarde"
    assert leccion["ambito"] == "técnica"
    assert leccion["expediente_id"] == uuid.UUID(EXPEDIENTE_1)
    assert leccion["aplicada"] is True

    sin_expediente = _fila("lecciones", "b1000000-0000-4000-8000-000000000002")
    assert sin_expediente["expediente_id"] is None
    assert sin_expediente["aplicada"] is False

    peritacion = _fila("peritaciones", "c1000000-0000-4000-8000-000000000001")
    assert peritacion["fecha"].isoformat() == "2026-01-03"
    assert peritacion["tipo"] == "patología"
    assert peritacion["cliente"] == "Comunidad Mar 3"
    assert peritacion["elemento"] == "forjado"
    assert peritacion["hipotesis"] == "Humedad ascendente"
    assert peritacion["hallazgos"] == "Fisuras"
    assert peritacion["causa"] == "Capilaridad"
    assert peritacion["estado"] == "borrador"
    assert peritacion["expediente_id"] == uuid.UUID(EXPEDIENTE_2)

    apunte = _fila("apuntes", "d1000000-0000-4000-8000-000000000001")
    assert apunte["importe"] == Decimal("49.9")
    assert apunte["tipo"] == "gasto"
    assert apunte["categoria"] == "software/suscripciones"
    assert apunte["concepto"] == "Suscripción mensual"
    assert apunte["expediente_id"] == uuid.UUID(EXPEDIENTE_1)

    # Backlog: la prioridad ausente cae a media y el estado a pendiente.
    with engine.connect() as connection:
        filas = [
            dict(fila)
            for fila in connection.execute(
                text("SELECT * FROM backlog ORDER BY t, id")
            ).mappings()
        ]
    assert len(filas) == 2
    assert filas[0]["titulo"] == "Ítem uno"
    assert filas[0]["prioridad"] == "alta"
    assert filas[0]["estado"] == "pendiente"
    assert filas[0]["pedido_por"] == "Socio"
    assert filas[0]["t"].isoformat().startswith("2026-03-01T08:00:00")
    assert filas[1]["titulo"] == "Ítem dos"
    assert filas[1]["prioridad"] == "media"
    assert filas[1]["estado"] == "pendiente"
    assert filas[1]["pedido_por"] is None

    # Calendario: solo la entrada del asiento pedido.
    with engine.connect() as connection:
        claves = [
            dict(fila)
            for fila in connection.execute(
                text("SELECT asiento_id, clave, revocada FROM calendario")
            ).mappings()
        ]
    assert claves == [
        {"asiento_id": ASIENTO, "clave": "clave-fixture-e6", "revocada": False}
    ]


def test_importacion_es_idempotente_y_checksum_estable(asiento_destino):
    primero = importar(FIXTURE, CODIGO, aplicar=False)
    segundo = importar(FIXTURE, CODIGO, aplicar=False)
    assert primero["checksum"] == segundo["checksum"]

    aplicado = importar(FIXTURE, CODIGO, aplicar=True)
    assert aplicado["checksum"] == primero["checksum"]
    assert aplicado["totales"]["insertados"] == 8
    assert aplicado["backlog"]["insertados"] == 2
    assert aplicado["calendario"]["insertados"] == 1

    repetido = importar(FIXTURE, CODIGO, aplicar=True)
    assert repetido["totales"] == {
        "leidos": 13,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 8,
        "invalidos": 5,
    }
    assert repetido["backlog"]["sin_cambios"] == 2
    assert repetido["calendario"]["sin_cambios"] == 1

    for tabla, esperado in (
        ("tareas", 2),
        ("lecciones", 2),
        ("peritaciones", 2),
        ("apuntes", 2),
        ("backlog", 2),
        ("calendario", 1),
    ):
        assert _contar(tabla) == esperado, tabla


def test_origen_sin_backlog_ni_calendario_es_valido(asiento_destino, tmp_path):
    for nombre in COLECCIONES:
        (tmp_path / f"{nombre}.json").write_text(json.dumps([]), encoding="utf-8")

    resultado = importar(tmp_path, CODIGO, aplicar=False)
    assert resultado["backlog"] == {
        "leidos": 0,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
    }
    assert resultado["calendario"]["estado"] == "sin_documento"
    assert resultado["calendario"]["leidos"] == 0


def test_calendario_sin_entrada_del_asiento(asiento_destino, tmp_path):
    for nombre in COLECCIONES:
        (tmp_path / f"{nombre}.json").write_text(json.dumps([]), encoding="utf-8")
    (tmp_path / "calendario.json").write_text(
        json.dumps({"OTRO": {"clave": "x", "revocada": False}}), encoding="utf-8"
    )

    resultado = importar(tmp_path, CODIGO, aplicar=False)
    assert resultado["calendario"]["estado"] == "sin_clave"
    assert resultado["calendario"]["leidos"] == 0


def test_cli_en_dry_run(asiento_destino, capsys):
    codigo = _modulo.main(["--origen", str(FIXTURE), "--asiento", CODIGO])
    assert codigo == 0
    salida = json.loads(capsys.readouterr().out)
    assert salida["aplicar"] is False
    assert salida["totales"]["leidos"] == 13
    assert _contar("tareas") == 0


def test_origen_inexistente_es_error(asiento_destino, tmp_path):
    with pytest.raises(FileNotFoundError):
        importar(tmp_path / "no-existe", CODIGO, aplicar=False)


def test_asiento_inexistente_es_error(tmp_path):
    for nombre in COLECCIONES:
        (tmp_path / f"{nombre}.json").write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(ValueError, match="asiento"):
        importar(tmp_path, "NO-EXISTE", aplicar=False)
