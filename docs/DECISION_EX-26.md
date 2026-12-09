# Decisión EX-26 · Backoffice de plataforma

> **Nota (EX-27, 2026-10-26):** el modelo de identidad de este documento
> (la cuenta de plataforma sin asiento que vivía en `users`) queda
> sustituido por la tabla `platform_admins` de `DECISION_EX-27.md`. El
> backoffice y sus reglas de negocio se conservan; lo que cambia es la
> identidad y la imposibilidad de conversión entre cuentas de plataforma y de
> estudio.

**Fecha de apertura:** 2026-10-24
**Estado:** **implementado** (2026-10-24); puerta completa en verde
(`make check` 1404 tests, Playwright 20 specs / 45 tests). EX-25 sigue **en
observación** hasta 2026-10-31.
**Paquete anterior:** EX-25 · Producción, **en observación** hasta 2026-10-31.
**Alcance:** dar al admin de plataforma una interfaz y una API propias para
crear estudios/asientos, crear y asignar sus gestores y gestionar su
estado, sin entrar en la oficina de ningún asiento.

Este documento fijó la decisión y el plan en la apertura. La implementación se
completó en la sesión del 2026-10-24; el detalle de lo ejecutado y de las
adaptaciones está en la sección 11.

## 1. Problema

Una cuenta creada por `seed_admin` es una cuenta de plataforma sin asiento en `users`.
Ese es el **admin de plataforma** (bootstrap). Hoy:

- El frontend solo tiene las 25 vistas de oficina, todas con contexto de
  asiento. El admin de plataforma entra en el shell de oficina y recibe 403 en
  `/api/panel`, `/api/estudio-datos`, `/api/oficina/*`, `/api/evidencias`…
- El backend solo expone tres operaciones de plataforma:
  `GET /api/asientos`, `POST /api/asientos` y
  `POST /api/asientos/{id}/usuarios/{user_id}` (asignar un usuario que ya
  existe).
- **No hay API para crear usuarios**, resetear contraseñas, desactivarlos ni
  crear un estudio con su primer gestor en una sola operación.
- **No hay UI de plataforma** ni guard que separe la cuenta de plataforma del gestor
  de asiento.

El legacy **tampoco tenía** este backoffice: el rol `gestor`/`estudio` vivía en
`data/codigos.json`, los usuarios en `data/usuarios.json`, y el alta se hacía
con ficheros/CLI. Por tanto, EX-26 no es un porte: es una capacidad nueva.

### Por qué es un prerrequisito del cutover

La importación EX-23:

- excluye `usuarios.json` y `codigos.json` (credenciales no portables y alta de
  asientos);
- exige que el asiento destino **ya exista** (`_validar_asiento` aborta con
  `asiento no encontrado`);
- deja los usuarios a recrear con `seed_admin`, pero `seed_admin` solo crea el
  admin de plataforma, no un gestor.

Sin EX-26, crear el estudio y su primer gestor antes de importar exige CLI/SQL
manual. Con EX-26 se hace desde una interfaz auditada y con las mismas reglas
de seguridad.

## 2. Modelo de identidad (decisión)

| Identidad | Condición | Puede |
|---|---|---|
| Admin de plataforma | cuenta sin asiento en `users` (hoy `platform_admins`) | Crear/gestionar estudios y usuarios de cualquier estudio; **no** leer datos de negocio de un asiento |
| Gestor | `role="gestor"` y `asiento_id` | Operar la oficina de **su** asiento y gestionar sus usuarios |
| Resto de roles de asiento | `role` en `socio/estudio/tecnico/delineante/operador` y `asiento_id` | Según la matriz de permisos existente |

**Decisiones:**

1. Se mantiene la invariante actual: un admin de plataforma **no** se asigna a
   un asiento. El backoffice crea usuarios de asiento distintos; no convierte
   al admin de plataforma en gestor.
2. Se impide desactivar o asignar al **último** admin de plataforma. Si hay más
   de uno, se puede desactivar a otro.
3. El backoffice podrá crear **otras cuentas de plataforma** (`asiento_id=NULL`)
   para no depender de una sola cuenta.
4. No se añade una columna `is_platform_admin` en este paquete: la condición
   la condición de cuenta sin asiento en `users` ya es explícita y está probada. Si en
   el futuro se necesita un usuario con doble rol (plataforma y asiento), se
   evaluará una migración aparte.
5. Los usuarios de asiento se crean con email normalizado a minúsculas, rol
   permitido y contraseña temporal fijada por el admin de plataforma. La API
   **nunca** devuelve la contraseña ni el hash.

## 3. API de plataforma

Router nuevo `backend/app/routers/plataforma.py`, prefijo `/api/plataforma`,
todas las rutas con `Depends(require_platform_admin)`. Sin `?asiento=` y sin
rutas públicas.

| Método y ruta | Función |
|---|---|
| `GET /api/plataforma/estudios` | Lista estudios con recuento de usuarios y estado |
| `POST /api/plataforma/estudios` | Crea estudio **y** primer gestor en una transacción |
| `GET /api/plataforma/estudios/{id}` | Detalle del estudio |
| `PATCH /api/plataforma/estudios/{id}` | Cambia nombre y `activo` |
| `GET /api/plataforma/estudios/{id}/usuarios` | Lista usuarios del estudio |
| `POST /api/plataforma/estudios/{id}/usuarios` | Crea un usuario y lo asigna al estudio |
| `GET /api/plataforma/usuarios` | Busca/listado global (`q`, `asiento_id`, `activo`) |
| `PATCH /api/plataforma/usuarios/{id}` | Nombre, rol y estado |
| `POST /api/plataforma/usuarios/{id}/password` | Resetea la contraseña |
| `POST /api/plataforma/usuarios/{id}/asiento` | Asigna o reasigna a un estudio |
| `DELETE /api/plataforma/usuarios/{id}` | Desactiva (baja lógica) |
| `GET /api/plataforma/estado` | Salud, versión y contadores de plataforma |

### Validaciones y reglas

- **Crear estudio + primer gestor** (`POST /api/plataforma/estudios`):
  `{codigo, nombre, gestor:{email, full_name, password}}`. El código cumple
  `^[A-Za-z0-9_-]{4,24}$` y se normaliza a mayúsculas; el email es `EmailStr`
  y se normaliza a minúsculas; la contraseña tiene 12–72 bytes. Si el código o
  el email ya existen → 409 y **rollback completo** (no queda un asiento sin
  gestor).
- **Crear usuario de estudio**: roles permitidos `socio`, `estudio`, `gestor`,
  `tecnico`, `delineante`, `operador`. Un rol desconocido → 422
  `ROL_INVALIDO`. El primer gestor usa el rol `gestor`.
- **Crear admin de plataforma**: mismo endpoint con `asiento_id=null`, solo desde una sesión de plataforma.
- **Último admin de plataforma**: no se puede desactivar, asignar a un asiento
  ni cambiar a otro rol. → 409 `ULTIMO_ADMIN_PLATAFORMA`.
- **Estudio inactivo**: se puede desactivar, pero sus usuarios no deben poder
  operar. Se añade la comprobación `asiento.activo` en `get_tenant_context`
  (hoy no existe) y se devuelve 403 `ASIENTO_INACTIVO`. Un estudio inactivo no
  se borra.
- **Baja de usuario**: lógica (`is_active=false`); no se borran filas ni datos.
- **Email duplicado**: 409 `USUARIO_YA_EXISTE`; la comparación es
  case-insensitive porque se guarda en minúsculas.
- **Contraseñas**: `hash_password` (bcrypt), mínimo 12 caracteres y máximo 72
  bytes, sin devolverla jamás. No se añade invitación por email ni cambio
  forzado de contraseña en este paquete.
- **Auditoría**: `POST`, `PATCH` y `DELETE` se escriben en el ledger con módulo
  `plataforma` y solo metadatos (ids, rol, estado, duración), nunca email
  completo, contraseña, hash ni token. Los `GET` no se auditan.
- **RLS**: las rutas de plataforma usan la conexión de propietario (`get_db`)
  porque no hay asiento; es una excepción deliberada y acotada a
  `require_platform_admin`. Las rutas de asiento siguen usando
  `get_tenant_context` + RLS. Un gestor o un usuario normal recibe
  403 en `/api/plataforma`.
- **Sin servicios ni dependencias nuevas**: no hay cola, email, Redis ni
  sidecar. Se reutilizan SQLAlchemy, Pydantic, bcrypt y el ledger existentes.

## 4. Frontend

- Nuevo layout `PlatformLayout` con cabecera y menú propios: **Estudios**,
  **Usuarios**, **Estado**.
- Rutas:
  - `/plataforma` — resumen: estudios activos, usuarios, salud.
  - `/plataforma/estudios` — listado y alta.
  - `/plataforma/estudios/:id` — detalle: datos, usuarios, crear/asignar,
    resetear contraseña, desactivar.
  - `/plataforma/usuarios` — búsqueda global y gestión.
- Guards:
  - `PlatformAdminRoute`: solo cuenta de plataforma sin asiento; si no,
    redirige a `/`.
  - `TenantRoute`: el `ProtectedRoute` actual más la exigencia de asiento; si
    el usuario no tiene asiento, redirige a `/plataforma`.
  - Un usuario de asiento que intente `/plataforma` vuelve a `/`.
- Login: tras autenticar, si `asiento_id` es nulo → `/plataforma`; si no → `/`.
- La oficina no se renderiza para el admin de plataforma: se elimina el spam
  de 403 y el shell vacío.
- UI en español, Tailwind, texto plano, sin `dangerouslySetInnerHTML`. Los
  errores 409/422/403 se muestran con mensajes claros.
- Sin vista nueva de negocio, sin cambios en las 25 vistas de oficina.

## 5. Datos y migraciones

- **No se prevé migración**: `asientos` y `users` ya existen con las columnas
  necesarias. La única lógica nueva es la comprobación de `asiento.activo` en
  `get_tenant_context` (código).
- No se añaden tablas, columnas, índices ni volúmenes. Si la implementación
  demuestra que hace falta un índice para la búsqueda global de usuarios, se
  justificará y se añadirá en una migración aditiva.
- `seed_admin` sigue siendo el bootstrap del primer admin de plataforma. El
  backoffice crea el resto. `seed_e2e` sigue siendo exclusivo de tests.

## 6. Tests

**Backend**

- `test_plataforma.py`: crear estudio + primer gestor (transacción y rollback),
  crear usuario, asignar/reasignar, resetear contraseña, desactivar, listar,
  búsqueda, estudio inactivo, último admin de plataforma, email duplicado,
  roles válidos e inválidos.
- `test_plataforma_seguridad.py`: 401 sin sesión; 403 para gestor,
  resto de roles y usuario de plataforma sin rol de plataforma; imposibilidad de leer
  datos de otro asiento desde `/api/plataforma`; sin contraseñas/hashes en
  respuestas, logs ni ledger; auditoría con módulo `plataforma`; el ledger no
  admite secretos; RLS intacta en las rutas de asiento.
- Sin migración nueva, `alembic check` sigue sin deriva.

**Frontend**

- `frontend/e2e/ex26.spec.ts`: login como admin de plataforma → `/plataforma`;
  crear estudio `EX26-01` con su gestor; logout; login como ese gestor → oficina
  con asiento; crear un cliente; verificar que el admin de plataforma no ve la
  oficina y que el gestor no ve `/plataforma`; consola sin
  `console.error`/`pageerror` en las rutas nuevas.
- Ampliar el canario para cubrir `/plataforma` con el admin de plataforma
  (specs pasan de 19 a 20).
- Los tests E2E siguen usando `terralia_test`; nunca `terralia_db` ni
  `terralia_dev`.

## 7. Dependencia del cutover

Antes de la importación real EX-23:

1. Entrar como admin de plataforma en `/plataforma`.
2. Crear el estudio con el código legacy (`ESTU-XXXX`) y su primer gestor.
3. Ejecutar la importación con `--asiento ESTU-XXXX` en el VPS viejo, con la
   app parada y backup verificado.
4. Entrar como el gestor y verificar recuentos, RLS y ledger.

El runbook de `README-OPS` se actualiza cuando EX-26 esté implementado. Hasta
entonces, el paso sigue siendo manual y EX-25 continúa en observación.

## 8. Fuera de alcance

- Invitaciones por email, SSO, 2FA, recuperación de contraseña autoservicio.
- Borrado físico de estudios o usuarios.
- Facturación, límites de plan, métricas comerciales.
- Backoffice de datos de negocio de un asiento (eso es la oficina).
- Cambios en `legacy/`, en las 25 vistas de oficina o en las rutas actuales.
- Nuevos servicios, contenedores, volúmenes, Arq/Redis, dependencias o
  migraciones no justificadas.

## 9. Criterios de aceptación

- Un admin de plataforma entra y aterriza en `/plataforma`; no ve el shell de
  oficina ni recibe 403 en cascada.
- Puede crear un estudio y su primer gestor en una sola operación; ambos quedan
  en la base y el gestor puede iniciar sesión y operar su oficina.
- Puede crear más usuarios, asignarlos, resetear contraseñas y desactivarlos.
- Un gestor no puede llamar a `/api/plataforma` (403) ni abrir
  `/plataforma` (redirect).
- Un admin de plataforma no puede leer datos de negocio de ningún asiento.
- No se puede dejar la plataforma sin ningún admin.
- Un estudio inactivo no permite operar a sus usuarios.
- Todas las mutaciones quedan auditadas sin secretos.
- `make check`, `make lint`, gates, `npm run build`, `alembic check` y
  Playwright (20 specs) en verde.

## 10. Orden de implementación (siguiente sesión)

1. Backend: esquemas, router `/api/plataforma`, comprobación de asiento activo,
   auditoría y tests.
2. Frontend: guards, `PlatformLayout`, rutas y pantallas.
3. Playwright `ex26.spec.ts` + canario de plataforma.
4. Documentación (`README-OPS`, plan, handoff), puerta completa y commit
   `feat: EX-26 · Backoffice de plataforma`.

**Estado:** implementado (2026-10-24); puerta completa en verde (ver sección
11).

## 11. Implementación (2026-10-24)

**Especificación primero.** Se escribieron `backend/tests/plataforma_soporte.py`,
`test_plataforma.py` y `test_plataforma_seguridad.py` antes del router y del
cambio de `get_tenant_context`. El primer pase fue rojo real: 39 fallos y 1
verde engañoso (una comprobación que un 404 no rompe). Después: **40 tests
nuevos** y la suite de 1364 → **1404 tests**.

**Backend.**

- `backend/app/schemas/plataforma.py`: contratos de estudio, usuario,
  asignación, contraseña y estado. Las contraseñas son `SecretStr` con 12
  caracteres mínimo y 72 bytes máximo; los emails se normalizan a minúsculas y
  el código de estudio a mayúsculas.
- `backend/app/routers/plataforma.py`: todas las rutas con
  `require_platform_admin`. El alta de estudio + primer gestor usa una única
  transacción con rollback completo si el código o el email ya existen. El
  último admin de plataforma activo no se puede desactivar, asignar ni degradar
  (`409 ULTIMO_ADMIN_PLATAFORMA`). La baja de usuario es lógica.
- `get_tenant_context` comprueba `asiento.activo` después de activar RLS y
  devuelve `403 ASIENTO_INACTIVO`. El backoffice no pasa por esa dependencia.
- Auditoría: el middleware global escribe `intent`/`result` con módulo
  `plataforma` y solo metadatos (estado, duración, actor y asiento). No hay
  cuerpos, emails, contraseñas ni hashes en el ledger. Los `GET` no se auditan.
- Sin migración: `asientos` y `users` ya tenían las columnas necesarias. Sin
  servicios, contenedores, volúmenes ni dependencias nuevas.

**Adaptaciones documentadas.**

1. Se añade `POST /api/plataforma/usuarios` como endpoint genérico de alta de
   usuarios. `POST /api/plataforma/estudios/{id}/usuarios` fija el asiento por
   ruta; el genérico acepta `asiento_id=null` **solo** para cuentas de plataforma y es
   la vía para crear otros admins de plataforma. Sin esta ruta, el «mismo
   endpoint con `asiento_id=null`» del apartado 3 no tenía una URL coherente.
2. El backend existente llama `operator` al rol operativo. La API acepta el
   alias español `operador` y guarda `operator`.
3. `422 ASIENTO_REQUERIDO` si se intenta crear o degradar a un usuario distinto de gestor sin
   asiento. Un admin de plataforma que quiera cambiar de rol debe asignarse
   primero a un estudio (si no es el último).
4. El `DELETE` de usuario no exige `X-Confirmar`: el módulo `plataforma` tiene
   el gate humano de borrado desactivado en el contrato 0004 y la baja es
   lógica.
5. La protección del último admin cuenta **admins activos** con
   `asiento_id IS NULL`; un admin inactivo no da capacidad de administración.

**Frontend.**

- `PlatformLayout` con menú Estudios / Usuarios / Estado y rutas
  `/plataforma`, `/plataforma/estudios`, `/plataforma/estudios/:id` y
  `/plataforma/usuarios`.
- `PlatformAdminRoute` (solo cuentas de plataforma sin asiento) y
  `TenantRoute` (exige asiento). Un usuario de asiento que intenta
  `/plataforma` vuelve a `/`; el admin de plataforma que intenta `/` vuelve a
  `/plataforma`; una cuenta huérfana ve un aviso claro en vez de un bucle.
- Login redirige según `asiento_id`. Las pantallas permiten crear estudio +
  gestor, crear usuarios, editar nombre/rol/estado, asignar, resetear
  contraseña y desactivar. Los errores 409/422/403 se muestran con mensajes
  claros. Sin `dangerouslySetInnerHTML`.

**Tests de UI.** `frontend/e2e/ex26.spec.ts` recorre el flujo completo con la
UI real; el canario incorpora las tres pantallas de plataforma. El seed E2E
crea `plataforma@terralia.es` (solo test) y el arranque borra los asientos
`EX26-*` de ejecuciones anteriores. Playwright pasa de 19 specs / 43 tests a
**20 specs / 45 tests**.

**Puerta.** `make check` (**1404 tests**), `make lint`,
`scripts/gate_no_legacy.sh`, `make gate-datos` (self-test incluido),
`npm run build`, `alembic check` sin deriva en test y dev, Playwright completo
(20 specs / 45 tests) y `docker compose config`. `terralia_db` y el stack de
producción no se han tocado; no hay datos reales ni cutover.

**Pendiente.** El cutover real sigue bloqueado por dominio/DNS, acceso al
sistema viejo y autorización. El flujo previsto es: entrar en `/plataforma`
con el admin de plataforma, crear el estudio con el código legacy y su primer
gestor, importar con EX-23 y verificar recuentos/RLS/ledger. EX-25 sigue en
observación hasta 2026-10-31.

## 12. Ajuste de UX del alta (2026-10-24)

**Petición.** En `/plataforma/estudios` no debe ser obligatorio crear el
usuario gestor al dar de alta el estudio ni escribir el código a mano. Las
pantallas de estudios y usuarios deben mostrar primero los datos y abrir los
formularios de alta en modales desde un botón. En `/plataforma/usuarios` el
alta debe permitir elegir entre **admin de plataforma** y **usuario de un
estudio**.

**API.**

- `POST /api/plataforma/estudios` acepta `codigo` y `gestor` opcionales. Sin
  `codigo`, se genera un slug del nombre en mayúsculas
  (`^[A-Za-z0-9_-]{4,24}$`, sin acentos, con sufijo `-2`, `-3`… si colisiona).
  Sin `gestor`, el estudio se crea vacío con `usuarios=0`.
- El alta conjunta anterior sigue funcionando sin cambios para importaciones y
  clientes existentes; la transacción y el rollback completo se mantienen
  cuando se envía gestor.
- No hay migración: `asientos.codigo` ya era único y el código generado cumple
  su `CHECK`.

**Frontend.**

- Componente compartido `Modal` (portal, bloqueo de scroll, cierre con Escape,
  foco inicial y restauración) para todas las altas y ediciones.
- `/plataforma/estudios`: tarjetas con la información de cada estudio como
  contenido principal; «Nuevo estudio» abre un modal que solo exige el nombre.
  El código queda como campo opcional para estudios heredados.
- `/plataforma/estudios/:id`: los datos se editan en un modal y el alta de
  usuarios del estudio en otro; «Gestionar» abre la gestión del usuario en un
  modal en lugar de un formulario inline.
- `/plataforma/usuarios`: tabla y búsqueda como contenido principal; «Nuevo
  usuario» abre un modal con selector de tipo (admin de plataforma o usuario de
  estudio), selector de estudio y rol.
- `GestionUsuario` pasa a ser modal y conserva edición, reset de contraseña,
  asignación y baja lógica.

**Tests.** El E2E `ex26.spec.ts` recorre el alta del estudio en modal, el alta
del gestor desde el selector de tipo de `/plataforma/usuarios` y el
login posterior en la oficina. Los tests de backend cubren el alta sin gestor,
la generación automática del código, su unicidad con acentos y la
compatibilidad con el código manual.

## 13. Códigos de usuario y borrado definitivo (2026-10-24)

**Aclaración del modelo.** El código de estudio (`asientos.codigo`) no es una
credencial de acceso: es el identificador del espacio de trabajo (tenant) y el
prefijo estable del código de sus usuarios. Se sigue generando solo. La
credencial personal es el **código de usuario**, que ahora es único por fila.

**Formato.** `TER-<código del estudio>-<10 caracteres generados>`. Los admins
de plataforma, que no tienen estudio, usan `TER-PLAT-<10 caracteres>`. El
alfabeto generado excluye `0/O` y `1/I` para evitar ambigüedad. La generación
es aleatoria y la unicidad se comprueba contra `users.codigo` antes de insertar;
la base tiene un índice único.

**Migración `0023_codigo_usuario`.** Añade `users.codigo` (nullable, único) y
rellena todas las filas existentes en la misma transacción. Las altas nuevas
del backoffice, `seed_admin` y `seed_e2e` generan el código si falta. La
columna queda nullable para importaciones o altas históricas que no lo
conozcan; el backoffice lo muestra como «Sin código (usuario heredado)».

**Login.** `POST /api/auth/login-codigo` permite entrar con el código personal
sin email ni contraseña. Se aplica el mismo límite de 5 intentos/minuto que al
login por email, se comprueba `is_active` y el código no se escribe en el
ledger (solo metadatos de la petición). El login por email y contraseña se
mantiene sin cambios. La pantalla `/login` ofrece dos pestañas: «Email y
contraseña» y «Código de acceso».

**Borrado definitivo.** `DELETE /api/plataforma/usuarios/{id}/definitivo`
elimina la fila. Las referencias de negocio a `users.id` (`horas`,
`diario_obra`, `evidencias`, `ia_uso`) son `ON DELETE SET NULL`, así que los
datos se conservan sin autor. Se mantienen:
- `409 ULTIMO_ADMIN_PLATAFORMA` si se intenta borrar el último admin de
  plataforma activo.
- `409 NO_PUEDES_BORRARTE` si un admin intenta borrar su propia cuenta.
- Un gestor sí se puede borrar: el estudio queda sin gestor,
  pero conserva sus datos y puede recibir otro usuario.

La baja lógica (`DELETE /usuarios/{id}`) sigue existiendo y es la opción
recomendada para conservar la cuenta inactiva. En la UI, el modal de gestión
muestra el código de acceso y ofrece «Desactivar usuario» y «Borrar usuario
definitivamente», con confirmación explícita para el borrado.

**Tests.** Backend: formato y unicidad de códigos por estudio y `PLAT`, login
con código (incluido el normalizado a mayúsculas y el rechazo de códigos
inválidos), ausencia del código en el ledger, borrado definitivo de usuario de
estudio y de gestor, protección del último admin y de la propia
cuenta. E2E: el gestor entra con su código y se borra un usuario
desde el modal, verificando que desaparece de la tabla.

## 14. Borrado de estudios y discreción del login (2026-10-24)

**Login.** La pestaña «Código de acceso» ya no muestra la explicación del
formato ni un placeholder con la estructura. El campo queda vacío: no se dan
pistas sobre el patrón `TER-…`.

**Resumen antes de borrar.** `GET /api/plataforma/estudios/{id}/borrado`
devuelve el desglose de todo lo que se eliminaría: usuarios y filas de cada
tabla con `asiento_id`, con etiqueta legible y cantidad. La lista se obtiene
de `information_schema`, así que una tabla nueva con `asiento_id` aparece
automáticamente. Se incluye `total_registros` y, aparte,
`auditoria_eventos`, que no se borra.

**Borrado.** `DELETE /api/plataforma/estudios/{id}?confirmar=<codigo>` elimina
en una transacción todas las filas de las tablas con `asiento_id` (incluidos
los usuarios del estudio) y, por último, el asiento. El ledger
(`auditoria_eventos`) se conserva intacto: es el historial de seguridad. Si
`confirmar` no coincide con el código del estudio → `409
CONFIRMACION_INCORRECTA`; si queda una dependencia no prevista → `409
ESTUDIO_CON_DEPENDENCIAS` y rollback completo.

**UI.** En el detalle del estudio, «Borrar estudio» abre un modal que muestra
el desglose agrupado y el total, recuerda que el ledger se conserva y exige
escribir el código del estudio. El botón permanece deshabilitado hasta que el
código coincide. Al borrar, se vuelve al listado de estudios.

**Tests.** Backend: resumen con usuarios y clientes, confirmación obligatoria,
código incorrecto sin efectos, borrado físico de asiento, usuarios y datos,
conservación de otros estudios/admins y 404 al repetir. E2E: alta de estudio,
alta de un usuario, desglose en el modal y borrado con confirmación.
