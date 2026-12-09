#!/usr/bin/env bash
# Backend aislado para Playwright: base de test, migraciones y usuario E2E.
# Nunca usa terralia_db ni terralia_dev.
set -euo pipefail
cd "$(dirname "$0")/../../backend"

if [ -f ../../.env ]; then
    set -a
    # shellcheck disable=SC1091
    . ../../.env
    set +a
fi

if [ -z "${TEST_DATABASE_URL:-}" ]; then
    : "${DATABASE_URL:?define TEST_DATABASE_URL o DATABASE_URL para los tests E2E}"
    TEST_DATABASE_URL="$DATABASE_URL"
fi
export APP_ENV=test
export DATABASE_URL="$TEST_DATABASE_URL"
export DEV_DATABASE_URL="$TEST_DATABASE_URL"

# Los adjuntos del diario nunca se escriben en el repo durante E2E.
DIR_ADJUNTOS="${DIARIO_ADJUNTOS_DIR:-/tmp/terralia-e2e-adjuntos}"
rm -rf "$DIR_ADJUNTOS"
mkdir -p "$DIR_ADJUNTOS"
export DIARIO_ADJUNTOS_DIR="$DIR_ADJUNTOS"

# Los planos de la mesa tampoco: se guardan en /tmp y se vacían en cada arranque.
DIR_PLANOS="${PLANOS_DIR:-/tmp/terralia-e2e-planos}"
rm -rf "$DIR_PLANOS"
mkdir -p "$DIR_PLANOS"
export PLANOS_DIR="$DIR_PLANOS"

# Modelos FreeCAD: /tmp y sin binario real. El E2E comprueba el 501, no una
# generación real (este host no tiene freecadcmd).
DIR_FREECAD="${FREECAD_DIR:-/tmp/terralia-e2e-freecad}"
rm -rf "$DIR_FREECAD"
mkdir -p "$DIR_FREECAD"
export FREECAD_DIR="$DIR_FREECAD"
export FREECAD_CMD="${FREECAD_CMD:-/tmp/terralia-e2e-freecad/freecadcmd-no-instalado}"

# BCF: este host no tiene obra-bcf-core. El E2E comprueba el 503
# BCF_NO_CONFIGURADO y que el visor no simula geometría; nunca habla con un
# sidecar real.
unset BCF_CORE_URL BCF_CORE_KEY

# EX-17: el copiloto se prueba sin proveedor real. El test de hechos exige la
# degradación honesta (200 + aviso), no una llamada a un LLM configurado.
unset LLM_PROVIDER LLM_API_KEY LLM_BASE_URL LLM_MODEL \
    LLM_LIMITE_MIN LLM_TIMEOUT_SEGUNDOS LLM_MAX_TOKENS

# EX-18: tampoco hay clave de visión real. El E2E exige el 501 determinista y
# la degradación honesta (el resto de la mesa sigue funcionando).
unset VISION_PROVIDER VISION_API_KEY VISION_BASE_URL VISION_MODEL \
    VISION_TIMEOUT_SEGUNDOS VISION_MAX_TOKENS

# EX-19: no hay sidecar UrbaLex, Terral, Paperless ni Gotenberg reales. El
# E2E intercepta las rutas externas en el navegador y exige el 503/501
# determinista del backend; nunca habla con un servicio real.
unset URBALEX_BASE_URL OBRA_URBALEX_COMPLETO_URL TERRAL_BASE_URL TERRAL_CODIGO \
    PAPERLESS_URL PAPERLESS_TOKEN GOTENBERG_URL

# EX-20: tampoco hay proveedor xAI/Grok real. El ciclo se prueba en su
# degradación determinista (hechos + boletín) y las rutas de bandeja se
# interceptan en el navegador. IA_SOLO_EEE es de EX-21 y aquí no se usa.
unset XAI_API_KEY XAI_BASE_URL XAI_MODEL \
    ORG_MAX_LLAMADAS ORG_MAX_EXPEDIENTES ORG_PERMITIR_PILOTOS ORG_ASIENTOS \
    ORG_HORARIO IA_SOLO_EEE

if [ -x ../.venv/bin/python ]; then
    PYTHON_BIN="../.venv/bin/python"
    ALEMBIC_BIN="../.venv/bin/alembic"
    UVICORN_BIN="../.venv/bin/uvicorn"
else
    PYTHON_BIN="python"
    ALEMBIC_BIN="alembic"
    UVICORN_BIN="uvicorn"
fi

"$ALEMBIC_BIN" upgrade head

# La suite debe ser repetible: cada arranque deja vacías las colecciones de
# negocio del asiento E2E (nunca users, asientos ni el ledger append-only).
# EX-26 añade una limpieza acotada de los estudios que crea el propio spec
# (códigos EX26-*): sus usuarios y el asiento se borran, nada más.
"$PYTHON_BIN" - <<'PY'
from sqlalchemy import text

from app.database.base import engine

TABLAS = (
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
    "estudio_datos",
    "diario_adjuntos",
    "diario_obra",
    "horas",
    "acta_evaluacion_pronunciamientos",
    "acta_evaluaciones",
    "actas",
    "apuntes",
    "backlog",
    "calendario",
    "certificaciones",
    "clientes",
    "encargos",
    "expedientes",
    "lecciones",
    "licencias",
    "ordenes",
    "peritaciones",
    "tareas",
)
with engine.begin() as connection:
    connection.execute(
        text(f"TRUNCATE TABLE {', '.join(TABLAS)} RESTART IDENTITY CASCADE")
    )
    # Las cuentas de plataforma se recrean con seed_e2e. No comparten tabla con
    # los usuarios de estudio (EX-27).
    connection.execute(
        text("TRUNCATE TABLE platform_admins RESTART IDENTITY CASCADE")
    )
    # Solo los asientos sintéticos de EX-26 y sus usuarios. El asiento E2E
    # principal (E2E-01), los usuarios sembrados y el ledger no se tocan.
    connection.execute(
        text(
            "DELETE FROM users WHERE asiento_id IN "
            "(SELECT id FROM asientos WHERE codigo LIKE 'EX26-%')"
        )
    )
    connection.execute(
        text("DELETE FROM asientos WHERE codigo LIKE 'EX26-%'")
    )
PY

"$PYTHON_BIN" -m scripts.seed_e2e
exec "$UVICORN_BIN" app.main:app \
    --host 127.0.0.1 \
    --port "${E2E_BACK_PORT:-8010}"
