# Decisión EX-30 · Paleta de búsqueda global (Ctrl/⌘+K)

**Fecha:** 2026-10-29
**Estado:** implementado.
**Paquete anterior:** EX-29 · Oficina útil, perfil y auditoría de plataforma.

## 1. Problema

El buscador de la cabecera era un campo pequeño que solo aparecía en escritorio y
servía para localizar registros. No había un atajo global ni una forma rápida de
saltar a una sección del menú sin usar el ratón. En móvil, además, el buscador
quedaba oculto.

## 2. Decisiones

1. **Paleta tipo Spotlight en lugar del campo de cabecera.** `Ctrl+K` (o `⌘K` en
   macOS) abre y cierra un modal centrado con velo difuminado, entrada grande y
   animación de entrada. El disparador de la cabecera muestra `Buscar…` y la
   tecla; en móvil queda un botón de lupa.
2. **Secciones primero, registros después.** La paleta reutiliza `grupos`,
   `inicio` y `destacado` del `ShellLayout`, así que respeta `soloRoles` y no
   duplica la matriz de permisos. Con dos o más caracteres añade los resultados
   de `GET /api/buscar` (solo en la oficina del estudio), con 220 ms de retardo.
3. **Búsqueda tolerante.** Se pliegan acentos (`economia` encuentra `Economía`),
   se admite más de un término y cada sección declara sinónimos («presupuesto» →
   Mesa, «gastos» → Apuntes, «contraseña» → Perfil…). Las secciones conservan el
   orden del menú; los registros se agrupan aparte.
4. **Teclado y accesibilidad.** `↑`/`↓`, `Inicio`/`Fin`, `Enter` para abrir,
   `Esc` para cerrar y clic en el velo. El foco entra en el campo, recorre la
   lista con `aria-activedescendant`, se restaura al cerrar y el fondo queda
   bloqueado. La animación se desactiva con `prefers-reduced-motion`.
5. **La plataforma también tiene paleta.** `PlatformLayout` pasa
   `registros={false}`: navega por sus secciones sin consultar el buscador de
   oficina. El atajo funciona en todos los shells.
6. **Sin resultados obsoletos.** Mientras el servidor responde no se muestran
   registros de la consulta anterior; Enter solo abre la opción vigente.

## 3. Archivos principales

- `frontend/src/components/PaletaBusqueda.tsx`: modal, filtrado, sinónimos,
  teclado, roles y búsqueda de registros.
- `frontend/src/components/ShellLayout.tsx`: atajo global, disparador de
  cabecera y montaje de la paleta.
- `frontend/src/components/PlatformLayout.tsx`: paleta solo de secciones.
- `frontend/src/index.css`: animaciones `paleta-velo` y `paleta-entrada`.
- Se retira `frontend/src/components/BuscadorGlobal.tsx`.

## 4. Tests

- `frontend/e2e/ex29.spec.ts`: la búsqueda de un registro se hace ahora con
  `Ctrl+K` y sigue llevando a `?destacar=<id>`.
- `frontend/e2e/ex30.spec.ts`: apertura y foco, listado de secciones, filtro,
  `Enter`, cierre con `Esc`, paleta de plataforma y filtrado por rol con el
  usuario delineante.

## 5. Verificación

- `npm run build` y `npm run lint` en verde.
- Playwright `ex29.spec.ts` y `ex30.spec.ts` en verde.
- Revisión visual del modal en escritorio con capturas de la cabecera, la lista
  de secciones, la búsqueda y la paleta de plataforma.

## 6. Fuera de alcance

- Puntuación difusa o ranking por frecuencia de uso.
- Historial de búsquedas recientes.
- Acciones rápidas de alta (`?nuevo=1`) dentro de la paleta.
- Paleta en rutas fuera de `ShellLayout` (visor BCF, formularios públicos).
