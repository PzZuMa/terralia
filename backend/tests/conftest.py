import os
from pathlib import Path

ENV_CANDIDATES = (
    Path(__file__).resolve().parents[3] / ".env",  # /opt/apps/terralia/.env
    Path(__file__).resolve().parents[2] / ".env",  # repo/.env, si existe
)
for ENV_FILE in ENV_CANDIDATES:
    if ENV_FILE.exists():
        from dotenv import load_dotenv

        # Los tests usan las credenciales reales del proyecto, sin imprimirlas.
        # Las variables ya exportadas (CI) tienen prioridad.
        load_dotenv(ENV_FILE, override=False)
        break

os.environ["APP_ENV"] = "test"
os.environ["COOKIE_SECURE"] = "false"
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@127.0.0.1:5432/terralia_test")
os.environ.setdefault("DEV_DATABASE_URL", "postgresql://test:test@127.0.0.1:5432/terralia_dev")
os.environ.setdefault("TEST_DATABASE_URL", "postgresql://test:test@127.0.0.1:5432/terralia_test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-long-enough-for-tests-1234567890")

import pytest  # noqa: E402
from agentes_soporte import (  # noqa: E402,F401
    escenario_agentes,
    llm_agentes,
)
from alembic.config import Config  # noqa: E402

# Fixture compartida de EX-04; se registra aquí para no reimportar el nombre
# en cada módulo (ruff lo marcaría como redefinición).
from automedir_soporte import (  # noqa: E402,F401
    escenario_automedir,
    sin_vision,
    vision_configurada,
    vision_falso,
)
from cad_soporte import dxf_dir, freecad_dir, planos_dir  # noqa: E402,F401
from chat_soporte import (  # noqa: E402,F401
    escenario_chat,
    llm_configurado,
    llm_falso,
    sin_llm,
)
from ex05_soporte import escenario_ex05  # noqa: E402,F401
from ex09_soporte import escenario_ex09  # noqa: E402,F401
from ex10_soporte import escenario_ex10  # noqa: E402,F401
from ex12_soporte import (  # noqa: E402,F401
    escenario_ex12,
    sidecar_falso,
    sin_sidecar,
)
from ex14_soporte import escenario_ex14  # noqa: E402,F401
from fastapi.testclient import TestClient  # noqa: E402
from ia_soporte import escenario_ia  # noqa: E402,F401
from import_ex23_soporte import escenario_import_ex23  # noqa: E402,F401
from mcp_soporte import api_falsa, api_real  # noqa: E402,F401
from oficina_soporte import escenario_oficina  # noqa: E402,F401
from organizacion_soporte import (  # noqa: E402,F401
    detener_runner_org,
    entorno_org,
    escenario_org,
    grok_configurado,
    sin_grok,
    xai_falso,
)
from pdf_soporte import proyecto_pdf  # noqa: E402,F401
from plataforma_soporte import escenario_plataforma  # noqa: E402,F401
from sqlalchemy import inspect, text  # noqa: E402
from urbalex_soporte import (  # noqa: E402,F401
    archivo_falso,
    escenario_urbalex,
    sin_urbalex,
    terral_configurado,
    urbalex_configurado,
    urbalex_falso,
)

from alembic import command  # noqa: E402
from app.config import settings  # noqa: E402
from app.database.base import engine  # noqa: E402
from app.main import app  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    """Aplica las migraciones a la base de test antes de tocar datos.

    Los tests de aislamiento dependen de las políticas RLS creadas por Alembic,
    no de `create_all`: así se prueba exactamente lo que se despliega.
    """
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", settings.effective_database_url.replace("%", "%%"))
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_database(migrated_database):
    """Deja las tablas del paquete vacías entre tests.

    Es tolerante durante la fase roja: si una tabla aún no existe, no oculta el
    fallo real del test con un error de limpieza. El ledger es append-only por
    trigger; para vaciarlo entre tests se desactiva el trigger el tiempo justo
    de la limpieza (los tests de manipulación hacen lo mismo de forma explícita).
    """
    # Los ciclos lanzados en segundo plano deben parar antes de truncar: si
    # siguieran vivos, escribirían sobre tablas ya vaciadas.
    try:
        from app.services.organizacion import runner

        runner.detener_todos()
    except ImportError:  # fase roja
        pass

    with engine.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        present = [
            name
            for name in (
                "agentes_uso",
                "agentes",
                "org_uso",
                "org_bandeja",
                "org_ciclos",
                "org_estado",
                "evidencias",
                "ia_uso",
                "panel_precio",
                "politica_precio",
                "honorarios",
                "economia",
                "bcf_modelos",
                "cad_dxf",
                "freecad_modelos",
                "mediciones",
                "proyectos",
                "planos",
                "formulario_accesos",
                "formulario2_respuestas",
                "diagnostico_respuestas",
                "formulario2_codigos",
                "diagnostico_codigos",
                "estudio_datos",
                "diario_adjuntos",
                "diario_obra",
                "horas",
                "tareas",
                "lecciones",
                "peritaciones",
                "apuntes",
                "backlog",
                "calendario",
                "ordenes",
                "certificaciones",
                "actas",
                "licencias",
                "acta_evaluaciones",
                "acta_evaluacion_pronunciamientos",
                "clientes",
                "expedientes",
                "encargos",
                "platform_admins",
                "users",
                "asientos",
                "auditoria_eventos",
            )
            if name in tables
        ]
        if "auditoria_eventos" in present:
            connection.execute(
                text("ALTER TABLE auditoria_eventos DISABLE TRIGGER trg_auditoria_append_only")
            )
        try:
            if present:
                connection.execute(
                    text(f"TRUNCATE TABLE {', '.join(present)} RESTART IDENTITY CASCADE")
                )
        finally:
            if "auditoria_eventos" in present:
                connection.execute(
                    text("ALTER TABLE auditoria_eventos ENABLE TRIGGER trg_auditoria_append_only")
                )
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
