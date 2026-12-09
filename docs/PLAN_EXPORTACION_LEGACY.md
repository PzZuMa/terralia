# Plan de exportación del legacy — paquetes, oleadas y puertas

Plan operativo para replicar **TODO** el código de `legacy/` (OBRA, Node sin
dependencias) en la arquitectura nueva (FastAPI + Postgres + React), paquete a
paquete. Complementa a `PLAN_MIGRACION.md` (decisiones de arquitectura y
doctrina clean-room): aquel dice *por qué* y *qué*; este dice *cómo y en qué
orden*, con inventario verificado sobre el snapshot y criterio de salida por
paquete.

Inventario verificado a 2026-10-21 (fuente: `legacy/` @ `614f6e9`):

- **85 rutas API** distintas (`/api/*`), organizadas en **14 módulos con contrato**.
- **14 colecciones por asiento** (`legacy/datos-oficina.js`, línea 9): clientes,
  expedientes, ordenes, certificaciones, tareas, actas, licencias, encargos,
  apuntes, honorarios, peritaciones, lecciones, horas, diarioobra.
- Colecciones **globales** por fichero JSON: usuarios, sesiones, codigos,
  agentes, bandeja, boletin, calendario, evidencias, politica-precio, estudio,
  economia, estado, indicadores, port/propietario, `data/audit/audit.jsonl`.
- **22 vistas** del SPA (`app.html`): Panel, Clientes, Encargos, Peritaciones,
  Expedientes, Órdenes DF, Certificaciones, Actas, Licencias, Tareas,
  Honorarios, Economía, Normativa, IA y datos, Guía, Curso, Lecciones, Estudio,
  Formularios, Vigilancia, Trazas, Mesa + la vista Organización.
- **63 skills** del copiloto (`ia-skills.js`, 90 KB) distribuidas por pestaña.
- Suite: **115 tests** `node --test` (~4.000 líneas con herramientas) + la
  puerta `tools/puerta.sh` (sintaxis, ezdxf, suites, cobertura v1=100 % +
  higiene "sin datos del estudio") + sondas de navegador (`sonda-navegador.js`
  recorre las 24 vistas, `flujos-navegador.js`, `flujos-movil.js`).

## Principios de exportación

1. **Clean-room**: el código de `legacy/` es solo referencia (reglas en
   `legacy/README-LEGACY.md`, gate en CI). Lo que se exporta es
   *comportamiento verificado*, no ficheros.
2. **La especificación es ejecutable**: cada paquete nace de los fixtures y
   matrices del legacy, convertidos a pytest/Playwright **antes** de escribir
   el código nuevo (ver §6).
3. **Paquetes verticales**: cada uno cruza toda la pila (tablas → API →
   frontend → tests → importación) y termina en puerta propia en verde. Nada
   queda a medias entre paquetes.
4. **La doctrina no se negocia**: ledger fail-closed, asiento por sesión,
   borrados con gate humano, el LLM nunca produce cifras, la IA propone y una
   persona aplica. Cada principio tiene su test en la pila nueva.
5. **Aislamiento por RLS**, no por código: lo que en legacy era revalidar el
   asiento en cada ruta aquí vive en políticas de fila de Postgres.

## Mapa legacy → arquitectura nueva

| Legacy (módulo de contrato) | Destino nuevo |
|---|---|
| `plataforma` (login/session/audit/health) | `backend/app/api/{auth,health}` y `core/security` (hecho); RLS + tabla de auditoría (oleada 2) |
| `oficina` (14 colecciones CRUD, horas, trazas) | Routers CRUD + tabla propia por colección (oleada 3) |
| `mesa_obra` (proyectos, planos, medición) | Routers `proyectos`, `planos`, `mediciones` + `frontend/src/pages/mesa` con react-konva (oleada 4) |
| `cad` (DXF/FreeCAD) | `backend/app/servicios/cad` (ezdxf ya es Python nativo) + worker FreeCAD (oleada 4) |
| `economia` (honorarios, tesorería) | Routers `economia` + fixtures dorados (oleada 5) |
| `pdf` (dossier) | Servicio Python de PDF (weasyprint) (oleada 5) |
| `copiloto_ia` (63 skills) | `backend/app/servicios/ia/skills/` — hechos deterministas + cliente LLM (oleada 6) |
| `asistente` (`/api/chat`) | Router `chat` con rate limit y filtro de roles (oleada 6) |
| `ia_automedicion` | Router `ia/automedir` con visión y disparo explícito (oleada 6) |
| `urbaLex` | Cliente del sidecar UrbaLex + `evidencias` propias (oleada 6) |
| `organizacion` (10 departamentos, bucle) | Runner DB-backed en proceso + tablas ciclo/bandeja/estado/uso (oleada 7; sin Arq/Redis en el host) |
| `bcf` (sidecar :9270 del VPS) | Así se decide en la oleada 4: integrar o conservar el sidecar |
| `diagnostico` / `formulario2` (logins propios multi-tenant) | Routers con auth propia reutilizando el JWT (oleada 3) |
| `agentes` (orquestación `/api/agentes/*`) | Capa de agentes sobre la API propia (oleada 7) |
| `mcp/servidor.js` (12 herramientas) | Servidor MCP sobre la OpenAPI autogenerada (oleada 7) |
| `tools/puerta.sh` + sondas | `make check` + CI (Actions) + Playwright (cada oleada; completo en la 8) |

## El paquete de exportación estándar

Cada paquete `EX-nn` sigue el mismo ritual — nunca se salta un paso:

1. **Especificar**: extraer del legacy los fixtures y valores que demuestran el
   comportamiento (`legacy/tests/`, valores sellados del README del legacy) y
   convertirlos en `backend/tests/` (pytest) y `frontend/e2e/` (Playwright
   cuando hay UI).
2. **Modelar**: entidades SQLAlchemy + migración Alembic + **RLS por asiento**
   (`USING (asiento_id = current_setting('app.asiento')::uuid)`), índices y
   constraints. La garantía de "20 escrituras concurrentes sin perder ninguna"
   pasa a ser constraints + tests de concurrencia (pytest-xdist).
3. **API**: routers + schemas Pydantic con validación dura; la OpenAPI
   autogenerada sustituye el `mcp/openapi.json` mantenido a mano. Toda
   mutación escribe su evento en la tabla de auditoría **antes** de ejecutarse
   (middleware, fail-closed).
4. **Reglas de negocio**: servicios puros (cálculo de economía, mediciones,
   predimensionado) testeados contra dataset dorado al céntimo.
5. **Frontend**: página(s) React con TanStack Query, un componente por vista.
   Sin lógica de negocio duplicada en el cliente: los HECHOS se calculan en
   servidor.
6. **Importación**: script idempotente `scripts/import/legacy_ex<nn>.py` que
   vuelca la colección JSON del asiento a la tabla nueva (puente JSONB →
   normalizado), con checksum de recuentos y dry-run por defecto.
7. **Porte de UI y flujos**: Playwright replica el flujo real de la sonda
   correspondiente (clics, relleno, captura, **cero errores de consola**).
8. **Puerta del paquete**: `make check` + Playwright del paquete +
   importación verificada en `terralia_test` + sin regresiones de paquetes
   anteriores.
9. **Documentar**: marcar el paquete en la tabla de seguimiento del final.

## Desglose por oleadas y paquetes

### Oleada 0 — Infraestructura · **hecha** ✔
Docker multi-stage, compose, entrypoint con migraciones, CI. Criterio de
salida: `make check` en verde.

### Oleada 1 — Auth y usuarios · **hecha** ✔
JWT + refresh en cookie + rate limit + seed admin (equivalente a
`legacy/usuarios.js`, `/api/login`, `/api/session`). 5 tests pytest en verde.

### Oleada 2 — Núcleo multi-tenant y auditoría (EX-01…EX-03)

**EX-01 · Asiento y RLS.** La doctrina de `datos-oficina.js` (validación del
asiento, aislamiento, colecciones por asiento) pasa a modelo de BD.
- Tablas: `asientos`; helper de sesión `SET app.asiento` por request desde una
  dependencia FastAPI.
- Tests a derivar: matriz de aislamiento de `tests/adversarial.test.js`
  (mutación con asiento ajeno → denegado por RLS; ids maliciosos; HTML
  almacenado que no se ejecuta al renderizar).
- Salida: test "dos asientos no se ven nada" en verde a nivel SQL y API.

**EX-02 · Ledger de auditoría (GD5 fail-closed).** `audit.js` → tabla
`auditoria_eventos` append-only (`REVOKE UPDATE, DELETE`), cadena
`sha256(prev_hash ‖ canónico)`, middleware que registra `intent` ANTES y
`result` DESPUÉS; si el ledger no es escribible → 500
`AUDITORIA_NO_ESCRIBIBLE` y la operación no ocurre.
- Tests a derivar: `tests/integridad.test.js` (verificación de cadena,
  escrituras concurrentes íntegras, 401/404 también registrados).

**EX-03 · Contratos por módulo y gate humano de borrados.**
`contrato.obra.json` + `contratos.modulos.json` → tabla `modulos_contrato`
(seed de datos) + dependencia que resuelve el módulo por prefijo de ruta y
exige cabecera `X-Confirmar: SI` en DELETE cuando `gate_humano_borrado=true`.
- Tests a derivar: borrados de `tests/adversarial.test.js` y
  `tests/desastre.test.js` (con y sin cabecera).

### Oleada 3 — Oficina: las 14 colecciones (EX-04…EX-09)

Fuente única: `datos-oficina.js` (crear/borrar con traza y actor) + las rutas
`/api/oficina*` del monolito + las vistas correspondientes.

**EX-04 · Clientes, Encargos, Expedientes** (vistas Clientes, Encargos,
Expedientes) + `/api/buscar` + `/api/tags`. Tablas: `clientes`, `encargos`,
`expedientes` (UUID, FK a asiento, timestamps con tz). Se portan las
validaciones cruzadas del legacy (p. ej., expediente existente del asiento).

> **Cerrado (2026-10-21).** `/api/tags` **no se implementa**: en el legacy no
> era una ruta local, solo llamadas salientes a la API de Paperless dentro de
> UrbaLex/evidencias (`server.js:2238` y `:2244`). El asunto queda en EX-19.
> La búsqueda pliega acentos con NFD en Python porque la extensión `unaccent`
> no está instalada; no se añade la extensión por este paquete. La importación
> real de datos sigue en EX-23; el script de este paquete se prueba con un
> fixture sintético en dry-run.

**EX-05 · Órdenes DF, Actas (+ acta-evaluación), Licencias, Certificaciones**
(vistas Órdenes DF, Actas, Licencias, Certificaciones). Tablas: `ordenes_df`,
`actas` (+ `acta_evaluaciones`), `licencias` (+ `tramites`, con el hecho
determinista "trámite con >60 días"), `certificaciones` (+ antigüedad de
cobros → DSO).

> **Cerrado (2026-10-21).** La tabla es `ordenes` (el nombre de la colección en
> la fuente y de la ruta `/api/oficina/ordenes`), no `ordenes_df`. En el legacy
> **no existe** la colección `tramites`: `licencias` ES la colección de
> trámites, así que no se crea una tabla nueva. `fechaEmision`/`fechaCobro` no
> estaban en el formulario de certificaciones pero sí en los datos históricos
> y son la base del DSO; se conservan. El acta de evaluación se modela como
> `acta_evaluaciones` (una consulta por fila, append-only por contrato de
> rutas) + `acta_evaluacion_pronunciamientos` (PK `asiento_id`, decisión
> única); solo `fuentes` es JSONB. Sus rutas pasan al módulo de contrato
> `oficina` en la migración de seed 0007 (la 0004 no se edita). Los hechos
> deterministas viven en `app/services/hechos_oficina.py` y se exponen en
> `GET /api/oficina/hechos` — solo los tres hechos de este paquete, no el panel
> de EX-08. La búsqueda queda en el orden del legacy con el hueco documentado
> para peritaciones/tareas (EX-06). No se toca `diario.test.js`/`/api/horas`
> (EX-07) ni `/api/panel-precio` (EX-08).

**EX-06 · Tareas (+ calendario y backlog), Lecciones, Peritaciones, Apuntes**
(vistas Tareas, Lecciones, Peritaciones y notas). Tablas: `tareas`,
`calendario`, `backlog`, `lecciones`, `peritaciones`, `apuntes`.

> **Cerrado (2026-10-22).** `tareas` conserva el booleano antiguo `hecha`
> junto a `estado` (canónico): al escribir se sincronizan y al leer una tarea
> con `hecha:true` y sin `estado` se devuelve en la columna «hecha». El
> backlog es una tabla por asiento de 12 ítems máximo; `/api/backlog` pasa al
> módulo de contrato `oficina` en la migración de seed 0009 (la 0004/0007 no
> se editan). `calendario` es un registro global de claves por asiento, sin
> RLS y solo SELECT para `terralia_app`: la ruta ICS no tiene sesión y resuelve
> la clave antes de fijar el asiento; sigue resolviendo `plataforma` y no se
> audita. Las claves se gestionan por seed/SQL (el legacy no tenía rutas de
> alta ni revocación). La acción «→ Tarea» de Lecciones se porta como una única
> operación de servidor (crea la tarea con el título recortado a 60, estado
> pendiente, expediente y notas del detalle, y marca `aplicada`). Apuntes pasa
> de sección de Economía a vista propia (adaptación documentada); los agregados
> económicos siguen en EX-13. La búsqueda rellena sus huecos en el orden del
> legacy (peritaciones → tareas → … → lecciones) y deja honorarios para EX-13;
> Apuntes no entra. `data/calendario.json` global y `data/backlog/<asiento>/`
> se importan con `legacy_ex06.py` (dry-run por defecto). El arranque E2E
> limpia las colecciones de negocio para que la suite sea repetible.

**EX-07 · Horas y diario de obra.** `/api/horas`, imputación y borrado con
gate, diario con foto + voz (`diario-obra`). Tablas: `horas`, `diario_obra`
(adjuntos en disco del VPS con ruta registrada en tabla, en contenedor con
volumen).

> **Cerrado (2026-10-22).** Se re-derivaron de la fuente el cuerpo plano de
> `/api/horas`, el 400 `EXPEDIENTE_O_TIPO_REQUERIDO`, el 404 sin revelar, la
> normalización de tipo/fase/nota/minutos, la visibilidad por rol (jefe ve el
> asiento; el resto lo suyo, con respaldo por etiqueta `usuario` para filas
> históricas) y la forma genérica del CRUD de `diarioobra`. **Adaptación del
> plan**: las fotos dataURL del legacy se decodifican, se validan por *magic
> bytes* (JPEG/PNG/WebP), se guardan en disco con nombre generado por el
> servidor y se registran en `diario_adjuntos`; la respuesta solo devuelve
> `{id, nombre, kb, url}` y la descarga es una ruta autenticada con RLS. El
> directorio sale de `DIARIO_ADJUNTOS_DIR` (volumen persistente en producción,
> documentado en README-OPS y `.env.example`); los tests lo redirigen a un
> directorio temporal. Borrar o reemplazar fotos elimina los ficheros que
> sobran. La voz es Web Speech API en el navegador (es-ES, continuo,
> interim) con un intérprete puro (`visita`, `incidencia|problema|fallo`,
> `nota|recordatorio`, `y guardar`), sin ruta de servidor. `GET /api/horas`
> añade `puedeBorrar` por fila y `totalSemana`, calculados en servidor. Las
> tres tablas nuevas llevan RLS por asiento; los DELETE pasan por el gate de
> EX-03 sin duplicarlo y el 428 queda auditado. La migración 0010 no edita
> seeds de contrato: `/api/horas` y `/api/oficina/...` ya resolvían `oficina`.
> `legacy_ex07.py` importa horas y diario con dry-run por defecto, conserva
> `usuario` con `usuario_id` nulo y extrae las fotos con el mismo servicio.
> Horas y diario **no** entran en `/api/buscar`.

**EX-08 · Panel y agregados** (vista Panel): `/api/estado`, indicadores del
asiento (riesgos, parte del día, plan semanal). Solo leído desde las tablas
propias de las oleadas 3 — nada de ficheros sueltos.

> **Cerrado (2026-10-22).** Ruta canónica `GET /api/panel` y `GET /api/estado`
> como alias exacto del mismo cuerpo (oculto de OpenAPI): en la fuente
> `/api/estado` solo era el alias del proxy TERRAL del sidecar normativo
> (EX-19), no una ruta de panel, así que no se inventa un health ni se porta el
> sidecar. El panel es solo lectura sobre las tablas de EX-04…EX-07: **sin
> tabla, columna ni migración nueva** y **sin `legacy_ex08.py`**, porque no hay
> colección JSON propia que volcar. El ponderado se fija redondeando por ítem
> con la semántica de `Math.round` de `hechosEncargos` y sumando después (una
> sola cifra para el panel y para los hechos de EX-17; no se mezcla con la suma
> cruda de la tarjeta de la vista). Tareas 15, cobros 10, encargos 5 y trámites
> todos, con desempate estable por `id`; certificaciones por mes solo con
> datos y como máximo los 12 últimos; «en obra sin acta» compara `actas.fecha`
> (no `creado_en`) y sin acta también entra. Los indicadores `parteDelDia`,
> `riesgos` y `planSemanal` son hechos deterministas (listas y conteos) sin
> texto redactado, propuestas ni creación de tareas: la redacción es EX-17.
> `hoy` es inyectable en las funciones puras (UTC en la ruta) y el JSON lleva
> números, no cadenas. `/api/panel-precio`, `/api/politica-precio` y las rutas
> de IA no se implementan (EX-13/EX-17) y quedan fijadas con 404 en test.
> Tests: `test_ex08.py` y `test_ex08_seguridad.py` (401,
> 403 de plataforma, RLS entre asientos, parámetro `asiento` ignorado, GET sin
> eventos en el ledger y 405 en las escrituras) + Playwright `ex08.spec.ts`.

**EX-09 · Estudio, Formularios (diagnóstico/formulario2 con login propio),
Vigilancia, Trazas** (vistas Estudio, Formularios, Vigilancia, Trazas).
Doctrina crítica: los datos del estudio (económicos, empresas) **solo
rol estudio/gestor** — hay un test explícito porque ese bug se cazó una vez en
el legacy y no hay que reincidir.

> **Cerrado (2026-10-22).** Se re-derivaron de la fuente el documento del
> estudio por asiento (`ESTUDIO_CAMPOS`, PUT que reemplaza el documento entero,
> sin DELETE), las respuestas identificadas de los formularios (rondas
> archivadas + ronda vigente + Formulario 2, sin el código F2 hardcodeado ni
> economía), el login propio por código (token de 24 h con `type` `diag`/`f2`,
> cabeceras `X-Diag-Session`/`X-F2-Session`, rate limit y código tomado siempre
> del token), el guardado por sección con merge y `_meta`, la vigilancia de las
> dos familias y la vista de trazas. **Divergencia deliberada del `esInterno`
> legacy**: los datos del estudio son solo `estudio`/`gestor`; socio, técnico,
> delineante y operator reciben 403 `SOLO_ESTUDIO_TITULAR` (el test del asiento
> piloto que se cazó en el legacy queda cubierto). «Sección completada» se
> unifica en el criterio de F2 (al menos un valor no vacío), documentando la
> diferencia con el conteo por claves del legacy en diagnóstico.
> `/api/formulario2/admin` no existe (404, como en la fuente; la vigilancia de
> oficina cubre el caso). Las trazas leen `auditoria_eventos` (no hay tabla
> paralela), devuelven las últimas 200 invertidas del asiento y adaptan las
> columnas a lo que el ledger guarda (método, módulo, ruta, estado, actor); el
> id del registro no existe en el ledger. Los eventos de los formularios se
> auditan globalmente con asiento nulo (el código no es un asiento) y por eso
> no aparecen en las trazas del asiento. Modelo `0011_estudio_formularios`:
> `estudio_datos` con RLS (SELECT/INSERT/UPDATE, sin DELETE), códigos globales
> de solo lectura para `terralia_app`, respuestas en JSONB con ronda vigente
> única y accesos append-only (`origen` separa los nuevos de los importados).
> No se añade seed de contrato. `legacy_ex09.py` importa estudio, códigos,
> respuestas y accesos con dry-run, checksum estable e idempotencia; **no**
> importa `oficina/trazas.jsonl`. El Panel añade solo el bloque no económico
> (rondas archivadas y estado del Formulario 2). Tests: `test_ex09.py`,
> `test_formularios.py`, `test_ex09_seguridad.py`, `test_import_ex09.py` +
> Playwright `ex09.spec.ts`.

### Oleada 4 — Mesa de obra y CAD (EX-10…EX-12)

**EX-10 · Proyectos, planos y mesa** (módulo `mesa_obra`; vista Mesa): subir
plano (PDF/DXF) con validación de tipo y firma binaria, calibrado de escala,
tomas de medición (área/longitud/recuentos), deshacer. Front:
`frontend/src/pages/mesa/` con react-konva.
- Test portado a Playwright: el flujo "mesa a fondo" de las rondas 6-10
  (crear proyecto, dibujar cota, calibrar con el modal, medir en m² y
  verificar que el servidor persiste items y escala).
- `tests/mesa-proactiva.test.js` → servicio determinista de sugerencias en
  vivo (habitaciones típicas, muros paralelos a distancia de habitación,
  losas grandes sin puerta marcada), con prioridad de los avisos de seguridad.

> **Cerrado (2026-10-22).** Se re-derivaron de la fuente el listado ordenado
> por `actualizadoEn` con `numItems`, el alta con «Proyecto sin nombre»
> recortado a 120, la fusión del PUT (conversación a las últimas 60 y
> coordinaciones a las últimas 30), el 404 sin revelar, el gate humano del
> borrado, la subida binaria con `X-Tipo`, magic bytes y nombre generado, y la
> descarga autenticada. **Adaptaciones**: el 403 `PROYECTO_DE_OTRO_ASENTO` del
> legacy pasa a 404 `PROYECTO_NO_EXISTE` (no se revela la existencia); no se
> porta `ASENTO_REQUERIDO` (el asiento es de la sesión); el servido estático
> `/planos/...` desaparece y un test fija su 404. El snapshot pre-borrado del
> legacy **no** se porta: snapshots/backup son EX-25 y el gate + ledger
> intent/result bastan. Los valores de longitud/área/recuento y la conversión
> m/cm/mm/ft se calculan en `app/services/geometria.py` (sin economía: precio
> y desperdicio solo se guardan para EX-13). Las mediciones se reemplazan de
> forma atómica por id; los tipos inválidos responden 422 `MEDICION_INVALIDA`.
> Los planos viven en `PLANOS_DIR` (volumen persistente documentado), se
> validan por magic bytes y se sirven solo por ruta autenticada con RLS; el
> DXF queda fuera (EX-11) y responde 415. Las sugerencias proactivas son un
> servicio puro (`app/services/mesa_proactiva.py`) que reproduce los cuatro
> detectores y la prioridad aviso > escala > habitación > paralelo; el
> polígono envolvente se calcula en servidor. `POST /api/proyectos/calibrar`
> y `/sugerencias` son rutas de consulta excluidas explícitamente del ledger.
> Modelo `0012_mesa_ex10`: `proyectos`, `mediciones` (puntos JSONB justificado
> por geometría variable) y `planos` (sin DELETE para `terralia_app`), las tres
> con RLS por asiento. Tests: `test_ex10.py`, `test_mesa.py`,
> `test_mesa_proactiva.py`, `test_ex10_seguridad.py`, `test_import_ex10.py` +
> Playwright `ex10.spec.ts`; `legacy_ex10.py` importa proyectos, mediciones y
> planos referenciados con dry-run, checksum e idempotencia. No se toca
> `/api/buscar`, `/api/panel` ni `/api/oficina/hechos`.

**EX-11 · CAD: DXF + FreeCAD.** `cad/dxf_a_json.py` pasa a utilidad backend
(ezdxf ya vive en el Python del contenedor — ventaja directa del port a
FastAPI), rutas `/api/cad/{dxf,estado}`, importación a Mediciones con
distintivo «DXF», escala desde `$INSUNITS`. Fixtures portados de
`tests/cad.test.js` (9 casos): DXF R2018 en mm y R12 sin unidades; Salón
12,00 m², Cocina 7,50 m² exactos, 3 puertas, 23,14 m de muros.
- FreeCAD (`/api/freecad`): el sidecar «obra-cad» del VPS (127.0.0.1:9275 con
  token y cola) se sustituye por un worker FreeCAD propio con la misma
  disciplina (un trabajo a la vez, tiempo y memoria limitados, `freecadcmd`);
  mientras el worker no exista, la fase DXF sigue funcionando sola.
- `deploy`: si el VPS no tiene FreeCAD, la ruta responde 501 como en el
  legacy y el resto de la oleada sigue en verde.

> **Cerrado (2026-10-22).** Se re-derivaron de la fuente la firma DXF/DWG, los
> límites (400 000 vértices, profundidad de bloque 4), el aplanado de curvas,
> la explosión de INSERT con herencia de capa «0», los recintos con área y
> perímetro, los bloques sin `*`/`_`, las cotas y `$INSUNITS`. **Adaptaciones**:
> el DXF se registra en `planos` (`tipo='application/dxf'`, nombre UUID, bytes y
> sha256) y su geometría en `cad_dxf` (JSONB, sin reparsear en cada GET); el
> binario vive en `PLANOS_DIR`. Las unidades forzadas al subir mandan sobre
> `$INSUNITS`; la corrección posterior reparsea el binario inmutable (sha256
> intacto) y es idempotente. El vínculo al proyecto deriva el tipo del registro
> y responde 404 `PLANO_NO_EXISTE` para ajeno/inexistente; subir un DXF por
> `/api/planos` sigue siendo 415. `mediciones.ref` (índice único parcial) hace
> idempotente la importación DXF/FreeCAD. FreeCAD se sustituye por un worker
> propio (`freecadcmd` en proceso aparte, un trabajo a la vez, 90 s, memoria
> limitada) con artefactos en `FREECAD_DIR`; **este host no tiene `freecadcmd`
> ni `ifcopenshell`**, así que la generación real queda bloqueada y probada con
> un binario falso. La ruta sin binario responde **501** (el B0 legacy usaba
> 503) y `/api/freecad` pasa al contrato `cad` con la seed 0014. DWG no tiene
> conversor: 415 `DWG_NO_SOPORTADO`; `CAD_DWG2DXF` queda como límite
> documentado. No se portan «Ver en 3D», BCF, visor 3D ni `/api/ifc/*` (EX-12).
> Tests: `test_cad_dxf.py`, `test_cad_seguridad.py`, `test_freecad.py`,
> `test_import_ex11.py` + Playwright `ex11.spec.ts`.

> **Cerrado (2026-10-22).** Se re-derivaron de la fuente el contrato del parser
> SPF (`IfcSpace`, `IfcWall`/`IfcWallStandardCase`, `IfcSlab`;
> `IfcElementQuantity` + `IfcRelDefinesByProperties`; elección `Net*` → no
> `Gross*` → primera; muro→longitud/área, espacio/losa→área/longitud;
> `IFC_NO_LEGIBLE`; no adivinar cantidades), el fixture `puente.ifc` (5
> elementos, 4 con cantidad, Salón 24,5 m², Muro fachada 6,2 m, Muro interior
> 9,75 m², Losa 20 m², GUID con `$`, puerta excluida), el endpoint
> `POST /api/ifc/informe` (cuerpo crudo, 8 MB → 413, 422 `IFC_NO_LEGIBLE`,
> 401/403, sin guardar el fichero) y el proxy BCF (estado, modelos, QTO,
> psets, geometría, clash, topics/comentarios/viewpoints, `X-API-Key`,
> timeout 180 s, `Cache-Control: no-store`, 503 `BCF_NO_CONFIGURADO` /
> `BCF_NO_DISPONIBLE`). **Decisiones**: `ifcopenshell` instala (wheel
> manylinux), pero mutila los acentos del fixture (`Salón` → `Saln`) y no
> reproduce el contrato; **no se añade la dependencia** y el parser SPF se
> porta a Python puro (`app/services/ifc_spf.py`). BCF se integra como
> **proxy opcional** a un sidecar externo (`BCF_CORE_URL` +
> `BCF_CORE_KEY`): no va en Docker, no se leen sus ficheros locales y sin
> configuración todo `/api/bcf/*` responde 503. La propiedad vive en
> `bcf_modelos` (0015; RLS SELECT/INSERT, sin UPDATE/DELETE/TRUNCATE para
> `terralia_app`), no se duplica `proyectos` y un proyecto/modelo ajeno
> responde 404 sin revelar (`PROYECTO_NO_EXISTE` / `MODELO_NO_ENCONTRADO`).
> `POST /api/ifc/informe` se clasifica como **POST de consulta**
> (`RUTAS_CONSULTA_POST`, sin ledger) y `/api/ifc` no necesita seed 0016; las
> mutaciones BCF se auditan con el módulo `bcf` de la 0004. El QTO se
> normaliza en servidor (`/mediciones`: prioridad m³→m²→m, escala
> `unit_scale`, `origen:'ifc'`, `precio:0`, `ref` estable `ifc:<model>:<guid>`)
> y el navegador no recalcula cantidades. El visor `/visor-bcf` usa `three`
> empaquetado por Vite (sin CDN), pide solo triángulos y no descarga el IFC
> original; «Ver en 3D» del panel FreeCAD descarga el `modelo.ifc`
> autenticado, lo sube por multipart y abre el visor, con mensaje claro si no
> hay sidecar. **Bloqueo documentado**: este host no tiene
> `obra-bcf-core`, así que el proxy se prueba contra un **sidecar HTTP falso**
> (no es validación real) y el E2E solo cubre el 503 y la ausencia de
> geometría simulada. Tests: `test_ifc.py`, `test_ifc_seguridad.py`,
> `test_bcf.py`, `test_bcf_seguridad.py` + Playwright `ex12.spec.ts`.

### Oleada 5 — Economía sellada (EX-13…EX-15)

**EX-13 · Economía y honorarios.** `economia-calculo.js` (el motor, requerido
por el servidor) se reescribe en Python puro con el **dataset dorado**:
coste/hora 37,50 €, suelo 50 €, mínimo 57,69 €, DSO 30 días — clavados al
céntimo en `backend/tests/economia_dorada.py`. Tablas: `honorarios`,
`politica_precio`, `panel_precio`, `economia` (plan económico, tesorería).

> **Cerrado (2026-10-22).** Motor puro en `app/services/economia.py`
> (equipo, política, ventas, presupuesto, tesorería, honorarios, cronograma,
> productividad y panel) y persistencia del plan, propuestas, política y foto
> del panel. El dataset dorado se fija en `economia_dorada.py` y se demuestra
> en `test_economia.py`: 37,50 / 50 / 57,69, `ssPct=0`, equipo vacío, socio
> sin SS y ⅓ fuera del directo, `H = CD/(1−CE−BB)` con CE/BB al céntimo,
> `PORCENTAJES_INVALIDOS` (CE+BB ≥ 95), semilla exacta del plan (6 personas,
> 3 ventas, 30 cuentas A/B/D, tesorería 12+4, 7 fases y propuesta), ventas
> ponderadas, A/B/C/D/E a 1 decimal, tesorería con mínimo y meses en rojo,
> cronograma encadenado y KPI. **Decisiones de adaptación**: el documento
> canónico es `GET/PUT /api/economia` (módulo `economia`); se conservan
> `/api/politica-precio` y `/api/panel-precio` y la seed **0017** las añade al
> módulo (1.2.0); las propuestas son
> `/api/economia/honorarios/propuestas` con DELETE gateado. Roles:
> `socio`/`estudio`/`gestor`; delineante, técnico y operador → 403
> `ROL_SIN_ACCESO` (el legacy solo bloqueaba al delineante; los datos son
> salarios). El GET del plan devuelve la semilla sin persistir y el PUT
> guarda; el POST de honorarios no persiste y va en `RUTAS_CONSULTA_POST`; el
> ledger de las mutaciones lleva módulo `economia` y solo `duracion_ms`.
> `panel_precio` es una fila por asiento con la última foto y `calculado_en`
> (no histórico). El panel de EX-08 no añade la tarjeta del balance: `/api/panel`
> es de todos los roles y el balance es salario-dependiente. Se añaden
> `expedientes.horas_previstas` y `encargos.horas_estimadas` (aditivo, nullable)
> para previstas vs consumidas y coste de licitación; `planVsReal` empareja
> `categoria` con `concepto` porque el `Apunte` nuevo no tiene `grupo`.
> Redondeo fijado en test (`N2`, `floor(x+0,5)`, `toFixed` con
> `ROUND_HALF_UP`). Migración **0016** (cuatro tablas con RLS, sin DELETE para
> `terralia_app` salvo propuestas) y seed **0017**; `alembic check` sin deriva
> y downgrade/upgrade probado. Frontend `/oficina/economia` con nueve pestañas
> (Equipo, Ventas, Presupuesto, Tesorería, Honorarios, Cronograma,
> Productividad, Propuesta y Precio), cifras de servidor y 403 claro. Tests:
> `test_economia.py`, `test_economia_seguridad.py` + Playwright
> `ex13.spec.ts` (3 tests). `make check` 792 tests y Playwright 10 specs.

**EX-14 · BC3 y paquetes.** `bc3.js` (entrada y salida) → librería Python
(`backend/app/services/bc3.py`); fixtures de `tests/test_bc3_entrada.js` y
`test_bc3_salida.js`. `/api/exportar` + `/api/paquete/{export,import}`: ZIP
con descarga única.

> **Cerrado (2026-10-22).** Se re-derivaron de la fuente el códec FIEBDC-3
> completo (`~V`/`~C`/`~P`/`~M`/`~T`, W1252, CRLF, cantidades y precios a 3
> decimales con desperdicio absorbido, importes half-up a 2, `~E` rechazado y
> errores con línea/motivo), los fixtures propio y ajeno (2 capítulos y 3
> partidas, `~D` ignorados, coma decimal, `~T`, partida sin `~M`, capítulo por
> prefijo), la exportación global (11 colecciones del legacy ampliadas a la
> lista fija `EXPORTABLES`) y el paquete `obra-paquete/1` (expediente, proyecto,
> evidencias, topics BCF, manifiesto y dedupe). **Decisiones**: enlace
> `expedientes.obra_id` nullable con FK `ON DELETE SET NULL` (se descarta
> `proyectos.expediente_id`); rutas `GET /api/proyectos/{id}/bc3` y
> `POST /api/proyectos/{id}/bc3/import` (cuerpo crudo, 5 MB, solo añade);
> ZIP en memoria con `threading.Lock`, TTL 10 min y 50 MB, asumiendo
> `UVICORN_WORKERS=1` (sin tabla ni volumen); exportación para
> socio/estudio/gestor y `estudio_datos` solo para estudio/gestor (el socio nunca
> recibe los datos del estudio); paquete JSON (no ZIP) con `evidencias: []`
> porque EX-19 no estaba implementado al cerrar este paquete (EX-19 lo amplió
> después: el paquete ya exporta e importa las evidencias del expediente con
> dedupe, ver su cierre); `tipo='bc3'` en `TIPOS_MEDICION`/CHECK con
> cantidad/unidad explícitas y `ref` estable `bc3:<código>` (reimportar es
> idempotente); sin seed 0019 (`/api/exportar` y `/api/paquete` resuelven
> `plataforma`, BC3 resuelve `mesa_obra`); `POST /api/paquete/export` es
> consulta y no deja ledger. Límites: BC3 5 MB, paquete 10 MB, ZIP 50 MB, 5000
> partidas/items y 50 DOCX; DOCX OOXML mínimo con `zipfile` (sin dependencias). Migración **0018**
> (columna e índice, CHECK recreado, sin tabla nueva) con downgrade/upgrade
> probado. Frontend: botones BC3 en la mesa, `obraId` y paquete en
> Expedientes, y «Exportar todo (ZIP)» en el Dashboard. Tests:
> `bc3_soporte.py`, `test_bc3.py`, `test_exportar.py`, `test_paquete.py`,
> `test_ex14_seguridad.py` + Playwright `ex14.spec.ts` (4 tests). `make check`
> 855 tests y Playwright 11 specs / 18 tests.

**EX-15 · Dossier PDF.** `/api/pdf` + `dossier.js`: weasyprint en Python
(sustituye a Chromium/Gotenberg) con plantillas Jinja2; boletín de dirección
descargable en PDF con fallback a impresión.

> **Cerrado (2026-10-23).** El dossier se genera en proceso con
> **WeasyPrint 66.0 + Jinja2 3.1.6** (pinchados en `requirements.txt`; el
> `Dockerfile` instala las libs de Pango/HarfBuzz/fuentes de bookworm). El PDF
> es efímero (memoria), no hay servicio, volumen ni variable nueva.
> **Decisiones**: el documento primario es el dossier (plano anotado,
> mediciones/presupuesto, comprobaciones con evidencia, pendientes y pie de
> no-visado). El **boletín de dirección** se implementa como plantilla y
> contrato tipado (`{fecha, texto, motor?}`) reutilizable por EX-20, sin UI ni
> datos reales. La **memoria técnica** queda excluida: depende del motor de
> comprobaciones normativas/predimensionado, que no está portado. Las
> evidencias UrbaLex (EX-19) tampoco entran.
> **API**: `POST /api/pdf` con cuerpo tipado y cerrado
> (`{documento:"dossier", proyectoId, nombre?}` o
> `{documento:"boletin", fecha, texto, motor?}`); **no acepta `html` del
> cliente** (el legacy era proxy/SSRF) y responde 422 `PDF_INVALIDO` si llega.
> `GET /api/proyectos/{id}/dossier` devuelve el mismo HTML escapado
> (`text/html`, `no-store`) para `window.print()`. El plano raster
> (PNG/JPEG/WebP) se incrusta desde `PLANOS_DIR` con overlay SVG de las
> mediciones; PDF/DXF se referencian sin convertir. El render usa un
> `url_fetcher` que rechaza recursos externos y un hilo con tope de 30 s.
> Límites: cuerpo 8 MB, 5000 mediciones, PDF 25 MB; códigos
> `PDF_NO_CONFIGURADO` (501), `PDF_NO_DISPONIBLE` (503),
> `PDF_DEMASIADO_GRANDE` (413) y `PROYECTO_NO_EXISTE` (404). Cualquier rol del
> asiento puede generar el dossier; `?asiento=` se ignora y RLS oculta el
> proyecto ajeno. El nombre del PDF lo sanea el servidor
> (`Content-Disposition`). **Auditoría**: `POST /api/pdf` es consulta y se
> añadió a `RUTAS_CONSULTA_POST` (sin ledger, con test). Tests:
> `pdf_soporte.py`, `test_pdf.py`, `test_pdf_seguridad.py` + Playwright
> `ex15.spec.ts` (4 tests). `make check` 892 tests y Playwright 12 specs / 22
> tests. `alembic check` sin deriva (sin migración 0019). La imagen backend se
> construyó y se verificó el render de WeasyPrint dentro del contenedor.

### Oleada 6 — IA con doctrina (EX-16…EX-19)

**EX-16 · Asistente chat.** `/api/chat`: proxy OpenAI-compatible/Anthropic;
se filtran los mensajes con rol `system` que lleguen del cliente (bug cazado
en legacy); límite por sesión `LLM_LIMITE_MIN` (20/min por defecto); rate
limit. La voz (Web Speech API) es un asunto de frontend y viaja con la vista.

> **Cerrado (2026-10-23).** `POST /api/chat` con cuerpo tipado
> `{mensajes:[{role,content}], proyectoId?}` y **sin `contexto` libre del
> cliente** (extra → 422 `CHAT_INVALIDO`). Dos proveedores: **OpenAI-
> compatible** (`{base}/chat/completions`, `Authorization: Bearer`) y
> **Anthropic** (`{base}/messages`, `x-api-key` + `anthropic-version`).
> Variables (todas opcionales): `LLM_PROVIDER` (defecto `openai`),
> `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_LIMITE_MIN` (20),
> `LLM_TIMEOUT_SEGUNDOS` (60) y `LLM_MAX_TOKENS` (1200). Sin clave —o con una
> base que no sea `http`/`https`— responde **501 `LLM_NO_CONFIGURADO`** y el
> resto de la app sigue funcionando; defaults de modelo `gpt-4o-mini` y
> `claude-sonnet-5-5`.
> **Contexto**: lo construye el servidor desde `proyectoId` con
> `mesa.obtener`/`geometria.valor_item` (nombre, escala, zona, mediciones con
> valor/unidad, comprobaciones con evidencia); cap de 30.000 caracteres con
> marca `…(recortado)`; sin asiento. **Saneado**: solo `user`/`assistant`,
> los demás roles se descartan sin rechazar; últimos 12, 8.000 caracteres por
> contenido y primer mensaje `user`; el `system` es siempre el del servidor.
> **Cuota** por usuario del asiento con ventana de 60 s, `threading.Lock` y
> memoria por worker (`UVICORN_WORKERS=1`), más el rate limit de ruta con
> `slowapi`. **Auditoría**: `POST /api/chat` se audita (no está en
> `RUTAS_CONSULTA_POST`); el ledger deja `intent`+`result` con módulo
> `asistente` y solo `duracion_ms`. **Sin persistencia**: la conversación
> vive en el cliente; no hay tabla ni `chat-uso.jsonl` (el uso de IA es
> EX-17). **API**: 401 sin sesión, 403 plataforma, 404 `PROYECTO_NO_EXISTE`,
> 413 `CHAT_DEMASIADO_GRANDE` (1 MB), 422 `CHAT_INVALIDO`/
> `MENSAJES_INVALIDOS`, 429 `CUOTA_LLM`, 501 `LLM_NO_CONFIGURADO`, 502
> `LLM_NO_DISPONIBLE` y 504 `LLM_TIMEOUT`; sin streaming, tools, imágenes ni
> búsqueda web. **Frontend**: ruta `/asistente` con selector opcional de
> proyecto e historial local; la mesa enlaza con el proyecto abierto; la
> respuesta se pinta como texto plano (nunca `dangerouslySetInnerHTML`). La
> voz es opcional y solo de navegador (`es-ES`, sin claves ni servicios): se
> implementa dictado y lectura con aviso claro si no hay soporte; el E2E solo
> prueba la degradación, no el reconocimiento real. Tests:
> `chat_soporte.py` (servidor LLM falso OpenAI/Anthropic), `test_chat.py`,
> `test_chat_seguridad.py` + Playwright `ex16.spec.ts`. `make check` 934
> tests y Playwright 13 specs / 25 tests. `alembic check` sin deriva: no hay
> migración ni seed (el módulo `asistente` ya existe en la 0004). No hay
> dependencia, servicio ni volumen nuevo (`httpx2` ya estaba).

**EX-17 · Copiloto: las 63 skills.** `ia-skills.js` se descompone skill a
skill: cálculo determinista en `backend/app/servicios/ia/hechos/<vista>.py`
(python puro, testeable sin LLM) y prompts en
`backend/app/servicios/ia/prompts/<vista>.yml` (se trasladan literales:
son datos de configuración, revisados en PR — única excepción sancionada al
clean-room). Propuestas saneadas contra lista blanca de campos (sin importes,
fechas ISO válidas, expediente existente del asiento) → **bandeja humana**,
misma interacción «aplicar/descartar» que la organización. Uso trazado en
tabla `ia_uso` (vista IA y datos).
- Tests: port de `tests/copiloto.test.js` (16 casos: LLM simulado
  OpenAI/Anthropic; las skills ejecutadas; saneado; aislamiento; rutas
  protegidas).

> **Cerrado (2026-10-23).** **API**: `GET /api/ia/skills?vista=` (catálogo
> público sin `instr`, filtrado por rol; `PanelPrecio` fuera del general) y
> `POST /api/ia/skill` con cuerpo cerrado `{vista, skill, entrada?, refId?,
> proyectoId?}` (`extra="forbid"`, 64 KB). El banco completo son **36 vistas /
> 102 skills**: 25 de oficina + `PanelPrecio`, 10 de mesa, con la libre
> `preguntar` en cada una. **Reutilización del LLM**: `chat.completar` admite
> `json`, `max_tokens`, `temperatura` y `timeout`; sin `LLM_API_KEY` las
> skills responden **200 con hechos y `aviso`** (el 501 es solo del chat) y no
> consumen cuota. **Prompts como datos**: `app/services/ia/prompts/` con
> `doctrina.txt`, `banco.json` (instrucciones literales, excepción sancionada)
> y `curso.json`; se descarta el `.yml` por vista para no añadir `PyYAML`.
> **Hechos**: Python puro en `app/services/ia/hechos` (oficina y mesa), con
> los cálculos y redondeos sellados (`3.000 €`, `>90 d`, `1 vencidas`, `1 con
> más de 60 días`, `1 posibles duplicados`, `2.268 €`). **Propuestas**: lista
> blanca exacta, sin importes (los tipos `numero`/`cliente` no se copian),
> fechas ISO, expediente existente y foco manda, 12/80; no se persisten.
> «Aplicar» usa el CRUD existente o el PUT de la mesa; la 0019 añade
> `mediciones.capitulo` (nullable) para persistir `partidas-capitulo`.
> **`ia_uso`**: una fila por ejecución (también sin LLM) y una por llamada
> real del chat de EX-16 (`vista='chat'`, `skill='asistente'`), sin contenido;
> RLS por asiento y `SELECT`/`INSERT` para `terralia_app` (sin
> UPDATE/DELETE/TRUNCATE). **Auditoría**: `/api/ia/skill` se audita con módulo
> `copiloto_ia` y solo `duracion_ms`; los GET no. **Permisos**: matriz de los
> seis roles (`DatosEstudio`/`Vigilancia`/`Estudio` solo titular; `Economia`/
> `Honorarios`/`PanelPrecio` solo socio/estudio/gestor; `Certificaciones`
> vetada al delineante); proyecto ajeno/inexistente → 404. **UI**: ruta
> `/copiloto` con panel reutilizable (oficina y mesa), hechos, texto plano y
> «Aplicar»/«Descartar». **No portado**: Normativa (EX-19), Organización
> (EX-20) y Terral de la mesa devuelven hechos disponibles y aviso explícito.
> Tests: `ia_soporte.py`, `test_copiloto.py`, `test_ia_seguridad.py` +
> Playwright `ex17.spec.ts`. `make check` **1004 tests** y Playwright **14 specs
> / 28 tests**. `alembic check` sin deriva en test y dev; downgrade/upgrade de
> la 0019 probado; `terralia_db` intacta. Sin dependencias, servicios,
> volúmenes ni cambio de `Dockerfile`.

**EX-18 · Automedición IA.** `/api/ia/automedir`: visión (Gemini/OpenRouter)
**solo con disparo explícito del usuario**, render de la imagen del plano
(los ficheros nunca salen del servidor), JSON de ejemplo validado (el legacy
corrigió un prompt con JSON malformado).

> **Cerrado (2026-10-23).** **API**: `GET /api/ia/automedir` (estado sin
> clave) y `POST /api/ia/automedir` con cuerpo cerrado
> `{proyectoId, buscar?}` (`extra="forbid"`, 16 KB). El cliente **no** envía
> imagen ni contexto: el servidor lee el plano raster del asiento con
> `mesa.obtener` + `mesa.obtener_plano` desde `PLANOS_DIR`. Solo PNG/JPEG/WebP
> (tope 8 MB); PDF/DXF → **415 `PLANO_NO_AUTOMEDIBLE`** (no hay rasterizador
> y no se añade; `Pillow` no se usa ni se pinea). Sin plano →
> `400 PROYECTO_SIN_PLANO`; fichero ausente → `404 PLANO_NO_EXISTE`.
> **Configuración propia** `VISION_PROVIDER` (`openai`/`openrouter`/`gemini`),
> `VISION_API_KEY`, `VISION_BASE_URL`, `VISION_MODEL`,
> `VISION_TIMEOUT_SEGUNDOS` (120) y `VISION_MAX_TOKENS` (2400), sin respaldo a
> `LLM_*`: sin clave, **501 `VISION_NO_CONFIGURADA`** y el resto de la app
> sigue. OpenAI-compatible con `image_url`, OpenRouter con
> `provider.data_collection='deny'` y Gemini con `generateContent`,
> `inline_data` y `responseMimeType=application/json`; `httpx2`, la cuota
> (`LLM_LIMITE_MIN`, compartida con el chat) y el rate limit `slowapi` se
> reutilizan sin duplicarlos. **Contrato único** de elementos
> `{tipo:"area"|"longitud"|"recuento", etiqueta<=80, poligono:[[x,y],...],
> confianza:0..1|null}` con coordenadas enteras 0-1000, mínimos por tipo,
> recuento de 1 punto, máximo 60 y `descartados`; JSON ilegible o vacío →
> 502; `elementos:[]` → 200 con `aviso`; `buscar` ≤200 como dato. **`ia_uso`**:
> una fila por llamada real (`vista='Mesa:IA'`, `skill='automedir'`), sin
> imagen, prompt ni elementos; `GET /api/ia-uso` la separa y deja de
> declararla `disponible:false`. **Auditoría**: POST auditado (módulo
> `ia_automedicion`, solo `duracion_ms`), fuera de `RUTAS_CONSULTA_POST`; GET
> no. **Permisos**: los seis roles del asiento, proyecto ajeno/inexistente →
> 404, plataforma → 403. **UI**: `PanelAutomedir` en `/mesa` con estado de
> visión, `buscar`, clic explícito, elementos y «Aplicar»/«Descartar» (el PUT
> existente con `origen:'ia'` y `confianza`; nada automático), sin captura de
> canvas ni `dangerouslySetInnerHTML`. **No portado**: captura de imagen del
> cliente, rasterización de PDF/DXF, streaming, tools y web. Tests:
> `automedir_soporte.py`, `test_automedir.py`, `test_automedir_seguridad.py` +
> Playwright `ex18.spec.ts`. Sin migración (0019 sigue siendo head), sin
> dependencias, servicios, volúmenes ni cambio de `Dockerfile`;
> `terralia_db` intacta. Bloqueo documentado: no hay proveedor de visión real
> en este host; el contrato se prueba con servidor HTTP falso y el E2E
> intercepta `POST /api/ia/automedir`.

**EX-19 · UrbaLex y evidencias.** Cliente del sidecar UrbaLex (URL con clave
en `.env` del proyecto — el legacy aprendió que la clave jamás en el front);
`/api/enlaces/urbalex` entregada solo con sesión; `/api/geo/consulta` +
jurisprudencia CENDOJ; certificados de vigencia; `/api/evidencias` con gate
humano de borrado.

> **Cerrado (2026-10-23).** **Configuración y transporte**: `URBALEX_BASE_URL`
> (túnel privado, solo servidor) y `OBRA_URBALEX_COMPLETO_URL` (URL externa con
> clave, solo con sesión); `PAPERLESS_URL`/`PAPERLESS_TOKEN`/`GOTENBERG_URL`
> opcionales y `TERRAL_BASE_URL`/`TERRAL_CODIGO` para geo. Los timeouts (salud
> 15 s, consulta 30 s, vigencia 45 s, certificado 60 s, descarga 30 s) y la
> concurrencia (2 activos + cola 20) son **constantes de módulo**, no variables
> de entorno. Sin `URBALEX_BASE_URL` todo `/api/urbalex/*` responde 503
> `URBALEX_NO_CONFIGURADO`; con la cola llena, 503 `URBALEX_SATURADO`.
> `httpx2` sin redirecciones, solo `http(s)`, sin credenciales embebidas, tope
> de 4 MB y allowlist explícita (404 `RUTA_URBALEX_INVALIDA` para lo demás).
> **Rutas**: health, sentinel, norms, chat_decide, verify, certificates
> (emisión y descarga html/json con CSP `sandbox` y reescritura de enlaces),
> respuesta y consulta. **Redactor**: reutiliza `chat.configuracion_llm`,
> `chat.completar` y `chat.consumir_cuota`; prompts como datos
> (`prompts/redactor.txt`, `normalizador.txt`), temperatura 0, 900 tokens y
> cierre obligatorio «Requiere revisión por el arquitecto responsable.» Si no
> cita ninguna unidad, `citacion_valida:false` y no se muestra texto. Sin LLM,
> `/respuesta` responde 503 `RESPUESTA_NO_CONFIGURADA` y `/consulta` 200 con
> fuentes + `aviso`; la abstención del sidecar se muestra tal cual.
> **Evidencias**: migración **0020** con `evidencias` (RLS por asiento,
> `SELECT/INSERT/UPDATE/DELETE` para `terralia_app`, sin `TRUNCATE`, índices y
> downgrade probado). La revisión `pendiente_revision` se **deriva** de
> `sentinel/status`; solo se guardan `vigente`/`revisada`. `payload` con lista
> blanca (≤64 KB) y `archivo` ≤32 KB; nunca la respuesta cruda. Anclas a
> expediente/obra/modelo/GUID con 404 sin revelar; el borrado usa el gate
> global (428/200). El archivo Paperless+Gotenberg es opcional: 501
> `ARCHIVO_NO_CONFIGURADO` sin variables. **Paquete y dossier**: el paquete
> (`obra-paquete/1`) exporta e importa evidencias con dedupe por id (UUID
> derivado estable si el id existe en otro asiento); el dossier PDF incluye
> aditivamente las `dossier=true` con aviso de no certificación administrativa.
> **Geo**: `/api/geo/consulta` se porta como proxy Terral (no UrbaLex), con
> cuerpo `{x,y,zoom?,capa?}`, 400 `COORDENADAS_INVALIDAS` y 503/502/504; es
> consulta pura y se añadió a `RUTAS_CONSULTA_POST` (sin ledger). **Enlace**:
> GET autenticado, 501 si falta la variable; nunca en JS estático.
> **Permisos**: los seis roles para consulta y evidencias; plataforma 403;
> `?asiento=` ignorado; RLS entre asientos. **Auditoría**: POST/PUT/DELETE de
> UrbaLex y evidencias con módulo `urbaLex` y solo `duracion_ms`; los GET no.
> **Transparencia**: no hay tabla `urbalex_uso`; solo la llamada real al
> redactor se traza en `ia_uso` (`vista='UrbaLex'`, `skill='redactor'`) y
> `GET /api/ia-uso` añade la función `normativa`, ya no «no portada».
> **UI**: ruta `/normativa` con Chat, Consulta, Vigencia, Certificados,
> Jurisprudencia, Evidencias y Estado; texto plano, abstención y fuentes
> visibles, certificados con avisos, revisión/dossier/borrado con confirmación
> y enlace condicional «Última consulta citada» desde el expediente. Tests:
> `urbalex_soporte.py` (sidecar/Paperless/Gotenberg falsos),
> `test_urbalex.py`, `test_evidencias.py`, `test_urbalex_seguridad.py`,
> `test_urbalex_ficha.py` + Playwright `ex19.spec.ts` (suite a 16 specs).
> `make check` **1208 tests** y Playwright **16 specs / 35 tests**.
> `alembic check` sin deriva en test y dev; `terralia_db` intacta. Sin
> dependencias, servicios, volúmenes ni cambio de `Dockerfile`. Bloqueo
> documentado: no hay sidecar UrbaLex, Terral, Paperless, Gotenberg ni CENDOJ
> reales en este host; el contrato se prueba con servidores falsos y el E2E
> intercepta las rutas externas.

### Oleada 7 — Agentes y organización (EX-20…EX-22)

**EX-20 · Organización Grok.** `organizacion.js` (10 departamentos, cadencias,
presupuesto de llamadas por ciclo, lock por asiento, aprendizaje de patrones,
boletín de dirección) → **runner DB-backed en proceso** (no hay Arq ni Redis en
el host; la cola y el lock viven en PostgreSQL, con liveness de 30 min).
Tablas: `org_ciclos`, `org_bandeja`, `org_estado`, `org_uso`; API
`/api/organizacion*`; vista Organización en React con la bandeja
«aplicar/descartar».

> **Cerrado (2026-10-23).** La cifra verificada es **10 departamentos**, no 9:
> el legacy incluye `oficina-bim` y su test lo exige. `org_patrones` **no se
> persiste**: se deriva de `org_bandeja` en cada lectura. `org_estado` es el
> equivalente justificado para ajustes, últimas ejecuciones e historial de
> cadencia. Se añadió `origen` nullable a las seis colecciones destino. Sin
> proveedor Grok real en este host; el contrato se prueba con un servidor xAI
> falso y el E2E intercepta la bandeja. Ruta `/organizacion`. Tests:
> `organizacion_soporte.py`, `test_organizacion.py`,
> `test_organizacion_seguridad.py`, `test_organizacion_worker.py` y
> `frontend/e2e/ex20.spec.ts` (suite a 17 specs). Sin dependencias, servicios,
> volúmenes ni cambio de `Dockerfile`.

**EX-21 · Agentes (orquestador).** `agentes.js` (`/api/agentes/*`): skills,
mesa, proyectos, freecad, organización — como acciones de agentes sobre la
API nueva; guardia EEE con `deploy/subencargados.json` (solo proveedores
`eee:true` cuando `IA_SOLO_EEE=1`).

> **Cerrado (2026-10-23).** Tokens `obra_ag_…` con hash SHA-256 + sal y
> comparación en tiempo constante; la verificación se hace con el rol
> propietario (el token no tiene asiento hasta resolverse) y la revocación es
> inmediata. Presets del legacy y `cubreVista` (`Mesa:*` cubre toda la mesa);
> `Vigilancia`/`DatosEstudio`/`Trazas` solo explícitos. El agente ejecuta con
> rol efectivo mínimo (`operator`): el ámbito no amplía el rol y los datos
> internos/económicos siguen vetados. Rutas `yo`, `skills`, `skill`,
> `organizacion`, `cad`, `proyectos`, `skill-mesa`, `freecad`, `freecad/{id}`
> y `normativa`; cuerpos cerrados, tope 16 KB, `RUTA_AGENTE_INVALIDA` para el
> resto y sin rutas HTTP de alta/revocación. Las propuestas se sanean y van a
> `org_bandeja` con `origen=agente:<id>`; los capítulos de mesa se excluyen
> (la bandeja conserva sus seis colecciones). Cuotas 30/min por token y 3
> FreeCAD/hora, en memoria por proceso (`UVICORN_WORKERS=1`), más la ventana
> LLM compartida con clave `agente:<id>`. FreeCAD reutiliza el servicio y
> responde 501 (el legacy usaba 503) sin `freecadcmd`. La guardia EEE es
> global (chat, visión, organización y redactor UrbaLex), con registro
> embebido saneado y fail-closed; `"parcial"` no cuenta. Cada llamada deja
> traza en `agentes_uso` (GET y POST) y `GET /api/ia-uso` añade `agentes` y
> `subencargados`/`guardiaEEE`. Contrato `agentes` con la 0022, orden 14 antes
> de `plataforma` (15). Solo CLI (`scripts/agentes_cli.py`), sin UI: Playwright
> sigue en 17 specs. Tests: `agentes_soporte.py`, `test_agentes.py`,
> `test_agentes_seguridad.py`, `test_eee.py` y `test_agentes_cli.py` (**55
> casos nuevos**: 52 tests + 3 rutas del contrato; `make check` 1304). Sin
> dependencias, servicios, volúmenes ni cambio de `Dockerfile`.

**EX-22 · MCP.** `mcp/servidor.js` (12 herramientas) reescrito con FastMCP
exponiendo las rutas nuevas; la OpenAPI autogenerada elimina el JSON a mano.

> **Cerrado (2026-10-23).** Servidor MCP **stdio** en
> `backend/scripts/mcp_servidor.py`, sin FastMCP ni dependencia nueva:
> JSON-RPC 2.0 por líneas (el framing del protocolo MCP para stdio) con la
> biblioteca estándar y `httpx2` (ya en `requirements.txt`). El cliente lanza
> `python -m scripts.mcp_servidor` con `TERRALIA_URL` y `TERRALIA_TOKEN` en el
> entorno del proceso hijo, nunca en argumentos ni logs. No hay servicio,
> puerto, contenedor ni volumen. Se conservan los 12 nombres y el orden del
> legacy; **10 herramientas** llaman a `/api/agentes/*` y **2 quedan como
> exclusión documentada** porque el contrato EX-21 no expone el dato
> (`terralia_aprendizajes` y `terralia_comparar_presupuesto_modelo`, que
> responden `HERRAMIENTA_NO_DISPONIBLE` sin llamar a la API). Esquemas
> cerrados, solo `http`/`https` sin credenciales/query/fragmento, sin
> redirecciones, sin proxy del entorno, timeouts acotados y 2 MiB de respuesta
> máxima. La API sigue aplicando ámbitos, rol efectivo, RLS, cuotas y
> `agentes_uso`; el servidor no accede a la base ni a ficheros. Sin ruta HTTP,
> módulo de contrato ni migración nuevos. Tests: `mcp_soporte.py`,
> `test_mcp.py` y `test_mcp_seguridad.py` (**41 casos nuevos**; `make check`
> 1345). Sin UI: Playwright sigue en **17 specs**. Sin dependencias, servicios,
> volúmenes ni cambio de `Dockerfile`/`requirements.txt`.

### Oleada 8 — Cutover (EX-23…EX-25)

**EX-23 · Importación de datos reales.** `scripts/import/` lee las colecciones
JSON de `data/` del asiento (fuera de git, en el VPS viejo): espejo JSONB →
tablas normalizadas, checksums, dry-run obligatorio, nunca a mano. El
`data/audit/audit.jsonl` histórico se re-encadena al ledger de Postgres.

> **Cerrado (2026-10-24).** `backend/scripts/import/legacy_ex23.py` orquesta la
> importación por asiento reutilizando `legacy_ex04…ex11` y añade economía
> (`economia`, `honorarios`, `politica_precio`), organización
> (`org_estado`/`org_ciclos`/`org_bandeja`), FreeCAD (`freecad_modelos` y sus
> artefactos) y el re-encadenado del histórico. **No se crea tabla espejo ni
> migración 0023**: las tablas normalizadas ya existen, los importadores son
> idempotentes y el manifiesto con checksums sustituye al staging persistente;
> un espejo JSONB duplicaría datos personales sin aportar corrección. Dry-run
> por defecto, `--apply` explícito, `--solo` por unidad y `--audit` para el
> ledger. El inventario clasifica **todo** el `data/`: lo no inventariado se
> excluye con motivo. Fuera: `usuarios.json`, `agentes.json`, `codigos.json`,
> sesiones, `port.json`, papelera, certificados, documentos, trazas de uso,
> exportaciones y documentos sin tabla destino (`maestro`, `sla`,
> `metricas-ahorro`, `indicadores-exito`). `panel_precio` no se importa porque
> el legacy no lo persistía. El histórico se verifica con el algoritmo legacy y
> solo se re-encadenan `intent`/`result` con método auditable; el resto se
> excluye con recuento. **La importación real no se ha ejecutado en este host**
> (no está el `data/` del estudio): el mecanismo se prueba con el fixture
> sintético `backend/tests/fixtures/import_ex23` y queda pendiente en el VPS
> viejo con la app parada y backup verificado. Tests:
> `import_ex23_soporte.py`, `test_import_ex23.py`, `test_import_audit_ex23.py`
> (**19 casos nuevos**; `make check` 1364). Sin UI, rutas HTTP, endpoint,
> worker, servicios ni volúmenes nuevos; `terralia_db` no se toca.

**EX-24 · La puerta final.** Playwright completo: las 24 vistas recorridas
sin un solo error de consola + los flujos reales (diario con voz, mesa con
ratón sintético, borrado con la ✕) + `make check` + higiene del legacy "sin
datos del estudio" convertida en job de CI (grep).

> **Cerrado (2026-10-24).** La fuente real tiene **25 entradas** en
> `VISTAS_OFICINA` (24 vistas de trabajo y la ayuda `Guia`); no se inventó
> ninguna vista para cuadrar el «24» del plan. El canario recorre las **25
> rutas protegidas actuales** con el gestor E2E y falla con cualquier
> `console.error`/`pageerror`, sin allowlist. Mapa: 20 vistas legacy portadas
> (Panel, Clientes, Encargos, Peritaciones, Expedientes, Ordenes,
> Certificaciones, Actas, Licencias, Tareas, Economia, Horas, Diario,
> Normativa, Lecciones, Estudio, DatosEstudio, Vigilancia, Trazas y
> Organizacion), `Honorarios` fusionada como pestaña de Economía,
> `IADatos`/`GuiaMesa`/`Curso`/`Guia` sin pantalla propia (el temario de Curso
> vive en los prompts del servidor), y cinco rutas actuales nuevas o
> adaptadas: Apuntes, Acta de evaluación, Mesa, Asistente y Copiloto. Las
> vistas especializadas `/visor-bcf`, `/login` y los formularios públicos
> quedan en sus specs (EX-12/EX-09). El canario intercepta solo las rutas
> externas de UrbaLex que Normativa consulta al montar; la degradación real
> 503/501 sigue en `ex19.spec.ts`. La voz del diario se prueba con un
> `SpeechRecognition` falso inyectado (Chromium headless no tiene Web Speech
> API): se verifica el cambio de tipo, el guardado con «y guardar» y la ✕ con
> confirmación, más la degradación visible sin API; **no** se probó voz real.
> `ex10.spec.ts` ya cubría la mesa con ratón sintético (plano, cota,
> calibración, m², guardado y recarga); EX-24 añade solo la aserción del
> banner proactivo con m². El borrado con la ✕ añade el 428 sin
> `X-Confirmar: SI` y el HTML almacenado escapado (sin `onerror`). El grep de
> la sección 4b de `puerta.sh` se convierte en `scripts/gate_sin_datos_estudio.sh`
> con `--self-test` y job de CI `higiene-datos`: escanea el árbol de trabajo,
> excluye `legacy/` (referencia con los datos originales y fuera de la
> imagen), el propio detector y logs/datos locales, y demuestra en cada
> corrida que el repo limpio pasa y un marcador sintético falla. Tests:
> `frontend/e2e/canario.spec.ts`, `frontend/e2e/confianza.spec.ts` y
> `frontend/e2e/soporte.ts`; `make check` sigue en **1364 tests** (sin tests
> de backend nuevos) y Playwright pasa a **19 specs / 43 tests**. No se tocó
> producto ni UI (el canario no encontró defectos de consola), no hay rutas
> HTTP, dependencias, servicios ni volúmenes nuevos, y `terralia_db` no se
> consulta ni migra. El cutover, snapshots, restauración real, DNS, Caddy,
> Uptime Kuma y los 7 días de mirada quedan para EX-25.

**EX-25 · Producción.** Levantar el stack con los datos importados, seed del
admin, `/api/health/ready` en Uptime Kuma, `backup-db.sh` verificado con una
restauración real, Caddy en el dominio definitivo, y 7 días de mirada con el
sistema viejo parado pero intacto como fallback; después, archivar el repo
original en GitHub.

> **En observación (2026-10-24; revisión 2026-10-31).** Este host es
> `vps-produccion`, pero **no es el VPS viejo** ni tiene su `data/`: no se
> ejecutó la importación real ni el cutover. Sí se ejecutó el despliegue base:
> `terralia_db` migrada de 0 a `0022_agentes_ex21` (47 tablas, 136 políticas
> RLS), `terralia-app` y `terralia-web` en `healthy` en `127.0.0.1:3070`,
> `seed_admin` idempotente y login 200, `/health`, `/api/health` y
> `/api/health/ready` en 200. Se montaron los directorios persistentes
> `data/{diario,planos,freecad}` (bind mounts; sin volúmenes nombrados ni
> servicios nuevos). El drill de backup/restore se hizo **de verdad**: backup
> de producción verificado por sha256 y `pg_restore -l`, restauración en
> `terralia_restore_test`, recuentos y migraciones iguales, RLS probada con
> dos asientos (sin contexto: 0 filas; `terralia_app` sin `BYPASSRLS`), ledger
> de `terralia_test` restaurado con **418 eventos `ok=true`**, ledger de
> producción con **4 eventos `ok=true`**, y rollback ensayado con
> `--clean --if-exists` (marcador eliminado, 5.1 s). El dump final de
> producción (194 228 B) se restauró y verificó; `terralia_restore_test` se
> eliminó. Backup diario programado a las 03:15 con retención de 14 días.
> **Tres defectos reales corregidos:** el entrypoint quedaba en `751 root:root`
> y `app` no podía leerlo (`chmod 755`); `backend/data/` (29 MB de artefactos
> sintéticos) entraba en la imagen (`.dockerignore`); y `ADMIN_EMAIL` usaba el
> dominio especial `.local`, rechazado por `EmailStr` (login 422), corregido a
> `example.com` con actualización de la fila y eliminación del duplicado.
> **Bloqueado:** no hay dominio ni DNS (Caddy sin bloque terralia), no hay
> monitor de terralia en Uptime Kuma (instancia con autenticación y sin
> credenciales en la sesión), no hay acceso al sistema viejo y no hay remoto
> Git ni autorización para archivar. `terralia_db` solo contiene el esquema y
> el admin de seed; no hay datos reales. **EX-25 no se marca hecho** hasta que
> transcurran los 7 días y se ejecute el cutover. Evidencias completas en
> `docs/DECISION_EX-25.md`.

### Oleada 9 — Administración de plataforma (EX-26)

**EX-26 · Backoffice de plataforma.** El admin de plataforma (cuenta sin asiento,
`asiento_id=NULL`) deja de caer en el shell de oficina y obtiene una interfaz y
una API propias para crear estudios/asientos, crear y asignar sus usuarios
admin, resetear contraseñas y desactivarlos. La oficina sigue siendo solo para
usuarios con asiento; el admin de plataforma no lee datos de negocio.

Esta capacidad **no existe en el legacy** (allí el rol `gestor` era un rol de
asiento y el alta se hacía con `codigos.json`/`usuarios.json` y CLI), así que
no se porta: se especifica en `docs/DECISION_EX-26.md`. Es además un
**prerrequisito del cutover real**: EX-23 excluye `usuarios.json`/`codigos.json`
y exige que el asiento destino exista, de modo que hay que crear el estudio y
su primer gestor antes de importar.

> **Implementado (2026-10-24).** API `/api/plataforma`, guards y layout
> `/plataforma`, comprobación de asiento activo, auditoría y tests. El alta de
> estudio + primer gestor es transaccional; el último admin de plataforma está
> protegido; un estudio inactivo devuelve `403 ASIENTO_INACTIVO`. Se añadió
> `POST /api/plataforma/usuarios` para crear otros admins de plataforma y se
> acepta `operador` como alias de `operator`. Sin migración, servicios,
> contenedores, volúmenes ni dependencias nuevas. Puerta: `make check`
> (**1404 tests**), Playwright **20 specs / 45 tests**, gates, build,
> `alembic check` y `docker compose config` en verde. El cutover real sigue
> pendiente y EX-25 continúa en observación. Detalle en
> `docs/DECISION_EX-26.md` §11.
>
> **EX-27 (2026-10-26, implementado).** El modelo de identidad cambia:
> las cuentas de plataforma viven en `platform_admins` (sin asiento ni rol de
> estudio), `users` exige `asiento_id` y el gestor gestiona a su
> equipo que no es gestor desde `/oficina/usuarios`. Se añade `/plataforma/admins` y
> `/plataforma/asistencia`. No hay conversión entre los dos tipos de cuenta.
> Ver `docs/DECISION_EX-27.md`.

## Especificación ejecutable — de dónde sale cada test nuevo

| Máquina legacy | Se convierte en |
|---|---|
| `tests/adversarial.test.js` | `backend/tests/test_aislamiento.py` + `test_borrados.py` (EX-01/EX-03) |
| `tests/integridad.test.js` | `backend/tests/test_ledger.py` + concurrencia con xdist (EX-02) |
| `tests/economia-dorada.test.js` + `economia-calculo.js` + `oficina-economia.js` + `server.js` (economía, honorarios, política y panel) (EX-13) | `backend/tests/economia_dorada.py`, `test_economia.py`, `test_economia_seguridad.py` + `frontend/e2e/ex13.spec.ts` |
| `tests/cad.test.js` (9 casos ezdxf) + `tests/test_freecad.js` + `freecad-puente.js` + `freecad_generar.py` (EX-11) | `backend/tests/test_cad_dxf.py`, `test_cad_seguridad.py`, `test_freecad.py`, `test_import_ex11.py` + `frontend/e2e/ex11.spec.ts` |
| `tests/test_ifc_puente.js` + `ifc-spf.js` + `bcf.js` + `visor-bcf.html` + `freecad-mesa.js` («Ver en 3D») (EX-12) | `backend/tests/test_ifc.py`, `test_ifc_seguridad.py`, `test_bcf.py`, `test_bcf_seguridad.py` + `frontend/e2e/ex12.spec.ts` |
| `tests/test_bc3_entrada.js` + `tests/test_bc3_salida.js` + `bc3.js` + `server.js` (`/api/exportar`, `/api/paquete/*`) + `tests/contrato.test.js` (ZIP y descarga única) (EX-14) | `backend/tests/bc3_soporte.py`, `test_bc3.py`, `test_exportar.py`, `test_paquete.py`, `test_ex14_seguridad.py` + `frontend/e2e/ex14.spec.ts` |
| `dossier.js` + `server.js` (`POST /api/pdf`) + `organizacion.js` (boletín) + `app.html` (botones PDF/Dossier) (EX-15) | `backend/tests/pdf_soporte.py`, `test_pdf.py`, `test_pdf_seguridad.py` + `frontend/e2e/ex15.spec.ts` |
| `tests/copiloto.test.js` (chat: sesión y rol `system`) + `server.js` (`POST /api/chat`) + `ia-skills.js` (`configLLM`, `completar`, `sanearMensajes`) + `asistente.js` + `voz-mesa.js` (EX-16) | `backend/tests/chat_soporte.py`, `test_chat.py`, `test_chat_seguridad.py` + `frontend/e2e/ex16.spec.ts` |
| `tests/desastre.test.js` | drill de restauración (EX-25) + re-encadenamiento del ledger (EX-02) |
| `tests/confianza-e2e.test.js` | Playwright `e2e/confianza.spec.ts` (EX-24, hecho): dictado simulado, 428 y HTML escapado |
| `organizacion.js` + `bucle-terralia.js` + `tests/organizacion[-estres].test.js` + `ia-skills.js` (Grok/Responses) + `assets/js/organizacion.js` (EX-20) | `backend/tests/organizacion_soporte.py`, `test_organizacion.py`, `test_organizacion_seguridad.py`, `test_organizacion_worker.py` + `frontend/e2e/ex20.spec.ts` |
| `agentes.js` + `tools/agentes.js` + `tests/agentes.test.js` (sin el bloque MCP) + `deploy/subencargados.json` + `server.js` (rutas `/api/agentes/*`) (EX-21) | `backend/tests/agentes_soporte.py`, `test_agentes.py`, `test_agentes_seguridad.py`, `test_eee.py`, `test_agentes_cli.py` (sin UI; Playwright sigue en 17 specs) |
| `mcp/servidor.js` + bloque MCP de `tests/agentes.test.js` (EX-22) | `backend/tests/mcp_soporte.py`, `test_mcp.py`, `test_mcp_seguridad.py` (sin UI; Playwright sigue en 17 specs) |
| `audit.js` + `tools/exportar.js` + `tools/copia.js` + `tools/limpiar_demo.js` + bloques de auditoría de `tests/integridad.test.js` y `tests/desastre.test.js` + importadores de `scripts/import/legacy_ex04…ex11` (EX-23) | `backend/scripts/import/legacy_ex23.py` (+ `legacy_ex23_audit.py`, `legacy_ex23_economia.py`, `legacy_ex23_organizacion.py`, `legacy_ex23_freecad.py`, `legacy_ex23_comun.py`), `backend/tests/import_ex23_soporte.py`, `test_import_ex23.py`, `test_import_audit_ex23.py` (sin UI; Playwright sigue en 17 specs) |
| `tests/mesa-proactiva.test.js` + rondas 6-10 + `geom.js` + `medicion.js` (EX-10) | `backend/tests/test_ex10.py`, `test_mesa.py`, `test_mesa_proactiva.py`, `test_ex10_seguridad.py`, `test_import_ex10.py` + `frontend/e2e/ex10.spec.ts` |
| `tests/copiloto.test.js` (16 casos) + `ia-skills.js` + `server.js` (`/api/ia/skills`, `/api/ia/skill`, cuota y `/api/ia-uso`) + `copiloto.js` + `mesa-copiloto.js` (EX-17) | `backend/tests/ia_soporte.py`, `test_copiloto.py`, `test_ia_seguridad.py` + `frontend/e2e/ex17.spec.ts` |
| `server.js` (`llamarGemini`, `POST /api/ia/automedir`, `/api/ia-uso`) + `ia-skills.js` (`configLLM` para `vision`, `completar` con imagen) + `assets/js/ia.js` + `tests/openrouter.test.js` (EX-18) | `backend/tests/automedir_soporte.py`, `test_automedir.py`, `test_automedir_seguridad.py` + `frontend/e2e/ex18.spec.ts` |
| `server.js` (UrbaLex/evidencias/enlace/geo) + `assets/js/urbalex.js` + `urbalex-enlace.js` + `dossier.js` + `tests/test_urbalex_ficha.js` (EX-19) | `backend/tests/urbalex_soporte.py`, `test_urbalex.py`, `test_evidencias.py`, `test_urbalex_seguridad.py`, `test_urbalex_ficha.py` + `frontend/e2e/ex19.spec.ts` |
| `datos-oficina.js` + CRUD `/api/oficina` + `/api/buscar` (fixtures de `tests/copiloto.test.js` e `tests/integridad.test.js`) | `backend/tests/test_oficina.py`, `test_oficina_seguridad.py`, `test_import_ex04.py` + `frontend/e2e/oficina.spec.ts` (EX-04) |
| `datos-oficina.js` + CRUD `/api/oficina` + `/api/buscar` + `ia-skills.js` (hechos) + acta de evaluación (EX-05) | `backend/tests/test_ex05.py`, `test_ex05_seguridad.py`, `test_hechos_ex05.py`, `test_acta_evaluacion.py`, `test_import_ex05.py` + `frontend/e2e/ex05.spec.ts` |
| `datos-oficina.js` + CRUD `/api/oficina` + tablero de tareas + lecciones → tarea + `/api/backlog` + `/api/calendario.ics` + `/api/buscar` (EX-06) | `backend/tests/test_ex06.py`, `test_ex06_seguridad.py`, `test_backlog.py`, `test_calendario.py`, `test_import_ex06.py` + `frontend/e2e/ex06.spec.ts` |
| `oficina.js` (vista Panel) + `ia-skills.js` (`hechosTareas`, `hechosCertificaciones`, `hechosLicencias`, `hechosEncargos`, `hechosExpedientes`, `hechosPanel`) (EX-08) | `backend/tests/test_ex08.py`, `test_ex08_seguridad.py` + `frontend/e2e/ex08.spec.ts` |
| `oficina.js` (vistas Estudio, DatosEstudio, Vigilancia y Trazas) + `server.js` (`/api/estudio-datos`, `/api/diagnostico/*`, `/api/formulario2/*`) + `diagnostico.html`/`formulario2.html` (EX-09) | `backend/tests/test_ex09.py`, `test_formularios.py`, `test_ex09_seguridad.py`, `test_import_ex09.py` + `frontend/e2e/ex09.spec.ts` |
| Cifras selladas del README (37,50 / 50 / 57,69 / 30) | constantes del dataset dorado (EX-13) |
| `sonda-navegador.js` (24 vistas, 0 errores) | Playwright canary `e2e/canario.spec.ts` con listener global de `console.error` (EX-24, hecho; 25 rutas actuales) |
| `puerta.sh` §4b (grep «sin datos del estudio») | `scripts/gate_sin_datos_estudio.sh` con `--self-test` + job de CI `higiene-datos` (EX-24, hecho) |
| — (no existe en el legacy: el alta era `codigos.json`/`usuarios.json` + CLI) | Backoffice de plataforma: `backend/tests/test_plataforma.py`, `test_plataforma_seguridad.py` + `frontend/e2e/ex26.spec.ts` (EX-26, hecho) |

## Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Recaer en bugs ya cazados (la racha del legacy: ≈40 correcciones documentadas) | Nadie abre un paquete sin leer su fila de "tests a derivar" en §6 |
| Copiar-pegar sin entender (restos) | Gate de CI + revisión de PR verificando la derivación fixture a fixture |
| Rutas del legacy sin destino | Inventario de 85 rutas; ninguna muere sin destino o decisión anotada en este plan |
| FreeCAD/ifcopenshell no disponibles en el VPS | Fase DXF primero (independiente); ruta responde 501 como fallback |
| Datos reales del estudio durante la importación | Scripts en dry-run por defecto; `data/` nunca en git |
| Deriva doctrinal (que el LLM produzca cifras) | Test por capa: hechos deterministas exclusivamente en python puro; el LLM solo recibe datos hechos y devuelve texto |

## Seguimiento (marcar al cerrar cada paquete)

| Paquete | Oleada | Estado | Puerta verde |
|---|---|---|---|
| EX-01 | 2 | hecho (2026-10-21) | ☑ `make check` (30 tests) |
| EX-02 | 2 | hecho (2026-10-21) | ☑ `make check` (51 tests) |
| EX-03 | 2 | hecho (2026-10-21) | ☑ `make check` (116 tests) |
| EX-04 | 3 | hecho (2026-10-21) | ☑ `make check` (166 tests) + Playwright |
| EX-05 | 3 | hecho (2026-10-21) | ☑ `make check` (265 tests) + Playwright |
| EX-06 | 3 | hecho (2026-10-22) | ☑ `make check` (350 tests) + Playwright |
| EX-07 | 3 | hecho (2026-10-22) | ☑ `make check` (403 tests) + Playwright |
| EX-08 | 3 | hecho (2026-10-22) | ☑ `make check` (436 tests) + Playwright |
| EX-09 | 3 | hecho (2026-10-22) | ☑ `make check` (501 tests) + Playwright |
| EX-10 | 4 | hecho (2026-10-22) | ☑ `make check` (614 tests) + Playwright |
| EX-11 | 4 | hecho (2026-10-22) | ☑ `make check` (681 tests) + Playwright (8 specs) |
| EX-12 | 4 | hecho (2026-10-22) | ☑ `make check` (764 tests) + Playwright (9 specs) |
| EX-13 | 5 | hecho (2026-10-22) | ☑ `make check` (792 tests) + Playwright (10 specs) |
| EX-14 | 5 | hecho (2026-10-22) | ☑ `make check` (855 tests) + Playwright (11 specs) |
| EX-15 | 5 | hecho (2026-10-23) | ☑ `make check` (892 tests) + Playwright (12 specs) |
| EX-16 | 6 | hecho (2026-10-23) | ☑ `make check` (934 tests) + Playwright (13 specs) |
| EX-17 | 6 | hecho (2026-10-23) | ☑ `make check` (1004 tests) + Playwright (14 specs) |
| EX-18 | 6 | hecho (2026-10-23) | ☑ `make check` (1066 tests) + Playwright (15 specs) |
| EX-19 | 6 | hecho (2026-10-23) | ☑ `make check` (1208 tests) + Playwright (16 specs) |
| EX-20 | 7 | hecho (2026-10-23) | ☑ `make check` (1249 tests) + Playwright (17 specs) |
| EX-21 | 7 | hecho (2026-10-23) | ☑ `make check` (1304 tests) + Playwright (17 specs) |
| EX-22 | 7 | hecho (2026-10-23) | ☑ `make check` (1345 tests) + Playwright (17 specs) |
| EX-23 | 8 | hecho (2026-10-24) | ☑ `make check` (1364 tests) + Playwright (17 specs) |
| EX-24 | 8 | hecho (2026-10-24) | ☑ `make check` (1364 tests) + `make gate-datos` + Playwright (19 specs / 43 tests) |
| EX-25 | 8 | en observación (2026-10-24; revisión 2026-10-31) | ☑ despliegue base + backup/restore + rollback + ledger/RLS; ☐ cutover real, DNS/Caddy, Uptime Kuma y 7 días |
| EX-26 | 9 | hecho (2026-10-24) | ☑ `make check` (1404 tests) + Playwright (20 specs / 45 tests) |
| EX-27 | 9 | hecho (2026-10-26) | ☑ `make check` (1438 tests) + `alembic check` + Playwright (48 tests) |

Regla de trabajo: **un paquete abierto por sesión**; nada se mezcla. Al
cambiar de paquete, puerta en verde o anotar por qué quedó pendiente.
