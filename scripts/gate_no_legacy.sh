#!/usr/bin/env bash
# Gate anti-legacy: el código nuevo no puede referenciar legacy/.
# legacy/ es material de referencia solo-lectura; su uso se documenta en
# docs/ y en legacy/README-LEGACY.md, nunca en el código.
set -euo pipefail
cd "$(dirname "$0")/.."

DIRS=(backend frontend docker .github)
FICHEROS=(Dockerfile Makefile)

violaciones=0
for d in "${DIRS[@]}"; do
    [ -d "$d" ] || continue
    if grep -rIn --exclude='*.md' -E '(^|[^A-Za-z0-9_./-])legacy/' "$d"; then
        violaciones=1
    fi
done
for f in "${FICHEROS[@]}"; do
    [ -f "$f" ] || continue
    if grep -In -E '(^|[^A-Za-z0-9_./-])legacy/' "$f"; then
        violaciones=1
    fi
done

if [ "$violaciones" -eq 1 ]; then
    echo >&2 "GATE FALLIDO: el código nuevo referencia legacy/."
    echo >&2 "legacy/ es referencia solo-lectura: el comportamiento se replica en el"
    echo >&2 "código nuevo y se demuestra con tests (ver docs/PLAN_MIGRACION.md)."
    exit 1
fi
echo "OK: sin referencias a legacy/ en el código nuevo."
