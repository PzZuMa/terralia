# Decisión EX-25 · Producción

**Fecha:** 2026-10-24
**Host:** `vps-produccion` (`/opt/apps/terralia`, usuario `pablo`, uid 1000)
**Commit de partida:** `8ca4bf9` · `feat: EX-24 · Canario de 25 vistas, flujos reales e higiene`
**Alcance:** despliegue del stack, ensayo real de backup/restore, cutover,
rollback, observación de 7 días y archivo del repo original.

Este documento se escribe **antes** de tocar infraestructura. Fija el
inventario, el go/no-go y el runbook. Las evidencias de ejecución se añaden al
final, en la sección 10.

## 1. Inventario verificado

| Elemento | Estado real | Fuente |
|---|---|---|
| Host | `vps-produccion`, host compartido con otros proyectos | `hostname` |
| Repo | `/opt/apps/terralia/repo`, rama `main`, árbol limpio, `8ca4bf9` | `git status`, `git log -1` |
| Dominio | **No definido**. El único valor documentado es el placeholder `terralia.example.com` | `Caddyfile.snippet`, `.env` (`CORS_ORIGINS`) |
| DNS | El placeholder no resuelve. No hay registro A/AAAA de terralia verificado | `getent hosts terralia.example.com` |
| Caddy | Activo, con bloques de Evidenzia, Gestor Alhambra Venture, Atlas y SDH. **Sin bloque terralia** | `/etc/caddy/Caddyfile` |
| TLS | Caddy gestiona certificados de los otros dominios. No hay certificado de terralia | `/etc/caddy/Caddyfile` |
| Uptime Kuma | Contenedor `uptime-kuma` sano, 13 monitores de otros proyectos, **0 de terralia**, autenticación activa (usuario `pablo`). No hay credenciales de administración en esta sesión | SQLite de Kuma en solo lectura |
| VPS viejo / sistema legacy | No está en este host y no hay acceso ni autorización documentados en la sesión | EX-23, README-OPS |
| `data/` real del estudio | **No está aquí**: `/opt/apps/terralia/data` solo contiene `.gitkeep` | `find` + cierre EX-23 |
| `terralia_db` | Existe, owner `terralia_user`, **0 tablas** en `public`, 7583 kB (tamaño base). No se ha consultado ni migrado | `psql` |
| `terralia_dev` | Existe, revisión `0022_agentes_ex21`, sin usuarios ni asientos | `psql` |
| `terralia_test` | Existe, revisión `0022_agentes_ex21`, 10 usuarios, 3 asientos, 418 eventos de ledger | `psql` |
| Roles | `terralia_user` (LOGIN) y `terralia_app` (NOLOGIN, sin BYPASSRLS) existen | `pg_roles` |
| Volúmenes terralia | Ninguno. Redes `backend` y `monitoring_net` existen | `docker volume ls`, `docker network ls` |
| Backups | `/opt/apps/terralia/backups` vacío (solo `.gitkeep`) | `find` |
| `.env` | Existe, permisos `600`. `DATABASE_URL` apunta a `terralia_db`; `SECRET_KEY` definida y fuerte; `COOKIE_SECURE=true`; `ADMIN_PASSWORD` no es placeholder. `ADMIN_EMAIL` usaba el dominio especial `.local`, rechazado por `EmailStr` (se corrigió a `example.com`; ver 10.2). `CORS_ORIGINS` conserva `example.com` | comprobación sin imprimir valores |
| Compose | `docker compose config` válido. El servicio `app` **no monta** todavía los directorios persistentes de adjuntos, planos ni FreeCAD | `docker compose config` |
| Imagen | `.dockerignore` excluye `**/.env`, `data/`, `backups/`, `*.dump` y `legacy/` | `.dockerignore` |
| Remoto Git | **Sin remoto configurado**. `gh` autenticado como `PzZuMa`, pero no hay repo destino ni autorización para archivar | `git remote -v`, `gh auth status` |

## 2. Separación ejecutable / bloqueado

### Ejecutable en este host (seguro y reversible)

1. Backup previo de `terralia_db` (vacía) y verificación del dump.
2. Montaje persistente de `data/diario`, `data/planos` y `data/freecad` en el
   contenedor `terralia-app` (bind mounts a directorios existentes; no se crean
   contenedores, servicios ni volúmenes nombrados nuevos).
3. `docker compose build` y `docker compose up -d`.
4. Migraciones automáticas del entrypoint sobre `terralia_db` (0 → `0022`).
5. Seed idempotente del administrador y comprobación de `/api/health`,
   `/api/health/ready` y `/health` en `127.0.0.1:3070`.
6. Drill real de backup/restore en una base desechable
   (`terralia_restore_test`), nunca sobre `terralia_db` ni `terralia_dev`.
   Se usará el dump de producción recién creado y, para verificar RLS y ledger
   con datos, el dump de `terralia_test` (solo lectura).
7. Rollback de datos ensayado sobre la base desechable; el stack se recreó y
   volvió a `healthy`.
8. Observación inicial del stack desplegado (7 días, revisión 2026-10-31).

### Bloqueado (no se simula)

| Bloqueo | Motivo | Qué queda documentado |
|---|---|---|
| Importación real EX-23 | El `data/` del estudio no está en este host y la regla de casa prohíbe ejecutarla aquí | Runbook para el VPS viejo con app parada y backup verificado |
| Cutover del sistema viejo | El sistema legacy no está en este host; no hay acceso ni autorización | Checklist de cutover y criterios de rollback |
| Caddy/TLS en dominio definitivo | No hay dominio ni DNS de terralia | Snippet listo; falta el dato de negocio |
| Monitor de Uptime Kuma | La instancia existe, pero no hay credenciales de administración en la sesión | URL y configuración exactas para alta manual |
| Archivo del repo original en GitHub | No hay remoto en este repo ni repo original identificado/autorizado | Procedimiento y requisito de autorización |
| Cierre «hecho» de EX-25 | Los 7 días de observación no han transcurrido | Estado «en observación» con fecha 2026-10-31 |

## 3. Go / no-go

**Go** para el despliegue base de producción en este host y para el ensayo
completo de backup/restore, porque:

- `terralia_db` está vacía y las migraciones son la primera escritura; no hay
  datos de negocio que puedan perderse.
- El entrypoint exige `SECRET_KEY`, `DATABASE_URL` y `COOKIE_SECURE=true`; las
  tres condiciones se cumplen.
- Los roles RLS existen y las migraciones los exigen.
- El puerto solo se publica en `127.0.0.1:3070`; no se abre nada a Internet.
- El backup previo deja una vuelta atrás verificable.

**No-go** para el cutover real: faltan dominio/DNS, el `data/` real, acceso al
sistema viejo y autorización de archivo. El despliegue base **no** sustituye al
sistema viejo ni marca EX-25 como hecho.

## 4. Runbook de despliegue

### 4.1 Preflight

```bash
cd /opt/apps/terralia
git -C repo status --short            # debe estar vacío
docker compose config --quiet         # debe salir 0
./scripts/backup-db.sh                # snapshot previo de terralia_db
```

Verificar el dump antes de seguir:

```bash
ls -l backups/terralia_db_*.dump
sha256sum backups/terralia_db_*.dump
docker exec -i postgres-main pg_restore -l < backups/terralia_db_<fecha>.dump >/dev/null
```

### 4.2 Volúmenes persistentes (excepción justificada)

`README-OPS` exige que adjuntos, planos y FreeCAD sobrevivan a un
redespliegue. El compose actual no los monta. Se añaden **bind mounts** a
directorios ya existentes en `/opt/apps/terralia/data`; no se crean volúmenes
nombrados, servicios ni contenedores nuevos:

```yaml
    volumes:
      - ./data/diario:/data/diario
      - ./data/planos:/data/planos
      - ./data/freecad:/data/freecad
    environment:
      DIARIO_ADJUNTOS_DIR: /data/diario
      PLANOS_DIR: /data/planos
      FREECAD_DIR: /data/freecad
```

Los directorios se crean con propietario `pablo:pablo` (uid/gid 1000, el mismo
del usuario `app` de la imagen) y permisos `750`.

### 4.3 Construcción y arranque

```bash
cd /opt/apps/terralia
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=100 app
```

El entrypoint valida variables, espera a PostgreSQL y aplica
`alembic upgrade head` antes de arrancar Uvicorn.

### 4.4 Seed y salud

```bash
docker compose exec app python -m scripts.seed_admin
docker compose exec app python -m scripts.seed_admin   # idempotencia
curl -fsS http://127.0.0.1:3070/health
curl -fsS http://127.0.0.1:3070/api/health
curl -fsS http://127.0.0.1:3070/api/health/ready
```

No se imprime el email ni la contraseña del administrador. El seed se ejecuta
dos veces para demostrar que actualiza en lugar de duplicar.

### 4.5 Verificación de la imagen

```bash
docker compose exec app sh -c '
  test ! -e /app/backend/.env &&
  test ! -d /app/legacy &&
  test ! -d /app/backend/data &&
  echo "imagen limpia"'
docker compose exec app id
docker compose exec app python -c "import os; print(os.access('/data/diario', os.W_OK), os.access('/data/planos', os.W_OK), os.access('/data/freecad', os.W_OK))"
```

## 5. Runbook de backup y restauración

### 5.1 Backup

```bash
cd /opt/apps/terralia
./scripts/backup-db.sh
```

El script deriva la base de `DATABASE_URL` (hoy `terralia_db`), vuelca en
formato custom `-Fc`, deja el fichero en `backups/` con permisos `600` y
conserva 14 días. **No** incluye adjuntos, planos ni FreeCAD: esos directorios
se copian aparte.

Verificación obligatoria:

```bash
sha256sum backups/terralia_db_<fecha>.dump
docker exec -i postgres-main pg_restore -l < backups/terralia_db_<fecha>.dump >/dev/null
```

### 5.2 Restauración real en base desechable

Nunca sobre `terralia_db` ni `terralia_dev` sin backup previo y confirmación.

```bash
# 1. Crear la base desechable como superusuario
docker exec postgres-main psql -U postgres -c \
  "DROP DATABASE IF EXISTS terralia_restore_test;"
docker exec postgres-main psql -U postgres -c \
  "CREATE DATABASE terralia_restore_test OWNER terralia_user;"

# 2. Restaurar como terralia_user (conserva RLS y propietario real)
docker exec -i -e PGPASSWORD="<password-de-DATABASE_URL>" postgres-main \
  pg_restore -U terralia_user -h 127.0.0.1 -d terralia_restore_test \
  --no-owner --role=terralia_user < backups/terralia_db_<fecha>.dump
```

La contraseña se lee del `.env` en memoria y no se imprime. El `--no-owner`
evita intentar cambiar propietarios entre roles; `--role=terralia_user` fija
el rol de creación para que las tablas sigan siendo del propietario y las
políticas RLS se apliquen a `terralia_app`, no al superusuario.

### 5.3 Verificación tras el restore

1. **Recuentos**: comparar `users`, `asientos`, `clientes`, `proyectos`,
   `auditoria_eventos`, `agentes`, `org_ciclos` entre origen y restore.
2. **Migraciones**: `alembic_version` debe ser `0022_agentes_ex21`.
3. **RLS**: la base de producción recién migrada no tiene asientos; para
   ejercitar RLS con datos se restaura también el dump de `terralia_test`
   (solo lectura) en la misma base desechable. Como `terralia_user`:
   ```sql
   SELECT set_config('app.asiento', '<uuid>', false);
   SET ROLE terralia_app;
   SELECT count(*) FROM clientes;  -- solo las filas del asiento
   ```
   Sin contexto (`app.asiento` vacío) el recuento debe ser 0.
4. **Ledger**: ejecutar `app.core.auditoria.verificar_cadena()` contra la base
   restaurada. La cadena completa debe devolver `{"ok": true, "eventos": N}`.
5. **Ficheros**: comprobar que los directorios persistentes siguen montados y
   escribibles; el dump no los contiene.

### 5.4 RPO / RTO

- **RPO** con el cron diario propuesto: hasta 24 h de datos de PostgreSQL.
  Los binarios dependen de la copia de los directorios persistentes. Se puede
  reducir el RPO añadiendo una copia cada 6 h (fuera de este paquete).
- **RTO medido**: tiempo de `pg_restore` + `alembic upgrade head` (si hiciera
  falta) + arranque y `/api/health/ready`. El valor real se anota en la
  sección 10.
- La restauración **no** debe hacerse sobre el sistema en caliente: se para la
  app, se restaura, se verifica y se vuelve a arrancar.

## 6. Cutover y rollback

### 6.1 Checklist de cutover (solo cuando existan dominio, datos y acceso)

1. Backup verificado de `terralia_db` y de los volúmenes persistentes.
2. Importación real EX-23 en el VPS viejo con **la app parada**, `--apply`
   explícito y manifiesto guardado fuera de `data/`.
3. Verificación de recuentos y ledger del sistema nuevo con los datos reales.
4. Seed del administrador real y comprobación de login.
5. `/api/health/ready` en 200 a través de Caddy/TLS.
6. Monitor de Uptime Kuma activo y notificando.
7. Ventana de cutover: parar el sistema viejo **solo después** de que el nuevo
   esté verificado. El viejo queda intacto y arrancable como fallback.
8. Registrar la hora de parada, la versión desplegada y el checksum del backup.

### 6.2 Criterios de rollback (cualquiera dispara la vuelta atrás)

- `/api/health/ready` devuelve 503 o no responde durante más de 5 minutos.
- Errores 5xx sostenidos o pérdida de datos comprobada.
- El ledger no verifica (`ok=false`) tras una escritura.
- Latencia de lectura/escritura inaceptable para el estudio.
- Fallo de backup o imposibilidad de restaurar.

### 6.3 Procedimiento de rollback

1. Parar el sistema nuevo: `docker compose stop`.
2. Arrancar el sistema viejo (sigue intacto).
3. Si hay que volver a la foto anterior del nuevo:
   ```bash
   docker compose stop app
   docker exec -i postgres-main pg_restore -U terralia_user -h 127.0.0.1 \
     -d terralia_db --clean --if-exists \
     --no-owner --role=terralia_user < backups/terralia_db_<pre-cutover>.dump
   docker compose start app
   ```
4. Verificar `/api/health/ready` y el ledger.
5. Documentar causa, hora y decisión.

En este host el rollback real de `terralia_db` **no se ejecuta**: la base solo
contiene el esquema y el admin de seed. Se ensaya sobre
`terralia_restore_test`.

## 7. Observación de 7 días

**Inicio:** 2026-10-24 · **Revisión:** 2026-10-31

Mientras no exista dominio ni importación real, la observación es del
**despliegue base**, no de un cutover. Checklist diaria:

- [ ] `/api/health` y `/api/health/ready` en 200 (Uptime Kuma o `curl`).
- [ ] `docker compose ps` sin reinicios inesperados.
- [ ] `docker compose logs app` sin 5xx, trazas ni errores de migración.
- [ ] Ledger: `ok=true` y sin huecos (`GET /api/audit` o verificación directa).
- [ ] Latencia de `/api/health/ready` < 1 s.
- [ ] Backup diario presente, con checksum y `pg_restore -l` correcto.
- [ ] Discrepancias de datos: 0 (no hay datos reales todavía).
- [ ] Espacio en disco y crecimiento de los directorios persistentes.

**EX-25 no se marca «hecho» hasta completar los 7 días.** Al cierre de esta
sesión queda **en observación**, con el cutover y el archivo **bloqueados**.

## 8. Archivo del repo original

Requisitos: remoto identificado, autorización explícita y confirmación de que
el repo no se usa. Procedimiento (cuando se cumpla):

```bash
gh repo archive <owner>/<repo> --yes
```

No se reescribe historia, no se heredan datos sensibles y no se empuja a un
remoto desconocido. En esta sesión **no se ejecuta**.

## 9. Riesgos y límites

- El despliegue base no es un cutover: no hay datos reales, dominio ni TLS.
- `CORS_ORIGINS` conserva el placeholder; es inocuo para la SPA same-origin,
  pero debe actualizarse antes de publicar el dominio.
- El backup de PostgreSQL no incluye los binarios; la copia de
  `data/{diario,planos,freecad}` es un paso separado y hoy están vacíos.
- Uptime Kuma no se modifica sin credenciales de administración.
- El sistema viejo no está en este host; su parada y el archivo de GitHub
  quedan fuera del alcance ejecutable.
- Cualquier restauración sobre producción exige backup previo, app parada y
  confirmación explícita.

## 10. Evidencias de ejecución (2026-10-24)

### 10.1 Despliegue base

| Evidencia | Resultado |
|---|---|
| `docker compose config --quiet` | 0 (válido) |
| Imágenes | `terralia-app:latest` 650 MB · `terralia-web:latest` 77.9 MB |
| Migraciones | `0001_initial_users` → `0022_agentes_ex21` sobre `terralia_db` |
| Estado de la base | 47 tablas en `public`, 136 políticas RLS |
| Contenedores | `terralia-app` y `terralia-web` en `healthy` |
| Salud | `/health` 200 · `/api/health` 200 · `/api/health/ready` 200 (`{"status":"ready"}`) |
| Seed | `seed_admin` dos veces, salida 0; 1 usuario `admin` |
| Login | 200; `/api/auth/me` 200; cookie de refresh `HttpOnly` + `Secure`; `admin` sin asiento (correcto antes de la importación) |
| Volúmenes | `/data/diario`, `/data/planos`, `/data/freecad` como `app:app 750`, escribibles |
| Imagen | sin `.env`, sin `legacy/`, sin `backend/data/` |
| Backup previo | 839 B · sha256 `d3638e50…fca9` · `pg_restore -l` OK |
| Backup post-seed | 193 845 B · sha256 `c3503d36…3603` |
| Backup final | 194 228 B · sha256 `c86ae565…a126` · 47 tablas |
| Cron | `15 3 * * * /opt/apps/terralia/scripts/backup-db.sh >> /var/log/apps/backup-terralia.log 2>&1` |
| Disco | `/` 40 % usado (154 G de 387 G); backups 392 K; repo 811 M |

### 10.2 Defectos encontrados y corregidos

1. **Entrypoint sin permiso de lectura.** El `COPY` dejaba
   `/usr/local/bin/app-entrypoint` en `751 root:root`; `chmod +x` no añadía
   lectura para `app` y el contenedor reiniciaba con
   `Permission denied`. Se cambió a `chmod 755` en `Dockerfile`.
2. **Datos locales dentro de la imagen.** `backend/data/` (29 MB, 1 034
   artefactos sintéticos de tests, ignorados por Git) entraba en la imagen
   porque `.dockerignore` solo excluía `data/` en la raíz. Se añadió
   `backend/data/`; la imagen reconstruida ya no lo contiene.
3. **Email del administrador inválido.** `ADMIN_EMAIL` usaba el dominio
   especial `.local`, que `EmailStr` rechaza; el login devolvía 422. Se cambió
   el dominio a `example.com` (reservado por RFC 2606), se actualizó la fila
   existente y se eliminó el duplicado creado al recrear el contenedor. El
   login pasa a 200. **Antes del cutover hay que poner el buzón real y volver
   a sembrar.**
4. **Faltaban los montajes persistentes.** El compose no montaba adjuntos,
   planos ni FreeCAD. Se añadieron bind mounts a los directorios existentes de
   `/opt/apps/terralia/data`; no se crearon volúmenes nombrados, servicios ni
   contenedores nuevos.

### 10.3 Drill de backup y restauración

| Prueba | Resultado |
|---|---|
| Restauración del dump de producción | 3.968 s; 47 tablas, 136 políticas, `users=1`, revisión `0022` |
| Restauración del dump de `terralia_test` | 2.659 s; 10 usuarios, 3 asientos, 2 clientes, 18 proyectos, 418 eventos, 136 políticas |
| RLS asiento A1 | `users=2`, `clientes=2`, `asientos=1`; filas de otro asiento: 0 |
| RLS asiento A2 | `users=6`, `clientes=0`, `asientos=1` |
| RLS sin contexto | `users=0`, `clientes=0`, `asientos=0` |
| Rol `terralia_app` | `rolbypassrls=false`; ledger `SELECT/INSERT=true`, `UPDATE/DELETE/TRUNCATE=false` |
| Intentos de mutar el ledger | `UPDATE` y `DELETE` → `permission denied for table auditoria_eventos` |
| Ledger restaurado (test) | `{"ok": true, "eventos": 418}` |
| Ledger final (restore y producción) | `{"ok": true, "eventos": 4}` |
| Rollback ensayado | marcador `ROLLBACK_MARKER` introducido; restore limpio 5.117 s; marcador 0, `users=1`, `asientos=0`, `ledger=0`, 136 políticas |
| Base desechable | `terralia_restore_test` eliminada al terminar |

El rollback se ensayó **solo** sobre la base desechable. `terralia_db` no se
sobrescribió; las únicas escrituras fueron el despliegue, el seed y la
corrección del email del admin.

### 10.4 RPO / RTO

- **RPO:** 24 h con el cron diario de las 03:15 (retención 14 días). Los
  binarios de `diario`, `planos` y `freecad` requieren copia aparte; hoy están
  vacíos. Para reducirlo, añadir una copia cada 6 h.
- **RTO medido:** 3.9–5.1 s para el tamaño actual (47 tablas, 194 KB de dump),
  incluyendo `pg_restore` y verificación. El RTO real crecerá con el volumen de
  datos y debe re-medirse tras la importación.
- El cron solo cubre PostgreSQL; la copia de los directorios persistentes sigue
  siendo un paso manual documentado.
- El comando exacto del cron se ejecutó con un `PATH` mínimo (`/usr/bin:/bin`),
  escribió en `/var/log/apps/backup-terralia.log` y generó el dump de 09:48
  (sha256 `74741b58…80d2b`), verificado con `pg_restore -l`.

### 10.5 Bloqueos verificados

| Bloqueo | Evidencia |
|---|---|
| Caddy/TLS | `/etc/caddy/Caddyfile` sin bloque terralia; no se recargó Caddy |
| DNS | `terralia.example.com` no resuelve; no hay dominio real documentado |
| Uptime Kuma | 13 monitores, 0 de terralia; autenticación activa y sin credenciales de administración en la sesión. URL preparada y **comprobada desde el contenedor de Kuma**: `http://terralia-web:8080/api/health/ready` → `{"status":"ready"}` (red `monitoring_net`) |
| Importación EX-23 | `/opt/apps/terralia/data` solo tiene `.gitkeep`; no se ejecutó |
| Cutover | El sistema legacy no está en este host; no hay acceso ni autorización |
| Archivo GitHub | `git remote -v` vacío; `gh` autenticado como `PzZuMa`, sin repo objetivo ni autorización |
| 7 días | Inicio 2026-10-24; revisión 2026-10-31. EX-25 **no** se marca hecho |

### 10.6 Primera foto de observación (2026-10-24 09:42 UTC)

- Contenedores `healthy`, sin errores en `docker compose logs --since=10m`.
- `/health`, `/api/health` y `/api/health/ready` en 200.
- Ledger de producción: 4 eventos, `ok=true`.
- Backup final presente, checksum calculado y restauración verificada.
- Disco al 40 %; sin crecimiento anómalo (datos y backups vacíos salvo dumps).
- Pendiente para la revisión del 2026-10-31: repetir esta foto, comprobar el
  cron de las 03:15, revisar logs y confirmar que no hay 5xx ni reinicios.

### 10.7 Dependencia abierta (EX-26)

El cutover real necesita crear el estudio y su primer admin **antes** de
importar: EX-23 excluye `usuarios.json`/`codigos.json` y aborta si el asiento
no existe. El backoffice de plataforma se abrió como **EX-26** el 2026-10-24 y
quedó **implementado** el mismo día (ver `docs/DECISION_EX-26.md` §11). La
dependencia de herramienta está resuelta; el cutover sigue pendiente de
dominio/DNS, acceso al sistema viejo y autorización. Esta dependencia **no
cambia el estado de EX-25**, que sigue en observación hasta el 2026-10-31 y no
se marca hecho sin el cutover.

