#!/bin/sh
set -eu

is_unconfigured() {
    trimmed=$(printf '%s' "$1" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
    case "$trimmed" in
        ""|\#*|*PENDING*|*REEMPLAZAR*|*CHANGE_ME*|*change_me*|changeme)
            return 0
            ;;
    esac
    return 1
}

if [ "${APP_ENV:-production}" = "production" ]; then
    for var_name in DATABASE_URL SECRET_KEY; do
        value=$(eval "printf '%s' \"\${$var_name:-}\"")
        if is_unconfigured "$value"; then
            echo "ERROR: $var_name no está configurada para producción" >&2
            exit 1
        fi
    done

    if [ "${COOKIE_SECURE:-}" != "true" ]; then
        echo "ERROR: COOKIE_SECURE debe ser true en producción" >&2
        exit 1
    fi
fi

echo "▶ Esperando a PostgreSQL y aplicando migraciones..."
attempt=1
until alembic upgrade head; do
    if [ "$attempt" -ge 10 ]; then
        echo "ERROR: no se pudieron aplicar las migraciones tras $attempt intentos" >&2
        exit 1
    fi
    echo "   intento $attempt fallido; reintentando en 3 s..." >&2
    attempt=$((attempt + 1))
    sleep 3
done

echo "▶ Arrancando API..."
exec "$@"
