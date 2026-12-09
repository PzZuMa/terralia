"""EX-10 · importación idempotente de proyectos, mediciones y planos.

El repo no contiene datos reales; el contrato se prueba con el fixture
sintético ``fixtures/mesa_ex10``: proyectos de dos asientos, un plano válido,
uno inválido, uno inexistente, un huérfano que no debe importarse y mediciones
válidas/inválidas.

Decisiones fijadas aquí:

* dry-run por defecto y checksum estable de recuentos, ids y sha256;
* ids legacy conservados si son UUID; ``uuid5`` estable si faltan;
* solo se importan los planos referenciados por proyectos del asiento;
* un plano inválido o ausente se informa y el proyecto se importa sin plano;
* el binario se copia a ``PLANOS_DIR`` con nombre nuevo y validación de magic
  bytes; la importación real de ``data/`` sigue siendo EX-23.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from app.database.base import engine

_RUTA_SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex10.py"
)
_spec = importlib.util.spec_from_file_location("legacy_ex10", _RUTA_SCRIPT)
_modulo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modulo)
importar = _modulo.importar

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "mesa_ex10"
ASIENTO = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddef10")
CODIGO_ASIENTO = "IMP-E10"
PLANO_A = FIXTURE / "planos" / "plano-a.png"


@pytest.fixture
def asiento_destino():
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO asientos (id, codigo, nombre, activo, created_at, updated_at)
                VALUES (CAST(:id AS uuid), :codigo, 'Importación EX-10', true, now(), now())
                """
            ),
            {"id": str(ASIENTO), "codigo": CODIGO_ASIENTO},
        )
    return ASIENTO


@pytest.fixture
def planos_dir(tmp_path, monkeypatch):
    destino = tmp_path / "planos-importados"
    destino.mkdir()
    monkeypatch.setenv("PLANOS_DIR", str(destino))
    yield destino
    for fichero in destino.rglob("*"):
        if fichero.is_file():
            fichero.unlink()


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


def _mediciones(proyecto_id) -> list[dict]:
    return _filas(
        "mediciones",
        "proyecto_id = :proyecto_id ORDER BY orden, id",
        {"proyecto_id": proyecto_id},
    )


def test_dry_run_no_escribe_y_devuelve_recuentos_y_checksum(
    asiento_destino, planos_dir
):
    resultado = importar(FIXTURE, CODIGO_ASIENTO, aplicar=False)

    assert resultado["aplicar"] is False
    assert resultado["asiento"] == CODIGO_ASIENTO
    assert resultado["colecciones"]["proyectos"] == {
        "leidos": 4,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 0,
        "ignorados": 1,
    }
    assert resultado["colecciones"]["mediciones"] == {
        "leidos": 4,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 1,
    }
    assert resultado["colecciones"]["planos"] == {
        "leidos": 3,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 2,
        "ignorados": 1,
    }
    assert resultado["totales"]["insertados"] == 0
    assert len(resultado["checksum"]) == 64
    int(resultado["checksum"], 16)

    for tabla in ("proyectos", "mediciones", "planos"):
        assert _contar(tabla) == 0, f"el dry-run no debe escribir en {tabla}"
    assert list(planos_dir.iterdir()) == []


def test_apply_importa_proyectos_mediciones_y_planos(asiento_destino, planos_dir):
    resultado = importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    assert resultado["totales"]["insertados"] == 7
    assert resultado["totales"]["invalidos"] == 3

    proyectos = {fila["nombre"]: fila for fila in _filas("proyectos")}
    assert set(proyectos) == {
        "Vivienda Importada",
        "Sin plano válido",
        "Plano ausente",
    }
    assert _contar("proyectos", "asiento_id = :id", {"id": ASIENTO}) == 3

    vivienda = proyectos["Vivienda Importada"]
    assert vivienda["id"] == uuid.UUID("11111111-1111-4111-8111-111111111111")
    assert vivienda["escala"] == pytest.approx(0.01)
    assert vivienda["sistema"] == "m"
    assert vivienda["pagina"] == 2
    assert vivienda["zona"] == "Planta baja"
    assert vivienda["comprobaciones"] == [{"tipo": "ok"}]
    assert vivienda["conversacion"] == [{"rol": "user", "texto": "hola"}]
    assert vivienda["coordinaciones"] == [{"nombre": "choque", "aceptada": True}]
    assert vivienda["plano_id"] is not None

    mediciones = _mediciones(vivienda["id"])
    assert len(mediciones) == 2
    assert [m["orden"] for m in mediciones] == [0, 1]
    muro, sala = mediciones
    assert muro["id"] == uuid.UUID("22222222-2222-4222-8222-222222222222")
    assert muro["tipo"] == "longitud"
    assert float(muro["precio"]) == pytest.approx(12.5)
    assert float(muro["desperdicio"]) == pytest.approx(5)
    assert sala["tipo"] == "area"

    sin_plano = proyectos["Sin plano válido"]
    assert sin_plano["plano_id"] is None
    # Id legacy no UUID -> uuid5 estable y conservación de la medición.
    recuento = _mediciones(sin_plano["id"])[0]
    assert recuento["tipo"] == "recuento"
    uuid.UUID(str(recuento["id"]))

    assert proyectos["Plano ausente"]["plano_id"] is None

    planos = _filas("planos")
    assert len(planos) == 1
    plano = planos[0]
    assert plano["asiento_id"] == ASIENTO
    assert plano["tipo"] == "image/png"
    assert plano["original"] == "vivienda.png"
    assert plano["bytes"] == PLANO_A.stat().st_size
    assert plano["sha256"] == hashlib.sha256(PLANO_A.read_bytes()).hexdigest()
    assert plano["id"] == vivienda["plano_id"]
    assert (planos_dir / plano["archivo"]).read_bytes() == PLANO_A.read_bytes()
    # El huérfano no se copia.
    assert sorted(p.name for p in planos_dir.iterdir()) == [plano["archivo"]]


def test_segundo_pase_es_idempotente(asiento_destino, planos_dir):
    primero = importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    segundo = importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)

    assert primero["checksum"] == segundo["checksum"]
    assert segundo["totales"]["insertados"] == 0
    assert segundo["totales"]["actualizados"] == 0
    assert segundo["totales"]["sin_cambios"] == primero["totales"]["insertados"]
    assert _contar("proyectos") == 3
    assert _contar("mediciones") == 3
    assert _contar("planos") == 1
    # El binario no se duplica ni se reescribe.
    assert len(list(planos_dir.iterdir())) == 1


def test_ids_uuid5_estables_entre_ejecuciones(asiento_destino, planos_dir):
    importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    sin_plano = _filas("proyectos", "nombre = 'Sin plano válido'")[0]
    medicion = _mediciones(sin_plano["id"])[0]
    id_estable = medicion["id"]

    importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    assert _mediciones(sin_plano["id"])[0]["id"] == id_estable


def test_plano_invalido_no_impide_importar_el_proyecto(
    asiento_destino, planos_dir
):
    resultado = importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    assert resultado["colecciones"]["planos"]["invalidos"] == 2
    sin_plano = _filas("proyectos", "nombre = 'Sin plano válido'")[0]
    assert sin_plano["plano_id"] is None
    # Solo se copia el plano válido.
    assert len(list(planos_dir.iterdir())) == 1


def test_otro_asiento_y_planos_huerfanos_no_se_importan(
    asiento_destino, planos_dir
):
    importar(FIXTURE, CODIGO_ASIENTO, aplicar=True)
    nombres = {fila["nombre"] for fila in _filas("proyectos")}
    assert "No debe importarse" not in nombres
    con_sha = {
        fila["sha256"]
        for fila in _filas("planos")
    }
    assert hashlib.sha256(
        (FIXTURE / "planos" / "huerfano.png").read_bytes()
    ).hexdigest() not in con_sha


def test_cli_en_dry_run(asiento_destino, planos_dir):
    completado = subprocess.run(
        [
            sys.executable,
            str(_RUTA_SCRIPT),
            "--origen",
            str(FIXTURE),
            "--asiento",
            CODIGO_ASIENTO,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completado.returncode == 0, completado.stderr
    salida = json.loads(completado.stdout)
    assert salida["aplicar"] is False
    assert salida["totales"]["insertados"] == 0
    assert _contar("proyectos") == 0


def test_asiento_inexistente_falla(asiento_destino, planos_dir):
    with pytest.raises(ValueError, match="asiento no encontrado"):
        importar(FIXTURE, "NO-EXISTE", aplicar=True)
