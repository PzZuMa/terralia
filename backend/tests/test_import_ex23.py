"""EX-23 · importación de datos reales: inventario, dry-run, apply e idempotencia.

El repo no contiene el ``data/`` real del estudio. El contrato se fija con el
fixture sintético ``fixtures/import_ex23``, que reproduce la forma del sistema
anterior: colecciones de oficina de dos asientos, documentos de asiento,
proyectos y planos, organización, FreeCAD, auditoría y fuentes que deben
excluirse (usuarios, agentes, papelera, certificados y trazas de uso).

Decisiones fijadas aquí:

* dry-run por defecto y sin escrituras (ni filas, ni binarios, ni manifiesto
  en el origen);
* ``--apply`` explícito; no hay ``--confirmar`` adicional (el operador ya
  confirma con la bandera y el backup previo es obligatorio en README-OPS);
* una transacción por importador/colección; las filas inválidas se cuentan y
  se saltan, y un error estructural aborta sin dejar escrituras parciales de
  ese importador;
* ids legacy UUID conservados y ``uuid5`` estable para ids históricos que no
  eran UUID; segundo pase sin duplicar ni reescribir;
* checksum SHA-256 canónico del inventario, estable entre dry-run y apply y
  entre ejecuciones con ``--solo`` distinto;
* RLS por asiento: no se importa nada de otro asiento y las tablas ajenas
  (usuarios, agentes, uso, ledger sin ``--audit``) no cambian;
* secretos y datos borrados no se importan ni se vuelcan en el manifiesto.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from import_ex23_soporte import (
    ASIENTO,
    CLIENTE_AJENO,
    CODIGO,
    OTRO,
    contar,
    fila,
    filas,
)
from sqlalchemy import text

from app.database.base import engine

RUTA_SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "import" / "legacy_ex23.py"
)
_spec = importlib.util.spec_from_file_location("legacy_ex23", RUTA_SCRIPT)
_modulo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modulo)
importar = _modulo.importar

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "import_ex23"

CLIENTE_UUID = uuid.UUID("c0000000-0000-4000-8000-00000000e231")
CLIENTE_SIN_UUID = uuid.uuid5(
    uuid.NAMESPACE_URL, "terralia:IMP-E23:clientes:legacy-cliente-sin-uuid"
)
EXPEDIENTE_UUID = uuid.UUID("e0000000-0000-4000-8000-00000000e231")
PROYECTO_PNG = uuid.UUID("90000000-0000-4000-8000-00000000e231")
PROYECTO_DXF = uuid.UUID("90000000-0000-4000-8000-00000000e232")
FREECAD_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")

SECRETOS = (
    "PIN_SECRETO_NO_IMPRIMIR",
    "HASH_SECRETO_NO_IMPRIMIR",
    "SAL_SECRETA_NO_IMPRIMIR",
    "TOKEN_SECRETO_NO_IMPRIMIR",
    "HASH_AGENTE_NO_IMPRIMIR",
    "SAL_AGENTE_NO_IMPRIMIR",
    "SESION_SECRETA_NO_IMPRIMIR",
    "PROYECTO_BORRADO_NO_RESUCITAR",
    "CERTIFICADO_SUPRESION_NO_IMPORTAR",
)


@pytest.fixture
def escenario(escenario_import_ex23):
    return escenario_import_ex23


def _rutas(resultado: dict) -> dict[str, dict]:
    return {ficha["ruta"]: ficha for ficha in resultado["ficheros"]}


def _destinos(resultado: dict, unidad: str) -> dict[str, dict]:
    return resultado["colecciones"][unidad]


# ---------------------------------------------------------------------------
# Dry-run e inventario
# ---------------------------------------------------------------------------


def test_dry_run_no_escribe_y_manifiesto_determinista(escenario):
    resultado = importar(FIXTURE, CODIGO, aplicar=False)

    assert resultado["ok"] is True
    assert resultado["paquete"] == "EX-23"
    assert resultado["asiento"] == CODIGO
    assert resultado["aplicar"] is False
    assert resultado["con_auditoria"] is False
    assert resultado["origen"] == "."

    oficina = _destinos(resultado, "oficina")
    assert oficina["clientes"] == {
        "leidos": 4,
        "insertados": 0,
        "actualizados": 0,
        "sin_cambios": 0,
        "invalidos": 1,
    }
    assert oficina["expedientes"]["leidos"] == 4
    assert oficina["expedientes"]["invalidos"] == 2
    assert oficina["encargos"]["invalidos"] == 1
    assert oficina["tareas"]["leidos"] == 3
    assert oficina["tareas"]["invalidos"] == 1
    assert oficina["horas"]["leidos"] == 4
    assert oficina["horas"]["invalidos"] == 2
    assert oficina["diarioobra"]["leidos"] == 4
    assert oficina["diarioobra"]["invalidos"] == 2
    assert oficina["diarioobra"]["adjuntos"] == 2
    assert oficina["diarioobra"]["adjuntos_invalidos"] == 1
    assert oficina["acta_evaluacion"]["leidos"] == 2
    assert oficina["backlog"]["leidos"] == 2
    assert oficina["calendario"]["leidos"] == 1

    assert resultado["totales"]["insertados"] == 0
    checksum = resultado["checksums"]["total"]
    assert len(checksum) == 64
    int(checksum, 16)

    for tabla, where, parametros in (
        ("clientes", "asiento_id = :a", {"a": ASIENTO}),
        ("expedientes", "asiento_id = :a", {"a": ASIENTO}),
        ("proyectos", "asiento_id = :a", {"a": ASIENTO}),
        ("planos", "asiento_id = :a", {"a": ASIENTO}),
        ("freecad_modelos", "asiento_id = :a", {"a": ASIENTO}),
        ("org_bandeja", "asiento_id = :a", {"a": ASIENTO}),
        ("honorarios", "asiento_id = :a", {"a": ASIENTO}),
        ("estudio_datos", "asiento_id = :a", {"a": ASIENTO}),
        ("auditoria_eventos", "", {}),
    ):
        assert contar(tabla, where, parametros) == 0, (
            f"el dry-run no debe escribir en {tabla}"
        )
    assert list(escenario["planos"].iterdir()) == []
    assert list(escenario["freecad"].iterdir()) == []
    assert list(escenario["diario"].iterdir()) == []

    segundo = importar(FIXTURE, CODIGO, aplicar=False)
    assert json.dumps(resultado, sort_keys=True) == json.dumps(
        segundo, sort_keys=True
    )
    rutas = [ficha["ruta"] for ficha in resultado["ficheros"]]
    assert rutas == sorted(rutas)


def test_inventario_excluye_secretos_papelera_y_otros_asientos(escenario):
    resultado = importar(FIXTURE, CODIGO, aplicar=False)
    rutas = _rutas(resultado)

    for ruta in (
        "usuarios.json",
        "agentes.json",
        "port.json",
        "sesiones.json",
        "codigos.json",
        "oficina/trazas.jsonl",
        "ia-uso.jsonl",
        "chat-uso.jsonl",
        "organizacion-uso.jsonl",
        "freecad-uso.jsonl",
        "exportaciones.jsonl",
        "modelos-bcf.json",
        "politica-precio.json",
        "papelera/proyectos/90000000-0000-4000-8000-00000000e299.json",
        "certificados/supresion-IMP-E23-1.json",
        "maestro/IMP-E23/maestro.json",
        "sla/IMP-E23/sla.json",
        "sla/sondas.jsonl",
        "metricas-ahorro/IMP-E23/metricas-ahorro.json",
        "indicadores-exito/IMP-E23/indicadores.json",
        "documentos/IMP-E23/doc.txt",
        "export-1.zip",
        "datos-completos.json",
    ):
        assert rutas[ruta]["estado"] == "excluido", ruta
        assert rutas[ruta]["sha256"] is None, ruta

    assert rutas["oficina/OTRO-E23/clientes.json"]["estado"] == "ignorado"
    assert rutas["organizacion/OTRO-E23/estado.json"]["estado"] == "ignorado"
    assert rutas["acta-evaluacion/OTRO-E23/acta-evaluacion.json"]["estado"] == (
        "ignorado"
    )
    assert rutas["audit/audit.jsonl"]["estado"] == "no_solicitado"

    serializado = json.dumps(resultado, ensure_ascii=False)
    for secreto in SECRETOS:
        assert secreto not in serializado
    serializado_stderr = serializado
    assert "sintetico23@example.test" not in serializado_stderr

    exclusiones = {entrada["ruta"]: entrada for entrada in resultado["exclusiones"]}
    assert exclusiones["papelera/"]["ficheros"] >= 1
    assert exclusiones["certificados/"]["ficheros"] >= 1
    assert exclusiones["documentos/"]["ficheros"] >= 1
    assert "no se resucitan" in exclusiones["papelera/"]["motivo"].lower()
    assert "secreto" in exclusiones["usuarios.json"]["motivo"].lower()


def test_solo_limita_unidades_y_no_cambia_el_checksum(escenario):
    completo = importar(FIXTURE, CODIGO, aplicar=False)
    solo_org = importar(
        FIXTURE, CODIGO, aplicar=False, unidades=["organizacion"]
    )

    assert set(solo_org["colecciones"]) == {"organizacion"}
    assert solo_org["checksums"]["total"] == completo["checksums"]["total"]
    rutas = _rutas(solo_org)
    assert rutas["oficina/IMP-E23/clientes.json"]["estado"] == "no_solicitado"
    assert rutas["organizacion/IMP-E23/estado.json"]["estado"] == "incluido"


# ---------------------------------------------------------------------------
# Apply, referencias e idempotencia
# ---------------------------------------------------------------------------


def test_apply_importa_oficina_y_conserva_referencias(escenario):
    resultado = importar(FIXTURE, CODIGO, aplicar=True)
    assert resultado["ok"] is True
    assert resultado["aplicar"] is True
    assert resultado["totales"]["insertados"] > 0

    assert contar("clientes", "asiento_id = :a", {"a": ASIENTO}) == 3
    assert (
        contar(
            "clientes",
            "asiento_id = :a AND nombre = :nombre",
            {"a": ASIENTO, "nombre": "Comunidad Simulada 23"},
        )
        == 2
    )
    assert contar("expedientes", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("encargos", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("ordenes", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("certificaciones", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("actas", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("licencias", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("tareas", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("lecciones", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("peritaciones", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("apuntes", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("horas", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("diario_obra", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("diario_adjuntos", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("acta_evaluaciones", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert (
        contar(
            "acta_evaluacion_pronunciamientos",
            "asiento_id = :a",
            {"a": ASIENTO},
        )
        == 1
    )
    assert contar("backlog", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("calendario", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("honorarios", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("economia", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("politica_precio", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("estudio_datos", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("org_estado", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("org_ciclos", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("org_bandeja", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("freecad_modelos", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("proyectos", "asiento_id = :a", {"a": ASIENTO}) == 4
    assert contar("mediciones", "asiento_id = :a", {"a": ASIENTO}) == 1
    assert contar("planos", "asiento_id = :a", {"a": ASIENTO}) == 2
    assert contar("cad_dxf", "asiento_id = :a", {"a": ASIENTO}) == 1

    cliente_sin_uuid = fila(
        "clientes", "id = :id", {"id": CLIENTE_SIN_UUID}
    )
    assert cliente_sin_uuid["nombre"] == "Cliente Histórico Sin UUID"
    expediente = fila("expedientes", "id = :id", {"id": EXPEDIENTE_UUID})
    assert expediente["cliente_id"] == CLIENTE_UUID
    assert expediente["ref"] == "EXP-23-001"

    tarea_legacy = fila(
        "tareas", "id = :id", {"id": uuid.UUID("a2000000-0000-4000-8000-00000000e231")}
    )
    assert tarea_legacy["hecha"] is True
    assert tarea_legacy["estado"] is None
    hora = fila(
        "horas", "id = :id", {"id": uuid.UUID("a6000000-0000-4000-8000-00000000e231")}
    )
    assert hora["usuario_id"] is None
    assert hora["usuario"] == "Usuario Histórico"

    honorario = fila(
        "honorarios",
        "id = :id",
        {"id": uuid.UUID("a8000000-0000-4000-8000-00000000e231")},
    )
    assert honorario["titulo"] == "Propuesta sintética de honorarios"
    assert honorario["estado"] == "presentada"
    assert fila(
        "economia", "asiento_id = :a", {"a": ASIENTO}
    )["documento"]["anyo"] == 2026
    assert (
        fila("politica_precio", "asiento_id = :a", {"a": ASIENTO})[
            "aprobada_por"
        ]
        == "Dirección Sintética"
    )
    assert fila("estudio_datos", "asiento_id = :a", {"a": ASIENTO})[
        "nombre"
    ] == "Estudio Sintético 23"

    estado_org = fila("org_estado", "asiento_id = :a", {"a": ASIENTO})
    assert estado_org["ajustes"]["Mesa:Med/revisar-partidas"] == "semanal"
    ciclos = {
        fila["id"]: fila
        for fila in filas("org_ciclos", "asiento_id = :a", {"a": ASIENTO})
    }
    assert len(ciclos) == 2
    assert any(ciclo["estado"] == "interrumpido" for ciclo in ciclos.values())
    bandeja = filas("org_bandeja", "asiento_id = :a", {"a": ASIENTO})
    assert {fila["col"] for fila in bandeja} == {"tareas", "encargos"}
    assert any(fila["estado"] == "aplicada" for fila in bandeja)

    modelo = fila("freecad_modelos", "id = :id", {"id": FREECAD_ID})
    assert modelo["nombre"]
    assert modelo["informe"]["segmentos"] == 2
    directorio_modelo = escenario["freecad"] / str(FREECAD_ID)
    assert (directorio_modelo / "modelo.ifc").is_file()
    assert (directorio_modelo / "modelo.FCStd").is_file()
    assert (directorio_modelo / "informe.json").is_file()

    proyecto_png = fila("proyectos", "id = :id", {"id": PROYECTO_PNG})
    assert proyecto_png["plano_id"] is not None
    proyecto_dxf = fila("proyectos", "id = :id", {"id": PROYECTO_DXF})
    assert proyecto_dxf["plano_id"] is not None
    assert contar(
        "cad_dxf", "plano_id = :id", {"id": proyecto_dxf["plano_id"]}
    ) == 1

    # El asiento ajeno no se toca: el cliente sembrado sigue siendo el único.
    assert contar("clientes", "asiento_id = :a", {"a": OTRO}) == 1
    assert fila("clientes", "id = :id", {"id": CLIENTE_AJENO})["nombre"] == (
        "Cliente del otro asiento"
    )

    # Sin --audit no se escribe el ledger; tampoco agentes ni uso. El usuario
    # del escenario es el único que existe (lo siembra el soporte de tests).
    assert contar("auditoria_eventos") == 0
    assert contar("users") == 1
    for tabla in ("agentes", "agentes_uso", "ia_uso", "org_uso"):
        assert contar(tabla) == 0, tabla


def test_apply_idempotente_y_checksum_estable(escenario):
    primero = importar(FIXTURE, CODIGO, aplicar=True)
    antes = {
        tabla: contar(tabla, "asiento_id = :a", {"a": ASIENTO})
        for tabla in (
            "clientes",
            "expedientes",
            "encargos",
            "ordenes",
            "certificaciones",
            "actas",
            "licencias",
            "tareas",
            "lecciones",
            "peritaciones",
            "apuntes",
            "horas",
            "diario_obra",
            "diario_adjuntos",
            "acta_evaluaciones",
            "backlog",
            "calendario",
            "honorarios",
            "economia",
            "politica_precio",
            "estudio_datos",
            "org_estado",
            "org_ciclos",
            "org_bandeja",
            "freecad_modelos",
            "proyectos",
            "mediciones",
            "planos",
            "cad_dxf",
        )
    }
    segundo = importar(FIXTURE, CODIGO, aplicar=True)
    despues = {
        tabla: contar(tabla, "asiento_id = :a", {"a": ASIENTO})
        for tabla in antes
    }

    assert primero["checksums"]["total"] == segundo["checksums"]["total"]
    assert segundo["totales"]["insertados"] == 0
    assert segundo["totales"]["sin_cambios"] > 0
    assert antes == despues
    assert contar("auditoria_eventos") == 0


def test_rls_impide_ver_el_asiento_ajeno(escenario):
    importar(FIXTURE, CODIGO, aplicar=True)

    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE terralia_app"))
        connection.execute(
            text("SELECT set_config('app.asiento', :a, true)"),
            {"a": str(ASIENTO)},
        )
        assert connection.execute(
            text("SELECT count(*) FROM clientes")
        ).scalar_one() == 3
        connection.execute(
            text("SELECT set_config('app.asiento', :a, true)"),
            {"a": str(OTRO)},
        )
        assert connection.execute(
            text("SELECT count(*) FROM clientes")
        ).scalar_one() == 1


def test_no_se_usa_la_base_de_datos_de_produccion():
    from app.config import settings

    assert settings.effective_database_url.rstrip("/").endswith("/terralia_test")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _entorno_cli(escenario) -> dict[str, str]:
    import os

    entorno = dict(os.environ)
    entorno.update(
        {
            "PLANOS_DIR": str(escenario["planos"]),
            "FREECAD_DIR": str(escenario["freecad"]),
            "DIARIO_ADJUNTOS_DIR": str(escenario["diario"]),
        }
    )
    return entorno


def test_cli_dry_run_sin_escrituras(escenario):
    proceso = subprocess.run(
        [
            sys.executable,
            str(RUTA_SCRIPT),
            "--origen",
            str(FIXTURE),
            "--asiento",
            CODIGO,
        ],
        capture_output=True,
        text=True,
        env=_entorno_cli(escenario),
        timeout=180,
    )
    assert proceso.returncode == 0, proceso.stderr
    resultado = json.loads(proceso.stdout)
    assert resultado["aplicar"] is False
    assert resultado["ok"] is True
    assert contar("clientes", "asiento_id = :a", {"a": ASIENTO}) == 0
    assert list(escenario["planos"].iterdir()) == []
    for secreto in SECRETOS:
        assert secreto not in proceso.stdout
        assert secreto not in proceso.stderr


def test_cli_apply_escribe(escenario):
    proceso = subprocess.run(
        [
            sys.executable,
            str(RUTA_SCRIPT),
            "--origen",
            str(FIXTURE),
            "--asiento",
            CODIGO,
            "--apply",
        ],
        capture_output=True,
        text=True,
        env=_entorno_cli(escenario),
        timeout=240,
    )
    assert proceso.returncode == 0, proceso.stderr
    resultado = json.loads(proceso.stdout)
    assert resultado["aplicar"] is True
    assert contar("clientes", "asiento_id = :a", {"a": ASIENTO}) == 3
    assert contar("proyectos", "asiento_id = :a", {"a": ASIENTO}) == 4
