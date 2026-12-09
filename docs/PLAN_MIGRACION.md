# Plan de migración — del código legacy al proyecto nuevo

Decisiones tomadas en el diseño del proyecto (conversación de fundación,
octubre 2026). Este documento es la especificación de **cómo** se pasa del
código original (`legacy/`) al sistema nuevo, sin perder la corrección ya
ganada y sin arrastrar restos.

## Decisiones de arquitectura

| Área | Antes (legacy) | Ahora |
|---|---|---|
| Frontend | SPA vanilla, ~40 scripts globales | React 19 + Vite + TypeScript, Tailwind 4, React Router, TanStack Query |
| Backend | Node monolítico sin dependencias | FastAPI + SQLAlchemy 2.0 + Alembic |
| Datos | Ficheros JSON por "asiento" en disco | PostgreSQL 17 (`postgres-main`), con RLS |
| Multi-tenant | Revalidación manual del asiento en cada ruta | Row-Level Security: el aislamiento vive en la BD |
| Auditoría | `audit.jsonl` append-only con cadena SHA-256 | Tabla append-only en Postgres (`REVOKE UPDATE, DELETE`), misma cadena |
| IA | Copiloto (63 skills) + organización Grok en el monolito | Servicios propios; el LLM nunca produce cifras (doctrina intacta) |
| CI | `tools/puerta.sh` + sondas | GitHub Actions + `make check` + Playwright (cuando haya UI) |

## La regla de oro (clean-room)

> **Nada se copia de `legacy/`; todo se re-deriva de sus tests.**

El repo original pasó 10 rondas de "confianza" cazando bugs. Su valor no es el
código sino la corrección demostrada. Se conserva como **especificación
ejecutable**: los fixtures y matrices se extraen como datos de test del
proyecto nuevo; el código nuevo nace verificado contra ellos.

Fixture canonical disponible en el repo original (a extraer en la oleada de
economía): coste/hora **37,50 €**, suelo **50 €**, mínimo **57,69 €**,
DSO **30 días** — fórmulas selladas al céntimo. Matrices a replicar:
`tests/adversarial.test.js` (auth por ruta, aislamiento entre asientos),
`tests/integridad.test.js` (20 escrituras concurrentes), `tests/desastre.test.js`
(restauración desde backup), `tests/economia-dorada.test.js` (dataset dorado).

## Oleadas

| # | Oleada | Contenido | Criterio de salida |
|---|---|---|---|
| 0 | Infraestructura (hecha) | Docker multi-stage, compose, Nginx, entrypoint con migraciones, CI | `make check` verde |
| 1 | Auth y usuarios (hecha) | JWT + refresh cookie, bcrypt, rate limit, seed admin | tests de salud y seguridad en verde |
| 2 | Multi-tenancy y auditoría | Modelo de "asiento" con RLS + tabla append-only con cadena de hashes | test de aislamiento entre asientos verde |
| 3 | Proyectos y expedientes | CRUD, clientes, encargos, tareas | CRUD probado + OpenAPI |
| 4 | Mediciones y mesa | Porte de la "mesa" (canvas) con react-konva; importación DXF (ezdxf) | flujos E2E con Playwright |
| 5 | Presupuesto y economía | BC3, honorarios, tesorería con **dataset dorado sellado** | fixtures al céntimo en verde |
| 6 | Copiloto IA | Skills por vista: hechos deterministas en servidor + LLM redactor + bandeja humana | doctrina "ninguna cifra la produce la IA" testeada |
| 7 | Organización de agentes | Bucle de departamentos como worker (Arq/Celery) | presupuesto de llamadas y bandeja teste |
| 8 | Cutover | Importación de datos, DNS, parada del sistema viejo | puerta completa en verde |
| 9 | Administración de plataforma (EX-26/EX-27) | Backoffice de estudios y usuarios; el admin de plataforma no entra en la oficina de un asiento. EX-27 separa `platform_admins` de `users` sin conversión | crear estudio + gestor y entrar con él en verde; cuentas de plataforma y de estudio separadas |

## Importación de datos

Los `data/*.json` del sistema viejo (fuera de git) se cargan **tal cual como
JSONB** en tablas espejo y se van normalizando módulo a módulo, en sincronía
con las oleadas. Un script de importación idempotente por oleada; nunca a mano.

## Reglas de convivencia con `legacy/`

- Solo lectura. No se ejecuta, no se sirve, no entra en las imágenes Docker
  (excluido en `.dockerignore`).
- Gate `scripts/gate_no_legacy.sh` en CI: una referencia desde el código
  nuevo rompe el build.
- Cuando el cutover esté consolidado se decidirá si la carpeta se retira;
  el código quedará en el historial de git de todos modos.

## Pendientes de operación (fuera de código)

1. Empujar este repo a su remoto definitivo y archivar el repo original en
   GitHub (read-only). El historial del repo original **no** se reescribe ni
   se hereda: el problema de datos sensibles en su historial queda resuelto
   por el abandono del repo, no por cirugía.
2. Crear `terralia_db` / `terralia_dev` / `terralia_test` y `terralia_user`
   en `postgres-main` (pasos 2-3 de `../README-OPS.md` — un nivel arriba).
3. Definir dominio real, `.env` y Caddy.
