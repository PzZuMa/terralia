#!/usr/bin/env bash
# Gate de higiene: los datos reales del estudio no entran en el repo ni en la
# imagen. Re-deriva la sección 4b de legacy/tools/puerta.sh; el patrón vive
# aquí y no se reproduce en docs ni fixtures.
#
# Uso:
#   bash scripts/gate_sin_datos_estudio.sh
#   bash scripts/gate_sin_datos_estudio.sh --self-test
#
# `--self-test` comprueba las dos direcciones: el repo limpio pasa, un
# marcador sintético en un directorio temporal falla y un fichero con números
# parecidos pero sin el contexto no dispara el gate.
set -uo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
SELF_TEST=0
if [ "${1:-}" = "--self-test" ]; then
    SELF_TEST=1
    shift
fi
if [ "$#" -gt 0 ]; then
    echo "uso: $0 [--self-test]" >&2
    exit 2
fi

# Precios con coma decimal junto a contexto de coste/hora/suelo/SS, porcentaje
# de cotización junto a cotización/SS/empresa y el código de diagnóstico.
PATRON='(20,17|28,81|50,4[23]).{0,15}(€|eur|coste|hora|suelo|mínimo|SS)|(16,5 ?%).{0,10}(cotizaci|SS|empresa)|DIAG-QTDE'

# El árbol de trabajo es el ámbito: la imagen se construye desde él y
# .dockerignore deja fuera legacy/. Se excluye el propio detector (contiene su
# patrón), los logs y los datos locales ignorados por git.
escanear() {
    local raiz="$1"
    if git -C "$raiz" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        git -C "$raiz" grep -nI --untracked -E "$PATRON" -- \
            ':!legacy/*' \
            ':!scripts/gate_sin_datos_estudio.sh' \
            ':!*.log' \
            ':!data/*' \
            ':!backups/*'
    else
        grep -rInE "$PATRON" "$raiz" \
            --exclude-dir=legacy \
            --exclude-dir=.git \
            --exclude-dir=node_modules \
            --exclude-dir=.venv \
            --exclude-dir=dist \
            --exclude-dir=test-results \
            --exclude-dir=playwright-report \
            --exclude='gate_sin_datos_estudio.sh' \
            --exclude='*.log'
    fi
}

comprobar() {
    local raiz="$1"
    local salida estado
    salida="$(escanear "$raiz")" && estado=0 || estado=$?
    if [ "$estado" -gt 1 ]; then
        echo "GATE ERROR: no se pudo escanear $raiz" >&2
        exit 2
    fi
    if [ "$estado" -eq 0 ]; then
        echo "GATE FALLIDO: datos del estudio en $raiz" >&2
        printf '%s\n' "$salida" | sed 's/^/    /' >&2
        return 1
    fi
    return 0
}

if ! comprobar "$RAIZ"; then
    exit 1
fi
echo "OK: sin datos del estudio en el árbol de trabajo."

if [ "$SELF_TEST" -eq 1 ]; then
    TEMPORAL="$(mktemp -d)"
    trap 'rm -rf "$TEMPORAL"' EXIT

    # Números parecidos sin el contexto del estudio: el gate no debe disparar.
    printf 'coste 20,17 unidades\nhumedad 16,5 %% de la muestra\nDIAG-XXXX\n' \
        >"$TEMPORAL/benigno.txt"
    if ! comprobar "$TEMPORAL"; then
        echo "AUTOTEST FALLIDO: el fichero benigno disparó el gate." >&2
        exit 1
    fi

    # Marcador sintético construido en tiempo de ejecución para no dejar el
    # literal en el propio script.
    {
        printf 'coste 20%s17 %s/hora\n' ',' '€'
        printf 'cotización del 16,5 %s de la empresa\n' '%'
        printf 'DIAG-%s\n' 'QTDE'
    } >"$TEMPORAL/marcador.txt"
    if comprobar "$TEMPORAL"; then
        echo "AUTOTEST FALLIDO: el marcador sintético no disparó el gate." >&2
        exit 1
    fi

    echo "OK: autotest del gate (limpio pasa; marcador sintético falla)."
fi
