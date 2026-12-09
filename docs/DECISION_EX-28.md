# Decisión EX-28 · Vistas por rol y árbol único de oficina

**Fecha:** 2026-10-26
**Estado:** implementado.
**Paquete anterior:** EX-27 · Identidad de plataforma y usuarios del estudio.

## 1. Problema

La aplicación tenía dos árboles de rutas a medias: la oficina colgaba de
`/oficina/*`, pero el panel inicial, la mesa, el asistente, el copiloto, la
normativa, la organización y el visor BCF vivían en la raíz (`/`, `/mesa`,
`/asistente`, `/copiloto`, `/normativa`, `/organizacion`, `/visor-bcf`). El
botón **Inicio** apuntaba a `/`, de modo que la portada pública y el panel de
oficina compartían URL y no se distinguían.

Además, el menú de oficina mostraba todas las vistas a todos los roles. El
servidor ya aplicaba la matriz de permisos, pero la UI obligaba a descubrir los
403 entrando en cada vista.

## 2. Decisiones

1. **`/` es la portada pública.** Renderiza la landing/login. Un usuario con
   sesión es redirigido a su árbol: `/oficina` si tiene asiento y `/plataforma`
   si es admin de plataforma. `/login` sigue existiendo como alias de la misma
   portada para los guards y los enlaces existentes.
2. **`/oficina` es la única raíz de la oficina.** Todas las vistas cuelgan de
   ella, incluidas `/oficina/mesa`, `/oficina/asistente`, `/oficina/copiloto`,
   `/oficina/normativa`, `/oficina/organizacion` y `/oficina/visor-bcf`.
   El botón **Inicio** de la barra lateral apunta a `/oficina`.
3. **`/plataforma` conserva su árbol propio.** Los dos shells no se mezclan:
   un usuario de estudio que intenta `/plataforma` vuelve a `/oficina`, y un
   admin de plataforma que intenta `/oficina/*` vuelve a `/plataforma`.
4. **Los enlaces antiguos redirigen.** `/mesa`, `/asistente`, `/copiloto`,
   `/normativa`, `/organizacion` y `/visor-bcf` se conservan como redirecciones
   que mantienen query y hash (`/oficina/mesa#p=…`, `?expedienteId=…`, etc.).
5. **El menú filtra vistas por rol.** La matriz replica los permisos del
   servidor y se declara una sola vez en `frontend/src/lib/roles.ts`:

| Vista | Roles |
|---|---|
| Clientes, Encargos, Peritaciones, Expedientes, Órdenes, Actas, Licencias, Tareas, Acta eval., Horas, Diario, Organización, Copiloto, Normativa, Asistente, Lecciones, Mesa | Todos los roles del asiento |
| Certificaciones | Todos menos `delineante` |
| Economía, Apuntes | `socio`, `estudio`, `gestor` |
| Estudio, Datos estudio, Vigilancia, Trazas | `estudio`, `gestor` |
| Usuarios del estudio | `gestor` |

6. **Las pantallas de alta y gestión muestran qué ve cada rol.** Los
   selectores de rol de plataforma y oficina usan un único orden canónico, de
   menos a más permisos: **delineante, operador, técnico, socio, estudio y
   gestor**. El gestor no aparece en los selectores de oficina porque
   solo lo asigna plataforma.
7. **Comparativa visible al asignar un rol.** El componente
   `DiferenciasRoles` muestra una tabla con las capacidades que añade cada rol
   —certificaciones, economía, datos del estudio, usuarios, jefatura de
   horas/exportación/acta y ciclos de organización— y resalta el rol
   seleccionado. Se incluye en las altas y en las gestiones de usuario de
   plataforma y oficina.
8. **La autorización real sigue en el servidor.** Ocultar una vista no
   sustituye al 403. Economía, Estudio, Datos estudio, Vigilancia, Trazas,
   Organización (acciones de ciclo), acta de evaluación (pronunciamiento) y
   Usuarios siguen protegidos por sus dependencias de rol; las vistas que ya
   explican el 403 conservan ese mensaje si se entra por URL. Apuntes y
   Certificaciones se ocultan por coherencia con la vista económica y la regla
   heredada del legacy, pero su CRUD genérico mantiene la matriz de EX-06.

## 3. Rutas

| Antes | Ahora |
|---|---|
| `/` (panel) | `/` (portada) · `/oficina` (panel) |
| `/mesa` | `/oficina/mesa` |
| `/asistente` | `/oficina/asistente` |
| `/copiloto` | `/oficina/copiloto` |
| `/normativa` | `/oficina/normativa` |
| `/organizacion` | `/oficina/organizacion` |
| `/visor-bcf` | `/oficina/visor-bcf` |

Los formularios públicos (`/diagnostico`, `/formulario2`) y `/login` quedan
fuera de los dos árboles.

## 4. Archivos principales

- `frontend/src/App.tsx`: árbol de rutas, portada y redirecciones.
- `frontend/src/lib/roles.ts`: matriz de roles, orden canónico, destino inicial
  y descripciones.
- `frontend/src/lib/plataforma.ts`: reexporta el catálogo compartido para no
  duplicar etiquetas ni orden.
- `frontend/src/components/DiferenciasRoles.tsx`: tabla comparativa de
  capacidades por rol, reutilizada por plataforma y oficina.
- `frontend/src/components/Layout.tsx`: menú de oficina filtrado por rol.
- `frontend/src/components/RouteGuards.tsx`: destino `/oficina` para usuarios
  de estudio.
- Altas y gestiones de usuario: `plataforma/Usuarios.tsx`,
  `plataforma/GestionUsuario.tsx`, `plataforma/EstudioDetalle.tsx`,
  `oficina/UsuariosEstudio.tsx` y `oficina/GestionUsuarioEstudio.tsx`.
- Enlaces internos actualizados: mesa, asistente, visor BCF, normativa desde
  expedientes y buscador global.

## 5. Tests

- `frontend/e2e/canario.spec.ts`: las vistas del menú usan sus rutas
  `/oficina/*` y la portada ya no es el panel.
- `frontend/e2e/ex13.spec.ts`: el delineante no ve Economía en el menú y entra
  por URL para comprobar el 403.
- `frontend/e2e/ex27.spec.ts`: el técnico no ve Economía, Estudio, Trazas ni
  Usuarios; las redirecciones de guards apuntan a `/oficina`; el alta de
  oficina comprueba el orden de roles y la tabla comparativa.
- `frontend/e2e/ex26.spec.ts`: el alta de plataforma comprueba el orden
  completo (gestor al final) y la tabla comparativa.
- Resto de specs: mesa, asistente, copiloto, normativa, organización y visor
  BCF actualizados a las rutas canónicas.

## 6. Verificación

- `npm run build` en verde.
- `npm run lint` en verde.
- Playwright actualizado; la ejecución completa requiere la base de test y el
  `.env` del entorno E2E, que no están disponibles en esta sesión.
- Sin cambios de backend, migraciones ni datos.
