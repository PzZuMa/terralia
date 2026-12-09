# Decisión · Mesa como espacio de trabajo

**Fecha:** 2026-10-29
**Estado:** implementado.

## 1. Problema

Mesa era la vista principal del producto, pero seguía comportándose como una
página más de la oficina: cabecera y menú del shell, formulario de alta siempre
visible en la barra lateral, borrado con `window.confirm` y una tabla de
mediciones sin acciones. Además, el enlace «Mesa» vivía al final del menú, lejos
de Inicio.

## 2. Decisiones

1. **Mesa va justo debajo de Inicio.** `ShellLayout` pinta el enlace destacado
   inmediatamente después del enlace de inicio, también en la paleta de
   búsqueda. Así el espacio de trabajo principal queda a un clic desde
   cualquier pantalla de la oficina.
2. **Mesa es una zona full-screen.** La ruta `/oficina/mesa` vive fuera del
   `Layout`: no renderiza cabecera, menú lateral, buscador ni usuario de la
   oficina. La única referencia al entorno anterior es el botón **Volver**, que
   regresa a la pantalla de origen y cae a `/oficina` si Mesa es la primera
   entrada del historial.
3. **El alta de proyecto vive en un modal.** La barra lateral solo muestra la
   búsqueda y la lista de proyectos, con un botón «Nuevo». El formulario
   (`ModalProyecto`) pide nombre y plano opcional, valida el formato y muestra
   los errores dentro del propio modal. No hay formularios de creación
   permanentes.
4. **Nada de diálogos del navegador.** El borrado de proyecto usa el `Modal`
   compartido con una advertencia explícita y un botón destructivo. Las
   mediciones se borran desde la tabla con opción de deshacer (Ctrl+Z o el botón
   Deshacer), sin confirmaciones nativas.
5. **Mediciones editables.** Cada fila de la tabla permite abrir `ModalMedicion`
   para cambiar etiqueta, precio y desperdicio. El valor y la unidad siguen
   calculándose en servidor; el guardado usa el PUT existente y refresca la
   respuesta del servidor.
6. **Secciones con un orden reconocible.** El workspace queda así:
   barra de herramientas agrupada (Dibujo / Historial / Proyecto), lienzo,
   sugerencia proactiva, tabla de mediciones, automatización y modelos
   (Automedición, CAD, FreeCAD) y BIM y coordinación (IFC, BCF). El panel CAD ya
   no aparece antes del lienzo.
7. **Detalles de uso.** El cajón de proyectos es pegajoso en la parte superior,
   la búsqueda pliega acentos, el proyecto abierto se puede cerrar guardando
   antes los cambios pendientes y `Ctrl+S` guarda el proyecto.
8. **El asistente vive dentro de la mesa.** El botón «Asistente» abre un panel
   lateral en el propio workspace y no navega a `/oficina/asistente`. El panel
   usa el proyecto abierto como contexto: guarda los cambios pendientes antes
   de cada pregunta —el contexto lo construye el servidor desde el proyecto
   persistido— y muestra el nombre, número de mediciones, escala y página que
   recibe el modelo. En móvil se presenta como cajón con fondo modal; en
   escritorio, como panel acoplado a la derecha.

## 3. Archivos principales

- `frontend/src/components/ShellLayout.tsx` y
  `frontend/src/components/PaletaBusqueda.tsx`: posición de Mesa bajo Inicio.
- `frontend/src/App.tsx`: la ruta de Mesa queda fuera del `Layout`.
- `frontend/src/pages/mesa/Mesa.tsx`: workspace, agrupación, tabla editable,
  modales de borrado y cierre de proyecto.
- `frontend/src/pages/mesa/PanelProyectos.tsx`: lista, búsqueda y acceso al
  alta; sin formulario permanente.
- `frontend/src/pages/mesa/ModalProyecto.tsx`: alta de proyecto.
- `frontend/src/pages/mesa/ModalMedicion.tsx`: edición de etiqueta, precio y
  desperdicio.
- `frontend/src/pages/mesa/PanelAsistente.tsx`: chat contextual de la mesa, con
  atajos, contexto visible, guardado previo y errores claros.
- `frontend/src/pages/mesa/Mesa.tsx`: el botón «Asistente» alterna el panel
  embebido; ya no navega a la ruta independiente.
- `frontend/src/pages/mesa/Lienzo.tsx`: altura flexible, aviso de plano ausente
  y ayuda contextual de dibujo.
- `frontend/src/pages/mesa/PanelFreecad.tsx`: «Ver en 3D» navega en la misma
  pestaña y usa el enlace de vuelta del visor.

## 4. Tests

- `frontend/e2e/ex10.spec.ts` y `frontend/e2e/ex11.spec.ts`: el alta se hace
  abriendo el modal y los campos se buscan dentro de `role="dialog"`.
- `frontend/e2e/ex16.spec.ts`: el asistente de mesa se abre dentro de
  `/oficina/mesa` sin cambiar la URL y envía el `proyectoId` abierto.
- El resto de especificaciones de Mesa conservan sus selectores (`h1`,
  `estado-plano`, `badge-escala`, `tabla-mediciones`, paneles y botones).
- Validación manual con Playwright: alta con PNG y DXF, calibración, medición,
  edición y borrado de medición, deshacer, cierre de proyecto con guardado,
  borrado de proyecto sin diálogo nativo y cajón de proyectos en móvil.

## 5. Verificación

- `npm run lint` y `npm run build` en verde.
- Flujos de EX-10 y EX-11 reproducidos contra el backend de desarrollo sin
  errores de consola.

## 6. Fuera de alcance

- Sustituir los `window.confirm` que quedan en oficina y plataforma.
- Añadir o reemplazar el plano de un proyecto ya creado (requiere contrato de
  backend).
- Convertir los formularios contextuales de BCF (incidencia/comentario) en
  modales.
