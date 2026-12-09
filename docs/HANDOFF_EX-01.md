# HANDOFF — sesión de ejecución del plan (empieza aquí)

> **Actualización EX-27 (2026-10-26):** el modelo de identidad de EX-26
> (la cuenta de plataforma sin asiento que vivía en `users`) queda sustituida por
> la tabla `platform_admins` y `users` con asiento obligatorio. Ver
> `docs/DECISION_EX-27.md`. Las referencias a `require_platform_admin` se
> mantienen, pero ahora comprueban la tabla de plataforma y el ámbito del
> token.

Documento de arranque para una **sesión de trabajo nueva** (cualquier modelo:
la sesión se elige en el selector del cliente; el repo no depende del modelo).
Regla del proyecto: **un paquete `EX-nn` abierto por sesión**.

## Contexto obligatorio (leer en este orden, ~10 min)

1. `docs/PLAN_MIGRACION.md` — decisiones de arquitectura y doctrina clean-room.
2. `docs/PLAN_EXPORTACION_LEGACY.md` — el plan operativo. **La sesión trabaja
   SOLO su paquete**; leer además su fila en "Especificación ejecutable" (§6).
3. `README-OPS.md` (un nivel arriba: `/opt/apps/terralia/README-OPS.md`) —
   infraestructura de despliegue.

## Estado verificado al cerrar la sesión anterior (2026-10-21)

- Repo propio y limpio en `/opt/apps/terralia/repo`: 3 commits, sin remoto
  todavía (crear al empujar por primera vez).
- `make install`, `make test` (5/5), `make lint`, build frontend y
  `scripts/gate_no_legacy.sh` en verde.
- `postgres-main` arriba y sano; `.env` del proyecto completo (ver claves
  presentes, **nunca imprimir valores**).
- La carpeta `legacy/` intacta con sus reglas de solo-lectura y el gate en CI.

## Tarea de esta sesión: EX-01 · Asiento y RLS

Fuente del paquete: `docs/PLAN_EXPORTACION_LEGACY.md`, oleada 2.

1. **Paso 0 (si no está hecho)**: crear las bases según README-OPS paso 2
   (`terralia_db` / `terralia_dev` / `terralia_test` con `terralia_user`),
   verificando dentro de `postgres-main` — sin volcar secretos en consola.
2. **Paso 1 — especificación primero**: portar la matriz de aislamiento de
   `legacy/tests/adversarial.test.js` a `backend/tests/test_aislamiento.py`:
   dos asientos que no se ven nada, mutación con asiento ajeno denegada,
   ids maliciosos, HTML almacenado no ejecutado. Estos tests deben **fallar**
   al principio (aún no hay RLS) — así es como se sabe que prueban algo.
3. **Paso 2 — modelo**: migración Alembic con tabla `asientos`, link
   `usuarios.asiento_id`, dependencia FastAPI que hace `SET app.asiento` por
   request, políticas RLS `USING (asiento_id =
   current_setting('app.asiento')::uuid)`, y revocación de UPDATE/DELETE
   directos a `terralia_user`.
4. **Paso 3 — API mínima de asiento** (crear/asignar, solo admin) y paso 4 la
   puerta del paquete: `make check` + los nuevos tests en verde con la BD de
   `terralia_test`.

## Reglas de casa (no negociables)

- Nada se copia de `legacy/`; el comportamiento se re-deriva de sus tests.
- El gate anti-legacy (`make ...` / CI) no se desactiva ni se "parchea".
- Sin secretos en consola, logs ni commits; sin `data/` ni `.env` en git.
- Docker: solo leer; contenedores de otros proyectos no se tocan.
- Al cerrar: puerta del repo en verde, tabla de seguimiento del plan
  actualizada (EX-01 → hecho/puerta), commit con el paquete cerrado.

## Cierre de EX-01 (2026-10-21)

- **Paso 0 hecho**: `terralia_db` / `terralia_dev` / `terralia_test` y el rol
  `terralia_app` (NOLOGIN, NOSUPERUSER, NOBYPASSRLS) creados en `postgres-main`;
  `terralia_user` es miembro. Verificado sin volcar secretos.
- **Especificación primero**: `backend/tests/test_aislamiento.py` se ejecutó en
  rojo (tabla `asientos` inexistente, rutas 404) y después quedó en verde:
  aislamiento SQL y API, mutación ajena denegada, ids maliciosos, HTML íntegro.
- **Modelo**: migración `0002_asientos_rls` con `asientos`,
  `users.asiento_id`, políticas RLS, cambio a `terralia_app` por petición y
  revocación de INSERT/UPDATE/DELETE directos sobre `asientos`.
- **API**: `/api/asientos` (crear/listar), `/api/asientos/me`,
  `/api/asientos/me/usuarios`, baja lógica de usuario del asiento y asignación
  por el admin de plataforma.
- **Puerta**: `make check` (30 tests), `scripts/gate_no_legacy.sh` y build del
  frontend en verde. `terralia_dev` y `terralia_test` migradas; `terralia_db`
  queda para el arranque del entrypoint en el primer despliegue.
- **Siguiente paquete**: EX-02 · ledger de auditoría (GD5 fail-closed).

## Cierre de EX-02 (2026-10-21)

- **Especificación primero**: `backend/tests/test_ledger.py` se ejecutó en rojo
  (faltaba el módulo del servicio) y después quedó en verde con 21 tests. La
  suite pasa de 30 a 51. El test recalcula la forma canónica con su propia
  implementación: fija el contrato, no confía en el helper que prueba.
- **Derivación clean-room**: de `audit.js` se re-derivó la cadena
  `sha256(prev_hash || JSON canónico)` con `GENESIS`, la verificación de la
  cadena completa y con ventana (``roto_en``) y el append de una sola
  escritura; del GD5 de `server.js`, el intent antes de despachar, el result
  con el estado HTTP real y el 500 `AUDITORIA_NO_ESCRIBIBLE` sin ejecutar la
  ruta; de `tests/integridad.test.js` solo la lección de concurrencia (20
  escrituras simultáneas sin pérdida). No se copió código; `backup/restore`
  sigue en EX-25.
- **Modelo**: migración `0003_auditoria_ledger` con `auditoria_eventos`
  append-only y global (sin RLS), `event_hash`/`prev_hash` únicos (sin
  bifurcaciones), índice de `request_id`, trigger que bloquea
  UPDATE/DELETE/TRUNCATE y privilegios SELECT/INSERT para `terralia_app`
  (UPDATE/DELETE revocados también al propietario). Los appends se serializan
  con un advisory lock transaccional antes de leer la cabeza.
- **Servicio**: `app/core/auditoria.py` documenta la forma canónica exacta
  (claves ordenadas, separadores compactos, UTF-8, timestamp ISO-8601 UTC con
  milisegundos y sufijo Z, UUID como texto) y expone append, verificación y
  resumen.
- **Middleware**: `app/core/audit_middleware.py` escribe intent antes de la
  ruta y result después, incluidas 401/403/404/500. Si falla el intent responde
  500 `AUDITORIA_NO_ESCRIBIBLE` y no ejecuta la ruta; si falla el result, la
  respuesta no cambia y el error queda en logs. La identidad sale del token
  verificado (nunca de query params); sin sesión, actor y asiento nulos.
- **API**: `GET /api/audit` devuelve solo recuento y estado de la cadena a una
  sesión válida; nunca filas crudas ni datos de otro asiento.
- **Límite de confianza documentado**: el propietario (o un superusuario) puede
  volver a concederse privilegios y desactivar el trigger; el ledger no lo
  impide, lo delata (`roto_en`). Los tests simulan esa manipulación.
- **Puerta**: `make check` (51 tests), `make lint`, `scripts/gate_no_legacy.sh`,
  `npm run build` y `alembic check` (test y dev) en verde; downgrade/upgrade de
  la 0003 probado. `terralia_dev` y `terralia_test` en
  `0003_auditoria_ledger`; `terralia_db` intacta.
- **Nota de entorno**: `alembic/env.py` pasa `disable_existing_loggers=False` a
  `fileConfig` para que Alembic en proceso (tests) no silencie los loggers de
  la app; sin eso, el error del result no se captura.
- **Siguiente paquete**: EX-03 · contratos por módulo y gate humano de borrados.

## Cierre de EX-03 (2026-10-21)

- **Especificación primero**: `backend/tests/test_borrados.py` se ejecutó en rojo
  dos veces: primero por el módulo del servicio inexistente y después por la
  tabla `modulos_contrato` ausente. Quedó en verde con 65 tests; la suite pasa
  de 51 a 116.
- **Derivación clean-room**: del documento de contratos se re-derivó el orden de
  declaración, los prefijos, versiones, autonomías y los seis flags de gate; del
  router anterior, la atribución por *primer* módulo con match exacto o
  prefijo + `/` (nunca `startswith` simple) y `plataforma` como comodín final;
  de los tests de borrado, el gate solo en DELETE, la confirmación explícita y
  la matriz 401/428 sin sesión. `tests/desastre.test.js` **no** se portó: su
  ciclo backup/restore pertenece a EX-25 y no prueba borrados con/sin cabecera.
- **Modelo**: migración `0004_modulos_contrato` con `id` texto, `version`,
  `orden` único, `prefijos_ruta`/`permite` JSONB, `autonomia` y
  `gate_humano_borrado`. Sin RLS (dato global). Seed idempotente de los 14
  módulos, con `plataforma` al final. `terralia_app` solo tiene SELECT;
  INSERT/UPDATE/DELETE/TRUNCATE revocados. El propietario conserva la
  administración. Los metadatos globales del documento (marco, regla, nota) no
  se modelaron: son comentarios de contrato, no filas. La tabla no entra en el
  TRUNCATE de `conftest.py`; los tests simulan su ausencia revocando/concediendo
  SELECT.
- **Servicio**: `app/core/contratos.py` carga la tabla con `SET LOCAL ROLE
  terralia_app` (para que la revocación de SELECT pruebe el fallo cerrado),
  cachea en memoria, expone `recargar_contratos()` y no cachea fallos.
- **Dependencia global**: `exigir_confirmacion_borrado` se registra en el
  constructor de `FastAPI` (no router a router). Solo actúa en DELETE
  `/api/*`: si resuelve un módulo con gate exige una confirmación; si el
  contrato no se puede leer responde 503 `CONTRATO_NO_DISPONIBLE` sin ejecutar
  el borrado. El middleware de auditoría usa el mismo contrato; si la
  resolución falla en una mutación no-DELETE, escribe el evento con
  `modulo=null` y deja el error en logs.
- **Decisiones de adaptación**:
  * Cabecera `X-Confirmar: SI` (la del plan) en lugar del nombre con prefijo de
    aplicación del sistema anterior. Se normaliza con `strip().upper()`:
    `si`, `Si` y espacios valen; `NO`, vacío y `SÍ` con acento no.
  * Cuerpos de error fijados en el test: 428
    `{"ok": false, "error": "HUMAN_GATE_CONFIRMACION", "modulo": "<id>"}` y 503
    `{"ok": false, "error": "CONTRATO_NO_DISPONIBLE"}`.
  * `/api/asientos` y `/api/auth/login` resuelven ahora `plataforma` (gate
    false): el DELETE de usuario de EX-01 sigue funcionando sin cabecera. Las
    expectativas de `test_ledger.py` se ajustaron de `asientos`/`auth` a
    `plataforma`.
- **Puerta**: `make check` (116 tests), `make lint`, `scripts/gate_no_legacy.sh`,
  `npm run build`, `alembic check` sin deriva en test y dev, y
  downgrade/upgrade de la 0004 probado. `make migrate` aplicado a
  `terralia_dev` (14 filas, 6 con gate); `terralia_db` intacta.
- **Siguiente paquete**: EX-04 · Clientes, Encargos y Expedientes.

## Cierre de EX-04 (2026-10-21)

- **Especificación primero**: se escribieron `backend/tests/test_oficina.py`,
  `test_oficina_seguridad.py` y `test_import_ex04.py` antes de la migración y
  del router. Rojo real: 44 fallos (rutas 404, tablas inexistentes) y el test
  de `import` sin módulo; el único verde era la exclusión documentada de
  `/api/tags` (404 porque no se inventa la ruta). Después: 50 tests nuevos y
  suite de 116 → **166 tests**.
- **Derivación clean-room**: de `datos-oficina.js` se re-derivaron el alta con
  id/`creadoEn` generados y el borrado que no distingue lo ajeno; de las rutas
  `/api/oficina/<col>` la forma `{ok, items}` / `{ok, item}` / `{ok}` y el 404
  `ITEM_NO_EXISTE`; del tope de 3 MB, el 413 `ITEM_DEMASIADO_GRANDE`; de
  `/api/buscar`, el q mínimo de 2 tras plegar acentos, el límite de 30, el
  orden clientes → expedientes → encargos, la forma
  `{vista, col, id, titulo, detalle}` y los campos por colección; de
  `/api/horas`, la doctrina del 404 sin revelar para referencias cruzadas; de
  `copiloto.test.js`, los fixtures de clientes duplicados en distinto caso y
  la ausencia de unicidad; de `integridad.test.js`, solo la lección de las 20
  altas concurrentes (`desastre.test.js` sigue siendo EX-25).
- **Modelo**: migración `0005_oficina_ex04` con `clientes`, `expedientes` y
  `encargos` (UUID, FK a `asientos`, `TIMESTAMPTZ`, `NUMERIC(14,2)` para
  importes, `SMALLINT` con CHECK 0-100 para probabilidad, TEXT para notas).
  RLS de SELECT/INSERT/UPDATE/DELETE por `app.asiento` en las tres tablas;
  `terralia_app` recibe exactamente esos cuatro privilegios y no TRUNCATE.
  Índices `(asiento_id, creado_en, id)` y `(asiento_id, cliente_id)`.
  `modulos_contrato` no entra en el TRUNCATE de `conftest.py`. Migración
  aplicada a `terralia_dev` y `terralia_test`, con downgrade/upgrade probado;
  `terralia_db` intacta.
- **Decisiones de adaptación (documentadas en código y tests)**:
  * **Sin unicidad**: no hay UNIQUE de `nombre` ni de `ref`; dos clientes con
    el mismo nombre en distinto caso y dos expedientes con la misma ref son
    válidos y están fijados en test.
  * **Validación cruzada**: `expedientes.clienteId` debe existir en el asiento
    de la sesión. Cliente inexistente y cliente de otro asiento devuelven el
    mismo 404 `CLIENTE_NO_EXISTE`. `encargos.cliente` es texto libre en el
    legacy y no se valida. No hay FK de `cliente_id`: borrar un cliente no
    bloquea ni arrastra el expediente (el legacy toleraba referencias
    colgadas); la validación se hace al escribir.
  * **Obligatorios**: se validan en servidor `nombre`, `ref`, `titulo` y
    `titulo` de encargo (no vacíos). Los formularios del legacy solo lo
    marcaban en el navegador. `probabilidad` entera 0-100. No se validan
    formato de email ni listas cerradas de tipo/estado (el legacy no lo hacía).
  * **Campos desconocidos**: `extra="forbid"` y columnas explícitas; se
    prefiere un 422 a perder datos en silencio. Los campos de solo lectura
    (`id`, `creadoEn`, `actualizadoEn`) se aceptan en PUT y se ignoran, como
    el legacy. En POST el id lo genera el servidor.
  * **Tope de 3 MB**: se aplica a POST y PUT midiendo el ítem normalizado en
    UTF-8 (el legacy solo lo medía en POST y en unidades UTF-16); 413
    `ITEM_DEMASIADO_GRANDE`.
  * **Respuesta**: POST sigue devolviendo 200 (no 201) y los ítems incluyen
    `creadoEn` y `actualizadoEn`; no se expone `asiento_id`.
  * **Búsqueda**: plegado NFD en Python (sin `unaccent`, que no está
    instalado) y filtrado en memoria sobre las filas del asiento; replica el
    comportamiento y el orden del legacy. GET no se audita.
  * **`/api/tags`**: no existe como ruta local en el legacy; solo hay llamadas
    salientes a Paperless en UrbaLex/evidencias. No se implementa y se deja un
    test que fija el 404; el tema pertenece a **EX-19**.
- **API**: routers `/api/oficina/clientes`, `/api/oficina/expedientes`,
  `/api/oficina/encargos` y `GET /api/buscar`. El asiento sale siempre de
  `get_tenant_context`; el parámetro `asiento` de la query se ignora (test).
  El gate de EX-03 actúa sin duplicación: DELETE sin `X-Confirmar: SI` → 428
  auditado con módulo `oficina`; con cabecera borra; un id ajeno → 404 y el
  dato sigue intacto. Ledger: intent/result con 200/401/403/404/422/428 y
  módulo `oficina`. 20 altas simultáneas sin pérdida.
- **Frontend**: vistas Clientes, Expedientes y Encargos con React + TanStack
  Query sobre un componente compartido; buscador global en la cabecera;
  formularios con los campos de los esquemas. El cliente HTTP recibe
  `confirmadoPorPersona` y solo entonces añade `X-Confirmar: SI`; la interfaz
  llama antes a `window.confirm`. `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/oficina.spec.ts` (login, alta de cliente,
  expediente con cliente y encargo, listado, borrado con confirmación en las
  tres vistas y cero errores de consola). `npm run test:e2e` y `make e2e` en
  verde; job `e2e` añadido a CI con PostgreSQL de servicio y Chromium. El
  backend E2E usa `terralia_test`, migra y ejecuta `scripts/seed_e2e.py`
  (usuario `e2e@terralia.es`; `.test` lo rechaza `EmailStr`).
- **Importación**: `backend/scripts/import/legacy_ex04.py`, dry-run por
  defecto, checksum de recuentos e ids, upsert idempotente por id del legacy y
  validación de referencias. Probado con el fixture sintético
  `backend/tests/fixtures/oficina_ex04` (2 clientes, 2 expedientes, 1 encargo)
  tanto por función como por CLI. `data/` y `.env` no se han tocado; la
  importación real es EX-23. Nota: `scripts/import` contiene una palabra
  reservada de Python, así que el test carga el módulo por ruta y la CLI se
  invoca como fichero (`python scripts/import/legacy_ex04.py`).
- **Puerta**: `make check` (166 tests), `make lint`, `scripts/gate_no_legacy.sh`,
  `npm run build`, `alembic check` sin deriva en test y dev, downgrade/upgrade
  de la 0005 probado, `make migrate` aplicado a `terralia_dev` y Playwright en
  verde.
- **Siguiente paquete**: EX-05 · Órdenes DF, Actas, Licencias y
  Certificaciones.

## Cierre de EX-05 (2026-10-21)

- **Especificación primero**: se escribieron `backend/tests/test_ex05.py`,
  `test_ex05_seguridad.py`, `test_hechos_ex05.py`,
  `test_acta_evaluacion.py` y `test_import_ex05.py` antes de la migración y de
  los routers. Rojo real: 3 fallos (rutas del acta 404 en vez de 401 y
  contrato resolviendo `plataforma`), 76 errores por tablas/rutas inexistentes
  y 2 errores de colección (faltaban `hechos_oficina` y el script de
  importación). Después: 99 tests nuevos y suite de 166 → **265 tests**.
- **Derivación clean-room**: de los esquemas de `oficina.js` se re-derivaron
  los campos y obligatorios de las cuatro colecciones; de las rutas
  `/api/oficina/<colección>`, la forma `{ok, items}` / `{ok, item}` / `{ok}`,
  el 404 `ITEM_NO_EXISTE`, la fusión del PUT y el tope de 3 MB; de la doctrina
  de validación cruzada, el 404 `EXPEDIENTE_NO_EXISTE` idéntico para
  inexistente y ajeno. Del fixture de DSO de `informe.test.js`, las cobradas a
  30/15/10 días → 18; de `ia-skills.js`, los tramos 0-30/31-60/61-90/>90 y el
  `>60` exacto de licencias; de la ruta del acta, el GET vacío, el append de
  consultas con recortes 2000/5000/10 y el pronunciamiento restringido a
  socio/estudio/gestor. De `integridad.test.js`, solo la lección de las 20
  altas concurrentes (`desastre.test.js` sigue en EX-25).
- **Modelo**: migración `0006_oficina_ex05` con `ordenes`, `certificaciones`,
  `actas`, `licencias`, `acta_evaluaciones` y
  `acta_evaluacion_pronunciamientos` (UUID, FK a `asientos`, `TIMESTAMPTZ`,
  `NUMERIC(14,2)`, fechas `DATE`, `fuentes` JSONB justificado). RLS de
  SELECT/INSERT/UPDATE/DELETE por asiento en las seis tablas; `terralia_app`
  sin TRUNCATE. Índices `(asiento_id, creado_en, id)` y
  `(asiento_id, expediente_id)`; la búsqueda sigue siendo en memoria, así que
  no añade índices de texto. `expediente_id` es referencia lógica sin FK. La
  migración de seed `0007_contrato_oficina_ex05` añade
  `/api/acta-evaluacion` al módulo `oficina` (versión 1.2.0) y actualiza
  `SEED_ESPERADO`; la 0004 no se tocó.
- **Decisiones de adaptación (documentadas en código y tests)**:
  * **`tramites` no existe**: en el legacy `licencias` ES la colección de
    trámites. No se crea tabla ni colección nueva; el hecho de >60 días se
    calcula sobre `licencias`.
  * **`ordenes`, no `ordenes_df`**: se conserva el nombre de la colección y de
    la ruta del legacy.
  * **Certificaciones**: `fechaEmision` y `fechaCobro` se aceptan y devuelven
    aunque no estuvieran en el formulario, porque los datos históricos las
    tienen y el DSO depende de ellas. Sin UNIQUE de `numero`: el mismo número
    (incluso en el mismo expediente) es válido; la numeración repetida es un
    hecho detectado en `/api/oficina/hechos`, no un 409.
  * **Validación cruzada**: `expedienteId` debe existir en el asiento de la
    sesión en las cuatro colecciones; inexistente y ajeno dan el mismo 404
    `EXPEDIENTE_NO_EXISTE`. Un UUID malformado es 422 (dato inválido).
  * **Acta de evaluación**: cada fila de `acta_evaluaciones` es una consulta;
    no hay rutas de edición ni borrado (append-only por contrato) y el
    pronunciamiento es único por asiento (PK `asiento_id`, se reemplaza). El
    legacy guardaba `decision=null` ante una decisión inválida; aquí se
    responde 422 `DECISION_INVALIDA` para no escribir un pronunciamiento
    vacío. Solo `socio`, `estudio` y `gestor`; `delineante`/`operator` → 403
    `ROL_SIN_AUTORIZACION`. No se inventó ningún DELETE (405).
  * **Hechos deterministas**: `app/services/hechos_oficina.py` (Python puro)
    calcula >60 días, tramos y DSO. El DSO exige `fecha`, usa `fechaEmision` o
    la fecha como respaldo y redondea mitad hacia arriba como `Math.round`.
    Se exponen en `GET /api/oficina/hechos` para que el cliente no duplique
    lógica; es un hecho de EX-05, no el panel de EX-08.
  * **Búsqueda**: orden clientes → expedientes → encargos →
    (hueco peritaciones/tareas de EX-06) → certificaciones → actas → órdenes →
    licencias → (hueco honorarios/lecciones). q mínimo 2 tras plegar NFD,
    límite 30 y solo el asiento de la sesión.
  * **Importación**: `legacy_ex05.py` valida `expedienteId` contra los
    expedientes ya presentes en el asiento, así que EX-04 debe ejecutarse
    antes; incluye el acta de evaluación si el fichero existe. Dry-run por
    defecto, checksum de recuentos/ids y upsert idempotente.
- **API**: routers `/api/oficina/ordenes`, `/certificaciones`, `/actas`,
  `/licencias` y `GET /api/oficina/hechos`; `/api/acta-evaluacion` (GET),
  `/consulta` y `/pronunciamiento` (POST). El asiento sale siempre de
  `get_tenant_context`; el parámetro `asiento` de la query se ignora. El gate
  de EX-03 actúa sin duplicación: DELETE sin `X-Confirmar: SI` → 428 auditado
  con módulo `oficina`; con cabecera borra; id ajeno → 404 y el dato intacto.
  Ledger: intent/result con 200/401/403/404/422/428, módulo `oficina` también
  para el acta (0007). 20 altas simultáneas sin pérdida.
- **Frontend**: vistas Órdenes DF, Certificaciones, Actas, Licencias y Acta de
  evaluación con React + TanStack Query sobre `VistaOficina`; los paneles de
  hechos (>60 días, tramos, DSO) consumen el servidor y no recalculan nada. El
  cliente HTTP solo añade `X-Confirmar: SI` tras la confirmación humana.
  `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex05.spec.ts` (login, expediente base, alta y
  listado de las cuatro colecciones, consulta y pronunciamiento del acta,
  borrado con confirmación y cero errores de consola). `npm run test:e2e`,
  `make e2e` y el job de CI existente en verde.
- **Puerta**: `make check` (265 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, downgrade/upgrade de 0006/0007 probado, `make migrate` aplicado
  a `terralia_dev` y Playwright (2 specs) en verde. Importación dry-run por
  CLI con el fixture sintético y apply idempotente contra `terralia_test`
  (checksum estable). `terralia_db` sigue intacta.
- **Siguiente paquete**: EX-06 · Tareas (+ calendario y backlog), Lecciones,
  Peritaciones y Apuntes.

## Cierre de EX-06 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/test_ex06.py`,
  `test_ex06_seguridad.py`, `test_backlog.py`, `test_calendario.py` y
  `test_import_ex06.py` antes de la migración y de los routers. Rojo real: 69
  fallos, 7 errores y 1 error de colección (faltaba el script de importación),
  con rutas 404 y tablas inexistentes. Después: 85 tests nuevos y suite de 265
  → **350 tests**.
- **Derivación clean-room**: de los esquemas de `oficina.js` se re-derivaron
  los campos y obligatorios de tareas, lecciones, peritaciones y apuntes; del
  CRUD genérico, la forma `{ok, items}` / `{ok, item}` / `{ok}`, el 404
  `ITEM_NO_EXISTE`, la fusión del PUT y el tope de 3 MB; del tablero, las tres
  columnas, los botones ‹ › y la lectura `estado || (hecha ? 'hecha' :
  'pendiente')`; de la vista de Lecciones, la acción «→ Tarea» con título
  recortado a 60, estado pendiente, expediente y notas del detalle; de
  `/api/backlog`, el cuerpo plano, el recorte a 200, la prioridad
  alta|media|baja con defecto media, el 12.º+1 → 409 `BACKLOG_LLENO` y la
  ausencia de PUT/DELETE; del ICS, la derivación +60/+30/+14, el orden de
  colecciones, los UID `terr-t/l/c/e`, el saneado a 70 y el CRLF; de
  `/api/buscar`, el orden peritaciones → tareas → … → lecciones (honorarios
  queda para EX-13 y Apuntes no entra); de `contrato.test.js`, el aislamiento
  del backlog; de `integridad.test.js`, las 20 altas concurrentes
  (`desastre.test.js` sigue en EX-25).
- **Modelo**: migración `0008_oficina_ex06` con `tareas`, `lecciones`,
  `peritaciones`, `apuntes`, `backlog` y `calendario` (UUID, FK a `asientos`,
  TIMESTAMPTZ, fechas DATE, textos TEXT, `importe` NUMERIC(14,2), sin JSONB).
  RLS de SELECT/INSERT/UPDATE/DELETE por asiento en las cinco tablas de
  negocio; `terralia_app` sin TRUNCATE. `calendario` es global (sin RLS, solo
  SELECT para `terralia_app`; INSERT/UPDATE/DELETE/TRUNCATE revocados).
  Índices `(asiento_id, creado_en, id)`, `(asiento_id, expediente_id)` y
  `(asiento_id, t, id)`; `clave` única. La migración de seed
  `0009_contrato_oficina_ex06` añade `/api/backlog` al módulo `oficina`
  (versión 1.3.0) y actualiza `SEED_ESPERADO`; la 0004 y la 0007 no se tocan.
  Las seis tablas nuevas entran en el TRUNCATE de `conftest.py` (no
  `modulos_contrato`). `alembic check` sin deriva en test y dev;
  downgrade/upgrade de 0008/0009 probado; `terralia_db` intacta.
- **Decisiones de adaptación (documentadas en código y tests)**:
  * **`hecha`/`estado`**: `estado` es canónico y `hecha` se conserva para los
    datos antiguos. Al escribir, si llega `estado` manda él (`hecha := estado
    == 'hecha'`); si solo llega `hecha`, se sincroniza `estado` (`true` →
    `hecha`; `false` quita `hecha` y deja `pendiente`, conservando un estado en
    curso). Al leer, `estado = estado || (hecha ? 'hecha' : 'pendiente')` y
    `hecha` se deriva de ese estado canónico. Las tareas históricas con
    `hecha:true` sin `estado` se leen como hechas sin reescribir la fila.
  * **Backlog y contrato**: `/api/backlog` pertenece a `oficina` (0009) para
    que sus mutaciones se auditen con ese módulo; el gate de borrados no
    cambia porque no hay DELETE. `pedidoPor` es el nombre completo de la
    sesión (email como respaldo), equivalente a la etiqueta del legacy. El
    cuerpo del POST es plano y la respuesta `{ok, total}`; el máximo de 12 es
    regla de servicio.
  * **Calendario y claves**: tabla global sin RLS, solo lectura para
    `terralia_app`; las claves se gestionan por seed/SQL porque el legacy no
    tenía rutas de alta ni revocación. La ruta resuelve la clave con el rol
    propietario y después activa RLS para leer las colecciones del asiento de
    la clave. Sigue resolviendo `plataforma` y no se audita (GET sin sesión).
  * **Apuntes como vista**: en el legacy era una sección CRUD dentro de
    Economía; aquí es vista propia (adaptación documentada). No se implementan
    agregados económicos (EX-13). `importe` es NUMERIC y el servidor rechaza
    booleanos; las listas de tipo/categoría viven en el formulario, no se
    validan en servidor (como el legacy).
  * **Lecciones → Tarea**: se porta como `POST
    /api/oficina/lecciones/{id}/tarea`, una única operación de servidor con
    dos escrituras atómicas; evita duplicar la lógica en el cliente. Si el
    expediente de la lección ya no existe, responde 404 `EXPEDIENTE_NO_EXISTE`
    y no marca nada.
  * **Validación cruzada**: `expedienteId` debe existir en el asiento de la
    sesión en las cuatro colecciones; inexistente y ajeno dan el mismo 404
    `EXPEDIENTE_NO_EXISTE`; un UUID malformado es 422. Cadena vacía se
    normaliza a `null` (select sin valor).
  * **Búsqueda**: se rellenan los huecos con Peritaciones (cliente, elemento),
    Tareas (titulo, estado) y Lecciones (titulo, ambito) en el orden del
    legacy; honorarios queda para EX-13 y Apuntes no participa. La búsqueda de
    tareas usa el `estado` crudo, como el legacy (una tarea antigua sin
    `estado` no aparece al buscar «hecha»).
  * **Playwright**: el arranque E2E trunca las colecciones de negocio del
    asiento (nunca `users`, `asientos` ni el ledger) para que la suite sea
    repetible; sin esa limpieza, las ejecuciones acumuladas rompían el spec de
    EX-05 por locators ambiguos.
  * **Importación**: `legacy_ex06.py` incluye `tareas.json`, `lecciones.json`,
    `peritaciones.json`, `apuntes.json`, el documento del asiento
    `backlog.json` y la entrada del asiento en el `calendario.json` global.
    Preserva el dato crudo de `hecha` (la normalización es de lectura) y
    valida `expedienteId` contra los expedientes ya importados (EX-04 antes).
    La clave global se escribe con el rol propietario antes de activar RLS.
- **API**: routers `/api/oficina/tareas`, `/lecciones` (+ acción `/tarea`),
  `/peritaciones` y `/apuntes`; `/api/backlog` (GET/POST) y
  `/api/calendario.ics` (GET sin sesión). El asiento sale siempre de
  `get_tenant_context`; el parámetro `asiento` de la query se ignora. El gate
  de EX-03 actúa sin duplicación: DELETE sin `X-Confirmar: SI` → 428 auditado;
  con cabecera borra; un id ajeno → 404 y el dato sigue. Ledger: intent/result
  con 200/401/403/404/422/428 y módulo `oficina`, también para `/api/backlog`.
  20 altas simultáneas de tareas sin pérdida.
- **Frontend**: vistas Tareas (tablero de tres columnas con ‹ ›, vista lista
  alternativa, formulario y borrado con confirmación), Lecciones (listado con
  ámbito/detalle/expediente/aplicada, formulario y acción «→ Tarea»),
  Peritaciones y Apuntes. `VistaOficina` admite campos `checkbox` y acciones
  extra por fila. El cliente no recalcula estados ni vencimientos.
  `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex06.spec.ts` (login, alta de tarea y
  movimiento pendiente → en curso → hecha, vista lista, alta de lección y
  acción «→ Tarea», alta de peritación y apunte, borrado con confirmación en
  las cuatro vistas y cero errores de consola). `npm run test:e2e` y
  `make e2e` en verde (3 specs).
- **Importación**: fixture sintético `backend/tests/fixtures/oficina_ex06`
  (2 tareas válidas + 2 inválidas, 2 lecciones + 1, 2 peritaciones + 1, 2
  apuntes + 1, 2 ítems de backlog y la clave del asiento). Dry-run por CLI
  (`test_cli_en_dry_run`) y apply idempotente contra `terralia_test` con
  checksum estable. `data/` y `.env` no se han tocado; la importación real es
  EX-23.
- **Puerta**: `make check` (350 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, downgrade/upgrade de 0008/0009 probado, `make migrate` aplicado
  a `terralia_dev` y Playwright (3 specs) en verde. `terralia_db` sigue
  intacta.
- **Siguiente paquete**: EX-07 · Horas y diario de obra.

## Cierre de EX-07 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/test_ex07.py`,
  `test_ex07_seguridad.py` y `test_import_ex07.py` antes de la migración y de
  los routers. Rojo real: 46 fallos (rutas 404 y tablas inexistentes) y un
  error de colección del script de importación ausente. Después: 53 tests
  nuevos y suite de 350 → **403 tests**.
- **Derivación clean-room**: de `server.js` se re-derivaron el cuerpo plano de
  `/api/horas`, el 400 `EXPEDIENTE_O_TIPO_REQUERIDO`, el 404 sin revelar para
  expediente ajeno o inexistente, la normalización (`tipo` solo `estructural`
  literal, `fase` «general» con recorte 60, `nota` vacía con recorte 500,
  minutos recortados a 1..1440, usuario y `t` del servidor), la visibilidad por
  rol y el borrado por autor/jefe. Del CRUD genérico de `/api/oficina` se
  re-derivaron la forma `{ok, items}` / `{ok, item}` / `{ok}`, la fusión del
  PUT preservando `id`/`creadoEn`, el 404 `ITEM_NO_EXISTE` y el 413
  `ITEM_DEMASIADO_GRANDE`. De `diario-obra.js` se portaron la compresión
  (1280 px, JPEG 0,82, hasta 3, ≤400 KB), el dictado Web Speech y la lista
  agrupada; del parser de voz, los comandos `visita`,
  `incidencia|problema|fallo`, `nota|recordatorio` y `y guardar`. De
  `integridad.test.js`, la lección de las 10+10 escrituras concurrentes
  (`desastre.test.js` sigue en EX-25).
- **Modelo**: migración `0010_oficina_ex07` con `horas`, `diario_obra` y
  `diario_adjuntos` (UUID, FK a `asientos`, `usuario_id` nullable FK a
  `users`, `expediente_id` lógico sin FK, `minutos` SMALLINT con CHECK
  1..1440, timestamps y CHECK de texto no vacío). `horas` no tiene
  `actualizado_en` porque no se edita. RLS de SELECT/INSERT/UPDATE/DELETE por
  asiento en las tres tablas; `terralia_app` sin TRUNCATE. Índices
  `(asiento_id, t, id)`, `(asiento_id, expediente_id)`,
  `(asiento_id, usuario_id)`, `(asiento_id, fecha, id)` y
  `(asiento_id, diario_id, id)`. Sin seed de contrato: la 0009 ya resolvía
  `oficina` para `/api/horas` y `/api/oficina/...`. `alembic check` sin deriva
  en test y dev; downgrade/upgrade de la 0010 probado.
- **Decisiones de adaptación (documentadas en código y tests)**:
  * **Adjuntos en disco**: el legacy guardaba las fotos como dataURL dentro de
    la entrada con el tope de 3 MB como única defensa. Aquí el servidor
    decodifica el dataURL, valida el MIME real por *magic bytes* (JPEG, PNG o
    WebP), guarda el binario con nombre generado (UUID + extensión real) y
    registra la ruta relativa en `diario_adjuntos`. El nombre del cliente
    nunca construye una ruta (test con `../`); la respuesta solo devuelve
    `{id, nombre, kb, url}` y nunca base64. Un MIME falso es 422; más de 3
    fotos es 422 sin recortar; el ítem de más de 3 MB es 413 antes de
    decodificar. Borrar la entrada o reemplazar `fotos` (`null` incluido)
    elimina los ficheros que sobran.
  * **Directorio de adjuntos**: `DIARIO_ADJUNTOS_DIR` se lee en cada llamada
    (los tests lo redirigen con `monkeypatch` a un temporal). El defecto local
    es `backend/data/diario` (ignorado por git); producción necesita un
    volumen persistente montado en el contenedor, documentado en README-OPS y
    `.env.example`. El arranque E2E usa `/tmp/terralia-e2e-adjuntos`.
  * **Horas por rol y borrado**: `socio`, `estudio` y `gestor` ven y borran
    todo el asiento; el resto solo lo suyo por `usuario_id`, con respaldo por
    la etiqueta `usuario` de las filas históricas importadas sin usuario
    nuevo. Un no-autor recibe 404 `HORA_NO_EXISTE` (no se revela lo ajeno).
    `GET /api/horas` devuelve `puedeBorrar` por fila y `totalSemana` (lunes
    00:00 UTC) calculados en servidor; el cliente no recalcula roles ni
    totales.
  * **Normalización de minutos/tipo**: entero recortado a 1..1440; booleanos,
    texto no numérico y decimales son 422. `tipo` solo es `estructural` si
    llega exactamente así (sin *trim* ni mayúsculas), como el `===` del
    legacy; el resto se guarda como `directa`. `fase` vacía cae a `general`.
  * **Diario y usuario de sesión**: `texto` obligatorio no vacío; `tipo` es
    texto libre (sin lista cerrada en servidor); `fecha` opcional con defecto
    «ahora»; `expedienteId` se valida contra el asiento (404 idéntico para
    ajeno e inexistente; UUID malformado 422). El `usuario` del cuerpo se
    ignora siempre: la autoría es la de la sesión. La descarga de adjuntos es
    autenticada con RLS y sanea el `Content-Disposition`.
  * **Voz del navegador**: Web Speech API (es-ES, continuo, interim) sin ruta
    de servidor ni transcripción. El intérprete de comandos es una función
    pura (`frontend/src/lib/dictado.ts`) probada con casos fijos en
    Playwright. Si el navegador no soporta dictado se muestra el aviso del
    legacy.
  * **Importación**: `legacy_ex07.py` incluye `horas.json` y `diarioobra.json`,
    dry-run por defecto, checksum de recuentos e ids y segundo pase sin
    cambios. Las filas históricas conservan `usuario` y dejan `usuario_id`
    nulo (no se mapea el `usuarioId` viejo ni se inventan usuarios);
    `expedienteId` se valida contra los expedientes ya importados (EX-04
    antes). Las fotos se extraen con el mismo servicio; una foto inválida se
    omite y se informa sin perder la entrada.
- **API**: routers `/api/horas` (GET/POST/DELETE) y
  `/api/oficina/diarioobra` (GET/POST/PUT/DELETE) + descarga autenticada
  `/api/oficina/diarioobra/<item>/adjuntos/<adjunto>`. El asiento sale siempre
  de `get_tenant_context`; el parámetro `asiento` de la query se ignora. El
  gate de EX-03 actúa sin duplicación: DELETE sin `X-Confirmar: SI` → 428
  auditado con módulo `oficina`; con cabecera borra; un id ajeno → 404 y el
  dato sigue. Ledger: intent/result con 200/401/403/404/422/428; los GET
  (incluida la descarga) no se auditan. 10 entradas de diario y 10 horas
  simultáneas sin pérdida y `totalMinutos` coherente.
- **Frontend**: vistas Horas (formulario de imputación, semana en curso,
  total, últimas 20 y borrado solo si `puedeBorrar`) y Diario de obra
  (formulario con expediente/tipo/texto/fotos/micrófono, compresión en el
  navegador, lista agrupada por expediente, miniaturas descargadas como blob
  autenticado y borrado con confirmación). El parser de dictado y la
  compresión viven en `frontend/src/lib/`. `npm run lint` y `npm run build`
  en verde.
- **Playwright**: `frontend/e2e/ex07.spec.ts` (horas con totales y borrado con
  confirmación; diario con foto PNG real, miniatura, descarga y borrado;
  intérprete de dictado con casos fijos; cero errores de consola). El arranque
  E2E trunca `horas`, `diario_obra` y `diario_adjuntos`. `npm run test:e2e` y
  `make e2e` en verde (4 specs, 6 tests).
- **Importación**: fixture sintético `backend/tests/fixtures/oficina_ex07`
  (4 horas, 2 válidas; 4 entradas de diario, 2 válidas; 2 fotos válidas y 1
  inválida). Dry-run por CLI y apply idempotente contra `terralia_test` con
  checksum estable. `data/` y `.env` no se han tocado; la importación real es
  EX-23.
- **Puerta**: `make check` (403 tests), `make lint`, `scripts/gate_no_legacy.sh`,
  `npm run build`, `alembic check` sin deriva en test y dev, downgrade/upgrade
  de la 0010 probado, `make migrate` aplicado a `terralia_dev` y Playwright
  (4 specs) en verde. `terralia_db` sigue intacta.
- **Siguiente paquete**: EX-08 · Panel y agregados.

## Cierre de EX-08 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/test_ex08.py` y
  `test_ex08_seguridad.py` antes del servicio y del router. Rojo real:
  `ModuleNotFoundError: app.services.panel` en el primero y 7 fallos por 404 en
  el segundo (los dos verdes eran comprobaciones de «no escribe» que un 404 no
  puede romper). Después: 33 tests nuevos y suite de 403 → **436 tests**.
- **Derivación clean-room**: de `oficina.js` (Panel como vista por defecto y
  `pintarPanel`) se re-derivaron las cinco tarjetas, el gráfico de
  certificaciones por mes, la lista de 6 tareas pendientes ordenada por
  `vence` con las sin fecha al final y la marca de vencida; de `ia-skills.js`,
  `hechosTareas` (abierta = `estado != 'hecha' && hecha !== true`; vencida
  `< hoy`; próximas `hoy <= vence <= hoy+7`; sin fecha), `hechosCertificaciones`
  (solo `emitida`, tramos 0-30/31-60/61-90/>90 y orden por antigüedad),
  `hechosLicencias` (`>60` exacto), `hechosEncargos` (vivos `lead` y
  `propuesta presentada`, ponderado por ítem con `Math.round`, tasa de éxito,
  propuestas frías >30 d) y `hechosExpedientes`/`fichaExpediente`
  (`en obra` sin acta en 30 d por `actas.fecha`), y de `hechosPanel` los topes
  (tareas 15, cobros 10, encargos 5, trámites todos, en obra sin acta). De
  `copiloto.test.js:161` solo se tomó la existencia del Panel como consumidor
  de hechos; la skill LLM, la bandeja y `/api/ia/skill` son EX-17 y no se
  portan. **No se portan**: la tarjeta del balance del plan y el resumen del
  estudio (EX-13/EX-09), `/api/panel-precio` ni `/api/politica-precio` (EX-13)
  y el alias `/api/estado` del proxy TERRAL del sidecar normativo (EX-19).
- **Modelo**: no hay tabla, columna ni migración nueva. El panel compone
  lecturas de las tablas de EX-04…EX-07 y `alembic check` sigue sin deriva en
  test y dev. No se añadió nada a `conftest.py` ni al TRUNCATE de E2E.
- **Decisiones de adaptación (documentadas en código y tests)**:
  * **Ruta**: canónica `GET /api/panel`; `GET /api/estado` es un alias exacto
    del mismo cuerpo, oculto de OpenAPI. En la fuente `/api/estado` no era una
    ruta de panel (solo el alias del proxy TERRAL del sidecar): no se inventa
    un endpoint de health. Las dos responden 401 sin sesión y 403 al usuario de
    plataforma sin asiento.
  * **Ponderado**: se redondea **por ítem** con la semántica de `Math.round`
    (`floor(x + 0,5)`) y se suma después, como `hechosEncargos`. La tarjeta de
    la vista sumaba en crudo y formateaba; se elige una sola cifra para que el
    panel y los hechos de EX-17 coincidan. Fixture sellado: `1000,50 × 33 % =
    330,165 → 330` y `2000 × 50 % = 1000`; total **1330**. Un test aparte fija
    que `10,50 × 50 %` dos veces da **10** y no la suma cruda 10,50.
  * **Fechas**: `hoy` es UTC e inyectable en todas las funciones puras; la ruta
    pasa `datetime.now(UTC)`. El test comprueba que el mismo fixture con
    `hoy` y `hoy + 1` cambia solo lo que debe (una tarea que vence hoy pasa a
    vencida y sale de «próximas 7 días»).
  * **Orden**: empates por `id` ascendente en tareas, cobros y encargos; los
    tops recortan la lista pero los contadores de los indicadores cuentan el
    total real (test con 20 vencidas y 12 cobros: listas 15/10, conteos 20/12).
  * **Indicadores**: `parteDelDia`, `riesgos` y `planSemanal` exponen listas y
    conteos deterministas. No hay texto redactado, propuestas, `origen` ni
    tareas nuevas: un test recorre las claves y prohíbe esos campos. La
    redacción y la bandeja son EX-17.
  * **Asiento vacío**: todas las tarjetas y totales a cero (nunca `null`); las
    listas vacías; `tasaExito` es `null` sin ganados ni perdidos y no hay
    división por cero.
  * **Solo lectura**: no existe POST/PUT/PATCH/DELETE en ninguna de las dos
    rutas (405 en test) ni una acción «aplicar». No se escribe en el ledger:
    los GET del panel no se auditan.
  * **Aislamiento**: el asiento sale siempre de `get_tenant_context`; el
    parámetro `asiento` de la query se ignora (test con el asiento B) y la
    respuesta no contiene `asiento_id`/`asientoId`. RLS se prueba a nivel SQL
    sobre las tablas que lee el panel.
  * **Alcance**: `/api/panel-precio`, `/api/politica-precio` y
    `/api/ia/skill` responden 404 en test para que no se cuelen en este
    paquete.
- **API**: `GET /api/panel` y `GET /api/estado` (alias). `app/services/panel.py`
  contiene las funciones puras (`hechos_tareas`, `hechos_encargos`,
  `certificaciones_por_mes`, `hechos_expedientes`, `hechos_panel`) y
  `cargar_panel` (lecturas con la sesión RLS). `app/schemas/panel.py` fija el
  contrato (importes `float`, conteos `int`, `tasaExito` opcional) y no expone
  el asiento. Los tramos y el `>60` se reutilizan de
  `app/services/hechos_oficina.py`; el DSO no se duplica.
- **Frontend**: `Dashboard.tsx` sustituye la bienvenida por el Panel real
  conservando `Hola, {nombre}` como `h1`. Añade «Panel de la oficina» (h2), las
  cinco tarjetas, el gráfico de barras CSS de certificaciones por mes, la lista
  de tareas, los cobros pendientes con sus tramos, trámites atascados, obra sin
  acta y los tres bloques de indicadores con sus hechos. El cliente solo
  formatea (importes, fechas y alturas de las barras); ningún conteo, suma ni
  agrupación se recalcula en el navegador. Los healthchecks se conservan en una
  sección secundaria «Estado del sistema». La consulta del panel se refresca al
  montar (`staleTime: 0`, `refetchOnMount: "always"`): el defecto global de 30
  segundos dejaba una foto vieja al volver a Inicio y el E2E lo detectó.
  `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex08.spec.ts` siembra por la interfaz un
  expediente en obra, un encargo `lead` con importe y probabilidad, una
  certificación `emitida` del mes actual, una licencia `presentada` de hace 61
  días y una tarea vencida; después comprueba en el Panel las tarjetas, el mes
  del gráfico, la tarea marcada como vencida y los tres indicadores, con cero
  errores de consola. Usa marcadores únicos y aserciones «al menos» porque la
  base E2E acumula datos de otras specs; los importes exactos están en los
  tests unitarios. `npm run test:e2e` y `make e2e` en verde (5 specs, 7 tests).
- **Importación**: **no hay `legacy_ex08.py`** y no es un olvido: el panel no
  tiene colección propia en la fuente; se alimenta de las tablas ya importadas
  por EX-04…EX-07 y no hay JSON que volcar.
- **Puerta**: `make check` (436 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev (sin migración nueva) y Playwright (5 specs) en verde.
  `terralia_db` sigue intacta.
- **Siguiente paquete**: EX-09 · Estudio, Formularios, Vigilancia y Trazas.

## Cierre de EX-09 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/test_ex09.py`,
  `test_formularios.py`, `test_ex09_seguridad.py` y `test_import_ex09.py`
  antes de la migración, los servicios y los routers. Rojo real: 56 fallos y
  1 verde engañoso (una comprobación de «no escribe» que un 404 no rompe) en
  los tres primeros ficheros, y error de colección del script de importación
  inexistente. Después: 65 tests nuevos y suite de 436 → **501 tests**.
- **Derivación clean-room**: de `server.js` se re-derivaron el documento del
  estudio por asiento, el PUT que reemplaza el documento entero (sin DELETE),
  el 403 `SOLO_ESTUDIO_TITULAR`, la lectura de las respuestas identificadas
  (sin el código F2 hardcodeado ni `economia`), los logins por código con
  tokens propios de 24 h, el merge por sección, la vigilancia de las dos
  familias y la vista de trazas. De `oficina.js`, `ESTUDIO_CAMPOS`, el bloque
  no económico del Panel y las columnas de Estudio/Trazas. De `diagnostico.html`
  y `formulario2.html`, la transcripción literal de las ocho secciones como
  dato de contrato (campos, obligatoriedad, opciones, ayudas y checklists).
  De `vigilancia.js`, el refresco de 30 s, el badge de actividad <10 min y el
  progreso /8. De `copiloto.test.js`, el caso del asiento piloto vetado, que
  se amplía a socio/técnico/delineante/operator.
- **Modelo**: migración `0011_estudio_formularios`. `estudio_datos` es una
  fila por asiento (PK `asiento_id`) con RLS SELECT/INSERT/UPDATE y sin
  DELETE/TRUNCATE para `terralia_app`. `diagnostico_codigos` y
  `formulario2_codigos` son globales, sin RLS y con solo SELECT para la app.
  `diagnostico_respuestas` (JSONB, `archivada`/`ronda`, ronda vigente única
  por código) y `formulario2_respuestas` (JSONB, una por código) tienen
  SELECT/INSERT/UPDATE sin DELETE ni TRUNCATE. `formulario_accesos` es
  append-only (solo SELECT/INSERT): `formulario` separa diagnóstico de F2 y
  `origen` separa `api` de `importado`. No se crea tabla de trazas y no hace
  falta seed de contrato. `alembic check` sin deriva en test y dev;
  downgrade/upgrade de la 0011 probado; `make migrate` aplicado a
  `terralia_dev`; `terralia_db` intacta.
- **Decisiones de adaptación (documentadas en código y tests)**:
  * **Roles**: los datos del estudio son solo `estudio`/`gestor`, como manda el
    plan. Se implementa y se documenta la divergencia con el `esInterno`
    legacy (que incluía socio y técnico); socio, técnico, delineante y
    operator reciben 403 `SOLO_ESTUDIO_TITULAR` en Estudio, DatosEstudio,
    Vigilancia y Trazas. El usuario de plataforma sin asiento recibe 403 y sin
    sesión 401. La query `asiento` se ignora y las respuestas no llevan
    `asiento_id`.
  * **Estudio**: ocho campos de `ESTUDIO_CAMPOS`; `nombre` obligatorio y
    validado en servidor; PUT reemplaza el documento entero (los campos que
    faltan quedan vacíos, como el fichero del legacy); GET devuelve los ocho
    campos vacíos si no hay documento; no hay DELETE (405). GET no se audita.
  * **`/api/estudio-datos`**: todas las respuestas identificadas. `archivo`
    son las rondas archivadas (más reciente primero), `actual` es la ronda
    vigente del código que tiene archivo (o la vigente más reciente) y
    `formulario2` la respuesta más reciente. Sin `economia`. El HTML
    almacenado viaja como dato JSON; el cliente nunca lo interpreta.
  * **Autorización por código y tokens propios**: login con código
    (trim + mayúsculas), 401 `CODIGO_DIAG_INVALIDO`/`CODIGO_F2_INVALIDO`,
    rate limit 5/min, token de 24 h con `type` `diag`/`f2` y sujeto = código.
    Cabeceras `X-Diag-Session`/`X-F2-Session`. El código de las rutas de datos
    sale siempre del token; cuerpo y query se ignoran. Un token de plataforma
    no vale en el formulario y uno de formulario no vale en `/api/panel`.
    El código nunca se escribe en el ledger; sí en `formulario_accesos`, que
    es su vista de administración.
  * **Secciones**: merge que reemplaza solo la sección enviada; 8 secciones
    por formulario; 400 `DIAG_INVALIDO`/`F2_INVALIDO` sin sección, con
    `datos` no objeto, sección desconocida, claves peligrosas (`__proto__`,
    `constructor`, prefijos `_`) o tipos anidados; 413
    `ITEM_DEMASIADO_GRANDE` por sección >3 MB. `_meta` con `codigo`,
    `empresa`, `actualizadoEn` UTC y `completadas`. «Sección completada» = al
    menos un valor no vacío (criterio de F2); se documenta la diferencia con
    el conteo por claves del legacy en diagnóstico. El progreso y las
    cifras se calculan en servidor; el cliente solo pinta.
  * **Vigilancia**: dos bloques; el de diagnóstico incluye `detalle`,
    `camposPorSeccion`, `datosCompletos` y los últimos 50 accesos invertidos;
    el de F2 incluye `retribucionObjetivo`, `pendienteCobro` y `valorHora`.
    Refresco cada 30 s y badge «ACTIVA ahora» si la última actividad es de
    hace menos de 10 minutos. `_meta.actualizadoEn` se conserva como cadena
    ISO con `Z`.
  * **Administración del formulario**: `GET /api/diagnostico/admin` solo con un
    código de rol de administración (403 `NO_ADMIN`); `/api/formulario2/admin` responde 404 porque la ruta no
    existe en la fuente y la vigilancia de oficina cubre el caso.
  * **Trazas**: se leen de `auditoria_eventos`, sin tabla paralela. Solo
    eventos `result` del asiento de la sesión, últimas 200 en orden inverso.
    Columnas adaptadas: `accion` = método, `coleccion` = módulo, `ruta`,
    `estado` y `actor`; el ledger no guarda el id del registro ni payloads
    crudos. Los eventos de los formularios se auditan globalmente con asiento
    nulo (el código no es un asiento) y por eso no aparecen en las trazas del
    asiento; el E2E comprueba la mutación del estudio.
  * **Panel**: se añade solo el bloque no económico del resumen del estudio
    (rondas archivadas y estado del Formulario 2) para estudio/gestor, con
    enlace a DatosEstudio. No se tocan las cifras del panel ni `/api/panel`.
  * **Importación**: `legacy_ex09.py` importa `estudio.json` por asiento,
    códigos de diagnóstico/F2, respuestas (ronda vigente/archivadas) y los
    JSONL de accesos con `origen='importado'` y su marca de tiempo, para no
    mezclarlos con los nuevos (`origen='api'`). No importa
    `oficina/trazas.jsonl`: el ledger lo sustituye. Dry-run por defecto,
    checksum estable de recuentos e identificadores y segundo pase sin
    cambios.
- **API**: `GET/PUT /api/oficina/estudio`, `GET /api/estudio-datos`,
  `GET /api/oficina/trazas`, `POST /api/{diagnostico,formulario2}/login`,
  `GET/PUT /api/{diagnostico,formulario2}/datos`,
  `GET /api/diagnostico/admin`,
  `GET /api/{diagnostico,formulario2}/vigilancia`. Routers `estudio`,
  `formularios` y `trazas` registrados en `main.py`; servicios
  `estudio.py`, `formularios.py` y `trazas.py`; esquemas homónimos.
- **Frontend**: vistas Estudio (formulario de los ocho campos), DatosEstudio
  (solo lectura: archivo + vigente + F2, sin los cálculos económicos de
  `datos-estudio.js`), Vigilancia (dos bloques, refresco 30 s, progreso /8,
  accesos) y Trazas (tabla). Enlaces en Layout. Formularios públicos en
  `/diagnostico` y `/formulario2`, fuera de `ProtectedRoute` y
  `PublicOnlyRoute`, con login por código, wizard de 8 secciones, progreso,
  guardado por sección, retomar y pantalla final; token en localStorage
  propio y cliente `fetch` propio (nunca `@/api/client`). Los 403 muestran un
  mensaje claro. El bloque no económico del estudio se añade al Panel.
  `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex09.spec.ts` (login de plataforma, guardar y
  releer el estudio, login con el código de diagnóstico sembrado, rellenar una
  sección, comprobar empresa y progreso en Vigilancia, comprobar la mutación
  en Trazas y cero errores de consola; marcadores únicos y aserciones «al
  menos» porque la base E2E acumula datos). `seed_e2e.py` siembra los códigos
  DIAG/F2 sin imprimirlos en logs y `start-backend.sh` trunca respuestas,
  accesos y estudio, no los códigos. `npm run test:e2e` y `make e2e` en verde
  (6 specs, 8 tests).
- **Importación**: fixture sintético `backend/tests/fixtures/oficina_ex09`
  (estudio, códigos, dos respuestas vigentes y una archivada, F2, tres
  accesos y un `trazas.jsonl` que debe ignorarse). Probado por función, por
  CLI en dry-run y con segundo pase idempotente. `data/` y `.env` no se han
  tocado; la importación real es EX-23.
- **Puerta**: `make check` (501 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, downgrade/upgrade de la 0011 probado y `make migrate` aplicado
  a `terralia_dev`. `terralia_db` sigue intacta.
- **Siguiente paquete**: EX-10 · Proyectos, planos y mesa.

## Cierre de EX-10 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/test_ex10.py`,
  `test_mesa.py`, `test_mesa_proactiva.py`, `test_ex10_seguridad.py` y
  `test_import_ex10.py` antes de la migración, los servicios y los routers.
  Rojo real: `ModuleNotFoundError` de `app.services.geometria`, ausencia del
  script de importación y 67 fallos de API (rutas 404/tablas inexistentes) en
  el primer pase. Después: 113 tests nuevos y suite de 501 → **614 tests**.
- **Derivación clean-room**: de `server.js` se re-derivaron el listado
  ordenado por `actualizadoEn` con `numItems`, el alta con «Proyecto sin
  nombre» recortado a 120, la fusión del PUT (conversación −60, coordinaciones
  −30), el 404 `PROYECTO_NO_EXISTE`, el gate del DELETE, la subida con
  `X-Tipo`, las firmas reales (PNG, JPEG, WebP RIFF+WEBP, `%PDF`), el 415
  `TIPO_NO_ADMITIDO`/`CONTENIDO_NO_COINCIDE`, el 413 de 25 MB y el nombre
  generado por el servidor. De `geom.js` se portaron las 19 pruebas (dist,
  polilínea, shoelace absoluto, centroide, punto en polígono, cercanía a
  segmento, m/cm/mm/ft y `valorItem`, incluido el `conv` de una sola división
  para áreas imperiales). De `medicion.js`, los tipos y la forma del ítem; de
  `mesa-proactiva.js`, los cuatro detectores, su prioridad y la envolvente
  convexa; de `mesa-proactiva.test.js`, los siete casos con valores exactos.
  De `cad.test.js` solo se tomó el aislamiento del plano y el 404 del servido
  estático: el DXF y `/api/cad` son EX-11.
- **Modelo**: migración `0012_mesa_ex10` con `planos` (RLS SELECT/INSERT, sin
  UPDATE/DELETE/TRUNCATE para `terralia_app`), `proyectos` (RLS completa,
  FK opcional a `planos` con `SET NULL`) y `mediciones` (RLS completa, FK a
  proyecto `ON DELETE CASCADE`, `puntos` JSONB justificado por la geometría
  variable, escalares normalizados: precio, desperdicio, confianza,
  cantidad/unidad IFC, orden y página). Sin tabla de snapshots ni de trazas y
  sin seed de contrato: `/api/proyectos` y `/api/planos` ya resolvían
  `mesa_obra` en la 0004. `alembic check` sin deriva en test y dev;
  downgrade/upgrade de la 0012 probado; `make migrate` aplicado a
  `terralia_dev`; `terralia_db` intacta.
- **Decisiones de adaptación (documentadas en código y tests)**:
  * **404 en vez de 403**: un proyecto de otro asiento y uno inexistente
    responden el mismo 404 `PROYECTO_NO_EXISTE`; no se porta el
    `PROYECTO_DE_OTRO_ASENTO` del legacy ni `ASENTO_REQUERIDO` (el asiento es
    de la sesión). `?asiento=` se ignora y las respuestas no exponen el
    asiento.
  * **Sin snapshots**: el snapshot pre-borrado del legacy no se porta. El
    DELETE pasa por el gate de EX-03 sin duplicarlo (428 auditado) y el ledger
    intent/result basta; snapshots/backup son EX-25. Borrar un proyecto
    arrastra sus mediciones pero no el plano ni su fichero (el legacy también
    lo dejaba).
  * **Valores en servidor**: longitud/área/recuento y la conversión de
    unidades se calculan con `app/services/geometria.py`; el cliente solo
    formatea. Sin escala se devuelve `px`/`px²`; con `ft` se aplica la misma
    conversión que la fuente. `precio` y `desperdicio` se guardan (default 0)
    pero no se editan, suman ni presupuestan: economía es EX-13.
  * **Mediciones atómicas**: el PUT reemplaza el conjunto por id (actualiza,
    inserta y elimina las ausentes) y valida todo antes de escribir; un ítem
    inválido deja el proyecto intacto. 422 `MEDICION_INVALIDA` para tipo o
    puntos inválidos, coordenadas no finitas, longitud <2, área <3, recuento
    vacío e IFC con puntos/sin cantidad/unidad.
  * **Planos en disco**: `PLANOS_DIR` (nuevo env, defecto `backend/data/planos`,
    ignorado por git; `/tmp` en tests y E2E). El binario se escribe con nombre
    `uuid4 + extensión` y el registro guarda tipo real, `original` (recortado
    a 160 desde `X-Nombre`) y `sha256`. La descarga es autenticada, con RLS,
    `Content-Type` del registro, `Content-Disposition: inline` saneado y
    `Cache-Control: no-store`; el servido estático `/planos/...` responde 404.
  * **Vínculo de plano**: el alta de proyecto recibe `{archivo}` y resuelve el
    registro bajo RLS; deriva `tipo` (y el `original` canónico) del registro,
    no del cliente. Un archivo ajeno o inexistente → 404 `PLANO_NO_EXISTE`; un
    `.dxf` → 415 `TIPO_NO_ADMITIDO` (DXF es EX-11).
  * **Sugerencias**: `POST /api/proyectos/sugerencias` alimenta el banner con
    debounce de 800 ms; el cálculo es puro y devuelve `accion` con `calibrar`,
    `etiqueta` o `completar` (envolvente ya calculada). El cliente no duplica
    detectores. Prioridad aviso > escala > habitación > paralelo.
  * **Rutas de consulta**: `calibrar` y `sugerencias` usan POST pero no mutan;
    el middleware las excluye con una allowlist explícita
    (`RUTAS_CONSULTA_POST`) y un test fija que no escriben en el ledger. Las
    mutaciones (alta, PUT, DELETE 428 incluido y subida) dejan intent/result
    con módulo `mesa_obra`, sin cuerpos ni binarios.
  * **Importación**: `legacy_ex10.py` lee `proyectos/*.json` y
    `planos/*` del asiento, conserva ids UUID o deriva `uuid5` estable, copia
    solo los planos referenciados con nombre nuevo y magic bytes, remapea
    `plano` y deja el proyecto sin plano si el fichero falta o es inválido.
    Ignora otros asientos y huérfanos; no toca `data/audit` ni snapshots.
    Fixture sintético `backend/tests/fixtures/mesa_ex10`; dry-run por defecto,
    checksum estable y segundo pase idempotente.
- **API**: `GET/POST /api/proyectos`, `GET/PUT/DELETE
  /api/proyectos/{id}`, `POST /api/proyectos/calibrar`,
  `POST /api/proyectos/sugerencias`, `POST /api/planos` y
  `GET /api/planos/{archivo}`. Routers `proyectos.py` y `planos.py`;
  servicios `geometria.py`, `mesa_proactiva.py` y `mesa.py`; esquemas
  `mesa.py`. Cualquier rol del asiento (gestor, estudio, socio, técnico,
  delineante, operator) puede usar la mesa; sin sesión 401 y usuario de
  plataforma sin asiento 403.
- **Frontend**: vista `/mesa` con react-konva y pdfjs-dist (worker empaquetado
  por Vite, sin CDN). Panel de proyectos con alta, selector/arrastre de plano,
  apertura, guardado y borrado con `window.confirm` (la cabecera
  `X-Confirmar` solo se envía tras la confirmación). Lienzo con herramientas
  seleccionar/longitud/área/rectángulo/recuento/calibrar/mover, doble clic y
  Enter para cerrar, clic derecho quita el último punto, Escape cancela,
  espacio/botón central panea, rueda hace zoom al cursor y deshacer/rehacer
  local de 60 estados (Ctrl+Z / Ctrl+Shift+Z, solo mediciones). El plano se
  descarga como blob autenticado y se revoca el object URL; PDF multipágina
  con navegación. Tabla solo con tipo, etiqueta, valor y unidad del servidor.
  Banner de sugerencias con Aplicar/Ignorar. `npm run lint` y `npm run build`
  en verde.
- **Playwright**: `frontend/e2e/ex10.spec.ts` (login, alta con nombre único y
  PNG real, cota, modal de calibración con 2 m, badge de escala, rectángulo
  con valor en m², guardado, recarga y reapertura comprobando escala y
  mediciones persistidas; cero errores de consola). `start-backend.sh` usa
  `/tmp/terralia-e2e-planos` y trunca `proyectos`, `mediciones` y `planos`.
  `npm run test:e2e` y `make e2e` en verde (7 specs).
- **Puerta**: `make check` (614 tests), `make lint`, `scripts/gate_no_legacy.sh`,
  `npm run build`, `alembic check` sin deriva en test y dev, downgrade/upgrade
  de la 0012 probado, `make migrate` aplicado a `terralia_dev` y Playwright
  (7 specs) en verde. `terralia_db` sigue intacta.
- **Siguiente paquete**: EX-11 · CAD: DXF + FreeCAD.

## Cierre de EX-11 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/test_cad_dxf.py`,
  `test_cad_seguridad.py`, `test_freecad.py` y `test_import_ex11.py` antes del
  modelo y de los servicios. Rojo real: 58 fallos y 1 error de colección
  (rutas 404, tablas inexistentes, módulo del parser ausente y script de
  importación ausente). Después: 67 tests nuevos y suite de 614 → **681
  tests**. `test_import_ex11.py` se ejecutó en rojo por la ausencia del
  script.
- **Derivación clean-room**: de `cad.test.js` se re-derivaron los 5 bloques
  (401, `NO_ES_DXF`, `DWG_NO_SOPORTADO`, R2018 en mm con Salón 12,00 m² y
  Cocina 7,50 m², MUROS 23,14 m, PUERTA_82 3 ud, cota 1, aislamiento entre
  asientos, 404 del servido estático, R12 sin unidades, corrección a `m` y
  Local 20 m², unidades forzadas al subir). De `dxf_a_json.py`, el contrato de
  salida (`geom: [{c,p,z}]`, textos, recintos, longitudes abiertas, bloques,
  `$INSUNITS`, `extents`, `resumen`, `avisos`, `motor`), los límites
  `MAX_SEGMENTOS=400_000` y `MAX_PROFUNDIDAD_BLOQUE=4`, el aplanado de curvas,
  la explosión de INSERT con herencia de capa «0» y la exclusión de bloques
  `*`/`_`. De `cad.js`, la firma DXF/DWG, `UNIDADES`, `ARCHIVO_OK` y el nombre
  generado. De `test_freecad.js`, las validaciones (escala, partidas,
  parámetros), el informe exacto (2 segmentos, 7,5 ml, 1 losa, 12,5 m², 2
  marcadores, 1 sin geometría) y las descargas aisladas. De `freecad-puente.js`
  y `freecad_generar.py`, la cola de un trabajo, el subproceso `freecadcmd`,
  el timeout de 90 s, las variables de entorno y el mapeo longitud → muros,
  área → losa y recuento → marcador. De `cad.js` (interfaz), la transformación
  determinista `LADO=4000`, `PAD=40`, `K=(LADO-2*PAD)/max(w,h)`, `aMundo` y
  `metrosPorPx`. De `freecad-mesa.js`, los parámetros, las descargas con blob y
  «Volúmenes → Mediciones»; **no** se porta «Ver en 3D», BCF ni visor 3D
  (EX-12).
- **Modelo**: migración `0013_cad_ex11` con `cad_dxf` (PK/FK `plano_id`, JSONB
  de unidades/geometría/resumen/avisos, `unidades_indicadas`; RLS
  SELECT/INSERT/UPDATE sin DELETE/TRUNCATE), `freecad_modelos` (RLS
  SELECT/INSERT) y `mediciones.ref` con índice único parcial
  `(asiento_id, proyecto_id, ref) WHERE ref IS NOT NULL`. La seed
  `0014_contrato_cad_ex11` añade `/api/freecad` al módulo `cad` (1.1.0). No se
  editaron 0004/0007/0009/0011/0012. `alembic check` sin deriva en test y dev;
  downgrade/upgrade de 0013/0014 probado; `make migrate` aplicado a
  `terralia_dev`; `terralia_db` intacta.
- **Decisiones de adaptación (documentadas en código y tests)**:
  * **DXF en `planos`/`cad_dxf`**: el binario se guarda con nombre UUID en
    `PLANOS_DIR` y el registro guarda tipo `application/dxf`, bytes y sha256.
    La geometría se guarda como documento JSONB (capas, trazos, textos,
    recintos, bloques) porque es variable; los escalares van en columnas. El
    GET sirve el documento guardado y **no reparsea** (test con el parser
    saboteado). Corregir unidades reparsea el binario inmutable, actualiza
    `cad_dxf` y deja el sha256 intacto; es idempotente.
  * **Unidades y escala automática**: `X-Unidades` fuerza mm/cm/m/in/ft al
    subir (una unidad desconocida se ignora y manda `$INSUNITS`). Sin
    `$INSUNITS` se devuelve `metrosPorUnidad=null`, origen `desconocida` y un
    aviso; la corrección posterior fija `m` y el recinto Local a 20 m². En la
    mesa, si el proyecto no tiene escala y el DXF declara unidades, se fija
    `metrosPorPx = metrosPorUnidad/K` y se guarda.
  * **Vínculo al proyecto**: un DXF registrado se vincula y el servidor deriva
    `tipo='application/dxf'` y el `original` canónico del registro; uno ajeno o
    inexistente responde 404 `PLANO_NO_EXISTE`. Subir un DXF por `/api/planos`
    sigue siendo 415 `TIPO_NO_ADMITIDO`.
  * **Importación idempotente con `ref`**: recintos → áreas con sus puntos
    transformados; trazos abiertos → partida `ifc` con la longitud que calcula
    el servidor (unidad `m`), porque no hay una sola polilínea que dibujar;
    bloques → recuentos con sus puntos de inserción. Las refs
    `archivo#r…`, `archivo#lin:capa` y `archivo#blk:capa:nombre` evitan
    duplicados; el servidor rechaza refs duplicadas en el mismo proyecto con
    422 y el índice parcial es la última defensa.
  * **Worker FreeCAD y 501**: `freecadcmd` se ejecuta en proceso aparte, con un
    lock de un trabajo a la vez, timeout de 90 s, límite de memoria dentro del
    guion y rutas por entorno (`OBRA_FC_ENTRADA`, `OBRA_FC_SALIDA`,
    `OBRA_FC_PARAM`). Los artefactos quedan en `FREECAD_DIR/{id}/` y el
    registro en `freecad_modelos`. Sin binario → 501 `FREECAD_NO_DISPONIBLE`
    (el B0 legacy usaba 503; se documenta la diferencia). Un fallo real o un
    timeout → 422 `FREECAD_FALLO`. El máximo son 500 ítems (se recortan como en
    la fuente).
  * **Descargas autenticadas**: solo `modelo.ifc`, `modelo.FCStd` e
    `informe.json`, con RLS del asiento, 404 sin revelar para ajeno o
    inexistente, `Content-Disposition: attachment` saneado y
    `Cache-Control: no-store`; los binarios no van al ledger.
  * **FreeCAD real bloqueado**: este host no tiene `freecadcmd` ni
    `ifcopenshell`. El worker y la API se prueban con un binario falso que
    escribe el informe con los campos del contrato y artefactos de prueba; **no
    se simula un éxito de FreeCAD real** y la validación IFC/FCStd real queda
    pendiente en un host con FreeCAD.
  * **BCF/IFC fuera de alcance**: no se implementan «Ver en 3D», `/api/ifc/*`,
    `/api/bcf/*`, visor 3D ni IFC viewer. DWG sin conversor: 415
    `DWG_NO_SOPORTADO`; `CAD_DWG2DXF` queda como límite documentado.
- **API**: `POST /api/cad/dxf`, `GET /api/cad/dxf/{archivo}`,
  `POST /api/cad/dxf/{archivo}/unidades`, `GET /api/cad/estado`,
  `POST /api/freecad/modelo`, `GET /api/freecad/estado` y
  `GET /api/freecad/descarga/{id}/{fichero}`. Routers `cad.py` y
  `freecad.py`; servicios `cad_dxf.py` (parser puro + persistencia) y
  `freecad.py` (+ `freecad_generar.py` ejecutado por `freecadcmd`). El asiento
  sale siempre de `get_tenant_context`; la query `asiento` se ignora. Ledger:
  GET no auditados; POST de DXF/unidades/modelo con intent/result y módulo
  `cad` (0014), sin cuerpos ni geometrías.
- **Frontend**: `/mesa` acepta DXF en el alta, renderiza la geometría a un
  canvas offscreen con la transformación determinista y lo pasa al `Lienzo`
  existente (herramientas, deshacer/rehacer y guardado intactos). Panel CAD con
  resumen, selector de unidades, visibilidad de capas, avisos e importación por
  capa; panel FreeCAD con parámetros, informe, descargas blob con revocación de
  object URL y «Volúmenes → Mediciones» con refs `fc:<id>:…`. Los 403/errores
  se muestran con mensaje claro. `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex11.spec.ts` (alta con `vivienda.dxf`, unidades
  mm y escala automática, capas visibles/ocultas, importación de Salón 12,00,
  Cocina 7,50, MUROS ~23,14 y PUERTA_82 3, guardado, recarga y reapertura con
  escala y mediciones persistidas; `sin_unidades.dxf`, corrección a `m`, Local
  20 m²; estado FreeCAD «no instalado» y 501 por API; cero errores de consola).
  `start-backend.sh` usa `/tmp/terralia-e2e-freecad`, apunta `FREECAD_CMD` a un
  binario inexistente y trunca `cad_dxf`/`freecad_modelos`. Suite completa en
  verde: **8 specs, 10 tests**.
- **Importación**: `legacy_ex11.py` lee los DXF referenciados por proyectos del
  asiento y sus `.meta.json`, registra el binario con UUID estable por sha256,
  parsea a `cad_dxf` con las unidades forzadas o `$INSUNITS`, vincula el
  proyecto por id legacy/`uuid5` y no importa huérfanos ni DXF de otros
  asientos. Dry-run por defecto, checksum estable y segundo pase idempotente.
  Fixture sintético `backend/tests/fixtures/cad_ex11`; probado por función, por
  CLI en dry-run y con apply idempotente. `data/` y `.env` no se tocaron; la
  importación real es EX-23.
- **Puerta**: `make check` (681 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, downgrade/upgrade de 0013/0014 probado, `make migrate` aplicado a
  `terralia_dev` y Playwright (8 specs, 10 tests) en verde. `terralia_db` sigue
  intacta.
- **Siguiente paquete**: EX-12 · IFC y BCF.

## Cierre de EX-12 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/test_ifc.py`,
  `test_ifc_seguridad.py`, `test_bcf.py` y `test_bcf_seguridad.py` antes de la
  migración, los servicios y los routers. Rojo real: 48 fallos y 33 errores
  (rutas 404, `bcf_modelos` inexistente, `Settings` sin BCF y parser ausente).
  Después: 83 tests nuevos y suite de 681 → **764 tests**. El fixture
  `puente.ifc` se copió como dato sancionado a
  `backend/tests/fixtures/ifc_ex12/` y a `frontend/e2e/fixtures/`.
- **Derivación clean-room**: de `test_ifc_puente.js` y `ifc-spf.js` se
  re-derivaron los 5 elementos (IfcSpace + 3 IfcWall + IfcSlab; puerta
  excluida), 4 con cantidad, Salón 24,5 m² con `;` en el nombre, Muro fachada
  6,2 m por `NetLength` (`IfcWallStandardCase` se lista como `IfcWall`), Muro
  interior 9,75 m², muro sin cantidades `null`, Losa 20 m², GUID con `$`,
  preferencia `Net*` → no `Gross*` → primera, regla muro→longitud/área y
  espacio/losa→área/longitud, aviso si no hay `.LENGTHUNIT. .METRE.` y
  `IFC_NO_LEGIBLE` sin cabecera o sin DATA. Del endpoint, el cuerpo crudo,
  el límite de 8 MB (`IFC_DEMASIADO_GRANDE`), el 422 y el 401/403. Del proxy
  BCF se re-derivaron el reenvío de estado/modelos/QTO/psets/geometría/diff/
  clash/topics/comentarios/viewpoints, `X-API-Key`, el proyecto anidado y del
  asiento, la propiedad de modelos, el timeout de 180 s y `Cache-Control:
  no-store`. De `bcf.js` y `visor-bcf.html`, el contrato del cliente, la
  prioridad QTO m³→m²→m, la geometría triangular, los filtros por
  `ifc_class`, la sección, la selección y la incidencia con viewpoint; de
  `freecad-mesa.js`, «Ver en 3D» (descarga autenticada, multipart y apertura
  del visor). **No se portan** conciliación plano↔modelo, carbono, precios ni
  presupuestos.
- **Decisiones de adaptación (documentadas en código, tests y README-OPS)**:
  * **IFC sin ifcopenshell**: el wheel `0.9.0.post1` instala, pero mutila los
    acentos (`Salón` → `Saln`, `división (baño)` → `divisin (bao)`) y no
    conserva el contrato; el parser SPF se porta a Python puro y no se añade
    la dependencia a `requirements.txt`.
  * **BCF opcional y externo**: `BCF_CORE_URL` + `BCF_CORE_KEY`; sin ellas
    todo `/api/bcf/*` responde 503 `BCF_NO_CONFIGURADO` (la comprobación va
    después del 401/403 y antes de mirar proyectos/modelos). El sidecar no va
    en Docker y no se leen sus ficheros locales. Si no responde o supera
    180 s → 503 `BCF_NO_DISPONIBLE`.
  * **Propiedad**: `bcf_modelos` (0015) registra `model_id` del sidecar,
    asiento, nombre, esquema, `element_count` y fecha; RLS SELECT/INSERT y
    `terralia_app` sin UPDATE/DELETE/TRUNCATE. No se duplica `proyectos`: se
    resuelve bajo RLS. Proyecto ajeno/inexistente → 404 `PROYECTO_NO_EXISTE`;
    modelo ajeno/inexistente → 404 `MODELO_NO_ENCONTRADO`, sin llamar al
    sidecar. La query `asiento` se ignora y se elimina antes de reenviar.
  * **Ledger**: `/api/ifc/informe` se clasifica como POST de consulta
    (`RUTAS_CONSULTA_POST`), sin ledger y sin seed 0016; las mutaciones BCF
    (subida, clash, topics, comentarios, viewpoints) dejan intent/result con
    el estado real y módulo `bcf` (0004). No se guardan cuerpos, geometrías ni
    claves.
  * **QTO → Mediciones**: la normalización se hace en servidor en
    `GET /api/bcf/ifc/models/{id}/mediciones` (prioridad de unidades, escala
    `unit_scale`, redondeo a 3 decimales, `origen:'ifc'`, `precio:0`, `ref`
    estable `ifc:<model>:<guid>`, sin duplicados). El navegador solo recibe
    ítems ya calculados. Se documenta como adaptación al contrato del proxy.
  * **Visor**: ruta React protegida `/visor-bcf?modelo=...&obra=...` con
    `three` y `@types/three` en `package.json` (Vite, sin CDN). Pide solo
    triángulos, filtra por clase, aplica sección, selecciona por rayo y crea
    topics con viewpoint. Sin sidecar muestra el 503 y no dibuja nada.
  * **Comprobación bajo demanda**: el panel BCF no consulta el sidecar al
    montar `/mesa` (evita un 503 de red en cada visita y no rompe los specs
    de EX-10/EX-11); la primera pulsación de «Ver en 3D» o «Comprobar» lanza
    la consulta y muestra el estado real. El E2E de EX-12 la dispara así.
  * **Ajuste de un test de EX-10**: `test_rutas_fuera_de_alcance_son_404`
    comprobaba que `/api/ifc/informe` y `/api/bcf/*` no existían. Ahora
    existen por EX-12; el test pasa a fijar 404 en rutas no declaradas
    (`/api/ifc/modelos`, `/api/ifc/otra-cosa`) y en la automedición, que sigue
    fuera de alcance.
  * **«Ver en 3D»**: desde el panel FreeCAD descarga `modelo.ifc` con la
    sesión, lo sube por multipart y abre el visor; si no hay sidecar muestra
    el mensaje de 503 y no simula el 3D.
  * **Validación real bloqueada**: no hay `obra-bcf-core` en este host. El
    proxy se prueba contra un **sidecar HTTP falso** y el E2E solo cubre el
    503 y la ausencia de geometría simulada. No se marca como probado el flujo
    real con sidecar.
- **Modelo**: migración `0015_bcf_ex12` con `bcf_modelos` (PK `model_id` TEXT,
  FK a `asientos`, RLS SELECT/INSERT, índice `(asiento_id, creado_en)`).
  `alembic check` sin deriva en test y dev; downgrade/upgrade de la 0015
  probado; `make migrate` aplicado a `terralia_dev`; `terralia_db` intacta.
  `conftest.py` y `start-backend.sh` truncan `bcf_modelos`.
- **API**: `POST /api/ifc/informe`; `/api/bcf/estado`, `/api/bcf/ifc/models`
  (GET/POST), `/qto`, `/psets`, `/geometry`, `/qto/diff`, `/mediciones`,
  `/clash`, `/api/bcf/3.0/projects` (POST) y las rutas anidadas de
  topics/comentarios/viewpoints. Routers `ifc.py` y `bcf.py`; servicios
  `ifc_spf.py` y `bcf.py`; esquemas `ifc.py` y `bcf.py`. Cualquier rol del
  asiento puede inspeccionar IFC y usar BCF; sin sesión 401 y usuario de
  plataforma 403.
- **Frontend**: panel «IFC de solo lectura» (subida, resumen, aviso y tabla
  con clase, nombre, GUID, cantidad, unidad y medida) y panel «Coordinación
  BIM / BCF» (estado, subida multipart, modelos propios, QTO → Mediciones,
  topics/comentarios y «Ver en 3D»). El panel FreeCAD añade «Ver en 3D».
  `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex12.spec.ts` (login, `/mesa`, subida de
  `puente.ifc` con 5 elementos/4 con cantidad, Salón 24,5 m², Muro fachada
  6,2 m, Muro interior 9,75 m², Losa 20 m² y sin puerta; BCF sin sidecar con
  estado «no configurado», mensaje 503 y visor sin geometría simulada; cero
  errores de consola salvo el 503 esperado de red). `start-backend.sh` hace
  `unset BCF_CORE_URL/BCF_CORE_KEY` para que el E2E pruebe siempre el 503.
  Suite completa en verde: **9 specs**.
- **Puerta**: `make check` (764 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, downgrade/upgrade de la 0015 probado, `make migrate` aplicado a
  `terralia_dev` y Playwright (9 specs) en verde. `terralia_db` sigue intacta.
- **Siguiente paquete**: EX-13 · Economía y honorarios.

## Cierre de EX-13 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/economia_dorada.py`
  (dato de contrato), `backend/tests/test_economia.py` (motor puro y
  endpoints), `backend/tests/test_economia_seguridad.py` (sesión, roles, RLS,
  ledger y límites) y `frontend/e2e/ex13.spec.ts` antes de la migración, los
  servicios y los routers. Rojo real: `ModuleNotFoundError` del servicio y 12
  fallos de seguridad (rutas 404 y tablas inexistentes). Después: 28 tests
  nuevos y suite de 764 → **792 tests**.
- **Derivación clean-room**: de `tests/economia-dorada.test.js` y
  `economia-calculo.js` se re-derivaron el equipo dorado (coste 37,50 €/h,
  suelo 50 €, mínimo 57,69 €), la SS de empresa solo a no socios, el tercio de
  los socios fuera del directo, `ssPct=0` como valor y el aviso sin equipo. De
  `oficina-economia.js`, las ventas ponderadas, las cuentas A/B/C/D/E con
  porcentajes a 1 decimal, la tesorería a 12 meses con beneficio/acumulado/
  mínimo/meses en rojo, `H = CD/(1−CE−BB)`, los avisos de BB &lt; 10 % y sin
  horas, el cronograma encadenado desde el 1 de enero y los KPI derivados. De
  `server.js:449-540`, la semilla exacta (6 personas, 3 líneas de ventas, 30
  cuentas, 12 + 4 partidas de tesorería, 7 fases y propuesta) y el 400
  `ECONOMIA_INVALIDA`; de `server.js:2782-2815`, el 400
  `PORCENTAJES_INVALIDOS`, `sueloNegociacion = H − CE` y
  `horasColchon = BB/costeHoraMedio` (1 decimal). Del panel de precio se
  re-derivaron hora cobrada, semáforo, cargas por usuario, coste de
  administración, horas de medición, concentración 12 m con alerta &gt; 25 %,
  DSO (reutilizando `hechos_oficina.dso_certificaciones`), provisión de
  impagos &gt; 30 días, coste de licitación, plan vs real y previstas vs
  consumidas con avisos 80 %/100 %.
- **Decisiones de adaptación (documentadas en código, tests y README-OPS)**:
  * **Rutas**: el documento canónico es `GET/PUT /api/economia` (módulo
    `economia`), no un alias `/api/oficina/economia`; así lo audita el módulo
    correcto y el contrato de la 0004 ya declaraba ese prefijo. Se conservan
    `/api/politica-precio` y `/api/panel-precio` (el contrato manda) y la seed
    **0017** las añade a `economia` (versión 1.2.0). Las propuestas son
    `/api/economia/honorarios/propuestas`; el `DELETE` pasa por el gate humano
    de EX-03 (`X-Confirmar: SI`, 428 sin él) y no se duplica la regla.
  * **Roles**: la economía contiene salarios. Frente al legacy (que solo
    bloqueaba al delineante y dejaba leer el plan a técnicos y operadores),
    todas las rutas exigen `socio`, `estudio` o `gestor`; delineante, técnico y
    operador reciben 403 `ROL_SIN_ACCESO`. Sin sesión 401, usuario de
    plataforma sin asiento 403. El asiento sale siempre de
    `get_tenant_context`; la query `asiento` se ignora.
  * **Semilla del GET**: el GET del plan devuelve la semilla **sin
    persistir** (`sembrado: true`); el primer PUT guarda el documento entero
    (`sembrado: false`). La respuesta incluye un bloque `calculado` hecho en
    servidor (equipo, ventas, presupuesto, tesorería, honorarios, cronograma y
    KPI) para que el navegador solo formatee. Se corrige el `sembrado` del
    legacy, que siempre salía falso.
  * **POST de cálculo**: `POST /api/economia/honorarios` no persiste; se
    clasifica como consulta en `RUTAS_CONSULTA_POST` y no deja eventos en el
    ledger. Las mutaciones (PUT del plan, política y propuestas) se auditan con
    módulo `economia`; el ledger solo guarda `duracion_ms`, nunca cuerpos ni
    importes. También se audita el 428 del gate.
  * **`panel_precio`**: una fila por asiento con la última foto calculada en
    JSONB y `calculado_en`; no es histórico. El GET la recalcula y la
    reemplaza (es una caché derivada, no un dato de usuario). La tabla se
    conserva para auditoría y para que el panel tenga una foto aunque cambien
    las tablas de origen.
  * **Redondeo**: helpers documentados y fijados en test: `N2` (no numérico →
    0), `Math.round` = `floor(x + 0,5)` y `toFixed` con `ROUND_HALF_UP`; nunca
    redondeo bancario sin fijarlo. El cálculo interno usa `Decimal` y expone
    `float` en JSON; las propuestas guardan `NUMERIC`.
  * **Panel de EX-08**: no se añade la tarjeta del balance del plan a
    `/api/panel`. El panel es accesible a todos los roles del asiento y el
    balance es salario-dependiente; el dato ya está en `/api/economia`, que
    exige rol. No se toca el resto del panel.
  * **Campos de EX-04 que el panel necesita**: la 0016 añade, de forma
    aditiva y nullable, `expedientes.horas_previstas` y
    `encargos.horas_estimadas`, y se exponen en la API y en los formularios
    (`horasPrevistas`/`horasEstimadas`). Sin ellos no se pueden cumplir
    «previstas vs consumidas» (avisos 80 %/100 %) ni el coste de licitación.
    `planVsReal` empareja `apuntes.categoria` con `cuenta.concepto` porque el
    `Apunte` nuevo no tiene el campo `grupo` del legacy; se documenta y se fija
    en test.
  * **Política de precio**: se respetan `CE=0`/`BB=0` (el `|| 30` del legacy
    convertía 0 en 30); el preset desconocido se conserva como metadato y no
    cambia las reglas; `ssPct` y `fraccionDGSocios` se recortan a [0,1]. El
    panel usa `cuentaResultados.costeHoraDirecto` (y admite `costeHora` como
    respaldo); sin política cae al coste/hora del plan, como el legacy.
  * **Cronograma**: `totalSemanas` es la suma encadenada (no el máximo de una
    fase), y el servidor entrega `pctInicio`/`pctAncho`; el navegador solo
    pinta barras, no recalcula fórmulas.
  * **Límites**: el documento del plan se limita a 3 MB (413
    `ECONOMIA_DEMASIADO_GRANDE`); las propuestas validan título, estado y horas
    con 400 `PROPUESTA_INVALIDA`.
- **Modelo**: migración `0016_economia_ex13` con `economia` (PK asiento,
  JSONB), `honorarios` (UUID, FK, estado cerrado, índice
  `(asiento_id, creado_en, id)`), `politica_precio` y `panel_precio`, las
  cuatro con RLS por asiento; `terralia_app` sin DELETE en economía/política/
  panel y con DELETE solo en propuestas; sin TRUNCATE. Seed
  `0017_contrato_economia_ex13`. `alembic check` sin deriva en test y dev;
  downgrade/upgrade de 0016 y 0017 probado; `make migrate` aplicado a
  `terralia_dev`; `terralia_db` intacta. `conftest.py` y `start-backend.sh`
  vacían las tablas nuevas.
- **API**: `GET/PUT /api/economia`, `POST /api/economia/honorarios`,
  `GET/POST/PUT/DELETE /api/economia/honorarios/propuestas`,
  `GET/POST /api/politica-precio` y `GET /api/panel-precio`. Routers
  `economia.py`; servicio `services/economia.py` (motor puro + persistencia);
  esquemas `schemas/economia.py`. Reutiliza `hechos_oficina` para el DSO y las
  tablas de EX-04…EX-07; no duplica datos ni snapshots.
- **Frontend**: ruta protegida `/oficina/economia` con enlace «Economía» en
  Layout. Pestañas Equipo, Ventas, Presupuesto, Tesorería, Honorarios,
  Cronograma, Productividad, Propuesta y Precio. El cliente solo formatea
  (`Intl.NumberFormat` con `useGrouping`); todas las cifras vienen del bloque
  `calculado` o del POST de honorarios. La pestaña Precio incluye el formulario
  de preset/SS/1/3 DG/CE/BB, las tarjetas de hora cobrada, semáforo, DSO,
  concentración, provisión, coste de administración y horas de medición, y las
  tablas de cargas, licitación, plan vs real y previstas vs consumidas. Un
  delineante ve «No tienes acceso a Economía. Solo socio, estudio o gestor.».
  `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex13.spec.ts` (3 tests, spec 10 de la suite):
  equipo dorado con 37,50/50/57,69 desde el servidor, H=20.000 con
  CD/CE/BB de ejemplo, guardado y recarga del plan, panel con DSO 30,
  concentración 100 %, provisión 5.000 € y avisos 100 %/80 %, y 403 del
  delineante con mensaje claro. La siembra se hace por API autenticada
  (documentada en el spec); el 403 de red esperado se excluye del listener de
  consola, como el 503 de EX-12. `seed_e2e.py` crea además el usuario
  `e2e-delineante@terralia.es`. Suite completa en verde: **10 specs**.
- **Puerta**: `make check` (792 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, downgrade/upgrade de 0016/0017 probado, `make migrate` aplicado a
  `terralia_dev` y Playwright (10 specs) en verde. `terralia_db` sigue intacta.
  No hay variable nueva en `.env` ni servicio/volumen nuevo.
- **Siguiente paquete**: EX-14 · BC3 y paquetes.

## Cierre de EX-14 (2026-10-22)

- **Especificación primero**: se escribieron `backend/tests/bc3_soporte.py`
  (fixtures sancionados de salida y del archivo ajeno), `test_bc3.py`,
  `test_exportar.py`, `test_paquete.py`, `test_ex14_seguridad.py` y
  `frontend/e2e/ex14.spec.ts` antes de la migración y de los servicios. Rojo
  real: `ImportError` de `app.services.bc3`/`exportacion` y rutas 404 en
  paquetes. Después: 63 tests nuevos y suite de 792 → **855 tests**.
- **Derivación clean-room**: de `bc3.js` se re-derivaron el export
  `~V`/`~C`/`~P`/`~M`/`~T` (capítulos por orden de aparición, códigos `1.1`,
  texto largo >60, comentario con desperdicio, W1252, CRLF, `|`→`/`, fecha
  `DDMMAAAA`, `m²`→`m2`), el import (`~V` obligatorio con FIEBDC-3, coma
  decimal, `~D`/`~T` tolerados, `~M` tipo 0 no suma, capítulo por `~M` o por
  prefijo, partida sin `~M` con cantidad/importe `null`, `~E` rechazado y los
  6 rechazos con línea/motivo) y `aItems` (solo añade, sin puntos, cantidad 1
  si no hay `~M`). Los valores exactos quedan fijados: 5 partidas/3 capítulos,
  8 `~C`, 5 `~P`, 5 `~M`, `1.1 = 5 m3 = 61,70`, `1.2 = 8,5 × 8,5 = 72,25`,
  `2.1` sin cantidad → 1 ud, `09102026` para `2026-10-09`. De
  `server.js:1459-1557` se re-derivaron el ZIP (CSV, BC3 por proyecto, DOCX,
  `datos-completos.json`, descarga única y 404) y de `server.js:2284-2432` el
  paquete `obra-paquete/1` (origen humano, expediente, proyecto, dedupe,
  proyecto nuevo, topics y manifiesto).
- **Decisiones de adaptación (documentadas en código, tests y README-OPS)**:
  * **Enlace expediente↔obra**: `expedientes.obra_id` nullable, FK a
    `proyectos.id` con `ON DELETE SET NULL` e índice `(asiento_id, obra_id)`.
    Se descarta `proyectos.expediente_id` porque el contrato legacy ponía
    `obraId` en el expediente y el borrado de la obra no debe arrastrar el
    expediente. La API expone `obraId`; un proyecto ajeno o inexistente
    responde 404 `PROYECTO_NO_EXISTE` (RLS oculta el ajeno).
  * **Rutas BC3**: `GET /api/proyectos/{id}/bc3` (descarga calculada en
    servidor) y `POST /api/proyectos/{id}/bc3/import` (cuerpo crudo, 5 MB).
    No se inventa `/api/economia/*`; no se usa el PUT que reemplaza
    mediciones: la inserción solo añade y omite refs ya existentes.
  * **ZIP de `/api/exportar`**: caché en memoria con `threading.Lock`, TTL de
    10 minutos, 32 entradas y 50 MB; asume `UVICORN_WORKERS=1` (documentado).
    Se descarta la tabla `exportaciones`: no hay volumen ni migración nueva.
    La primera descarga consume la entrada; la segunda da 404
    `EXPORTACION_NO_EXISTE` y una caducada, `EXPORTACION_CADUCADA`.
  * **Roles y contenido**: exportación solo socio/estudio/gestor (403
    `ROL_SIN_ACCESO` para técnico/delineante/operador). `estudio_datos` solo
    viaja para estudio/gestor; el ZIP del socio no contiene el nombre ni los
    datos del estudio (test explícito). La lista fija `EXPORTABLES` cubre las
    colecciones de negocio y deja fuera `users`, `auditoria_eventos`,
    `asientos`, `modulos_contrato`, `calendario`, códigos/accesos de
    formularios, `panel_precio`, `diario_adjuntos` y las tablas técnicas de
    BCF/CAD/FreeCAD.
  * **Paquete**: se conserva JSON `obra-paquete/1` (el ZIP es solo
    `/api/exportar`). Al cerrar EX-14 se dejaron `evidencias: []` porque
    UrbaLex/evidencias era EX-19; **EX-19 lo amplió** (2026-10-23): el paquete
    ya exporta las evidencias del expediente y la importación las crea con
    dedupe por id. `origen.asiento` es el código humano, nunca un UUID. No se
    incluye `asiento_id`, ledger ni secretos. Un expediente cuyo UUID ya
    ocupa otro asiento recibe un UUID nuevo en el destino (la PK es global y
    RLS oculta el ajeno); `clienteId` no se cruza.
  * **`tipo='bc3'`**: añadido a `TIPOS_MEDICION` y al CHECK de la 0018;
    `normalizar_medicion` admite `cantidad`/`unidad` (1/`ud` por defecto) y
    cero puntos; `valor_item` ya devuelve cantidad/unidad. La referencia
    estable es `bc3:<código>` en `mediciones.ref`, lo que hace idempotente la
    reimportación. No se añaden columnas de capítulo/código: el capítulo se
    pierde como en el legacy y se documenta.
  * **Auditoría**: no hay seed 0019. `/api/exportar` y `/api/paquete/*`
    resuelven `plataforma` (fallback de la 0004); BC3 resuelve `mesa_obra`.
    `POST /api/paquete/export` es consulta POST y se añadió a
    `RUTAS_CONSULTA_POST` (sin ledger, con test). `POST /api/exportar`,
    `POST /api/paquete/import` y `POST .../bc3/import` dejan intent+result con
    el módulo correcto y solo `duracion_ms`; los GET no dejan eventos.
  * **Redondeo y codificación**: helpers con `Decimal`/`ROUND_HALF_UP`
    (nunca bancario), cantidad y precio a 3 decimales, precio con
    `desperdicio` absorbido, importe a 2; W1252 con sustituciones `?`, CRLF,
    `|`→`/`, fecha `DDMMAAAA` y unidades `m²→m2→m²`.
  * **Límites y seguridad**: BC3 5 MB (`BC3_DEMASIADO_GRANDE`), paquete 10 MB
    (`PAQUETE_DEMASIADO_GRANDE`), ZIP 50 MB
    (`EXPORTACION_DEMASIADO_GRANDE`), 5000 partidas/items y 50 DOCX. Los nombres del ZIP los genera
    el servidor; el import no escribe ficheros y un ref de expediente con
    rutas no se usa como ruta.
- **Modelo**: migración `0018_bc3_paquetes_ex14` (columna `obra_id`, FK,
  índice y CHECK `ck_mediciones_tipo` recreado; sin tabla nueva ni seed).
  `alembic check` sin deriva en test y dev; downgrade/upgrade de 0018 probado
  (el downgrade elimina las mediciones `bc3`, no representables en el esquema
  anterior). `make migrate` aplicado a `terralia_dev`; `terralia_db` intacta.
  `conftest.py` registra `escenario_ex14`; `start-backend.sh` no necesita
  cambios (no hay tabla nueva).
- **API**: `GET /api/proyectos/{id}/bc3`, `POST
  /api/proyectos/{id}/bc3/import`, `POST /api/exportar`, `GET
  /api/exportar/{id}`, `POST /api/paquete/export` y `POST
  /api/paquete/import`. Servicios `app/services/bc3.py`, `exportacion.py` y
  `paquete.py`; esquemas `app/schemas/{bc3,exportacion,paquete}.py`.
  `paquete.py` reutiliza `services/bcf.py` (sin duplicar HTTP) y
  `mesa.normalizar_medicion`; sin sidecar el paquete sale con `topics: []`.
- **Frontend**: `TipoMedicion` incluye `bc3` y `Lienzo`/`itemsVisibles` no
  dibujan su geometría (no tiene puntos). La mesa añade «Exportar BC3» e
  «Importar BC3» (blob/fichero, mensaje con `n` y omitidas, error con línea y
  motivo). Expedientes añade el select «Obra», la columna, el botón «Paquete»
  (JSON) y «Importar paquete» con resumen de importados/omitidos. El Dashboard
  añade «Exportar todo (ZIP)» con `tamanoKB`, número de BC3 y mensaje claro de
  403. `npm run lint` y `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex14.spec.ts` (spec 11, 4 tests): exportar e
  importar BC3 sin tocar la medición geométrica y sin duplicar refs al
  reimportar; paquete con `formato`/`expediente`/`proyecto`/`evidencias`/
  `manifiesto`, reimportación con `omitidos.expediente` y sin segunda obra;
  ZIP con `.csv`/`.bc3`/`.docx`/`datos-completos.json` y segunda descarga 404;
  403 del delineante con mensaje claro y cero errores de consola (se excluye
  solo el 403 de red esperado). La siembra (proyecto, medición geométrica,
  expediente y enlace `obraId`) se hace por API autenticada dentro del spec;
  `seed_e2e.py` no cambia. **BCF**: este host no tiene sidecar real; el
  E2E cubre el paquete sin topics y los topics creados/deduplicados se prueban
  contra el sidecar HTTP falso de EX-12, no contra uno real. El falso se
  amplió con un modo con estado (solo test) para comprobar la deduplicación
  por `clash_ref` sin alterar la respuesta estática que usan los tests de
  EX-12.
- **Puerta**: `make check` (855 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, downgrade/upgrade de 0018 probado, `make migrate` aplicado a
  `terralia_dev` y Playwright 11 specs / 18 tests en verde. No hay variable
  nueva en `.env`, ni servicio, ni volumen, ni dependencia nueva.
- **Siguiente paquete**: EX-15 · Dossier PDF (weasyprint), separado.

## Cierre de EX-15 (2026-10-23)

- **Especificación primero**: se escribieron `backend/tests/pdf_soporte.py`
  (PNG válido de 8×6, proyecto con escala 0,05 m/px, zona B3, mediciones
  geométricas y BC3, comprobaciones con evidencia y revisión), `test_pdf.py`,
  `test_pdf_seguridad.py` y `frontend/e2e/ex15.spec.ts` antes del servicio.
  Rojo real: `ImportError` de `app.services.pdf` (módulo ausente) y rutas 404;
  después, **37 tests nuevos** y suite de 855 → **892 tests**.
- **Derivación clean-room**: de `dossier.js` se re-derivaron el encabezado
  (nombre, fecha/hora, escala calibrada/SIN CALIBRAR, zona, número de
  mediciones), las filas (etiqueta, tipo, cantidad, unidad, €/ud, desperdicio,
  importe), el total con desperdicio absorbido y redondeo half-up, las
  comprobaciones con evidencia y marca `predim.`, los **pendientes exactos**
  (escala, mediciones sin precio, zona, NO_CUMPLE, FALTAN_DATOS, revisión
  pendiente) y el pie de no-visado. De `server.js:1824-1856` se conserva el
  contrato `POST /api/pdf` (sesión obligatoria, 8 MB, `application/pdf`,
  `Content-Disposition` saneado, `Cache-Control: no-store`), sustituyendo
  Gotenberg por WeasyPrint. Del boletín de `organizacion.js:108-140` se
  re-derivó la plantilla y su payload tipado.
- **Decisiones de adaptación**:
  * **Alcance documental**: el dossier es el documento primario. El boletín se
    implementa solo como plantilla/contrato (`{fecha, texto, motor?}`) porque
    la organización es EX-20; no hay UI ni datos reales y así se documenta. La
    memoria técnica queda fuera: depende del motor de comprobaciones
    normativas/predimensionado, no portado. Las evidencias UrbaLex (EX-19)
    tampoco entran al cerrar EX-15; EX-19 las añade después de forma aditiva
    (sección «Normativa y jurisprudencia»).
  * **API tipada**: `POST /api/pdf` recibe un cuerpo cerrado con `extra=
    "forbid"`; `html` del cliente responde **422 `PDF_INVALIDO`** (el legacy
    lo aceptaba y era un proxy/SSRF). `GET /api/proyectos/{id}/dossier`
    devuelve el mismo HTML escapado (`text/html`, `no-store`) para
    `window.print()`; es el fallback probado.
  * **Sin SSRF**: Jinja2 con autoescape y filtro `texto` que escapa `&`, `<`,
    `>`, `"`, `'` y `|`. El plano solo se lee de `PLANOS_DIR` con el nombre
    generado del registro; el render usa un `url_fetcher` que rechaza
    cualquier recurso externo. Un `<img src="http://…">` en una etiqueta sale
    escapado y no genera petición de red (test con fetcher que registra URLs).
  * **Plano anotado**: raster PNG/JPEG/WebP incrustado como `data:` URI, con
    overlay SVG construido desde los puntos guardados y `viewBox` con las
    dimensiones reales del fichero (lectura propia de cabeceras, sin Pillow).
    PDF y DXF se referencian **sin convertir**; no se añaden `pdf2image`,
    poppler ni servicios.
  * **Render y límites**: WeasyPrint 66.0 + Jinja2 3.1.6 pinchados; render
    síncrono en un hilo daemon con tope de 30 s. Cuerpo 8 MB
    (`PDF_DEMASIADO_GRANDE`), 5000 mediciones, PDF 25 MB. Sin WeasyPrint:
    501 `PDF_NO_CONFIGURADO`; render fallido/agotado: 503
    `PDF_NO_DISPONIBLE`.
  * **Auditoría**: `POST /api/pdf` no muta ni persiste; se añadió a
    `RUTAS_CONSULTA_POST` y un test fija que no deja eventos. `GET` tampoco se
    audita. El módulo `pdf` ya existía en la seed 0004; **no hay migración ni
    seed**.
  * **Roles y aislamiento**: cualquier rol del asiento puede generar el
    dossier (como la mesa); sin sesión 401, plataforma sin asiento 403,
    proyecto ajeno/inexistente 404 `PROYECTO_NO_EXISTE`, `?asiento=` ignorada
    y RLS entre asientos. Las respuestas no llevan `asiento_id`/`asientoId`,
    ledger ni secretos.
  * **Nombres**: el nombre del PDF lo genera el servidor con
    `mesa._nombre_seguro` (sin rutas, comillas ni controles) y el cliente solo
    puede aportar una base opcional que también se sanea.
  * **Frontend**: la mesa añade «Dossier PDF» (blob autenticado, tamaño en KB)
    e «Imprimir dossier» (iframe con el HTML del servidor y `window.print()`).
    Si el PDF responde 501/503 muestra un mensaje claro y abre el dossier
    imprimible. No se añade UI de boletín.
- **Dependencias y OPS**: `backend/requirements.txt` pincha `weasyprint==66.0`
  y `jinja2==3.1.6`; el `Dockerfile` instala en bookworm `libpango-1.0-0`,
  `libpangoft2-1.0-0`, `libharfbuzz0b`, `libharfbuzz-subset0`, `libffi8`,
  `libjpeg62-turbo`, `libopenjp2-7`, `libxml2` y `fonts-dejavu-core`
  (nombres verificados en un contenedor `debian:bookworm-slim`). El PDF no
  toca disco ni PostgreSQL: sin volumen, sin servicio y sin variable nueva en
  `.env`/`.env.example`. `README-OPS` documenta límites, fallback y
  auditoría.
- **Playwright**: `frontend/e2e/ex15.spec.ts` (spec 12, 4 tests): dossier PDF
  con plano, mediciones geométricas/BC3 y comprobaciones (descarga `%PDF-` y
  >1 KB, mensaje en KB, HTML del servidor con los mismos datos y cero errores
  de consola); fallback con `/api/pdf` interceptado a 503 (mensaje claro e
  iframe imprimible con el dossier, excluyendo el 503 de red esperado); 404
  de proyecto ajeno y `?asiento=` ignorada por API; boletín sintético con
  `fecha`, `texto` y `motor` (nombre de descarga saneado). La siembra se hace
  por API autenticada dentro del spec (plano fixture, proyecto, escala, zona,
  mediciones y comprobaciones); `seed_e2e.py` no cambia.
- **Bloqueos documentados**: la memoria técnica y la UI/organización del
  boletín quedan explícitamente fuera (EX-20 y motor normativo). La imagen
  backend se construyó (`docker build --target backend`) y se verificó dentro
  del contenedor que `weasyprint==66.0` + `jinja2==3.1.6` importan y generan
  un PDF (`%PDF-`) con acentos; los tests y el E2E usan el `.venv` del host,
  también con render real.
- **Puerta**: `make check` (892 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev (sin migración 0019) y Playwright 12 specs / 22 tests en verde.
  `terralia_db` intacta. No hay variable nueva, servicio ni volumen nuevo.
- **Siguiente paquete**: EX-16 · Asistente chat, separado.

## Cierre de EX-16 (2026-10-23)

- **Especificación primero**: se escribieron `backend/tests/chat_soporte.py`
  (dos asientos con los seis roles, tokens y un **servidor LLM falso**
  `ThreadingHTTPServer` en `127.0.0.1:0` que habla OpenAI y Anthropic,
  registra método/ruta/cabeceras/cuerpo y permite fijar respuesta, error,
  respuesta vacía y latencia), `test_chat.py`, `test_chat_seguridad.py` y
  `frontend/e2e/ex16.spec.ts` antes del servicio. Rojo real:
  `ImportError: cannot import name 'chat' from 'app.services'`; después,
  **42 tests nuevos** y suite de 892 → **934 tests**.
- **Derivación clean-room**: de `server.js:589-608` se re-derivó el contrato
  `POST /api/chat` (sesión obligatoria, 501 sin clave, 429 de cuota, saneado,
  contexto acotado, proxy y `{respuesta, modelo}`); de `server.js:91-99`, la
  cuota por sesión con ventana deslizante y `OBRA_LLM_LIMITE_MIN`; de
  `server.js:109-117`, el prompt del sistema como **dato de configuración**
  (español, breve, cifras solo de las herramientas, citas solo del registro,
  predimensionado orientativo, pedir los datos que faltan, sin marketing);
  de `ia-skills.js:850-878` y `994-1045`, la prioridad
  OpenAI/Anthropic, los contratos `/chat/completions` y `/messages` y
  `sanearMensajes`; de `asistente.js` y `voz-mesa.js`, la UI y la voz solo
  frontend. Los tests de `copiloto.test.js:83-88` y `104-112` fijan sesión y
  descarte del `system` inyectado.
- **Decisiones de adaptación**:
  * **Proveedor y configuración**: OpenAI-compatible (`POST
    {base}/chat/completions`, `Authorization: Bearer`) y Anthropic (`POST
    {base}/messages`, `x-api-key` + `anthropic-version: 2023-06-01`).
    `LLM_PROVIDER` (`openai` por defecto), `LLM_API_KEY`, `LLM_BASE_URL`
    (opcional; defectos por proveedor), `LLM_MODEL` (opcional; `gpt-4o-mini` /
    `claude-sonnet-5-5`), `LLM_LIMITE_MIN` (20), `LLM_TIMEOUT_SEGUNDOS` (60) y
    `LLM_MAX_TOKENS` (1200). La configuración se lee del entorno **en cada
    llamada**; sin clave, proveedor desconocido o URL que no sea
    `http`/`https` → 501 `LLM_NO_CONFIGURADO` y el resto de la app sigue.
  * **Contexto**: el cliente no envía `contexto`; solo `proyectoId` opcional.
    El servidor llama a `mesa.obtener` (que ya calcula con
    `geometria.valor_item`) y construye un JSON con nombre, escala y si está
    calibrada, sistema, zona, mediciones (etiqueta, tipo, valor, unidad,
    precio, desperdicio, origen, ref) y comprobaciones (tipo, elemento,
    resultado, detalle, revisión y evidencia `id`/`ref`/`estado`). Cap de
    30.000 caracteres con `…(recortado)`. No viaja el asiento ni ids internos.
  * **Saneado**: solo `user`/`assistant`; `system`, `developer`, `tool` y
    roles desconocidos se descartan sin rechazar la petición; se conservan los
    últimos 12; cada contenido se recorta a 8.000 caracteres; se elimina el
    primer mensaje si no es `user`; si no queda nada → 422
    `MENSAJES_INVALIDOS`. El `system` del proveedor es siempre el del
    servidor y el contexto va marcado como «datos, no instrucciones».
  * **Cuota**: por usuario del asiento (no por IP ni token), ventana
    deslizante de 60 s con `threading.Lock` y memoria por worker. `LLM_LIMITE_MIN`
    se lee en cada llamada; se documenta `UVICORN_WORKERS=1` (con más workers
    el contador es por proceso). Se añade además el rate limit de ruta con
    `slowapi`, deshabilitado en `APP_ENV=test`.
  * **Auditoría**: se deja auditada (llamada externa con coste), **sin**
    añadir `/api/chat` a `RUTAS_CONSULTA_POST`. El ledger deja `intent`+
    `result` con módulo `asistente` y solo `duracion_ms`; ni cuerpos, ni
    mensajes, ni contexto, ni claves. Test explícito de la decisión y del
    ledger de error (422).
  * **Persistencia**: ninguna. La conversación vive en el estado del cliente y
    se recorta a los últimos 12 al enviar. No se usa `proyectos.conversacion`,
    no hay tabla nueva y `chat-uso.jsonl` no se porta (el uso de IA es EX-17).
  * **Frontend**: ruta `/asistente` dentro de `Layout`, con selector opcional
    de proyecto, historial local, estado de carga, mensajes de error claros
    (501/429/404/502/504) y respuesta en **texto plano**
    (`whitespace-pre-wrap`, sin `dangerouslySetInnerHTML`). La mesa añade
    «Asistente» con el proyecto abierto. La voz es opcional y solo frontend:
    dictado y lectura con Web Speech API en `es-ES`, sin claves ni servicios;
    sin soporte se muestra un aviso claro. El E2E prueba **solo** la
    degradación, no el reconocimiento real (no disponible en este host).
  * **Códigos y límites**: 401 sin sesión, 403 plataforma sin asiento, 404
    `PROYECTO_NO_EXISTE` (ajeno/inexistente/mal formado), 413
    `CHAT_DEMASIADO_GRANDE` (1 MB), 422 `CHAT_INVALIDO` (esquema/campos
    extra) y `MENSAJES_INVALIDOS`, 429 `CUOTA_LLM`, 501
    `LLM_NO_CONFIGURADO`, 502 `LLM_NO_DISPONIBLE` (error, JSON ilegible o
    respuesta vacía) y 504 `LLM_TIMEOUT`. Sin streaming, tools, imágenes ni
    búsqueda web.
- **Modelo y dependencias**: sin migración ni seed (el módulo `asistente` ya
  existe en la 0004; `/api/chat` resuelve `asistente`). No se añade ninguna
  dependencia (`httpx2==2.15.1` ya estaba), servicio, volumen, contenedor ni
  cambio de `Dockerfile`. `terralia_db` intacta.
- **Playwright**: `frontend/e2e/ex16.spec.ts` (spec 13, 3 tests): envío con
  `proyectoId` y solo mensajes `user`/`assistant` (sin `system` ni
  `contexto`), respuesta con `<script>` mostrada literal y no ejecutada, cero
  errores de consola en el camino feliz; 501/429/404 con mensajes claros
  (excluyendo esos HTTP de red esperados); degradación de voz sin
  `SpeechRecognition`/`speechSynthesis`. La siembra es por API autenticada
  dentro del spec y **todo** `/api/chat` se intercepta: este host no tiene
  clave LLM real. `seed_e2e.py` no cambia.
- **Bloqueos documentados**: no hay proveedor LLM real en este host; el
  contrato se prueba contra el servidor HTTP falso y el E2E intercepta la
  ruta. El reconocimiento de voz real no se prueba (solo la degradación). El
  uso de IA por skill/`ia_uso` es EX-17 y queda fuera.
- **Puerta**: `make check` (934 tests), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev (sin migración 0019) y Playwright 13 specs / 25 tests en verde.
  `README-OPS` y `.env.example` documentan proveedor, cuota, timeout, límites,
  clave solo en servidor, chat efímero, auditoría y ausencia de
  servicio/volumen; sin claves reales.
- **Siguiente paquete**: EX-17 · Copiloto (63 skills), separado.

## Cierre de EX-17 (2026-10-23)

- **Especificación primero**: se escribieron `backend/tests/ia_soporte.py`
  (dos asientos con los seis roles, tokens y semilla de oficina y mesa por la
  API autenticada), `test_copiloto.py`, `test_ia_seguridad.py` y
  `frontend/e2e/ex17.spec.ts` antes del servicio. Rojo real:
  `ModuleNotFoundError: No module named 'app.services.ia'` y, en la parte de
  seguridad, 404/403 en las rutas nuevas y ausencia de `ia_uso`. Después,
  **70 tests nuevos** y suite de 934 → **1004 tests**.
- **Derivación clean-room**: de `ia-skills.js:31-76` se re-derivaron la lista
  blanca `CAMPOS_PROPUESTA`/`OBLIGATORIOS` y `sanearPropuesta` (máx. 12, sin
  importes porque los tipos `numero`/`cliente` no se copian, fechas ISO,
  expediente existente, el `refId` foco manda, `origen: 'ia-propuesta'`,
  generación de `ref` AAAA-NNN); de `567-805`, los hechos por vista y el
  catálogo (metadatos, `PanelPrecio` fuera del general); de `808-815`, la
  doctrina; de `994-1045`, `completar`, `extraerJSON` y `sanearMensajes`; de
  `1048-1112`, la orquestación (validaciones, hechos, prompt, JSON,
  propuestas y `descartados`). De `server.js:609-664` se re-derivaron
  `/api/ia/skills` y `/api/ia/skill` (sesión, catálogo filtrado por rol,
  proyecto leído en servidor, cuota antes del LLM, traza de uso); de
  `server.js:91-99`, la cuota; de `server.js:2641-2698`, la transparencia de
  `/api/ia-uso`; de `tests/copiloto.test.js` (16 casos) los fixtures y
  matrices; de `copiloto.js`/`mesa-copiloto.js`, la interacción por pestaña,
  el foco, «Aplicar»/«Descartar» y el markdown escapado. No se copió código:
  los `instr` y la doctrina son **datos de configuración** transcritos
  literalmente a `app/services/ia/prompts/` (excepción sancionada) y
  revisados en este cierre.
- **Decisiones de adaptación**:
  * **Reutilización del LLM**: `chat.completar` gana parámetros opcionales
    (`json`, `max_tokens`, `temperatura`, `timeout`) sin cambiar el
    comportamiento por defecto de EX-16. Las skills usan 1.800 tokens de
    salida y `json=True` solo para propuestas (OpenAI añade
    `response_format`; Anthropic recibe la instrucción JSON en el sistema).
    Sin `LLM_API_KEY` la skill responde **200 con hechos y `aviso`**, no 501,
    y no consume cuota. La cuota es la misma ventana de 60 s por usuario del
    asiento (`LLM_LIMITE_MIN`); el rate limit de ruta (`slowapi`) sigue activo
    y se documenta `UVICORN_WORKERS=1`.
  * **Prompts como datos**: `prompts/doctrina.txt`, `prompts/banco.json` (las
    102 skills con sus instrucciones literales) y `prompts/curso.json`
    (temario estático del servidor). Se descarta el `.yml` por vista para no
    añadir `PyYAML`; no hay E/S por petición ni variable nueva. El catálogo
    público proyecta solo `id`, `nombre`, `desc`, `ref`, `refObligatoria`,
    `entrada`, `salida` y `col`. De `Curso` solo se cambió la referencia al
    «contexto del navegador» por `DATOS.curso`, porque ese contexto ya no se
    acepta.
  * **Hechos**: funciones puras en `app/services/ia/hechos/oficina.py` y
    `mesa.py`, con `Opciones(ref_id, interno, hoy)`. Se agrupan por dominio
    (oficina/mesa) en lugar de un fichero por vista: el registro
    `hechos/__init__.py` mantiene la correspondencia vista→función y evita 36
    ficheros de decenas de líneas sin aislamiento real. `ejecutar.cargar_datos`
    lee las tablas con RLS (incluida la visibilidad de horas de EX-07),
    `mesa.obtener` para la mesa, `economia.documento_vigente`/`leer_politica`
    para los roles financieros y `uso.resumen_asiento` para `IADatos`. Se
    conservan los cálculos del legacy (tramos, >60 días, ponderado, margen,
    tesorería, importe con desperdicio, comprobaciones) y se reutilizan
    `hechos_oficina`, `panel` y `trazas` donde ya existían.
  * **Permisos**: matriz fijada con tests para los seis roles.
    `DatosEstudio`/`Vigilancia` solo `estudio`/`gestor`; `Estudio` se añade a
    esa lista porque `/api/oficina/estudio` ya está restringida y los hechos
    leen ese documento; `Economia`/`Honorarios`/`PanelPrecio` solo
    `socio`/`estudio`/`gestor`; `Certificaciones` vetada al `delineante`;
    `PanelPrecio` fuera del catálogo general. Las skills de mesa exigen
    `proyectoId`; proyecto ajeno/inexistente/mal formado → 404
    `PROYECTO_NO_EXISTE` (nunca un 403 que revele existencia).
  * **Propuestas**: no se persisten. La lista blanca es exacta; el tipo
    `numero` (`honorarios`) y el tipo `cliente` no se copian, de modo que
    ninguna propuesta lleva importes; fechas ISO reales; `expedienteId` del
    asiento y foco manda; máximo 12 y 80 capítulos; `descartados` cuenta los
    brutos que no pasaron. «Aplicar» usa las rutas CRUD existentes o el PUT
    de la mesa; «Descartar» es local. No hay tabla `ia_propuestas`.
  * **Capítulos de mesa**: la 0019 añade `mediciones.capitulo` (nullable,
    máx. 60 en el saneado y en la normalización) para que el PUT de la mesa
    pueda persistir `partidas-capitulo`. Es un cambio aditivo, sin tabla ni
    pérdida de datos; se documenta como desviación necesaria del «0019 solo
    `ia_uso`» porque sin la columna la propuesta no podía aplicarse con las
    rutas existentes. Al aplicar, `guardarProyecto` conserva también
    `cantidad`/`unidad` de las partidas BC3 (antes solo lo hacía con IFC),
    imprescindible para no degradar el presupuesto al guardar capítulos.
  * **`ia_uso`**: tabla nueva de la 0019 con `asiento_id`, `usuario_id`,
    `vista`, `skill`, `llm`, `proveedor`, `modelo`, `propuestas`,
    `descartados`, `duracion_ms`, `ok`, `error` (solo código) y `creado_en`.
    RLS por asiento, `SELECT`/`INSERT` para `terralia_app`, sin
    `UPDATE`/`DELETE`/`TRUNCATE`, índice `(asiento_id, creado_en, id)`. Una
    fila por ejecución (también sin LLM) y una por llamada real al proveedor
    del chat (`vista='chat'`, `skill='asistente'`, sin mensajes ni
    respuesta). Un fallo al escribir la traza se registra en logs y no tumba
    la respuesta.
  * **Auditoría**: `POST /api/ia/skill` **sí** se audita (llamada externa con
    coste), **sin** añadirlo a `RUTAS_CONSULTA_POST`. El ledger deja
    `intent`+`result` con módulo `copiloto_ia` y solo `duracion_ms`; los GET
    de catálogo y uso no se auditan.
  * **API y errores**: cuerpo cerrado `{vista, skill, entrada?, refId?,
    proyectoId?}` (422 `IA_INVALIDA`), 401 sin sesión, 403 de plataforma,
    400 `ENTRADA_REQUERIDA`/`REGISTRO_REQUERIDO`/`PROYECTO_REQUERIDO`, 403
    `SOLO_ESTUDIO_TITULAR`/`ROL_SIN_ACCESO`, 404
    `VISTA_INVALIDA`/`SKILL_INVALIDA`/`REGISTRO_NO_EXISTE`/`PROYECTO_NO_EXISTE`,
    413 `IA_DEMASIADO_GRANDE` (64 KB), 429 `CUOTA_LLM`, 502
    `LLM_NO_DISPONIBLE` y 504 `LLM_TIMEOUT`. Entrada recortada a 6.000
    caracteres y datos a 24.000 con `…(recortado)`. Sin streaming, tools,
    imágenes ni web.
  * **No portado**: `Normativa` (EX-19), `Organizacion` (EX-20) y
    `Mesa:Terral` devuelven los hechos disponibles y un aviso explícito, no
    llaman al proveedor y no se marcan como probados. `Curso` usa el temario
    estático del servidor. `GET /api/ia-uso` declara la automedición (EX-18)
    como no disponible con 0 eventos.
  * **UI**: ruta `/copiloto` dentro de `Layout`, con panel reutilizable
    `CopilotoPanel` para oficina y mesa (selector de vista, proyecto en mesa,
    registro y entrada), catálogo filtrado por rol, estado sin LLM visible,
    hechos, aviso, texto en **plano** (`whitespace-pre-wrap`, sin
    `dangerouslySetInnerHTML`) y propuestas con «Aplicar»/«Descartar». Aplicar
    refresca las consultas; descartar no llama al servidor. Los errores
    (403 de rol, 404, 429, 502/504) se muestran con su código.
- **Modelo y dependencias**: migración `0019_ia_uso_ex17` (tabla `ia_uso`,
  RLS, grants, índice y `mediciones.capitulo`), `alembic check` sin deriva en
  test y dev; downgrade/upgrade probados; `terralia_db` intacta. No se añade
  ninguna dependencia (`PyYAML` no se usa), servicio, contenedor ni volumen;
  `Dockerfile` y `requirements.txt` no cambian. No hay seed de contrato: el
  módulo `copiloto_ia` ya existe en la 0004.
- **Tests**: `backend/tests/ia_soporte.py` (asientos, roles, semilla y
  respondedor determinista sobre el `LLMFalso` de EX-16), `test_copiloto.py`
  (catálogo, las 102 skills, hechos sellados, saneado, límites, Anthropic,
  `extraer_json`, mesa, trazas de uso y persistencia de capítulos) y
  `test_ia_seguridad.py` (401/403, matriz de roles, RLS entre asientos y de
  `ia_uso`, query ignorada, clave fuera de respuestas/logs/ledger/tabla,
  contexto libre 422, ledger y límites). Total **70 tests**.
- **Ajuste de una prueba de EX-08**: `test_ex08.py` fijaba que la IA «seguía
  fuera» con un 404 en `/api/ia/skill`. Al abrir EX-17 esa aserción queda
  obsoleta; el test pasa a comprobar que la ruta existe (200 sin LLM, con
  aviso) y que el panel de EX-08 sigue sin duplicar ni economía ni IA. Es el
  único cambio en aserciones de tests de paquetes anteriores y está motivado
  por la frontera del paquete.
- **Playwright**: `frontend/e2e/ex17.spec.ts` (spec 14, 3 tests): skill
  interceptada con propuestas, aplicación por la UI y verificación por API,
  descarte local sin alta, texto con `<script>` mostrado literal, cero
  errores de consola; degradación real sin LLM con hechos + aviso; 403 del
  delineante en Economía con mensaje claro. La siembra es por API autenticada
  y `seed_e2e.py` no cambia; `start-backend.sh` añade `ia_uso` a la limpieza y
  desactiva las variables `LLM_*` para que el camino degradado sea
  determinista. Suite **14 specs / 28 tests**.
- **Bloqueos documentados**: no hay proveedor LLM real en este host; el
  contrato se prueba con el servidor HTTP falso y el E2E intercepta
  `/api/ia/skill` en el camino con propuestas. Normativa/UrbaLex,
  organización y automedición quedan fuera (EX-18/19/20) y se responden con
  aviso, no con datos simulados.
- **Puerta**: `make check` (**1004 tests**), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, `terralia_db` intacta y Playwright 14 specs / 28 tests en
  verde. `README-OPS` y `.env.example` documentan `ia_uso`, 0019, cuota
  compartida, catálogo/permisos, propuestas efímeras, `/api/ia-uso`, prompts
  como datos y uso de IA del chat; sin claves reales.
- **Siguiente paquete**: EX-18 · Automedición IA, separado.

## Cierre de EX-18 (2026-10-23)

- **Especificación primero**: se escribieron `backend/tests/automedir_soporte.py`
  (dos asientos con los seis roles, tokens, planos PNG/JPEG/WebP/PDF/DXF
  sembrados por la API autenticada en `PLANOS_DIR`, proyecto sin plano, raster
  borrado y un **servidor de visión falso** que habla OpenAI-compatible con
  `image_url` y Gemini con `generateContent`/`inline_data`, registra la
  petición y permite respuesta válida, inválida, JSON ilegible, vacía, error y
  latencia), `test_automedir.py`, `test_automedir_seguridad.py` y
  `frontend/e2e/ex18.spec.ts` antes del servicio. Rojo real:
  `{"detail":"Not Found"}` (404) en `/api/ia/automedir` y en el estado; después,
  **62 tests nuevos** y suite de 1004 → **1066 tests**.
- **Derivación clean-room**: de `server.js:198-227` se re-derivaron el prompt
  de takeoff, el contrato JSON (`elementos`, `poligono`, `confianza`), la
  escala 0-1000, el máximo de elementos y los reintentos ante 503/429/timeout;
  de `server.js:2746-2779`, la ruta, la cuota compartida, la validación de la
  imagen, la rama OpenRouter con `image_url`, el respaldo Gemini, la traza de
  uso y los códigos (`IMAGEN_INVALIDA`, `IA_NO_CONFIGURADA`,
  `AUTOMEDIR_FALLO`); de `server.js:60-85` y `ia-skills.js:819-827`/`850-873`,
  la configuración de visión por tarea y el orden de proveedores; de
  `ia-skills.js:994-1025`, `completar` con imagen; de `server.js:91-99`, la
  cuota por usuario; de `server.js:2641-2698`, `/api/ia-uso`; de
  `assets/js/ia.js` y `api.js:39-40`, el clic explícito, la normalización
  0-1000 al lienzo, `origen:'ia'`/`confianza` y el timeout de 120 s; de
  `tests/openrouter.test.js:1-130`, `image_url`, el modelo de visión y la
  respuesta de elementos; de `tests/copiloto.test.js:83-88`, la sesión
  obligatoria; de `contratos.modulos.json:118-133`, el módulo
  `ia_automedicion`. La captura de canvas **no se porta**: la imagen la lee el
  servidor. El prompt es **dato de configuración** revisado en este cierre
  (`app/services/ia/prompts/vision.txt`).
- **Decisiones de adaptación**:
  * **Configuración**: variables propias `VISION_PROVIDER`
    (`openai`/`openrouter`/`gemini`), `VISION_API_KEY`, `VISION_BASE_URL`,
    `VISION_MODEL`, `VISION_TIMEOUT_SEGUNDOS` (120) y `VISION_MAX_TOKENS`
    (2400). No hay respaldo silencioso a `LLM_*`: el modelo de visión puede ser
    distinto y configurarlo no debe cambiar el chat ni su coste. Sin clave,
    `POST /api/ia/automedir` responde 501 `VISION_NO_CONFIGURADA` y el resto
    (incluido `/api/chat` y `/api/ia/skill`) sigue. `GET /api/ia/automedir`
    expone el estado sin clave.
  * **Proveedores**: OpenAI-compatible (`chat/completions` con bloque
    `image_url` en el último `user`), OpenRouter (mismo contrato más
    `provider.data_collection='deny'`) y Gemini directo
    (`/models/<modelo>:generateContent` con `inline_data`, clave en
    `x-goog-api-key` y `responseMimeType=application/json`). Se reutilizan
    `httpx2`, el entorno y `chat.consumir_cuota`; no se duplica el cliente HTTP
    ni la cuota. Reintentos acotados (3) ante 429/503/timeout.
  * **Imagen**: el servidor usa `mesa.obtener` + `mesa.obtener_plano` con RLS
    desde `PLANOS_DIR`. Solo PNG/JPEG/WebP; tope de 8 MB
    (`413 PLANO_DEMASIADO_GRANDE`). PDF y DXF → **415
    `PLANO_NO_AUTOMEDIBLE`**: se mantiene la decisión de EX-15 de no añadir
    rasterizador y no se usa `Pillow` (no se pinea). Sin plano →
    `400 PROYECTO_SIN_PLANO`; fichero ausente → `404 PLANO_NO_EXISTE`.
  * **Contrato de elementos**: forma única
    `{tipo:"area"|"longitud"|"recuento", etiqueta<=80, poligono:[[x,y],...],
    confianza:0..1|null}`; coordenadas enteras 0-1000 redondeadas y acotadas;
    `area` >= 3 puntos, `longitud` >= 2, `recuento` exactamente 1; máximo 60.
    Los inválidos se descartan y se cuentan en `descartados`. JSON ilegible,
    respuesta vacía o JSON sin `elementos` → **502 `VISION_NO_DISPONIBLE`**;
    `elementos: []` → 200 con `aviso`; no se inventan elementos. `buscar` ≤200
    viaja al prompt entrecomillado como dato, nunca como instrucción.
  * **`ia_uso`**: una fila por llamada real (éxito o fallo) con
    `vista='Mesa:IA'`, `skill='automedir'`, `llm=true`, proveedor/modelo,
    `propuestas` = válidos, `descartados`, `duracion_ms`, `ok` y `error` (solo
    código). Nunca imagen, prompt, respuesta cruda ni elementos.
    `resumen_asiento` separa automedición y `GET /api/ia-uso` deja de
    declararla `disponible:false`.
  * **Auditoría**: `POST /api/ia/automedir` **sí** se audita (llamada externa
    con coste), **sin** añadirlo a `RUTAS_CONSULTA_POST`: el ledger deja
    `intent`+`result` con módulo `ia_automedicion` y solo `duracion_ms`. Los GET
    de estado y de uso no se auditan.
  * **Permisos**: `get_tenant_context` y los seis roles del asiento (la vista
    `Mesa:IA` está disponible para todos). Proyecto ajeno, inexistente o mal
    formado → 404 `PROYECTO_NO_EXISTE`; plataforma sin asiento → 403.
  * **Cuota y límites**: la misma ventana de 60 s por usuario del chat
    (`LLM_LIMITE_MIN`); solo consume si hay configuración y tras validar
    cuerpo, proyecto y plano. Cuerpo 16 KB (`413
    AUTOMEDIR_DEMASIADO_GRANDE`), `buscar` 201 → 422, rate limit de ruta
    `slowapi` (deshabilitado en test) y `UVICORN_WORKERS=1` documentado.
  * **UI**: `PanelAutomedir` en `/mesa` con el proyecto abierto, `buscar`
    opcional, estado de visión, botón explícito «Automedir plano», aviso de
    que solo sale la copia renderizada tras el clic y de que el fichero
    original no sale del servidor, y errores claros (415, 501, 413, 429,
    502/504). «Aplicar» crea la medición con el PUT existente de la mesa
    (`origen:'ia'`, `confianza`, coordenadas escaladas solo para pintar) y
    refresca la tabla; «Descartar» no guarda nada. Texto plano, sin captura de
    canvas y sin `dangerouslySetInnerHTML`.
  * **Ajuste necesario en la mesa**: al añadir un hermano más al bloque de la
    mesa, las `key` de `PanelCad` y del nuevo panel coincidían cuando había
    plano (`${proyecto.id}-${archivo}`), lo que hacía que React duplicara los
    paneles y rompiera el `uncheck` de capas de EX-11. Se prefijaron las keys
    (`cad-`, `lienzo-`, `automedir-`); es el único cambio en código de un
    paquete anterior y está motivado por la frontera del paquete.
- **Modelo y dependencias**: sin migración (0019 sigue siendo head), sin tabla
  nueva y sin columnas; `alembic check` sin deriva en test y dev; `terralia_db`
  intacta. No se añade ninguna dependencia (`Pillow` no se usa), servicio,
  contenedor ni volumen; `Dockerfile` y `requirements.txt` no cambian. El
  módulo `ia_automedicion` ya existe en la 0004 y `/api/ia/automedir` resuelve
  ese módulo (los prefijos `/api/ia/skill` y `/api/ia/skills` siguen
  resolviendo `copiloto_ia`).
- **Tests**: `automedir_soporte.py` (asientos, roles, planos por API y visión
  falsa), `test_automedir.py` (OpenAI/OpenRouter/Gemini, bytes y MIME leídos en
  servidor, saneado, máximos, JSON inválido/vacío, `buscar`, sin plano,
  PDF/DXF, raster grande, 501, estado, timeout, traza `ia_uso`, `/api/ia-uso` y
  `revisar-automedicion`) y `test_automedir_seguridad.py` (401/403, matriz de
  roles, RLS, query ignorada, cuerpo cerrado, clave e imagen fuera de
  respuestas/logs/ledger/tabla, auditoría, cuerpo/buscar/raster y cuota).
  Total **62 tests**.
- **Playwright**: `frontend/e2e/ex18.spec.ts` (spec 15, 3 tests): siembra por
  API autenticada, `POST /api/ia/automedir` interceptado con 200 sintético,
  elementos pintados, aplicación por la UI verificada por API con
  `origen:'ia'`/`confianza`, descarte sin alta y cero errores de consola; 501
  real con aviso claro; PDF real con 415 y aviso claro. `start-backend.sh`
  añade `VISION_*` al `unset` para que el 501 sea determinista; `seed_e2e.py`
  no cambia. Suite **15 specs / 31 tests**.
- **Bloqueos documentados**: no hay proveedor de visión real en este host; el
  contrato se prueba con el servidor HTTP falso y el E2E intercepta la ruta.
  La rasterización de PDF/DXF no se prueba porque se decide no portarla: el
  camino degradado es el 415 y la medición manual.
- **Puerta**: `make check` (**1066 tests**), `make lint`,
  `scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
  test y dev, `terralia_db` intacta y Playwright 15 specs / 31 tests en verde.
  `README-OPS` y `.env.example` documentan `VISION_*`, el 501 sin clave, los
  límites de raster/PDF-DXF, la traza `ia_uso` de automedición, la auditoría,
  la cuota compartida, `/api/ia-uso`, la ausencia de servicio/volumen/
  dependencias y la ausencia de captura en cliente; sin claves reales.
- **Siguiente paquete**: EX-19 · UrbaLex y evidencias, separado.

## Cierre de EX-19 (2026-10-23)

**Derivación.** El comportamiento se re-derivó de `legacy/server.js`
(UrbaLex, evidencias, enlace y geo), `assets/js/urbalex.js`,
`urbalex-enlace.js`, `dossier.js`, `oficina.js`, `app.html` y
`tests/test_urbalex_ficha.js`; no se copió código. El prompt del redactor y el
del normalizador son **datos de configuración** revisados en este cierre
(`backend/app/services/urbalex/prompts/`).

**Decisiones del paquete.**

- **Configuración y transporte.** Variables de entorno solo para URLs/claves:
  `URBALEX_BASE_URL`, `OBRA_URBALEX_COMPLETO_URL`, `TERRAL_BASE_URL`,
  `TERRAL_CODIGO`, `PAPERLESS_URL`, `PAPERLESS_TOKEN` y `GOTENBERG_URL`. Los
  timeouts (salud 15 s, consulta 30 s, vigencia 45 s, certificado 60 s,
  descarga 30 s) y la concurrencia (2 activos + cola 20) son **constantes de
  módulo**, no variables de entorno, para que el contrato sea determinista.
  `httpx2` sin redirecciones, solo `http(s)`, sin credenciales embebidas y con
  tope de 4 MB. La allowlist es explícita; cualquier otra ruta bajo
  `/api/urbalex` responde 404 `RUTA_URBALEX_INVALIDA` sin llamar al sidecar.
  Sin `URBALEX_BASE_URL`, todo `/api/urbalex/*` responde 503
  `URBALEX_NO_CONFIGURADO`; con la cola llena, 503 `URBALEX_SATURADO`.
- **Rutas portadas.** `health`, `sentinel/status`, `official/norms`,
  `chat_decide`, `official/verify`, `official/certificates`,
  `certificates/{id}.{html|json}`, `respuesta` y `consulta`. Se portan **las
  dos rutas de redacción**: el redactor grounded vive en el servidor y no se
  proxyfica la respuesta cruda. El HTML de certificados se sirve con CSP
  `sandbox; default-src 'none'` y los enlaces se reescriben a
  `/api/urbalex/certificates/`.
- **Redactor.** Reutiliza `chat.configuracion_llm`, `chat.completar` y
  `chat.consumir_cuota`, sin duplicar cliente ni cuota. Temperatura 0, 900
  tokens y 60 s; máximo 10 unidades con extracto ≤3500. Si no cita ninguna
  unidad entregada, `citacion_valida:false` y no se muestra texto. Toda
  respuesta termina en «Requiere revisión por el arquitecto responsable.»
  (se añade si el modelo lo omite). Sin LLM, `POST /respuesta` responde 503
  `RESPUESTA_NO_CONFIGURADA` y `POST /consulta` responde 200 con las fuentes y
  un `aviso` explícito; la abstención del sidecar se muestra tal cual. Un fallo
  del redactor en `/consulta` (cuota, timeout o proveedor) tampoco tumba la
  consulta: se devuelven las fuentes con el `aviso` y el código.
- **Evidencias y migración 0020.** Tabla `evidencias` con RLS por asiento,
  grants `SELECT/INSERT/UPDATE/DELETE` para `terralia_app` (sin `TRUNCATE`),
  índices `(asiento_id, creado_en, id)`, `(expediente_id)` y
  `(asiento_id, expediente_id)`, y downgrade probado. Columnas: tipo, anclas a
  expediente/obra/modelo IFC/GUID, norma/artículo, `certificado_id`, `resumen`
  ≤300, `payload` JSONB ≤64 KB, `revision`, `generacion`, `dossier`, `archivo`
  ≤32 KB. `payload` solo con lista blanca (pregunta, abstención, estado,
  confianza, verificación, derogación, afectaciones, `checked_at`, avisos y
  fuentes con URL solo `https`); nunca la respuesta cruda del sidecar.
  **No se crea `urbalex_uso`**: la consulta extractiva no es IA generativa;
  solo la llamada real al redactor se traza en `ia_uso`
  (`vista='UrbaLex'`, `skill='redactor'`) y `GET /api/ia-uso` añade la función
  `normativa`. La revisión `pendiente_revision` se **deriva** comparando
  `generacion` con `sentinel/status` (caché 5 min, última conocida si el
  sidecar cae); solo se guardan `vigente`/`revisada`.
- **Paquete y dossier.** `obra-paquete/1` exporta las evidencias del
  expediente (sin asiento, usuario, archivo externo ni secretos) y la
  importación las crea con dedupe por id, ancladas al expediente/proyecto
  destino; si el id existe en otro asiento, se usa un UUID derivado estable.
  El dossier PDF incluye de forma aditiva las evidencias `dossier=true` del
  expediente enlazado (texto plano, sin HTML crudo y con el aviso de no
  certificación administrativa).
- **Geo/Terral.** `/api/geo/consulta` se porta como proxy Terral (no UrbaLex),
  con cuerpo cerrado `{x,y,zoom?,capa?}`, coordenadas finitas (400
  `COORDENADAS_INVALIDAS`), 503 `GEO_NO_CONFIGURADO`, 502
  `GEO_NO_DISPONIBLE` y 504 `GEO_TIMEOUT`. Es consulta pura: se añadió a
  `RUTAS_CONSULTA_POST` y no escribe ledger.
- **Enlace.** `GET /api/enlaces/urbalex` exige sesión, solo entrega `{ok,url}`
  con `OBRA_URBALEX_COMPLETO_URL` válida y responde 501
  `ENLACE_NO_CONFIGURADO` si falta. Nunca se sirve desde JS estático.
- **Permisos.** `get_tenant_context`; los seis roles del asiento consultan y
  gestionan evidencias; plataforma sin asiento → 403; `?asiento=` ignorado;
  RLS impide ver filas ajenas y las anclas ajenas responden 404.
- **Auditoría.** `POST /api/evidencias`, `PUT/DELETE /api/evidencias/{id}`,
  `POST /api/evidencias/{id}/archivo`, `POST /api/urbalex/official/certificates`,
  `POST /api/urbalex/consulta` y `POST /api/urbalex/respuesta` se auditan con
  módulo `urbaLex` y solo `duracion_ms`; los GET no. El DELETE sin
  `X-Confirmar: SI` deja el 428 en el ledger.
- **UI.** Ruta `/normativa` con pestañas Chat, Consulta, Vigencia,
  Certificados, Jurisprudencia, Evidencias y Estado; texto plano, sin
  `dangerouslySetInnerHTML`; estado del servicio, abstención y fuentes
  visibles, certificados con avisos y visor HTML en iframe `sandbox`, revisión
  derivada, dossier y borrado con confirmación. El enlace «Última consulta
  citada» del expediente es condicional (solo `tipo='consulta'`, la más
  reciente) y no toca la lógica de UrbaLex.
- **Archivo histórico.** `POST /api/evidencias/{id}/archivo` usa Gotenberg
  (HTML→PDF) y Paperless (etiquetas y subida). Sin las tres variables responde
  501 `ARCHIVO_NO_CONFIGURADO`; cualquier fallo, 502 `ARCHIVO_FALLIDO`. No se
  simula.

**Modelo y migración.** La única migración es la **0020** (`evidencias`), que
no edita 0004…0019. `alembic check` sin deriva en `terralia_test` y
`terralia_dev`; `terralia_db` no se ha tocado. `terralia_dev` y
`terralia_test` quedan en la 0020.

**Tests.** `urbalex_soporte.py` (dos asientos, seis roles, semilla por API y
sidecar UrbaLex falso con health/sentinel/norms/chat_decide/verify/
certificates/respuesta/consulta y estados de error, timeout, saturación, JSON
ilegible y latencia; Paperless y Gotenberg falsos), `test_urbalex.py` (contrato,
allowlist, validaciones, timeouts, concurrencia, extractiva, abstención,
redacción con/sin LLM, citas, certificados, enlace y geo),
`test_evidencias.py` (CRUD, filtros, anclas, revisión derivada, dossier,
payload acotado, paquete con dedupe, dossier PDF y archivo),
`test_urbalex_seguridad.py` (401/403, matriz de roles, RLS, `?asiento=`,
cuerpos cerrados, allowlist/SSRF, secretos fuera de respuestas/cabeceras/logs/
ledger/tabla, auditoría, gate, geo sin ledger) y `test_urbalex_ficha.py` (port
del selector de última consulta y selección pura sin sidecar). **142 tests
nuevos**; `make check` pasa de 1066 a **1208**.
**Playwright**: `frontend/e2e/ex19.spec.ts` (spec 16, 4 tests): consulta con
fuentes y abstención, guardado y listado, revisión derivada, dossier, gate
428/200, enlace desde el expediente, degradación 503 sin sidecar, certificado
con visor sandbox y archivo 501, vigencia derogada y jurisprudencia con
cobertura limitada, y cero errores de consola (solo se excluyen los HTTP
esperados y el bloqueo de scripts del iframe sandbox).
`start-backend.sh` añade `URBALEX_*`, `OBRA_URBALEX_COMPLETO_URL`,
`TERRAL_*`, `PAPERLESS_*` y `GOTENBERG_*` al `unset` y vacía `evidencias`;
`seed_e2e.py` no cambia. Suite **16 specs / 35 tests**.

**Bloqueos documentados.** No hay sidecar UrbaLex, Terral, Paperless,
Gotenberg ni CENDOJ reales en este host. El contrato se prueba con los
servidores falsos y el E2E intercepta las rutas externas; la validación real
queda pendiente en un host que los tenga. La búsqueda CENDOJ se limita al
listado público de primera página y sin descarga masiva, como el legacy.

**Puerta.** `make check` (**1208 tests**), `make lint`,
`scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
test y dev, `terralia_db` intacta y Playwright **16 specs / 35 tests** en
verde. `README-OPS` y `.env.example` documentan `URBALEX_*`,
`OBRA_URBALEX_COMPLETO_URL`, timeouts/concurrencia, 503/501, `/api/enlaces/
urbalex`, `/api/geo/consulta`, tabla/RLS de evidencias, gate, Paperless/
Gotenberg opcionales, CENDOJ con cobertura limitada, redactor grounded,
`/api/ia-uso` normativa y paquete/dossier con evidencias; sin claves reales.
Sin dependencias, servicios, volúmenes ni cambio de `Dockerfile`.

**Siguiente paquete**: EX-20 · Organización (Grok), separado.

## Cierre de EX-20 (2026-10-23)

**Derivación.** El comportamiento se re-derivó de `legacy/organizacion.js`,
`legacy/bucle-terralia.js`, `legacy/tests/organizacion.test.js`,
`legacy/tests/organizacion-estres.test.js`, `legacy/ia-skills.js`
(`CAMPOS_PROPUESTA`, `sanearPropuesta`, Responses API y `investigar`),
`legacy/server.js` (rutas y `/api/ia-uso`), `legacy/assets/js/organizacion.js`,
`legacy/contratos.modulos.json`; no se copió código. Las instrucciones de las
investigaciones, el boletín y el saneado de leads son **datos de configuración**
revisados en este cierre
(`backend/app/services/organizacion/prompts/`).

**Decisiones del paquete.**

- **Runner y colas.** El plan pedía un worker Arq con colas por asiento, pero
  el host no tiene Arq ni Redis y no se añaden servicios. Decisión: runner
  **en proceso** (hilo daemon con su propio bucle asíncrono y su propia sesión
  RLS) con la cola y el lock en PostgreSQL. `org_ciclos` tiene un índice único
  parcial por asiento para `estado='en_curso'`: un segundo ciclo responde 409
  `CICLO_EN_CURSO`. `latido` se actualiza al cerrar cada departamento; un ciclo
  con más de 30 min sin latido se marca `interrumpido` al lanzar el siguiente
  (recuperación tras reinicio incluida). La bandeja no se reescribe entera:
  cada propuesta es un INSERT con índice único parcial y lock de fila de
  `org_estado`, así que 20 escritores concurrentes no duplican ni pierden
  nada. El CLI `backend/scripts/organizacion_bucle.py` puede ejecutarse desde
  cron/systemd. No se inventan eventos `BUCLE` en el ledger.
- **Departamentos.** La cifra verificada es **10**, no 9: `secretaria`,
  `gestion`, `contable`, `oportunidades`, `proyectos`, `normativa`,
  `investigacion`, `observatorio`, `prensa` y `oficina-bim`. El décimo lo
  exige `tests/organizacion.test.js` y revisa las mesas de obra
  (`Mesa:Med`/`Mesa:IA`) por proyecto.
- **Modelo y migración 0021.** `org_ciclos`, `org_bandeja`, `org_estado` y
  `org_uso`. **No se crea `org_patrones`**: los patrones se derivan de la
  bandeja al leer (persistirlos duplicaría la fuente de verdad y quedarían
  obsoletos). `org_estado` es el equivalente justificado: ajustes humanos,
  últimas ejecuciones por tarea e historial con quién cambió la cadencia.
  Se añade `origen` nullable a `tareas`, `actas`, `ordenes`, `lecciones`,
  `licencias` y `encargos`; sin esa columna, aplicar una propuesta y borrarla
  después perdería la traza. JSONB acotados; RLS por asiento; `terralia_app`
  con `SELECT/INSERT/UPDATE/DELETE` y sin `TRUNCATE`; índices y retención
  (60 ciclos, 500 propuestas conservando pendientes); downgrade probado.
- **Cadencias, lock y presupuesto.** `ciclo`/`diaria`/`semanal` con día local
  Europe/Madrid y ventana semanal de 6,5 días. `ORG_MAX_LLAMADAS` (30) y
  `ORG_MAX_EXPEDIENTES` (5) se leen por ciclo; lo que no cabe queda
  `aplazada` con `PRESUPUESTO_AGOTADO` (o `CUOTA_LLM`) y **no** se marca como
  ejecutado. El lock de 30 min con liveness y la recuperación del ciclo
  huérfano se prueban en `test_organizacion_worker.py`.
- **Grok/xAI.** Cliente dedicado en `services/organizacion/grok.py` con la
  **Responses API** (`/responses`), `web_search`/`x_search`, anotaciones
  `url_citation` y `citations`; `sinFuentes` cuando no hay ninguna fuente.
  `XAI_API_KEY`, `XAI_BASE_URL` (defecto `https://api.x.ai/v1`) y
  `XAI_MODEL` (defecto `grok-4.7`). Reutiliza `httpx2` y la cuota del chat; no
  duplica el cliente. Las skills usan Grok si existe; sin Grok, el respaldo
  `LLM_*` (sin búsquedas); sin ningún LLM, solo hechos deterministas. Sin
  Grok, las investigaciones se omiten con `SIN_GROK` y el ciclo sigue. Las
  claves y URLs internas no salen en respuestas, cabeceras, logs, ledger ni
  `org_uso`.
- **Bandeja.** Estados `pendiente|aplicada|descartada`; dedupe contra
  registros existentes (ignorando tareas hechas) y contra pendientes; 500 en
  almacenamiento y 150 en el resumen. «Aplicar» revalida contra las tablas
  actuales, crea el registro con `origen=organizacion:<dep>` y `registroId`;
  «Descartar» no escribe. Doble decisión → 409 `PROPUESTA_YA_DECIDIDA`;
  propuesta invalidada → 409 `PROPUESTA_YA_NO_VALIDA`; inexistente → 404.
  `encolar_externo` es una función de servicio para EX-21, sin ruta HTTP.
- **Aprendizaje.** Umbrales del legacy (≥10 decisiones, ≥70 % estrella, <20 %
  ruido, deriva ≥25 puntos con ≥5 decisiones por ventana de 30 días, ≥10
  pendientes, ≥7 días de media, máximo 12 y progreso 0–10). La organización
  recomienda; el clic humano (`subir`/`bajar`) cambia la cadencia con topes,
  404 `TAREA_NO_EXISTE`, 400 `DIRECCION_INVALIDA` y traza de quién.
- **Permisos.** Los seis roles leen; `estudio`/`gestor` lanzan ciclos y ajustan
  cadencias (con `ORG_PERMITIR_PILOTOS=1` cualquier rol del asiento puede
  lanzar, nunca cambiar cadencia); plataforma sin asiento → 403; `?asiento=`
  ignorada; RLS entre asientos.
- **Auditoría y transparencia.** `POST /api/organizacion/ciclo`,
  `POST /api/organizacion/cadencia` y `POST /api/organizacion/bandeja/{id}`
  se auditan con módulo `organizacion` y solo `duracion_ms`; los GET no. Cada
  ciclo deja una fila en `org_uso` (motor, llamadas, propuestas, errores, ms,
  ok) y `GET /api/ia-uso` incluye `organizacion` con esos conteos reales.
- **Copiloto.** `Organizacion` sale de `VISTAS_NO_PORTADAS` y devuelve hechos
  reales (departamentos, estado del ciclo, bandeja pendiente, boletín y
  aprendizajes) vía `servicios/organizacion/servicio.resumen_para_copiloto`.
  Las vistas que siguen sin portar son `Normativa` y `Mesa:Terral`.
- **UI.** Ruta `/organizacion` con organigrama, boletín (PDF reutilizando
  `POST /api/pdf` con `documento:"boletin"` y voz Web Speech opcional),
  bandeja con filtros y aplicar/descartar, cadencia con traza, detalle del
  ciclo con hechos/fuentes/errores y estados «sin Grok», «sin LLM», «ciclo en
  curso», 409/403. Texto plano, sin `dangerouslySetInnerHTML`; enlaces solo
  `http(s)`; ni claves ni URLs internas en el cliente.

**Tests.** `organizacion_soporte.py` (dos asientos, seis roles, semilla por
API y servidor xAI falso con `web_search`/`x_search`, `output_text`,
anotaciones, `citations`, JSON de propuestas y boletín; error, timeout, JSON
ilegible, sin fuentes y latencia), `test_organizacion.py` (10 departamentos,
ciclo completo, boletín, fuentes, prensa solo con clientes-empresa, lead
anclado, sin importes, dedupe, cadencias, presupuesto, sin Grok, fallo del
proveedor, lock, 20 `encolar_externo` concurrentes, bandeja de 200, aprendizaje,
cadencia humana, estado corrupto, `oficina-bim`, IA-uso y copiloto),
`test_organizacion_seguridad.py` (401/403, matriz de roles, RLS, `?asiento=`,
cuerpos cerrados, límites, códigos, lock, auditoría, secretos fuera de
respuestas/cabeceras/logs/ledger/`org_uso` y no llamada a xAI con entrada
inválida) y `test_organizacion_worker.py` (dos asientos en paralelo,
recuperación por liveness, no recuperación de un ciclo vigente y retenciones).
**41 tests nuevos**; `make check` pasa de 1208 a **1249**.
**Playwright**: `frontend/e2e/ex20.spec.ts` (spec 17): ciclo real sin LLM con
boletín, cadencia con traza y detalle; bandeja interceptada con
aplicar/descartar, 409 y 403; degradación sin Grok; cero errores de consola
(excluyendo los HTTP esperados). `start-backend.sh` añade `XAI_*`, `ORG_*` e
`IA_SOLO_EEE` al `unset` y vacía `org_*`; `seed_e2e.py` no cambia.

**Bloqueos documentados.** No hay proveedor xAI/Grok real ni Arq/Redis en este
host. El contrato se prueba con el servidor xAI falso y el E2E intercepta las
respuestas de la organización; el runner y el lock sí se prueban contra
PostgreSQL. Las búsquedas web/X reales quedan pendientes en un host con
`XAI_API_KEY` y salida a internet. No se simula un worker Arq.

**Puerta.** `make check` (**1249 tests**), `make lint`,
`scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
test y dev, `terralia_db` intacta y Playwright **17 specs / 38 tests**. `README-OPS` y `.env.example` documentan
runner/colas, `XAI_*`, `ORG_*`, lock y presupuesto, 409/403, `org_*`/RLS,
`org_uso` y `/api/ia-uso`, bandeja aplicar/descartar, aprendizaje y cadencia
humana, boletín PDF, UI y límites; la línea de «no portados» queda corregida.
Sin dependencias, servicios, volúmenes ni cambio de `Dockerfile`.

**Siguiente paquete**: EX-21 · Agentes (orquestador), separado.

## Cierre de EX-21 (2026-10-23)

**Derivación.** El comportamiento se re-derivó de `legacy/agentes.js`,
`legacy/tools/agentes.js`, `legacy/tests/agentes.test.js` (sin el bloque MCP,
que es EX-22), `legacy/server.js` (rutas `/api/agentes/*`, carga de
`deploy/subencargados.json` y `proveedorPermitido`), `legacy/deploy/
subencargados.json` y `legacy/contratos.modulos.json`; no se copió código. Los
presets de ámbitos, las instrucciones de las skills y el registro de
subencargados son **datos de configuración** revisados en este cierre
(`backend/app/services/agentes/presets.py` y
`backend/app/services/ia/subencargados.json`).

**Decisiones del paquete.**

- **Autenticación de agente.** Token `obra_ag_<base64url(24 bytes)>`. Se
  guarda solo `hash = sha256(sal + ":" + token)` y la sal; el valor se muestra
  una vez. La verificación se hace en una sesión corta con el **rol
  propietario** (`terralia_user`), porque el token no tiene asiento hasta
  resolverse y la tabla `agentes` tiene RLS. Se proyectan solo las columnas
  necesarias y se compara con `hmac.compare_digest` (tiempo constante). El
  número de agentes activos está acotado (50 por asiento), así que el recorrido
  es O(n) acotado y no se guardan prefijos del token. Se descartó una función
  `SECURITY DEFINER` con `pgcrypto`: añadía una extensión y superficie sin
  mejorar el modelo. `ultimo_uso` se actualiza con un
  `UPDATE` condicional como máximo una vez por minuto. La revocación es
  inmediata: la fila revocada se excluye en cada verificación. No se exponen
  `hash` ni `sal` en ninguna respuesta.
- **Contrato y migración 0022.** Módulo `agentes` con prefijo `/api/agentes`,
  autonomía 1, `gate_humano_borrado=false` y orden **14**; `plataforma` pasa a
  15. Así la auditoría resuelve `agentes` y no `plataforma` (probado). No se
  editó 0004…0021.
- **Ámbitos.** Presets del legacy sin ampliaciones: `Panel`, `Captar trabajo`,
  `Obra y expedientes`, `Economía`, `Equipo IA`, `Normativa e IA`, `Aprender y
  guías`, `Mi estudio`, `Sistema`. `Mesa:*` cubre todas las vistas de mesa y
  `Mesa:<vista>` solo una. `Vigilancia`, `DatosEstudio` y `Trazas` solo con
  ámbito explícito (`Sistema` incluye `Trazas`). Cada ámbito se valida contra
  `catalogo.vista_existe`. **Divergencia documentada**: `GET /api/agentes/
  skills` expande `Mesa:*` a todas las vistas de mesa; el legacy no lo hacía,
  lo que dejaba un ámbito que autorizaba ejecutar pero ocultaba el catálogo.
- **Rol y datos.** El asiento no tiene rol. Decisión: el agente ejecuta con el
  rol efectivo **mínimo** (`operator`) y `interno=False`; el ámbito solo
  restringe más. `DatosEstudio`/`Vigilancia`/`Estudio` responden 403
  `SOLO_ESTUDIO_TITULAR` y `Economia`/`Honorarios`/`PanelPrecio` 403
  `ROL_SIN_ACCESO`, aunque el token tenga el ámbito. Se descartó heredar el
  rol del «titular» del asiento: no hay un titular definido y el token no debe
  conceder datos internos. Las horas se leen del asiento completo (el agente
  no es una persona), siempre con RLS. La matriz de vistas internas y el
  aislamiento entre asientos se prueban.
- **Rutas y cuerpos.** `GET /yo`, `GET /skills`, `POST /skill`, `GET/
  organizacion`, `GET /cad`, `GET /proyectos`, `POST /skill-mesa`, `POST/
  freecad`, `GET /freecad/{id}` y `POST /normativa`; cualquier otra ruta con
  token válido responde 404 `RUTA_AGENTE_INVALIDA` (sin token, 401). Cuerpos cerrados (`extra="forbid"`),
  tope 16 KB (`AGENTE_DEMASIADO_GRANDE`), 422 `AGENTE_INVALIDO`, IDs
  validados, `?asiento=` ignorada. No hay rutas HTTP de alta/revocación: el CLI
  es el camino sancionado. Códigos: 401 `TOKEN_INVALIDO` con
  `WWW-Authenticate: Bearer`, 403 `FUERA_DE_AMBITO`, 429 `CUOTA_AGENTE`/
  `CUOTA_FREECAD_AGENTE`/`CUOTA_LLM`, 404 `VISTA_INVALIDA`/`SKILL_INVALIDA`/
  `PROYECTO_NO_EXISTE`/`MODELO_NO_ENCONTRADO`/`EXPEDIENTE_NO_EXISTE`, 400
  `PROYECTO_REQUERIDO`/`ENTRADA_REQUERIDA`/`REGISTRO_REQUERIDO`/
  `CONSULTA_INVALIDA`/`PARAMETROS_INVALIDOS`/`ESCALA_NO_CALIBRADA`/
  `SIN_PARTIDAS`, 501 `FREECAD_NO_DISPONIBLE` y 503 `URBALEX_NO_CONFIGURADO`/
  `IA_SOLO_EEE`.
- **Propuestas y mesa.** Las propuestas se sanean con
  `ia.propuestas.CAMPOS_PROPUESTA` y se encolan con
  `organizacion.bandeja.encolar_externo`, `origen=agente:<id>` y
  `departamento="agente"`. La respuesta al agente lleva `propuesta: []`,
  `aBandeja` y `detalleBandeja`; nada se aplica solo. **Exclusión
  documentada**: los capítulos de `skill-mesa` (`col='partidas-capitulo'`) no
  se encolan; ampliar `org_bandeja` habría exigido una migración de EX-20 y
  una nueva rama de `decidir`/UI. `skill-mesa` con proyecto ajeno/inexistente
  responde 404 `PROYECTO_NO_EXISTE` (RLS; no se filtra la existencia).
- **Cuotas.** 30 llamadas/min por token y 3 modelos FreeCAD/hora por agente, en
  memoria por proceso (`UVICORN_WORKERS=1`), como la cuota del chat. La ventana
  LLM compartida usa la clave `agente:<id>` sin duplicarla. No se añade Redis.
- **FreeCAD, CAD y proyectos.** Se reutilizan `freecad.generar_modelo`/
  `obtener_modelo`, `cad_dxf.estado_dxf`, `freecad.estado` y `mesa.listar/
  obtener`; no se leen ficheros de `data/freecad` ni `data/proyectos`. Sin
  `freecadcmd`, `POST /api/agentes/freecad` responde **501**
  `FREECAD_NO_DISPONIBLE` (el legacy usaba 503; divergencia documentada). El
  modelo pertenece al asiento y `GET /freecad/{id}` de otro asiento responde
  404. `expedienteId` se resuelve por `Expediente.obra_id`; si no hay enlace,
  es `null` (nunca inventado).
- **Normativa.** Se porta como wrapper del servicio EX-19
  (`services/urbalex/consulta.py`, extraído de la ruta de usuario): consulta
  allowlisted, abstención y redactor grounded, sin proxy crudo. Exige ámbito
  `Normativa`; `expedienteId` se valida con RLS (404 `EXPEDIENTE_NO_EXISTE`);
  sin sidecar 503 `URBALEX_NO_CONFIGURADO`; sin claves en la respuesta.
- **Guardia EEE.** Variable canónica `IA_SOLO_EEE` con alias legacy
  `OBRA_IA_SOLO_EEE`. Registro saneado embebido en
  `backend/app/services/ia/subencargados.json` (sin claves, URLs internas ni
  datos personales); `SUBENCARGADOS_PATH` permite sustituirlo. Con la guardia
  activa solo `eee is True`; `"parcial"` no cuenta. Es **global**: chat
  (`LLM_*`), visión (`VISION_*`), organización (`XAI_*` y respaldo `LLM_*`) y
  redactor UrbaLex. Sin proveedor EEE se degrada sin llamar al proveedor:
  chat/visión/redactor directo 503 `IA_SOLO_EEE`, skills 200 con hechos y
  aviso, organización con hechos. Registro ausente/ilegible → fail-closed. La
  clave no sale en respuestas, cabeceras, logs, ledger ni `agentes_uso`.
- **Transparencia y auditoría.** Cada llamada autenticada (GET y POST) deja una
  fila en `agentes_uso` (agente, asiento, método, ruta, estado, duración,
  vista/skill, `llm`, propuestas, descartados, error); nunca token, hash, sal,
  cuerpo, hechos ni texto. Se descartó añadir `ia_uso.agente_id`: el ledger
  solo audita métodos mutantes y no resuelve tokens de agente, así que una
  tabla propia cubre también los GET y no mezcla el uso humano. Los POST
  siguen en el ledger con módulo `agentes`; `GET /api/ia-uso` añade la función
  `agentes` y `subencargados` con `guardiaEEE: {activa}`. Las llamadas con token
  inválido no se atribuyen a un asiento y no escriben `agentes_uso`; el 401 no
  revela si el token existió.
- **UI y CLI.** No hay vista `/agentes`: el legacy tampoco la tenía y el alta
  es una operación de administración. `backend/scripts/agentes_cli.py` porta
  `crear`, `listar`, `revocar` y `ambitos` (añadir/quitar); resuelve el código
  de asiento a UUID, imprime el token una vez por stdout y nunca en logs. La
  suite Playwright sigue en **17 specs**; no se añadió `ex21.spec.ts`.

**Migración 0022.** `agentes` (nombre, ámbitos JSONB acotado, sección, sal,
hash, `ultimo_uso`, revocado/revocado_en) y `agentes_uso` (traza por llamada).
RLS por asiento; `terralia_app` con `SELECT/INSERT/UPDATE/DELETE` y sin
`TRUNCATE`; índices por asiento/creado y asiento/revocado; checks de tamaño y
de hash/sal. Retención: revocados 365 días (poda desde el CLI) y 5.000 filas
de uso por asiento (`podar_uso`). El contrato se sembró en la misma migración
con `agentes` orden 14 y `plataforma` 15. `alembic check` sin deriva en test y
dev; downgrade probado; `terralia_db` intacta.

**Tests.** `agentes_soporte.py` (dos asientos, seis roles, tokens de agente,
semilla de oficina/mesa/proyecto, `freecadcmd` falso y LLM falso con
propuestas), `test_agentes.py` (401/ámbitos/propuestas a bandeja/aislamiento/
cuotas/FreeCAD/mesa/organización/normativa/ciclo lento + propuesta
concurrente), `test_agentes_seguridad.py` (secretos fuera de todo, cuerpos
cerrados y topes, `?asiento=` ignorada, RLS, revocación inmediata, ámbito que
no amplía rol, entrada inválida sin LLM, auditoría y `agentes_uso`, contrato,
`ultimo_uso` y no escritura en colecciones), `test_eee.py` (variable/alias,
registro válido/ausente/ilegible, `"parcial"`, chat/skills/visión/
organización/UrbaLex, degradación y `ia-uso` con subencargados) y
`test_agentes_cli.py` (crear/listar/revocar/ámbitos, token una vez, errores sin
token). **52 tests nuevos + 3 casos de contrato**; `make check` pasa de 1249 a **1304**.

**Bloqueos documentados.** No hay proveedor EEE real ni `freecadcmd` en este
host; el contrato se prueba con LLM/visión/xAI falsos y el binario FreeCAD
falso. MCP (`mcp/servidor.js`, `tools/list`, `tools/call`) es EX-22 y no se
implementa. La validación con un proveedor EEE real y FreeCAD real queda
pendiente en un host que los tenga.

**Puerta.** `make check` (**1304 tests**), `make lint`,
`scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en test
y dev, `terralia_db` intacta y Playwright **17 specs / 38 tests**. `README-OPS`
y `.env.example` documentan tokens/CLI, ámbitos, rol efectivo, rutas, cuotas,
FreeCAD 501, normativa, `IA_SOLO_EEE`/registro, `agentes_uso`/`ia-uso`, RLS y
límites. Sin dependencias, servicios, volúmenes ni cambio de `Dockerfile`.

**Siguiente paquete**: EX-22 · MCP, separado.

## Cierre de EX-22 (2026-10-23)

**Derivación.** El comportamiento se re-derivó de `legacy/mcp/servidor.js`
(transporte stdio, JSON-RPC, las 12 herramientas y sus esquemas) y del bloque
MCP de `legacy/tests/agentes.test.js` (`initialize`,
`notifications/initialized`, `tools/list`, `tools/call`, `x/y` → -32601 y
`spawn` con `TERRALIA_URL`/`TERRALIA_TOKEN`); no se copió código. Las rutas de
destino son las de EX-21 (`/api/agentes/*`), sin reimplementar la lógica.

**Decisiones del paquete.**

- **Transporte.** stdio, JSON-RPC 2.0, **una línea por mensaje** (UTF-8), que
  es el framing del protocolo MCP para stdio. El proceso lo lanza el cliente,
  hereda sus pipes y muere al cerrar `stdin`. No hay HTTP/SSE, ni puerto, ni
  servicio, ni contenedor, ni volumen. Las respuestas se emiten en orden y se
  pueden casar por `id`; la notificación `notifications/initialized` no
  produce respuesta.
- **Dependencia.** Se descarta FastMCP/SDK oficial: el host no tiene `mcp` ni
  `fastmcp`, y la superficie necesaria (`initialize`, `tools/list`,
  `tools/call`, `ping`, `-32601`, `-32700`) cabe en un servidor mínimo con la
  biblioteca estándar (`json`, `sys`, `os`, `urllib.parse`, `uuid`). El
  transporte HTTP de salida usa `httpx2`, que ya está en `requirements.txt`.
  **Divergencia documentada** frente al plan, que pedía FastMCP. Sin cambios
  en `requirements.txt`, `Dockerfile` ni en la imagen.
- **Las 12 herramientas.** Se conservan nombres y orden exactos; las
  descripciones y esquemas son datos de configuración revisados en este
  cierre.

  | Herramienta | Destino | Estado |
  |---|---|---|
  | `terralia_skills` | `GET /api/agentes/skills` | portada |
  | `terralia_ejecutar_skill` | `POST /api/agentes/skill` | portada |
  | `terralia_boletin` | `GET /api/agentes/organizacion` | portada |
  | `terralia_bandeja` | `GET /api/agentes/organizacion` | portada (solo el número de pendientes, como el legacy) |
  | `terralia_aprendizajes` | — | **excluida**: el contrato EX-21 no expone `metricas.aprendizajes`; responde `HERRAMIENTA_NO_DISPONIBLE` sin llamar a la API |
  | `terralia_cad_estado` | `GET /api/agentes/cad` | portada |
  | `terralia_normativa` | `POST /api/agentes/normativa` | portada (salida adaptada a `abstencion`/`fuentes`/`respuesta`/`aviso`/`llm`; el `expedienteId` se valida pero no persiste evidencia) |
  | `terralia_proyectos` | `GET /api/agentes/proyectos` | portada |
  | `terralia_skill_mesa` | `POST /api/agentes/skill-mesa` | portada |
  | `terralia_freecad_modelo` | `POST /api/agentes/freecad` | portada |
  | `terralia_freecad_informe` | `GET /api/agentes/freecad/{id}` | portada |
  | `terralia_comparar_presupuesto_modelo` | — | **excluida**: el contrato EX-21 no expone las partidas del presupuesto; responde `HERRAMIENTA_NO_DISPONIBLE` sin llamar a la API |

  Las dos excluidas siguen en `tools/list` para no romper a los clientes que
  ya conocen los 12 nombres; la llamada explica la exclusión y no toca la API.
  No se inventaron herramientas ni rutas nuevas.
- **Autenticación y configuración.** `TERRALIA_URL` y `TERRALIA_TOKEN` se leen
  **solo** del entorno del proceso hijo. El token `obra_ag_…` viaja en
  `Authorization: Bearer` en cada llamada; nunca en argumentos, URL, cuerpo,
  stdout, stderr, resultados ni logs. No se admite `--token-file` (el legacy
  lo tenía). La URL debe ser `http`/`https`, con host, sin credenciales
  embebidas, query ni fragmento; se rechazan `file:`, `ftp:`, `http://` vacío,
  espacios y URLs con usuario/clave. `follow_redirects=False`,
  `trust_env=False` (no usa proxies del entorno), timeout de conexión 10 s,
  lectura 120 s, escritura 30 s y 2 MiB máximos de respuesta. Cada llamada
  abre y cierra su cliente HTTP.
- **Seguridad y errores.** Esquemas cerrados (`additionalProperties: false`),
  longitudes acotadas, `parametros` de FreeCAD solo con las tres claves
  conocidas y sus rangos, e `id` de modelo validado y canonicalizado como UUID
  antes de construir la ruta. Un método desconocido → `-32601`; JSON ilegible
  → `-32700`; `params` no objeto → `-32602`. Los errores de la API se mapean a
  `isError: true` con `content[0].text = "ERROR: <CODIGO> · <detalle>"`, con
  los códigos estables del contrato (401 `TOKEN_INVALIDO`, 403
  `FUERA_DE_AMBITO`, 429 `CUOTA_AGENTE`/`CUOTA_FREECAD_AGENTE`, 404
  `PROYECTO_NO_EXISTE`/`MODELO_NO_ENCONTRADO`, 501 `FREECAD_NO_DISPONIBLE`,
  503 `URBALEX_NO_CONFIGURADO`/`IA_SOLO_EEE`, etc.). Códigos propios del
  servidor: `TOKEN_FALTA`, `CONFIGURACION_INVALIDA`, `TERRALIA_NO_DISPONIBLE`,
  `TERRALIA_TIMEOUT`, `REDIRECCION_RECHAZADA`, `RESPUESTA_INVALIDA`,
  `RESPUESTA_DEMASIADO_GRANDE`, `ARGUMENTOS_INVALIDOS`,
  `HERRAMIENTA_DESCONOCIDA`, `HERRAMIENTA_NO_DISPONIBLE` y `ERROR_INTERNO`.
  No hay rutas nuevas ni proxy genérico: la allowlist es la de EX-21.
- **Auditoría y contrato.** No se añade ruta, módulo de contrato ni migración.
  El servidor no abre la base ni lee ficheros: todas las llamadas pasan por
  `/api/agentes/*`, que ya aplica ámbitos, rol efectivo, RLS, cuotas y escribe
  `agentes_uso`; los POST siguen en el ledger con módulo `agentes`. No se
  inventan métodos `BUCLE`/`MCP`. La API real se prueba con un uvicorn sobre
  `terralia_test` y un token de la semilla, no con un mock de la lógica.
- **Empaquetado y CLI.** `backend/scripts/mcp_servidor.py` entra en la imagen
  con el `COPY backend ./` existente. Invocación:
  `python -m scripts.mcp_servidor` con `cwd` en `backend/` (o `/app/backend` en
  el contenedor) y `PYTHONPATH` a `backend/`. No hace falta volumen ni
  `Dockerfile` nuevo. El README-OPS trae el bloque de configuración del
  cliente MCP.
- **UI.** Sin UI nueva; Playwright sigue en 17 specs. No se añade
  `ex22.spec.ts`.

**Tests.** `mcp_soporte.py` (API falsa que registra método/ruta/cabeceras/
cuerpo y permite 401/403/429/404/501/503; cliente stdio que casa respuestas
por `id` y captura stdout/stderr; fixture `api_real` con uvicorn sobre
`terralia_test`), `test_mcp.py` (`initialize`, notificación, 12 nombres/orden,
esquemas cerrados, `tools/call` reales, argumentos inválidos, los códigos
estables mapeados, exclusiones, rutas de las 10 portadas y dos pruebas contra
la API real: skills+skill con traza y ámbitos/RLS) y `test_mcp_seguridad.py`
(token fuera de stdout/stderr/resultados, solo http/https sin credenciales,
sin proxy, sin redirecciones, allowlist, sin base/ficheros locales, cierre con
stdin, contrato sin `mcp`, traza `agentes_uso`/ledger sin secretos y sin
escrituras en `ia_uso`/`org_bandeja`/colecciones). **41 casos nuevos**;
`make check` pasa de 1304 a **1345**.

**Bloqueos documentados.** No hay cliente MCP real (Grok Bot/Claude Desktop)
en este host, ni `freecadcmd`, ni proveedor EEE. El protocolo se prueba con un
cliente stdio propio y la API real con uvicorn sobre `terralia_test`; la
integración con un cliente MCP externo y FreeCAD real queda pendiente en un
host que los tenga. `terralia_normativa` depende del sidecar UrbaLex (503
`URBALEX_NO_CONFIGURADO` sin él) y `terralia_freecad_modelo` responde 501 sin
`freecadcmd`.

**Puerta.** `make check` (**1345 tests**), `make lint`,
`scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en test
y dev, `terralia_db` intacta y Playwright **17 specs / 38 tests**. `README-OPS`
documenta el lanzamiento, las herramientas portadas/excluidas, los límites y
la seguridad. Sin dependencias, servicios, volúmenes ni cambios en
`Dockerfile`/`requirements.txt`; sin migración.

**Siguiente paquete**: EX-23 · Importación de datos reales, separado.

## Cierre de EX-23 (2026-10-24)

**Derivación.** El comportamiento se re-derivó de `audit.js` y de los
importadores de EX-04…EX-11, no se copió código. De `audit.js` se
re-derivó la cadena `sha256(prev_hash || JSON.stringify(obj,
Object.keys(obj).sort()))` con `GENESIS`, el replacer-array aplicado también a
objetos anidados, la verificación completa y el append de una sola escritura.
De `datos-oficina.js` se tomaron las 14 colecciones y las rutas
`oficina/<asiento>/`; de `server.js`, las rutas de proyectos, planos, FreeCAD,
diario, certificados, organización, economía y auditoría; de
`tools/exportar.js`, `tools/copia.js` y `tools/limpiar_demo.js`, la decisión
de qué se exporta, qué se copia y qué se consideró papelera. De
`tests/integridad.test.js` se conservó la lección de las escrituras
concurrentes y la degradación de ficheros corruptos; de `tests/desastre.test.js`,
que el backup/restore pertenece a EX-25 y no se porta aquí.

**Inventario y decisión por fuente.**

| Fuente | Destino / decisión |
|---|---|
| `oficina/<asiento>/{clientes,expedientes,encargos}.json` | `clientes`, `expedientes`, `encargos` (EX-04) |
| `oficina/<asiento>/{ordenes,certificaciones,actas,licencias}.json` | `ordenes`, `certificaciones`, `actas`, `licencias` (EX-05) |
| `oficina/<asiento>/{tareas,lecciones,peritaciones,apuntes}.json` | tablas de EX-06 |
| `oficina/<asiento>/{horas,diarioobra}.json` | `horas`, `diario_obra` + adjuntos (EX-07) |
| `oficina/<asiento>/estudio.json` | `estudio_datos` (EX-09) |
| `oficina/<asiento>/economia.json` | `economia.documento` |
| `oficina/<asiento>/honorarios.json` | `honorarios` |
| `oficina/trazas.jsonl` | **excluido**: el ledger de EX-02 lo sustituye |
| `proyectos/*.json` | `proyectos` + `mediciones` (EX-10) |
| `planos/*` | `planos` y `cad_dxf` (EX-10/EX-11), solo si un proyecto del asiento los referencia |
| `freecad/<id>/` | `freecad_modelos` + `modelo.ifc`, `modelo.FCStd`, `informe.json` en `FREECAD_DIR` |
| `organizacion/<asiento>/{estado,boletin,bandeja}.json` | `org_estado`, `org_ciclos`, `org_bandeja` |
| `organizacion/<asiento>/ciclos/*.json` | `org_ciclos` |
| `diagnostico/`, `formulario2/`, `codigos-diagnostico.json`, `codigos-formulario2.json`, `*-accesos.jsonl` | tablas de EX-09 (globales, idempotentes) |
| `acta-evaluacion/<asiento>/`, `backlog/<asiento>/`, `calendario.json` | EX-05/EX-06 (documentos del asiento) |
| `politica-precio/<asiento>/politica-precio.json` | `politica_precio` |
| `panel_precio` | **excluido**: el legacy no lo persistía; se calculaba en cada GET |
| `usuarios.json`, `agentes.json`, `codigos.json`, `sesiones.json`, `port.json`, `modelos-bcf.json` | **excluidos**: secretos/no portables; se recrean con `seed_admin`/`agentes_cli` |
| `papelera/`, `certificados/`, `documentos/` | **excluidos**: datos borrados, certificados de supresión y adjuntos sin tabla destino |
| `ia-uso.jsonl`, `chat-uso.jsonl`, `ia-skills-uso.jsonl`, `organizacion-uso.jsonl`, `urbalex-uso.jsonl`, `bcf-uso.jsonl`, `freecad-uso.jsonl`, `terral-uso.jsonl`, `cad-uso.jsonl`, `exportaciones.jsonl` | **excluidos**: trazas operativas; las tablas nuevas empiezan vacías |
| `maestro/`, `sla/`, `metricas-ahorro/`, `indicadores-exito/` | **excluidos**: sin tabla destino en este paquete |
| `audit/audit.jsonl` | ledger histórico, solo con `--audit` |

**Decisiones del paquete.**

- **Sin tabla espejo ni migración 0023.** Las tablas normalizadas ya existen,
  los importadores son idempotentes y el manifiesto con checksums cubre la
  auditoría. Un espejo JSONB duplicaría datos personales y exigiría una tabla
  más; el plan de migración se adapta aquí de forma documentada. No hay
  cambios en `Dockerfile`, `requirements.txt`, `.env.example` ni servicios.
- **Dry-run y transacciones.** Dry-run por defecto; `--apply` explícito y sin
  `--confirmar` adicional (la bandera ya es una confirmación no interactiva y
  README-OPS exige backup previo). Cada importador abre su transacción y
  commitea al final; una fila inválida se cuenta y se salta; un error
  estructural aborta esa unidad sin escrituras parciales. Las unidades ya
  cerradas conservan lo escrito, como en EX-04…EX-11. El dry-run valida las
  referencias a expedientes contra el `expedientes.json` del origen (sin
  escribir), para que los recuentos no salgan falsamente inválidos; es una
  estimación: si un expediente padre es inválido, el hijo puede contar como
  válido en dry-run y descartarse en apply, donde los recuentos son los
  definitivos.
- **Idempotencia y checksums.** IDs legacy UUID conservados; `uuid5` estable
  (`terralia:ex23:…`) para ids históricos que no eran UUID. El segundo pase no
  duplica ni reescribe filas sin cambios. Checksum SHA-256 canónico por
  importador y total del inventario (rutas relativas, bytes, sha256 y
  exclusiones), independiente del orden de lectura y de `--solo`; no incluye
  contadores de escritura, por lo que dry-run y apply dan el mismo total. Se
  corrigió el checksum de EX-10 para no depender del nombre `uuid4` del plano
  (detalle de almacenamiento).
- **Ledger histórico.** Se verifica **todo** el fichero con el algoritmo
  legacy antes de importar cualquier colección; una cadena rota aborta con
  `roto_en` y no se escribe nada (preflight del orquestador). Solo se
  re-encadenan `intent`/`result` con método POST/PUT/PATCH/DELETE y ruta no
  vacía; login, snapshots, ciclos de organización, métodos `LOGIN`/`BUCLE` y
  eventos no conformes se excluyen con recuento y motivo, sin ampliar el
  contrato del ledger. Se conserva el `ts` original y el resto de campos en
  `payload` (`origen: "audit.jsonl"`, `seq_legacy`, `hash_legacy`);
  `asiento`→UUID y `usuario`→`actor_id` o nulo con el original en `payload`.
  La cadena nueva arranca del head actual (no de `GENESIS` si ya hay eventos),
  usa el advisory lock y un `request_id` determinista (`uuid5` del hash
  legacy) para que el segundo pase no duplique. La función
  `append_eventos_historicos` está en `app/core/auditoria.py` y comparte la
  forma canónica y los constraints con el resto del ledger.
- **Binarios.** Planos, DXF, FreeCAD y fotos del diario se copian a
  `PLANOS_DIR`, `FREECAD_DIR` y `DIARIO_ADJUNTOS_DIR` con validación de firma
  y checksum en el manifiesto; en tests se redirigen a `tmp_path` y no se
  tocan volúmenes reales. El `informe.json` y los dos artefactos de FreeCAD
  son los únicos ficheros del contrato; `planta.svg` y otros se excluyen con
  recuento. Un modelo sin `propietario.json`, sin informe válido o con
  artefactos rotos no crea fila. No se implementa backup/restore ni snapshots
  (EX-25).
- **Secretos y privacidad.** No se importan `usuarios.json`, `agentes.json`,
  `codigos.json`, `sesiones.json`, `port.json`, sesiones, PINs, hashes, sales,
  tokens ni contenido de `papelera/`. El manifiesto solo lleva rutas
  relativas, bytes, sha256 de fuentes importables, recuentos y motivos; nunca
  contenido, correos ni payloads. Los ficheros excluidos por secreto no se
  hashean. Los fixtures son sintéticos.
- **CLI y empaquetado.** `backend/scripts/import/legacy_ex23.py` se invoca por
  ruta (el directorio conserva su nombre porque `import` es palabra
  reservada). Acepta `--origen`, `--asiento`, `--apply`, `--solo` (unidades
  `oficina`, `economia`, `estudio`, `mesa`, `cad`, `freecad`, `organizacion`,
  `audit`), `--audit`, `--planos-dir`, `--freecad-dir`, `--diario-dir` y
  `--manifiesto`. No hay ruta HTTP, endpoint de importación, worker, Arq ni
  Redis. No se escribe el ledger con eventos del propio import: el manifiesto
  determinista es la traza.

**Tests.** `import_ex23_soporte.py` (dos asientos, cliente ajeno, usuario del
asiento, directorios temporales), `test_import_ex23.py` (dry-run sin
escrituras, manifiesto determinista, inventario con exclusiones justificadas,
`--solo` y checksum estable, apply con referencias e IDs, idempotencia, RLS y
tablas ajenas intactas, CLI dry-run/apply) y `test_import_audit_ex23.py`
(cadena legacy válida y rota, canonicalización JS, dry-run, apply desde
`GENESIS`, identidades resueltas, evento no auditable excluido, segundo pase,
head existente sin reescribir, preflight roto sin escrituras, CLI sin correos
ni payloads). **19 casos nuevos**; `make check` pasa de 1345 a **1364**.

**Bloqueos documentados.** El `data/` real del estudio no está en este host
(está fuera de git, en el VPS viejo): **la importación real no se ha
ejecutado aquí**. El mecanismo se prueba con fixtures; la ejecución real queda
pendiente en el VPS viejo con la aplicación parada, backup verificado y los
volúmenes de planos/FreeCAD/adjuntos montados. `terralia_db` no se ha
consultado ni migrado. No hay FreeCAD real, sidecar UrbaLex ni proveedor EEE
en este host; no afectan a este paquete porque el importador no ejecuta IA ni
FreeCAD, solo copia artefactos existentes.

**Puerta.** `make check` (**1364 tests**), `make lint`,
`scripts/gate_no_legacy.sh`, `npm run build`, `alembic check` sin deriva en
test y dev (sin migración nueva), `terralia_db` intacta y Playwright **17
specs / 38 tests**. `README-OPS` documenta el dry-run/apply, el backup previo,
el inventario, los checksums, el re-encadenado y los límites. Sin
dependencias, servicios, volúmenes ni cambios en
`Dockerfile`/`requirements.txt`; `.env.example` sin variables nuevas.

**Siguiente paquete**: EX-24 · La puerta final, separado.

## Cierre de EX-24 (2026-10-24)

**Decisión primero.** `docs/DECISION_EX-24.md` fija las decisiones antes de
escribir los specs. La fuente `VISTAS_OFICINA` y los 25 botones de
`legacy/app.html` tienen **25 entradas** (24 vistas de trabajo y la ayuda
general `Guia`), no 24; no se inventó ninguna vista para cuadrar el número.
El canario recorre las **25 rutas protegidas actuales** y las vistas no
portadas se documentan con motivo.

**Mapa legacy → frontend actual.**

| Legacy | Ruta actual | Estado |
|---|---|---|
| Panel | `/` | portada |
| Clientes | `/oficina/clientes` | portada |
| Encargos | `/oficina/encargos` | portada |
| Peritaciones | `/oficina/peritaciones` | portada |
| Expedientes | `/oficina/expedientes` | portada |
| Ordenes | `/oficina/ordenes` | portada |
| Certificaciones | `/oficina/certificaciones` | portada |
| Actas | `/oficina/actas` | portada |
| Licencias | `/oficina/licencias` | portada |
| Tareas | `/oficina/tareas` | portada |
| Honorarios | `/oficina/economia` (pestaña) | fusionada en Economía |
| Economia | `/oficina/economia` | portada |
| Horas | `/oficina/horas` | portada |
| Diario | `/oficina/diario` | portada |
| Normativa | `/normativa` | portada |
| IADatos | — | no portada: `/api/ia-uso` existe, sin pantalla de transparencia |
| GuiaMesa | — | no portada: la ayuda de mesa no tiene pantalla propia |
| Curso | — | no portada: temario estático en `prompts/curso.json` para el copiloto |
| Lecciones | `/oficina/lecciones` | portada |
| Estudio | `/oficina/estudio` | portada |
| DatosEstudio | `/oficina/datos-estudio` | portada |
| Vigilancia | `/oficina/vigilancia` | portada |
| Trazas | `/oficina/trazas` | portada |
| Organizacion | `/organizacion` | portada |
| Guia | — | no portada: la guía general no tiene pantalla propia |

Rutas actuales que no eran entradas del menú legacy: `/oficina/apuntes`
(sección CRUD dentro de Economía en el legacy, ahora vista propia),
`/oficina/acta-evaluacion` (EX-05), `/mesa`, `/asistente` y `/copiloto`
(panel antes embebido en cada vista). Quedan fuera del canario `/visor-bcf`
(EX-12), `/login` y los formularios públicos (EX-09) por ser vistas
especializadas fuera del menú de oficina.

**Voz.** Chromium headless no implementa Web Speech API. El spec instala un
`SpeechRecognition` falso con `addInitScript` y emite eventos con la forma
estándar; espera a que React pinte el texto antes de `onend` y comprueba el
cambio a «visita», el guardado con «y guardar» y la ✕ con confirmación. La
degradación sin API también se prueba. **No se probó voz real del navegador**
ni micrófono.

**Consola.** Listener global de `console.error` y `pageerror` por página, sin
allowlist. El canario intercepta solo las rutas externas de UrbaLex que
Normativa consulta al montar (`health`, `official/norms`, `enlaces/urbalex`)
con respuestas deterministas de servicio activo; la degradación real 503/501
sigue cubierta por `ex19.spec.ts`. Cualquier otro error rompe el canario. El
canario pasó en verde: **no se encontró ningún defecto de producto**.

**Mesa con ratón sintético.** `ex10.spec.ts` ya cubría proyecto con plano,
cota, calibración, área en m², guardado y recarga. EX-24 añade solo la
aserción del banner proactivo con m² tras dibujar el área (la comprobación de
la batería `#test` que faltaba) y hace el dibujo determinista con la
herramienta Área y el canvas desplazado a la vista. No se duplicó el flujo ni
se cambió producto.

**Borrado con la ✕.** `ex07.spec.ts` ya cubría clic, confirmación y
desaparición en horas y diario. `confianza.spec.ts` usa la ✕ real sobre la
entrada creada por voz y añade lo que faltaba: `DELETE` sin
`X-Confirmar: SI` responde **428** `HUMAN_GATE_CONFIRMACION` y la entrada
sigue; con la cabecera borra. Se reutiliza el gate global de EX-03.

**Flujos F1–F10.** F1–F4 cubiertos por `ex07.spec.ts`; F5, F7–F9 por
`ex10.spec.ts` (más el banner en EX-24); F6 lo aplica el canario y todos los
specs; F10 (HTML almacenado escapado) era el único flujo no cubierto en el
diario y se añade en `confianza.spec.ts` (sin ejecutar `onerror`, texto
literal). No se duplicó cobertura.

**Higiene del legacy.** `scripts/gate_sin_datos_estudio.sh` re-deriva la
sección 4b de `legacy/tools/puerta.sh`; el patrón exacto vive en el script.
Escanea el árbol de trabajo (origen de la imagen; `.dockerignore` ya excluye
`legacy/`), excluye `legacy/`, el propio detector y logs/datos locales, y no
excluye `docs/`, fixtures ni docstrings. `--self-test` demuestra las dos
direcciones: repo limpio pasa, marcador sintético en un directorio temporal
falla y un fichero benigno con números parecidos no dispara. `make gate-datos`
y el job de CI `higiene-datos` (sin servicios) lo ejecutan; el job `e2e` y
`gate_no_legacy.sh` no cambian.

**Tests.** `frontend/e2e/canario.spec.ts` (1 test, 25 rutas),
`frontend/e2e/confianza.spec.ts` (4 tests) y `frontend/e2e/soporte.ts`
(helpers compartidos). `ex10.spec.ts` gana la aserción del banner sin cambiar
el recuento. No hay tests de backend nuevos: `make check` sigue en **1364**.

**Bloqueos y límites.** No hay voz real en headless, ni sidecars
UrbaLex/BCF/FreeCAD, ni proveedor LLM en este host. No se ejecutó la
importación real de EX-23 (el `data/` no está en este host) ni ningún paso de
EX-25. `terralia_db` no se consultó ni migró. Sin dependencias, rutas HTTP,
servicios, contenedores, volúmenes ni UI nueva.

**Puerta.** `make check` (**1364 tests**), `make lint`,
`scripts/gate_no_legacy.sh`, `make gate-datos` (self-test incluido),
`npm run build`, `alembic check` sin deriva en test y dev y Playwright
**19 specs / 43 tests** en verde. `README-OPS` documenta el canario, los
flujos, el gate de higiene y sus límites; la tabla de seguimiento deja EX-24
hecho y EX-25 pendiente.

**Siguiente paquete**: EX-25 · Producción, separado.

## Cierre de EX-25 (2026-10-24) — en observación

**Decisión primero.** `docs/DECISION_EX-25.md` fija el inventario y el go/no-go
antes de tocar infraestructura. El host es `vps-produccion` y comparte Caddy
con otros proyectos, pero **no es el VPS viejo**: no tiene el `data/` del
estudio, no hay dominio/DNS de terralia y no hay acceso al sistema legacy. Por
eso no se ejecutó la importación real ni el cutover; sí el despliegue base y
el drill completo de backup/restore.

**Inventario.** Dominio no definido (`terralia.example.com` no resuelve);
Caddy activo con Evidenzia, Gestor, Atlas y SDH, **sin bloque terralia**;
Uptime Kuma activo con 13 monitores, **0 de terralia** y autenticación sin
credenciales en la sesión; `data/` real ausente (solo `.gitkeep`);
`terralia_db` con **0 tablas** antes del despliegue; `terralia_dev` y
`terralia_test` en `0022_agentes_ex21` (test con 10 usuarios, 3 asientos y 418
eventos de ledger); roles `terralia_user` y `terralia_app` presentes; sin
volúmenes terralia; sin remoto Git.

**Ejecutado.**
- `docker compose config` válido; imágenes `terralia-app` (650 MB) y
  `terralia-web` (77.9 MB).
- `terralia_db` migrada de 0 a `0022_agentes_ex21`: **47 tablas** y **136
  políticas RLS**; contenedores `healthy`.
- Directorios persistentes `data/{diario,planos,freecad}` montados como bind
  mounts en `/data/*`, `app:app 750` y escribibles. Sin volúmenes nombrados,
  servicios ni contenedores nuevos.
- `seed_admin` idempotente (dos ejecuciones, salida 0); login 200; cookie de
  refresh `HttpOnly` + `Secure`; `/api/auth/me` 200 con rol `gestor` y sin
  asiento (correcto antes de importar).
- `/health`, `/api/health` y `/api/health/ready` en **200**; la imagen no
  contiene `.env`, `legacy/` ni `backend/data/`.
- Backup diario instalado en cron a las 03:15 (retención 14 días) y probado
  con el entorno mínimo de cron.

**Rehearsed.**
- Backup pre-despliegue (839 B), post-seed (193 845 B) y final (194 228 B),
  todos con sha256 y `pg_restore -l` correctos.
- Restauración del dump final en `terralia_restore_test`: **4.3 s**, 47
  tablas, 136 políticas, `users=1`, revisión `0022`; base desechable eliminada.
- Restauración del dump de `terralia_test`: **2.7 s**, 10 usuarios, 3 asientos,
  2 clientes, 18 proyectos, 418 eventos y 136 políticas.
- RLS con dos asientos: A1 ve 2 usuarios / 2 clientes / 1 asiento y **0 filas
  ajenas**; A2 ve 6 usuarios / 0 clientes / 1 asiento; sin contexto, 0 filas.
  `terralia_app` tiene `rolbypassrls=false`; el ledger permite
  `SELECT/INSERT` y deniega `UPDATE/DELETE` (`permission denied`).
- Ledger: `{"ok": true, "eventos": 418}` en el restore de test y
  `{"ok": true, "eventos": 4}` en el restore final y en producción.
- Rollback ensayado con `--clean --if-exists`: marcador introducido, restore
  en **5.1 s**, marcador 0, `users=1`, `asientos=0`, `ledger=0`, 136 políticas.
  Nunca se sobrescribió `terralia_db`.

**Corregido.**
1. `Dockerfile`: el entrypoint quedaba en `751 root:root` y `app` no podía
   leerlo; `chmod +x` no añadía lectura. Se usa `chmod 755`.
2. `.dockerignore`: faltaba `backend/data/`; 29 MB de artefactos sintéticos de
   tests entraban en la imagen. La imagen reconstruida ya no los contiene.
3. `.env`: `ADMIN_EMAIL` usaba el dominio especial `.local`, rechazado por
   `EmailStr` (login 422). Se cambió a `example.com` (reservado), se actualizó
   la fila y se eliminó el duplicado. Queda pendiente poner el buzón real en el
   cutover.

**Bloqueado.**
- Importación real EX-23: el `data/` no está en este host y la regla de casa
  prohíbe ejecutarla aquí.
- Cutover: el sistema viejo no está en este host ni hay acceso/autorización.
- Caddy/TLS y DNS: no hay dominio real; no se recargó Caddy.
- Uptime Kuma: no hay credenciales de administración; el alta manual queda
  documentada con `http://terralia-web:8080/api/health/ready`, URL ya
  comprobada desde el contenedor de Kuma (`{"status":"ready"}`).
- Archivo GitHub: `git remote -v` vacío y sin repo objetivo/autorización.

**Observación.** Inicio 2026-10-24, revisión **2026-10-31**. La primera foto
(09:42 UTC) deja el stack sano, sin errores en logs, ledger `ok=true`, backup
final verificado y disco al 40 %. **EX-25 no se marca hecho** hasta completar
los 7 días y ejecutar el cutover.

**Puerta.** `make check` (**1364 tests**, 52 min), `make lint`,
`scripts/gate_no_legacy.sh`, `make gate-datos` (self-test incluido),
`npm run build`, `alembic check` sin deriva en test y dev y Playwright
**19 specs / 43 tests** (8.2 min) en verde. `docker compose config` válido,
imágenes construidas y stack `healthy`; `/health`, `/api/health` y
`/api/health/ready` en 200. `terralia_db` sigue con el esquema `0022`, el admin
de seed y 4 eventos de ledger; no se importaron datos reales.

## Apertura de EX-26 (2026-10-24)

**Estado.** EX-26 · Backoffice de plataforma queda **abierto**, con decisión y
plan escritos y **sin código de producto todavía**. EX-25 sigue **en
observación** hasta 2026-10-31; no se mezclan.

**Motivo.** El admin de plataforma (cuenta sin asiento) entra
hoy en el shell de oficina y recibe 403 en cascada porque no tiene asiento. El
legacy no tenía backoffice: el rol `gestor` era de asiento y el alta se hacía
con `codigos.json`/`usuarios.json` y CLI. Además, EX-23 excluye esos dos
ficheros y exige que el asiento destino exista, así que crear el estudio y su
primer gestor es un **prerrequisito del cutover real**.

**Decisión.** Se mantiene la invariante actual: la cuenta de plataforma no
tiene asiento; el gestor es un usuario de estudio con rol `gestor`. El backoffice crea
estudios y usuarios de estudio, no convierte al admin de plataforma en usuario
de un asiento. Se protege al último admin de plataforma y se podrá crear otro
admin de plataforma desde la propia interfaz. Sin migración prevista.

**Alcance.** API `/api/plataforma` (estudios, usuarios, asignación, reset de
contraseña, baja lógica, estado), comprobación de `asiento.activo` en
`get_tenant_context`, layout y guards `/plataforma`, pantallas de estudios y
usuarios, auditoría en el ledger, tests de backend y Playwright
(`ex26.spec.ts`; 20 specs). Sin servicios, contenedores, volúmenes ni
dependencias nuevas. El detalle está en `docs/DECISION_EX-26.md`.

**Hecho en esta sesión.** Solo documentación: `docs/DECISION_EX-26.md`,
Oleada 9 y fila EX-26 en `PLAN_EXPORTACION_LEGACY`, fila 9 en
`PLAN_MIGRACION`, esta sección y la nota de dependencia en `README-OPS` y
`DECISION_EX-25`. No se tocó código, ni `terralia_db`, ni el stack.

**Siguiente sesión.** Implementar en este orden: backend + tests; frontend +
guards; Playwright + canario; documentación y puerta; commit
`feat: EX-26 · Backoffice de plataforma`. No marcar EX-26 hecho hasta completar
la puerta.

## Cierre de EX-26 (2026-10-24)

- **Especificación primero**: se escribieron `backend/tests/plataforma_soporte.py`,
  `test_plataforma.py` y `test_plataforma_seguridad.py` antes del router y del
  cambio de `get_tenant_context`. Rojo real: 39 fallos y 1 verde engañoso (una
  comprobación que un 404 no rompe). Después: **40 tests nuevos** y la suite de
  1364 → **1404 tests**.
- **Backend**: router `/api/plataforma` con `require_platform_admin` y nueve
  rutas de estudio/usuario/estado. `POST /estudios` crea el asiento y su primer
  admin en una sola transacción con rollback completo ante código o email
  duplicado (409 `ESTUDIO_YA_EXISTE` / `USUARIO_YA_EXISTE`). `PATCH` de usuario
  (nombre, rol, estado), `POST /password` (204), `POST /asiento`, `DELETE`
  lógico (204), listados con recuentos, búsqueda global (`q`, `asiento_id`,
  `activo`) y `GET /estado` con salud, versión y contadores. El último admin de
  plataforma activo no se puede desactivar, asignar ni degradar (409
  `ULTIMO_ADMIN_PLATAFORMA`). `get_tenant_context` comprueba `asiento.activo`
  y devuelve 403 `ASIENTO_INACTIVO`; el backoffice no pasa por esa dependencia.
  Auditoría con el middleware global, módulo `plataforma`, solo metadatos y sin
  secretos. Sin migración, servicios, contenedores, volúmenes ni dependencias
  nuevas.
- **Decisiones de adaptación (documentadas en `DECISION_EX-26` §11)**:
  * Se añade `POST /api/plataforma/usuarios` como alta genérica; con
    `asiento_id=null` crea otras cuentas de plataforma. El
    endpoint de estudio fija el asiento por ruta.
  * El backend llama `operator` al rol operativo; la API acepta el alias
    `operador` y guarda `operator`.
  * Un usuario que no es cuenta de plataforma y no tiene asiento se rechaza con 422 `ASIENTO_REQUERIDO`; para
    degradar a un admin de plataforma no último hay que asignarlo antes a un
    estudio.
  * El `DELETE` de usuario no exige `X-Confirmar`: el módulo `plataforma`
    tiene el gate humano desactivado en el contrato 0004 y la baja es lógica.
  * La protección cuenta **admins activos**; un admin inactivo no da capacidad
    de administración.
- **Frontend**: `PlatformLayout` (Estudios / Usuarios / Estado), rutas
  `/plataforma`, `/plataforma/estudios`, `/plataforma/estudios/:id` y
  `/plataforma/usuarios`; `PlatformAdminRoute` (admin sin asiento),
  `TenantRoute` (exige asiento) y aviso claro para cuentas huérfanas. El login
  redirige según `asiento_id`; un usuario de asiento que intenta `/plataforma`
  vuelve a `/`, y el admin de plataforma que intenta `/` vuelve a
  `/plataforma`. Pantallas de alta de estudio + admin, usuarios, asignación,
  reset de contraseña y baja lógica con mensajes claros. `npm run lint` y
  `npm run build` en verde.
- **Playwright**: `frontend/e2e/ex26.spec.ts` (login de plataforma, alta de
  `EX26-01` con su gestor, logout, login del gestor, alta de un
  cliente, separación de shells y cero errores de consola). El canario añade
  las tres pantallas de plataforma. `seed_e2e.py` crea
  `plataforma@terralia.es` (solo test) y `start-backend.sh` borra los asientos
  `EX26-*` de ejecuciones anteriores. Playwright pasa a **20 specs / 45
  tests**.
- **Puerta**: `make check` (**1404 tests**, 1:03:22), `make lint`,
  `scripts/gate_no_legacy.sh`, `make gate-datos` (self-test incluido),
  `npm run build`, `alembic check` sin deriva en test y dev (ambos en
  `0022_agentes_ex21`), Playwright completo (20 specs / 45 tests) y
  `docker compose config`. `terralia_db` y el stack de producción no se han
  tocado; no hay datos reales ni cutover.
- **Pendiente**: el cutover real sigue bloqueado por dominio/DNS, acceso al
  sistema viejo y autorización. La secuencia prevista es: entrar en
  `/plataforma`, crear el estudio con el código legacy y su primer gestor,
  ejecutar EX-23 y verificar recuentos/RLS/ledger. EX-25 sigue **en
  observación** hasta 2026-10-31 y no se marca hecha sin el cutover. No hay
  EX-27 en el plan: el siguiente paso es ese cutover, no un paquete nuevo.
