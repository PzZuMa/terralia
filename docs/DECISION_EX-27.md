# Decisión EX-27 · Identidad de plataforma y usuarios del estudio

**Fecha de apertura:** 2026-10-26
**Estado:** **implementado** (2026-10-26); puerta completa en verde.
**Paquete anterior:** EX-26 · Backoffice de plataforma (implementado).
**Alcance:** separar de forma explícita las cuentas de plataforma de las
cuentas de estudio, abrir la gestión de usuarios al gestor y añadir
un panel de asistencia de plataforma para todos los usuarios de estudio.

## 1. Problema

EX-26 modeló el admin de plataforma como una cuenta sin asiento en `users`,
mezclada con los usuarios de estudio. La separación funciona en las rutas
actuales, pero:

- El mismo valor de rol se usaba para dos conceptos distintos.
- La base no impone la invariante: acepta un `gestor` sin asiento, un rol
  desconocido o un usuario huérfano.
- `POST /api/plataforma/usuarios/{id}/asiento` puede convertir un admin de
  plataforma no-último en gestor.
- El gestor solo puede listar y desactivar usuarios; no puede crear,
  editar ni resetear contraseñas de su equipo.
- No hay una pantalla de asistencia para localizar y ayudar a un usuario de
  estudio concreto.

## 2. Decisiones

1. **Dos tipos de cuenta excluyentes.** El admin de plataforma vive en la
   tabla `platform_admins`; los usuarios de estudio viven en `users`. No existe
   conversión en ninguna dirección.
2. **`users.asiento_id` es NOT NULL.** Todo usuario de estudio pertenece a un
   estudio. `platform_admins` no tiene `asiento_id` ni `role`.
3. **El gestor gestiona solo roles que no son gestor** de su estudio:
   `socio`, `estudio`, `tecnico`, `delineante`, `operator`. Los usuarios con
   rol `gestor` de estudio los gestiona plataforma.
4. **La asistencia es de plataforma.** `/plataforma/asistencia` permite al
   admin de plataforma buscar cualquier usuario de estudio y resetear su
   contraseña, activarlo/desactivarlo o consultar su código. No se añaden
   tickets, centro de ayuda en la oficina ni revocación de sesiones.
5. **El reset de contraseña no revoca tokens.** Es una limitación conocida:
   para cortar el acceso se desactiva la cuenta.

## 3. Modelo de datos

### `platform_admins`

| Columna | Tipo | Notas |
|---|---|---|
| `id` | UUID PK | |
| `email` | varchar(320) | único `lower(email)` y único cruzado con `users` |
| `codigo` | varchar(64) | único, nullable, formato `TER-PLAT-XXXXXXXXXX` |
| `hashed_password` | varchar(255) | bcrypt |
| `full_name` | varchar(200) | |
| `is_active` | boolean | |
| `last_login` | timestamptz | |
| `created_at` / `updated_at` | timestamptz | |

La tabla no tiene privilegios para `terralia_app` y tiene RLS activa sin
políticas: solo la conexión de propietario (`terralia_user`) la usa.

### Invariantes en `users`

- `asiento_id NOT NULL`.
- `role IN ('socio','estudio','gestor','tecnico','delineante','operator')`.
- `codigo` no puede empezar por `TER-PLAT-`.
- Índice único `lower(email)`.

### Unicidad

- Email: trigger `SECURITY DEFINER` en ambas tablas que impide duplicados por
  `lower(email)` dentro y entre tablas.
- Código: `TER-PLAT-` queda reservado a plataforma y el código de estudio
  `PLAT` se prohíbe en `asientos`. Así los espacios de códigos no se solapan.

## 4. Migración `0024_identidad_plataforma`

1. Preflight fail-closed: huérfanos sin asiento, emails duplicados, estudio
   `PLAT`, usuarios de estudio con código `TER-PLAT-`.
2. Crear `platform_admins`.
3. Copiar las cuentas históricas de plataforma (sin asiento) a `platform_admins`.
4. Borrar esas filas de `users`.
5. Añadir `users.asiento_id NOT NULL`, CHECK de roles y de código, índice
   `lower(email)`.
6. Añadir CHECK/índices/RLS de `platform_admins`.
7. Crear el trigger de email cruzado y el CHECK `PLAT` en `asientos`.

La migración conserva hashes, códigos y fechas. Las sesiones de plataforma
abiertas quedan invalidadas y la cuenta de plataforma debe volver a entrar. Se recomienda
backup previo de `terralia_db`.

`downgrade()` deshace los triggers/checks, devuelve los platform admins a
`users` con `asiento_id=NULL`, retira el NOT NULL y elimina la
tabla.

## 5. Autenticación

- Los tokens de acceso y refresco llevan `scope`: `tenant` o `platform`. Los
  tokens antiguos sin `scope` se interpretan como `tenant`.
- `get_current_identity` carga `User` o `PlatformAdmin` según el `scope`.
- `get_current_user` rechaza credenciales de plataforma con 403.
- `get_current_platform_admin` rechaza credenciales de estudio con 403.
- `login` busca el email en ambas tablas; el trigger garantiza que solo exista
  en una.
- `login-codigo` enruta por prefijo: `TER-PLAT-` a `platform_admins`, el resto
  a `users`.
- `refresh` conserva el `scope` y comprueba `is_active`.
- `/api/auth/me` devuelve el mismo `UserRead` para ambos tipos, con
  `role="platform_admin"` y `asiento_id=null` para plataforma.
- La auditoría resuelve la identidad con el mismo `scope`; `actor_id` de
  plataforma es el id de `platform_admins` y `asiento_id` queda nulo.

## 6. API

### Plataforma

- `/api/plataforma/admins`: listar, crear, editar nombre/estado, resetear
  contraseña, baja lógica y borrado definitivo. Protección del último admin
  activo y de la propia cuenta.
- `/api/plataforma/usuarios`: solo usuarios de estudio. El alta exige
  `asiento_id`; el listado busca también por `codigo`; el reset y el cambio de
  estado asisten a cualquier usuario de estudio, incluido un gestor.
- `/api/plataforma/usuarios/{id}/asiento` mueve usuarios de estudio entre
  estudios; un id de `platform_admins` responde
  `409 CUENTA_PLATAFORMA_NO_ASIGNABLE`.
- `GET /api/plataforma/estado` cuenta usuarios de estudio y platform admins por
  separado.

### Gestor

Bajo `/api/asientos/me/usuarios`, con `require_gestor` y RLS:

- `GET`: usuarios del estudio con código, último acceso y `es_gestionable`.
- `POST`: alta con rol distinto de gestor.
- `PATCH /{id}`: nombre, rol distinto de gestor y estado; rechaza objetivos `gestor`.
- `POST /{id}/password`: reset de un usuario que no es gestor.
- `DELETE /{id}`: baja lógica; rechaza objetivos `gestor`.

No hay borrado definitivo, cambio de email ni movimiento entre estudios para
el gestor.

## 7. Frontend

- `PlatformAdminRoute` exige `role="platform_admin"` y `asiento_id=null`.
- `TenantRoute` exige asiento y rechaza `platform_admin`.
- `GestorRoute` exige asiento y `role="gestor"` para `/oficina/usuarios`.
- `ShellLayout` filtra enlaces por `soloRoles`; “Usuarios” solo lo ve el gestor.
- `PlatformLayout` añade **Admins** y **Asistencia**.
- Páginas nuevas: `plataforma/Admins`, `plataforma/Asistencia` y
  `oficina/UsuariosEstudio`.
- El código de acceso se muestra y se puede copiar en los modales de gestión.

## 8. Tests

- Backend: identidad, login por email/código con `scope`, rechazo cruzado,
  no conversión, unicidad cruzada, último admin, RLS de usuarios del estudio,
  alta/edición/reset/baja/reactivación por el gestor y asistencia
  por código.
- E2E: `ex27.spec.ts` con alta de platform admin, gestión de un técnico por el
  gestor, asistencia desde plataforma y separación de menús/shells.
- Canario: `/plataforma/admins`, `/plataforma/asistencia` y
  `/oficina/usuarios`.

## 9. Criterios de aceptación

- Un platform admin y un usuario de estudio no pueden entrar en el shell del
  otro.
- Ninguna ruta crea, convierte o asigna una cuenta de un tipo como la del
  otro.
- `users` no tiene filas sin asiento; `platform_admins` no tiene asiento ni rol
  de estudio.
- El gestor gestiona roles que no son gestor de su estudio.
- El platform admin asiste a cualquier usuario de estudio desde
  `/plataforma/asistencia`.
- Las mutaciones quedan auditadas sin contraseñas, hashes ni códigos.
- `make check`, `make lint`, `npm run build`, Playwright y `alembic check` en
  verde.

## 10. Fuera de alcance

- Centro de ayuda/FAQ en la oficina.
- Tickets o incidencias de soporte.
- Revocación de sesiones o cierre remoto.
- Cambio de contraseña autoservicio.
- Protección del último gestor.
- Borrado definitivo o cambio de email por el gestor.

## 11. Implementación (2026-10-26)

- **Datos:** migración `0024_identidad_plataforma` con preflight fail-closed,
  tabla `platform_admins`, `users.asiento_id NOT NULL`, CHECK de rol/código,
  índices funcionales de email y trigger de email cruzado. Ciclo
  `downgrade`/`upgrade` probado en desarrollo.
- **Auth:** tokens con `scope` (`tenant`/`platform`), login por email y código
  en ambas tablas, refresh con ámbito, `/api/auth/me` unificado y auditoría
  con la identidad correcta.
- **Plataforma:** `/api/plataforma/admins` (alta, edición, contraseña, baja y
  borrado), `/api/plataforma/usuarios` solo para usuarios de estudio, búsqueda
  por código y contadores separados. `seed_admin` y `seed_e2e` actualizados.
- **Gestor:** `/api/asientos/me/usuarios` con RLS para alta, edición,
  reset, baja y reactivación de roles que no son gestor; rechazo de objetivos `gestor`.
- **Frontend:** guards `PlatformAdminRoute`, `TenantRoute` y
  `GestorRoute`; menú filtrado por rol; páginas `/oficina/usuarios`,
  `/plataforma/admins` y `/plataforma/asistencia`. La página
  `/plataforma/usuarios` queda solo para usuarios de estudio.
- **Tests:** `test_ex27_identidad.py`, `test_ex27_usuarios_estudio.py`,
  actualización de fixtures de plataforma y `ex27.spec.ts`; el canario cubre
  las rutas nuevas.
- **Sin cambios** en la matriz de permisos de negocio, en la oficina de cada
  asiento ni en los formularios públicos.

**Puerta.** `ruff` y ESLint en verde; `npm run build`; `alembic check` sin
deriva en test y desarrollo; `gate_no_legacy` y `gate-datos`; migración
`0024` probada con `downgrade`/`upgrade` en desarrollo; suite de backend
**1438 tests en verde** más el test de privilegios RLS añadido después del
arranque (43 tests dirigidos con la versión final); Playwright **48 tests en
verde**. No se ha tocado `terralia_db`.
