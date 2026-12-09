# Decisión EX-29 · Oficina útil, perfil y auditoría de plataforma

**Fecha:** 2026-10-27
**Estado:** implementado.
**Paquete anterior:** EX-28 · Vistas por rol y árbol único de oficina.

## 1. Problema

La portada de `/oficina` terminaba con tres tarjetas de infraestructura
(API, base de datos y sesión) que no aportan nada al trabajo del estudio y
pertenecen al backoffice. El buscador global devolvía resultados, pero al
pulsarlos solo abría la colección sin localizar el registro. Los formularios
de alta y edición se pintaban dentro de la página, empujando la tabla. No
existía un lugar para cambiar la propia contraseña ni los datos personales.

Las trazas de auditoría vivían en `/oficina/trazas` y las veían los roles
`estudio` y `gestor`. El ledger es global y su lectura corresponde a
plataforma, que además necesita filtrarla por estudio y por otros criterios.

## 2. Decisiones

1. **Fuera los KPIs de sistema de la oficina.** `/oficina` ya no consulta
   `/api/health` ni `/api/health/ready`. En su lugar hay una sección de
   accesos rápidos con acciones reales:
   - altas directas de cliente, encargo, expediente y tarea
     (`?nuevo=1` abre el modal en la vista de destino);
   - atajos a Mesa, Horas, Diario, Copiloto, Economía, Datos del estudio,
     Equipo y Perfil, filtrados por rol.
2. **El buscador localiza el registro.** El campo consulta al servidor con
   250 ms de retardo, se recorre con las flechas, se abre con Enter y cada
   resultado navega a `/oficina/<colección>?destacar=<id>`. Las vistas CRUD
   resaltan la fila y la llevan a la pantalla; Tareas hace lo mismo con su
   tarjeta o fila. Cada vista incorpora además un filtro local por texto.
3. **Perfil autoservicio.** Nuevas rutas `/oficina/perfil` y
   `/plataforma/perfil` con:
   - datos personales (nombre visible editable; email, rol, estudio, código
     de acceso y último acceso de solo lectura);
   - cambio de contraseña con la actual como prueba, mínimo 12 caracteres y
     rechazo de la misma contraseña;
   - preferencias de interfaz guardadas en el navegador: densidad de tablas,
     vista inicial de tareas y confirmación antes de borrar.
   El email no se cambia desde el perfil porque su unicidad cruza
   `users` y `platform_admins`.
4. **Todos los formularios de entidad en modal.** `VistaOficina` (clientes,
   encargos, peritaciones, expedientes, órdenes, certificaciones, actas,
   licencias, lecciones, apuntes) y Tareas pintan alta y edición en el
   componente `Modal`. No se cambian los formularios que no son CRUD de
   entidad (Diario, Horas, Estudio, Acta de evaluación).
5. **Auditoría solo en plataforma.** Se retira la vista de oficina, su enlace
   y el endpoint `/api/oficina/trazas`. La nueva vista
   `/plataforma/auditoria` consume `GET /api/plataforma/auditoria` con:
   - filtro por estudio, o por eventos sin estudio (plataforma y formularios
     públicos);
   - evento (`intent`/`result`), método, resultado (2xx/3xx o 4xx/5xx),
     módulo, fechas desde/hasta y texto (ruta, módulo, estudio o actor);
   - paginación por total real y límite máximo de 500 eventos.
   La respuesta resuelve el código y nombre del estudio y el actor (usuario
   de estudio o admin de plataforma), pero nunca devuelve el payload, los
   hashes de la cadena ni secretos.

## 3. API

| Método | Ruta | Uso |
|---|---|---|
| `PATCH` | `/api/auth/me` | Cambiar el nombre visible de la propia cuenta. |
| `POST` | `/api/auth/me/password` | Cambiar la contraseña con la actual. |
| `GET` | `/api/plataforma/auditoria` | Ledger global filtrado (solo platform admin). |
| `GET` | `/api/auth/me` | Sin cambios; sirve a ambos tipos de identidad. |

Errores nuevos: `PASSWORD_ACTUAL_INCORRECTA`, `PASSWORD_SIN_CAMBIOS`,
`METODO_INVALIDO`, `EVENTO_INVALIDO`, `RESULTADO_INVALIDO` y
`RANGO_INVALIDO`.

## 4. Archivos principales

- `frontend/src/pages/Dashboard.tsx`: accesos rápidos y retirada del estado
  del sistema.
- `frontend/src/components/BuscadorGlobal.tsx`: búsqueda con teclado y enlace
  al registro. Sustituido en EX-30 por `PaletaBusqueda.tsx` (Ctrl/⌘+K).
- `frontend/src/pages/oficina/VistaOficina.tsx` y
  `frontend/src/pages/oficina/Tareas.tsx`: modales, filtro local, resaltado y
  `?nuevo=1`.
- `frontend/src/pages/Perfil.tsx` y `frontend/src/lib/preferencias.ts`.
- `backend/app/routers/auth.py`, `backend/app/schemas/auth.py`.
- `backend/app/routers/plataforma.py`, `backend/app/services/trazas.py`,
  `backend/app/schemas/plataforma.py`.
- `frontend/src/pages/plataforma/Auditoria.tsx` y
  `frontend/src/api/plataforma.ts`.

## 5. Tests

- `backend/tests/test_perfil.py`: nombre, email inmutable, contraseña actual,
  longitud, misma contraseña, usuarios y platform admins.
- `backend/tests/test_plataforma_auditoria.py`: permisos, metadatos sin
  payloads, filtros por estudio/sin estudio, evento, método, resultado,
  módulo, texto, actor, fechas, paginación y errores estables.
- `backend/tests/test_ex09.py` y `test_ex09_seguridad.py`: la ruta de trazas
  de oficina ya no existe.
- `frontend/e2e/canario.spec.ts`: Perfil entra en el canario de oficina y
  Auditoría y Perfil en el de plataforma.
- `frontend/e2e/ex09.spec.ts`: `/oficina/trazas` redirige al panel.
- `frontend/e2e/ex29.spec.ts`: perfil, preferencias locales y auditoría.

## 6. Verificación

- `npm run build` y `npm run lint` en verde.
- `ruff` en verde.
- Tests de backend de perfil, auditoría y EX-09 en verde.

## 7. Ampliación · modales de captura y trazabilidad por fila

**Fecha:** 2026-10-27.

1. **Diario, Horas y Acta de evaluación** ganan un botón de alta y pasan su
   formulario a `Modal`. En Diario el botón es «Nueva entrada»; en Horas,
   «Imputar horas»; en Acta, «Nueva consulta». El dictado del diario sigue
   guardando con «y guardar» y cierra el modal al terminar.
2. **Economía** cambia la fila de pestañas por una navegación lateral agrupada
   (Plan, Propuestas, Análisis), con icono, descripción, contador de sección y
   estado activo. La sección se sincroniza con `?seccion=` para poder enlazar
   una vista concreta. La sección **Propuesta** se rediseña por completo:
   tarjeta de resumen económico, editor por bloques (pago, validez,
   observaciones y exclusiones) y vista previa tipo documento con jerarquía,
   contraste y desglose por fases.
3. **Trazabilidad por fila.** Las entidades de oficina guardan ahora
   `creado_por_id`, `creado_por`, `actualizado_por_id` y `actualizado_por`
   (migración `0026_auditoria_usuario`). Se aplica a clientes, expedientes,
   encargos, órdenes, certificaciones, actas, licencias, tareas, lecciones,
   peritaciones y apuntes, además del plan de Economía y las propuestas de
   honorarios. El diario conserva su autor de alta (`usuario_id`/`usuario`) y
   añade el par de actualización. Las horas y las consultas del acta son
   inmutables y usan su autor original (`usuario_id`/`usuario`); el
   pronunciamiento añade `por_id`.
4. **UI de control.** `VistaOficina` añade a todas sus tablas las columnas
   ID, Creado, Creado por, Actualizado y Actualizado por, y cada página suma
   los campos internos que faltaban (dirección y notas de cliente, horas
   estimadas y notas de encargo, dirección/tipo/horas/notas de expediente,
   concepto y fechas de certificación, hipótesis/hallazgos/causa de
   peritación, etc.). Tareas, Horas, Diario y Acta muestran también la
   identidad del registro y la autoría.
5. **Compatibilidad.** Los registros importados del legacy no tienen usuario
   nuevo: los campos quedan nulos y la UI muestra «—». Los FK usan
   `ON DELETE SET NULL` para no bloquear el borrado de una cuenta; la
   etiqueta textual se conserva como rastro.

**Tests añadidos:** `backend/tests/test_trazabilidad_oficina.py` (alta,
edición, diario, acta, plan y propuestas). E2E actualizados: `ex05`, `ex07`,
`confianza` y `ex13` abren los nuevos modales y recorren la nueva navegación
de Economía.
