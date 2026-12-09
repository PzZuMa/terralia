#!/usr/bin/env bash
# Arranca backend y frontend en paralelo para desarrollo local.
# Uso: ./scripts/dev.sh   (o `make dev` desde la raíz del repo)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ENV_FILE="$ROOT_DIR/../.env"
VENV_DIR="$ROOT_DIR/.venv"
PYTHON="$VENV_DIR/bin/python"
UVICORN="$VENV_DIR/bin/uvicorn"

DEV_BACK_HOST="${DEV_BACK_HOST:-127.0.0.1}"
DEV_BACK_PORT="${DEV_BACK_PORT:-8000}"
DEV_FRONT_HOST="${DEV_FRONT_HOST:-127.0.0.1}"
DEV_FRONT_PORT="${DEV_FRONT_PORT:-5176}"

ok() { printf '\033[0;32m✓\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!\033[0m %s\n' "$*"; }
error() { printf '\033[0;31m✗\033[0m %s\n' "$*" >&2; }

port_busy() {
  ss -ltn 2>/dev/null | grep -q "[:.]${1}[[:space:]]"
}

find_port() {
  local port="$1"
  local limit=$((port + 9))
  while [ "$port" -le "$limit" ]; do
    if ! port_busy "$port"; then
      printf '%s\n' "$port"
      return 0
    fi
    port=$((port + 1))
  done
  return 1
}

wait_for_port() {
  local port="$1"
  local timeout="$2"
  local name="$3"
  local pid="$4"
  local attempts=$((timeout * 10))
  local i
  for i in $(seq 1 "$attempts"); do
    if port_busy "$port"; then
      return 0
    fi
    if ! kill -0 "$pid" 2>/dev/null; then
      error "$name terminó antes de levantar el puerto $port."
      return 1
    fi
    sleep 0.1
  done
  error "$name no levantó el puerto $port en ${timeout}s."
  return 1
}

for cmd in python3 node npm ss; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    error "No se encontró '$cmd' en PATH."
    exit 1
  fi
done

if [ ! -f "$ENV_FILE" ]; then
  error "No existe $ENV_FILE. Copia repo/.env.example y rellena los valores."
  exit 1
fi

if [ ! -x "$UVICORN" ]; then
  warn "Creando entorno virtual e instalando dependencias del backend..."
  python3 -m venv "$VENV_DIR"
  "$PYTHON" -m pip install --quiet --upgrade pip
  "$PYTHON" -m pip install --quiet -r backend/requirements.txt
  ok "Dependencias del backend instaladas."
fi

if [ ! -d frontend/node_modules ]; then
  warn "Instalando dependencias del frontend..."
  if [ -f frontend/package-lock.json ]; then
    (cd frontend && npm ci)
  else
    (cd frontend && npm install)
  fi
  ok "Dependencias del frontend instaladas."
fi

BE_PORT="$(find_port "$DEV_BACK_PORT")" || {
  error "No hay puerto libre para el backend en el rango ${DEV_BACK_PORT}-$((DEV_BACK_PORT + 9))."
  exit 1
}
FE_PORT="$(find_port "$DEV_FRONT_PORT")" || {
  error "No hay puerto libre para el frontend en el rango ${DEV_FRONT_PORT}-$((DEV_FRONT_PORT + 9))."
  exit 1
}
if [ "$BE_PORT" != "$DEV_BACK_PORT" ]; then
  warn "Puerto $DEV_BACK_PORT ocupado; el backend usará $BE_PORT."
fi
if [ "$FE_PORT" != "$DEV_FRONT_PORT" ]; then
  warn "Puerto $DEV_FRONT_PORT ocupado; el frontend usará $FE_PORT."
fi

set -a
# shellcheck source=/dev/null
source "$ENV_FILE"
set +a

export APP_ENV=development
export VITE_API_PROXY_TARGET="http://$DEV_BACK_HOST:$BE_PORT"

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  trap - EXIT INT TERM
  if [ -n "$BACKEND_PID" ] || [ -n "$FRONTEND_PID" ]; then
    [ -n "$BACKEND_PID" ] && kill -TERM -- "-$BACKEND_PID" 2>/dev/null || true
    [ -n "$FRONTEND_PID" ] && kill -TERM -- "-$FRONTEND_PID" 2>/dev/null || true

    # Espera máxima de 3 s antes de forzar la salida.
    for _ in $(seq 1 30); do
      backend_alive=0
      frontend_alive=0
      [ -n "$BACKEND_PID" ] && kill -0 -- "-$BACKEND_PID" 2>/dev/null && backend_alive=1
      [ -n "$FRONTEND_PID" ] && kill -0 -- "-$FRONTEND_PID" 2>/dev/null && frontend_alive=1
      [ "$backend_alive" -eq 0 ] && [ "$frontend_alive" -eq 0 ] && break
      sleep 0.1
    done

    [ -n "$BACKEND_PID" ] && kill -KILL -- "-$BACKEND_PID" 2>/dev/null || true
    [ -n "$FRONTEND_PID" ] && kill -KILL -- "-$FRONTEND_PID" 2>/dev/null || true
    wait 2>/dev/null || true

    printf '\n'
    ok "Servicios detenidos."
  fi
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

set -m
(
  cd backend
  exec "$UVICORN" app.main:app --host "$DEV_BACK_HOST" --port "$BE_PORT" --reload
) &
BACKEND_PID=$!

wait_for_port "$BE_PORT" 20 "Backend" "$BACKEND_PID" || exit 1

(
  cd frontend
  exec npm run dev -- --host "$DEV_FRONT_HOST" --port "$FE_PORT" --strictPort
) &
FRONTEND_PID=$!

wait_for_port "$FE_PORT" 30 "Frontend" "$FRONTEND_PID" || exit 1

printf '\n'
ok "Backend:  http://$DEV_BACK_HOST:$BE_PORT  (API: /api/health)"
ok "Frontend: http://$DEV_FRONT_HOST:$FE_PORT"
printf '\nTodo listo. Pulsa Ctrl+C para detener ambos.\n\n'

wait -n "$BACKEND_PID" "$FRONTEND_PID"
