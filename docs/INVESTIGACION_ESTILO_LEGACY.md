# Investigación: adaptar el estilo y la estructura del legacy al frontend nuevo

**Fecha:** 2026-10-26
**Alcance:** `legacy/` (solo lectura) y `frontend/` del proyecto nuevo.
**Objeto:** determinar qué identidad visual y qué estructura tiene el frontend
legacy, cuánto se separó de ella el frontend React, y cómo recuperarla sin
copiar código y sin romper los flujos ya verificados.
**Método:** lectura del HTML/CSS/JS del legacy, inventario de las 46 páginas
React, extracción de esqueletos DOM por vista y revisión de los 20 specs de
Playwright. No se ha modificado ningún archivo de código.

---

## Resumen ejecutivo

1. **No se perdió "un poco" de estilo: se perdió el sistema entero.** El
   legacy concentra su identidad en `legacy/assets/css/app.css` (482 líneas,
   31 KB): 15 variables de color, radios de 8/10/14 px, tipografía de 14 px y
   un vocabulario de 15 componentes. El frontend nuevo solo tiene
   `frontend/src/index.css` con 12 líneas (`@import "tailwindcss"` y
   `bg-slate-50 text-slate-900`). Todo lo demás son utilidades Tailwind
   `slate` escritas a mano.
2. **El legacy tiene dos identidades, no una.** La aplicación principal
   (portada, mesa y oficina) es **ámbar** (`#d97706`, fondo `#eef1f5`,
   borde `#d9e0e8`). Los formularios públicos `diagnostico.html` y
   `formulario2.html` son **verde teal** (`#2fbf9b`, fondo `#f7f9fa`,
   borde `#dde3e8`). El frontend nuevo las ha fundido en una sola paleta
   `slate`. Hay que decidir si esa fusión se mantiene o se recuperan las dos.
3. **La estructura legacy no es "una barra con enlaces".** Es un shell de
   52 px con marca, contexto, badges y acciones; un menú de oficina de 200 px
   agrupado en 8 categorías; y un espacio de mesa con raíl de herramientas de
   58 px, lienzo central, panel derecho de 348 px y barra de estado de 30 px.
   El frontend nuevo usa un header de 64 px con una fila horizontal de 24
   enlaces, sin menú lateral ni agrupación.
4. **El CRUD de oficina ya está centralizado** en
   `frontend/src/pages/oficina/VistaOficina.tsx`, lo que abarata muchísimo la
   adaptación: 10 de las 25 vistas comparten un único componente. Restylarlo
   una vez cubre Clientes, Encargos, Peritaciones, Órdenes, Certificaciones,
   Actas, Licencias, Apuntes, Lecciones y Expedientes.
5. **Hay una brecha funcional que no es de estilo.** El legacy tiene 25
   vistas de oficina y 10 pestañas de mesa. El frontend nuevo tiene 25 rutas
   protegidas, pero **no existen** equivalentes de Honorarios (como vista
   CRUD), IA y datos, Guía de la mesa, Curso, Guía de uso, Comprobaciones,
   Predimensionado, Normativa de edificación (Terral) ni Ayuda de la mesa.
   Ninguna operación de "restyling" puede recuperar pantallas que no existen:
   eso es alcance de producto, no de CSS.
6. **La restricción dura son los tests, no el CSS.** Playwright selecciona
   por rol, etiqueta y `data-testid` (144 testids únicos), nunca por clase.
   Se pueden cambiar colores, tipografías, sombras y contenedores; **no** se
   pueden renombrar encabezados (`h1` por vista), enlaces del menú, botones ni
   `data-testid`. El canario exige además que cada ruta tenga su `h1` visible.
7. **La adaptación correcta es en capas:** tokens → primitivas → shell →
   vistas. Empezar por las vistas es lo caro y lo frágil; empezar por tokens y
   primitivas hace que el 80 % del cambio visual ocurra sin tocar 16.725
   líneas de página.
8. **No conviene replicar la deuda del legacy:** 200+ estilos inline,
   variables inexistentes (`--linea`, 17 usos), clases que no existen
   (`.of-grid`, `.of-cabecera`, `.card`, `.sel-med`), un kanban de 3 columnas
   sobre un grid de 2, `window.confirm` nativo en 6-8 puntos, emojis como
   iconos y colores hexadecimales fuera de token. Se adapta la identidad, no
   los defectos.
9. **Esfuerzo estimado:** una persona con conocimiento del repo tarda
   8-10 jornadas en recuperar la "piel" dominante (tokens + primitivas +
   shell + VistaOficina + Dashboard/Login) y 26-33 jornadas en paridad visual
   completa de las pantallas existentes. No incluye reconstruir las vistas
   legacy ausentes.
10. **Recomendación:** ejecutar primero el alcance A (piel y shell), verificado
    con capturas y `make e2e`, y decidir después si se acomete el alcance B
    (mesa, normativa, organización, plataforma) y qué hacer con los huecos
    funcionales.

---

## 1. El frontend legacy

### 1.1 Anatomía y medidas

| Espacio | Estructura | Medidas y piezas |
|---|---|---|
| Portada | Split 1.1fr / 0.9fr | Izquierda: marca, titular, 5 rasgos y pie legal. Derecha: tarjeta de acceso de 400 px, radio 16, sombra. `legacy/index.html` |
| Mesa | Barra superior + raíl + lienzo + panel + estado | Barra 52 px; raíl 58 px; panel derecho 348 px; barra de estado 30 px; lienzo con rejilla de fondo. `legacy/app.html:16-670` |
| Oficina | Barra superior + menú 200 px + contenido | Menú con 8 grupos (`details.of-cat`) y 25 entradas; contenido con `padding: 22px 28px`; copiloto encima del contenido. `legacy/app.html:602-662` |
| Formularios públicos | Sidebar 280 px + main 680 px | Sidebar sticky con índice; main centrado; progreso de 4 px; tarjetas de 12 px de radio. `legacy/diagnostico.html`, `legacy/formulario2.html` |
| Visor BCF | Barra 52 px + lienzo + panel 300 px | Reutiliza `app.css`; el panel derecho es un `aside.panel` con pestañas. `legacy/visor-bcf.html` |
| Responsive | Un único corte a 760 px | La barra envuelve, el cuerpo se apila, el raíl pasa a fila y el panel al 100 %. `app.css:408-429` |

### 1.2 Tokens de la aplicación principal (ámbar)

Fuente: `legacy/assets/css/app.css:1-19`.

| Token | Valor | Uso |
|---|---|---|
| `--fondo` | `#eef1f5` | Fondo de la app y de los inputs |
| `--panel` | `#ffffff` | Tarjetas, barras, panel derecho |
| `--panel2` | `#f5f7fa` | Cabeceras de tabla, botones, fondos secundarios |
| `--borde` | `#d9e0e8` | Bordes de 1 px |
| `--tinta` | `#16212e` | Texto principal |
| `--tinta2` | `#48586b` | Texto secundario |
| `--tinta3` | `#7e8ea0` | Metadatos y texto terciario |
| `--acento` | `#d97706` | Acento ámbar |
| `--acento-osc` | `#b45309` | Ámbar oscuro y hover |
| `--ambar` | `#b45309` | Avisos |
| `--azul` | `#2563eb` | Longitudes y enlaces |
| `--malva` | `#e58ce5` | Chips de IA |
| `--peligro` | `#e5534b` | Borrado y errores |
| `--ok` | `#3fb950` | Estado correcto |
| `--r` | `10px` | Radio base |
| `--sombra` | `0 10px 30px rgba(15,23,42,.12)` | Modales y tarjeta de acceso |
| `--mono` | `ui-monospace, "SF Mono", Menlo, Consolas, monospace` | Cifras, códigos, atajos |

Tipografía: `14px/1.5` con la pila del sistema. No hay fuente web. Los títulos
van de 12 px (uppercase con `letter-spacing`) a 44 px en la portada; las
cifras KPI a 22 px en ámbar; las tablas a 12,5 px; las cabeceras de tabla a
10,5-11 px en mayúsculas y `tinta3`.

### 1.3 Tokens de los formularios públicos (teal)

Fuente: bloque `<style>` de `legacy/diagnostico.html` y
`legacy/formulario2.html`.

| Token | Valor |
|---|---|
| `--fondo` | `#f7f9fa` |
| `--panel` | `#ffffff` |
| `--linea` | `#dde3e8` |
| `--tinta` / `--tinta2` / `--tinta3` | `#1a2430` / `#5a6674` / `#8d99a5` |
| `--acento` / `--acento2` | `#2fbf9b` / `#1a9d78` |
| `--warn` / `--bad` | `#b8860b` / `#c0392b` |
| Radio | 8 px en campos y botones; 12 px en tarjetas |

### 1.4 Marca

- Legacy (app, portada, visor): cuadrado ámbar `#f59e0b` con tres líneas
  oscuras `#0e1319`; el favicon usa el mismo dibujo.
- Nuevo: `frontend/public/logo.svg` y `favicon.svg` son un cuadrado azul
  marino `#0f172a` con una "T" blanca y un punto verde `#34d399`.
- Son marcas distintas. La adaptación de estilo obliga a decidir si se
  conserva la marca nueva con la paleta legacy, o se recupera el cuadrado
  ámbar. No es una decisión que deba tomar la implementación por su cuenta.

### 1.5 Vocabulario de componentes

| Componente legacy | Valores concretos | Equivalente nuevo actual |
|---|---|---|
| `.btn` | Fondo `panel2`, borde 1 px, radio 8, padding 10×16, peso 600; hover borde ámbar | Botones Tailwind `bg-slate-950/900` o borde |
| `.btn.primario` | Fondo ámbar `#d97706`, texto `#06231c` | `bg-slate-950` (tinta) |
| `.btn.peligro` | Hover borde y texto `#e5534b` | `bg-red-700` o borde rojo |
| `.btn.mini-btn` | Padding 2×9, fuente 11 px | Botones icono `p-1.5` |
| `.campo` | Label 12 px mayúsculas, input con fondo `fondo`, radio 8, mono y `letter-spacing:1px` | Label 14 px medium, input blanco |
| `.fila-campos` | Flex con gap 8; cada campo `flex:1` | `grid`/`flex` variable por página |
| `.of-tabla` | Cabecera `panel2`, 11 px mayúsculas, celdas 8×12, 12,5 px | 26 tablas con 3 estilos distintos |
| `.of-tarjeta` | Tarjeta blanca con borde, radio 10, padding 14×20; cifra 22 px ámbar; label 11 px mayúsculas | 82 tarjetas con `rounded-lg border bg-white` |
| `.of-cab` | Cabecera de vista: `h2` + contador + acción primaria a la derecha | `PageHeader` repetido en 10+ páginas |
| `.pestana` | Pestaña con subrayado ámbar de 2 px en activo | 22 pestañas con `bg-slate-900 text-white` |
| `.vacio-panel` | Texto centrado `tinta3`, padding 30×10 | 28 frases de vacío dispersas |
| `.badge` | Píldora 11 px mono, borde 1 px | 33 `rounded-full` |
| `.veredicto` | Chip 11 px mono con fondo verde/ámbar/rojo | Badges sueltos |
| `.bloque` | Sección vertical con `margin-bottom:16px`; `h3` 12 px mayúsculas | `space-y-*` |
| `.copiloto` | Barra ámbar con chips, hechos y propuestas | `CopilotoPanel` como tarjeta |
| `.org-*` | Boletín, bandeja, organigrama y detalle de ciclos | Componentes locales de `Organizacion.tsx` |

### 1.6 Estructura por vista (legacy)

La tabla siguiente resume el esqueleto DOM que genera cada vista. Las clases
son las propias del legacy; los números de línea remiten a los archivos
citados en la sección de fuentes.

| Vista legacy | Esqueleto | Patrón dominante |
|---|---|---|
| Panel | `h2` → resumen con borde verde → 6 `.of-tarjeta` → gráfico `.of-graf` → 2 columnas (tareas / cómo se trabaja) | KPIs + gráfico de barras + listas |
| Clientes | `.of-cab` → `.of-tabla` de 4 columnas → acciones Editar/✕ → modal | CRUD genérico |
| Encargos | `.of-cab` → 3 `.of-tarjeta` → `.of-tabla` | KPIs + CRUD |
| Peritaciones | `.of-cab` → `.of-tabla` | CRUD |
| Expedientes | `.of-cab` → botón importar → lista `.of-exp` con acciones (mesa, libro, paquete, normativa, editar, borrar) | Lista de tarjetas con muchas acciones |
| Órdenes DF | `.of-cab` → `.of-tabla` | CRUD |
| Certificaciones | `.of-cab` → `.of-tabla` con importes | CRUD |
| Actas | `.of-cab` → `.of-tabla` | CRUD |
| Licencias | `.of-cab` → `.of-tabla` con estados | CRUD |
| Tareas | Tablero de 3 columnas con tarjetas y botones ‹ ›, o lista CRUD | Kanban sin drag & drop |
| Honorarios | `.of-cab` → `.of-tabla` | CRUD |
| Economía | 2 sub-pestañas (Panel operativo / Plan económico) → 3 KPIs → flujo mensual → rentabilidad → calculadora → apuntes | Panel + tablas + calculadora |
| Economía · Plan | 8 pestañas (Equipo, Ventas, Presupuesto, Tesorería, Honorarios, Cronograma, Productividad, Propuesta) + guardado | Tablas editables inline |
| Horas | `.of-grid` → tarjeta de alta → 2 KPIs → tabla de últimas imputaciones | Formulario + tabla |
| Diario | `.of-grid` → tarjeta de alta con voz y foto → tarjetas por expediente con entradas y galería | Formulario + lista |
| Normativa UrbaLex | `.of-cab` → aviso de expediente → 7 pestañas (Chat, Consulta, Vigencia, Certificados, Jurisprudencia, Evidencias, Corpus) | Pestañas + chat + tablas |
| IA y datos | `.of-cab` → tarjetas por función → declaración → botón copiar | Tarjetas informativas |
| Guía de la mesa | `h2` → secciones `h3` + `p.nota` → tabla de atajos | Documento estático |
| Curso | Cabecera con selector y progreso → chips de lección → SVG + tarjeta + práctica | Curso con estado local |
| Lecciones | `.of-cab` → lista de bloques `nota` con borde superior → botón “→ Tarea” | Lista + acción |
| Estudio | `h2` → formulario vertical de 8 campos | Formulario simple |
| Datos del estudio | Cabecera → `details` por sección con filas clave/valor → tarjetas de cálculo | Acordeones de solo lectura |
| Vigilancia | `.of-cab` → tarjetas por empresa con badge ACTIVA, barra de progreso, tabla de claves y detalle | Tarjetas expandibles + polling |
| Trazas | `h2` → `.of-tabla` (Cuándo, Acción, Colección, Registro) | Tabla simple |
| Organización | Cabecera + lanzador → 3 KPIs → boletín → aprendizajes → bandeja → organigrama → detalle de ciclos | Panel complejo |
| Guía de uso | `h2` → 9 secciones `h3` → tablas y cajas destacadas | Documento estático |

### 1.7 Estructura de la mesa (10 pestañas)

| Pestaña | Esqueleto | Nota |
|---|---|---|
| Mediciones | `table.med` con edición inline, totales, `details` IFC y FreeCAD | Tabla con cabecera sticky |
| Escala | 4 `.bloque`: escala actual, calibrar, ajuste directo, quitar | Formulario vertical |
| Comprobaciones | 7 `.bloque`: zona, auditoría, control solar, nueva comprobación, U ponderada, registro, biblioteca | Formulario + registro + biblioteca con scroll |
| Normativa Ed. (Terral) | 3 `.bloque`: consulta, plantillas, geoespacial | Formulario + resultado |
| Predimensionado | 6 formularios + 6 `details.leccion` | Calculadoras + lecciones |
| Asistente | `chat-mensajes` + `chat-form` | Burbujas + propuestas |
| Automedir | Estado del servicio + buscador + botón + resultado | Acción explícita |
| CAD | Bloques de DXF, capas, 3D y estado | Tabla de capas + acciones |
| BCF | Estado + 7 bloques (modelo, choques, pasadas, QTO, CO2, conciliación, topics) | Muchas acciones |
| Ayuda | 6 bloques de texto + atajos | Documento estático |

### 1.8 Qué no conviene replicar

- **Estilos inline masivos:** UrbaLex 46, DatosEstudio 32, oficina 20, Diario
  18, Plan económico 14, Curso 13, CAD 12, Guía 12, BCF 9, Vigilancia 9.
- **Variables y clases inexistentes:** `--linea` se usa 17 veces y no está
  definida; `.of-grid`, `.of-cabecera`, `.card` y `.sel-med` no existen en
  `app.css`.
- **Kanban mal encajado:** `.of-cols` es `1fr 1fr` y Tareas le mete 3 columnas.
- **Confirmaciones nativas:** `window.confirm` en 6-8 puntos.
- **Emojis como iconos:** `⤒`, `⤓`, `↻`, `▶`, `▦`, `☰`, `◂`, `📘`.
- **Colores fuera de token:** `#047857`, `#b8860b`, `#c0392b`, `#0f6cbd`,
  `#4da3ff`, etc.
- **Tablas sin paginación ni orden:** sólo recortes ad hoc (`slice(-20)`,
  `slice(0,6)`).
- **Cabeceras ausentes:** Horas y Diario no tienen `h2` de vista; el nuevo
  frontend ya las añadió y no debe perderlas.

---

## 2. El frontend nuevo hoy

### 2.1 Shell y rutas

- `frontend/src/components/Layout.tsx:80-240`: `div.min-h-screen.bg-slate-50`
  → header `h-16` con `max-w-6xl` → logo, nav horizontal de 24 enlaces,
  buscador, usuario y Salir → `main.mx-auto.max-w-6xl.px-4.py-8`.
- El nav se oculta por debajo de `lg` (`hidden ... lg:flex`) y no tiene
  sustituto móvil.
- `PlatformLayout.tsx:49-108` replica el mismo patrón con otro `NavItem`
  copiado literalmente.
- `App.tsx`: 34 rutas declaradas; 25 protegidas dentro de `Layout`; 4 de
  plataforma; login; dos formularios públicos; visor BCF fuera del shell.
- `Modal` compartido solo se usa en plataforma; `Mesa` tiene su propio
  `ModalCalibracion`; los borrados usan `window.confirm` en 8 sitios.
- No hay `Toast`, `Alert`, `Table`, `Card`, `Field`, `Button`, `Badge`,
  `Tabs`, `EmptyState`, `PageHeader` ni `ConfirmDialog`.

### 2.2 Métricas de duplicación

| Patrón | Apariciones |
|---|---:|
| `rounded-lg border border-slate-200 bg-white` | 82 |
| `<table>` | 26, en 3 familias visuales distintas |
| `<button>` | 160 |
| Input estándar `w-full rounded-md border border-slate-300 px-3 py-2 text-sm` | 40 |
| Label `mb-1 block text-sm font-medium text-slate-700` | 37 |
| Alerta roja `rounded-md bg-red-50 px-3 py-2 text-sm text-red-700` | 39 |
| `rounded-full` (badges/píldoras) | 33 |
| `window.confirm` | 8 |
| Definiciones locales de `Tarjeta` | 4 (Dashboard, PanelHechos, PlatformDashboard, Economía) |
| Definiciones locales de `Dato` | 3 (Dashboard, PlatformDashboard, Vigilancia) |
| Botones primarios con `bg-slate-950`/`bg-slate-900` | 54 |

### 2.3 Tamaño de las páginas

Las 46 páginas suman **16.725 líneas**; los componentes compartidos, 1.167.
Las cinco mayores son Economía (1.895), Normativa (1.558), Mesa (1.486),
Organización (872) y Dashboard (703). Cualquier estrategia que exija tocar
página a página debe empezar por las primitivas, no por las páginas.

### 2.4 Diferencias estructurales clave

| Aspecto | Legacy | Nuevo |
|---|---|---|
| Navegación | Menú lateral de 200 px con 8 grupos | Fila horizontal de 24 enlaces |
| Contexto | Barra con nombre de proyecto, badges y acciones | Header de marca + usuario |
| Mesa | Raíl de herramientas + lienzo + panel de 348 px | Página con cabecera, sidebar de proyectos de 300 px y paneles debajo |
| Oficina | Menú + contenido + copiloto encima | Página centrada a `max-w-6xl` |
| Login | Portada split con pitch y tarjeta | Tarjeta centrada `max-w-md` |
| Formularios públicos | Sidebar 280 + main 680 | Grid 13rem + main, ya cerca |
| Densidad | 14 px, tablas 12,5 px, labels 12 px | 14-16 px, tablas 14 px, labels 14 px |
| Acento | Ámbar `#d97706` | `slate-950` |
| Sombras | Solo modales/acceso | `shadow-sm` en 13 sitios |
| Iconografía | SVG inline de 1,8 px de trazo | `lucide-react` de 4 px |

---

## 3. Mapa legacy → nuevo

### 3.1 Vistas de oficina

| Legacy | Ruta nueva | Archivo | Paridad estructural | Brecha visual | Nota |
|---|---|---|---|---|---|
| Panel | `/` | `pages/Dashboard.tsx` | Media | Alta | El nuevo añade cobros, indicadores y estudio; pierde el gráfico de barras legacy y el resumen verde |
| Clientes | `/oficina/clientes` | `pages/oficina/Clientes.tsx` | Alta (tabla + modal) | Media | Cubierto por `VistaOficina` |
| Encargos | `/oficina/encargos` | `Encargos.tsx` | Media | Media | Falta el bloque de 3 KPIs del legacy |
| Peritaciones | `/oficina/peritaciones` | `Peritaciones.tsx` | Alta | Media | `VistaOficina` |
| Expedientes | `/oficina/expedientes` | `Expedientes.tsx` | Baja | Alta | Legacy: lista de tarjetas con 6 acciones. Nuevo: tabla + tarjeta de importación |
| Órdenes DF | `/oficina/ordenes` | `Ordenes.tsx` | Alta | Media | `VistaOficina` |
| Certificaciones | `/oficina/certificaciones` | `Certificaciones.tsx` | Media | Media | El nuevo añade panel de hechos |
| Actas | `/oficina/actas` | `Actas.tsx` | Alta | Media | `VistaOficina` |
| Licencias | `/oficina/licencias` | `Licencias.tsx` | Media | Media | El nuevo añade panel de hechos |
| Tareas | `/oficina/tareas` | `Tareas.tsx` | Alta | Media | Mismo kanban 3 columnas + lista |
| Honorarios | **sin ruta** | — | **N/A** | **N/A** | Solo existe como pestaña de Economía; decidir si se recupera la vista CRUD |
| Economía | `/oficina/economia` | `Economia.tsx` | Baja | Alta | Legacy: 2 niveles y 8 pestañas de plan. Nuevo: 9 pestañas en un nivel; el panel operativo legacy no está |
| Horas | `/oficina/horas` | `Horas.tsx` | Alta | Media | El nuevo añade `h1` correcto |
| Diario | `/oficina/diario` | `Diario.tsx` | Alta | Media | Misma estructura de tarjetas por expediente |
| Normativa | `/normativa` | `Normativa.tsx` | Alta (7 pestañas) | Alta | Misma estructura; estilos de tabla y chat distintos |
| IA y datos | **sin ruta** | — | **N/A** | **N/A** | No hay vista de transparencia de uso |
| Guía de la mesa | **sin ruta** | — | **N/A** | **N/A** | No hay guía de la mesa |
| Curso | **sin ruta** | — | **N/A** | **N/A** | No hay curso |
| Lecciones | `/oficina/lecciones` | `Lecciones.tsx` | Media | Media | `VistaOficina` + acción “→ Tarea” |
| Estudio | `/oficina/estudio` | `Estudio.tsx` | Alta | Media | Formulario simple |
| Datos del estudio | `/oficina/datos-estudio` | `DatosEstudio.tsx` | Alta | Media | Acordeones de solo lectura |
| Vigilancia | `/oficina/vigilancia` | `Vigilancia.tsx` | Alta | Media | Tarjetas con progreso y tabla |
| Trazas | `/oficina/trazas` | `Trazas.tsx` | Alta | Media | Tabla simple |
| Organización | `/organizacion` | `Organizacion.tsx` | Alta | Media | Boletín, bandeja, organigrama y ciclos |
| Guía de uso | **sin ruta** | — | **N/A** | **N/A** | No hay guía de uso |

### 3.2 Mesa

| Pestaña legacy | Equivalente nuevo | Archivo | Paridad | Brecha |
|---|---|---|---|---|
| Mediciones | Sí | `mesa/Mesa.tsx` + tabla | Media | Tabla y totales en otra disposición |
| Escala | Sí | `Mesa.tsx` + `ModalCalibracion.tsx` | Media | Calibración en modal, no en panel |
| Comprobaciones | **No** | — | **N/A** | Solo aparece como nombre de skill en `Copiloto.tsx:14` |
| Normativa Ed. (Terral) | **No** | — | **N/A** | Solo como skill en `Copiloto.tsx:15` |
| Predimensionado | **No** | — | **N/A** | Sin equivalente |
| Asistente | Sí, como ruta | `pages/Asistente.tsx` | Baja | De pestaña lateral a página completa |
| Automedir | Sí | `mesa/PanelAutomedir.tsx` | Media | Panel debajo del lienzo |
| CAD | Sí | `mesa/PanelCad.tsx` | Media | Tabla de capas y acciones |
| BCF | Sí | `mesa/PanelBcf.tsx` + `VisorBcf.tsx` | Media | Panel + visor |
| Ayuda | **No** | — | **N/A** | Sin equivalente |

### 3.3 Otras pantallas

| Legacy | Nuevo | Paridad | Brecha |
|---|---|---|---|
| Portada (`index.html`) | `pages/Login.tsx` | Baja | Legacy: split con pitch + código. Nuevo: tarjeta centrada con email/contraseña |
| Diagnóstico (`diagnostico.html`) | `pages/formularios/FormularioPublico.tsx` | Alta | Sidebar + main ya presentes; cambia la identidad teal por slate |
| Formulario 2 (`formulario2.html`) | Ídem | Alta | Ídem |
| Visor BCF (`visor-bcf.html`) | `pages/mesa/VisorBcf.tsx` | Media | Mismo concepto; distinto header y ancho de panel |
| Backoffice de plataforma | `pages/plataforma/*` | N/A | No existía en legacy; solo hay que aplicar tokens |

### 3.4 Huecos funcionales detectados

Estos huecos **no se resuelven con CSS** y deben decidirse antes de prometer
"paridad":

1. Honorarios como vista CRUD independiente.
2. IA y datos (transparencia de uso).
3. Guía de la mesa.
4. Curso.
5. Guía de uso.
6. Comprobaciones de la mesa.
7. Predimensionado de la mesa.
8. Normativa de edificación (Terral) de la mesa.
9. Ayuda de la mesa.
10. Panel operativo de Economía (ingresos, gastos, flujo, rentabilidad,
    calculadora y apuntes) dentro de la ruta de Economía.

---

## 4. Estrategia de adaptación

### 4.1 Principios

1. **Clean-room se mantiene:** no se copian ficheros ni código del legacy.
   Se re-derivan valores visuales, medidas y estructuras, igual que se
   re-derivó el comportamiento.
2. **No se toca la lógica:** ni contratos de API, ni estado, ni permisos, ni
   cálculos. La adaptación es de presentación y composición.
3. **Los tests son el contrato:** se conservan roles, etiquetas, `h1`, textos
   de acción y `data-testid`. Las clases CSS son libres.
4. **Una sola fuente de verdad visual:** tokens y primitivas. Ninguna página
   vuelve a escribir `rounded-lg border border-slate-200 bg-white`.
5. **Se adapta la identidad, no la deuda:** nada de `--linea`, `.of-grid`,
   emojis, `window.confirm` ni colores hardcodeados.

### 4.2 Capa 0 — tokens

En Tailwind 4 los tokens viven en `@theme` dentro de `index.css`. Propuesta:

```css
@import "tailwindcss";

@theme {
  --color-fondo: #eef1f5;
  --color-panel: #ffffff;
  --color-panel-2: #f5f7fa;
  --color-borde: #d9e0e8;
  --color-tinta: #16212e;
  --color-tinta-2: #48586b;
  --color-tinta-3: #7e8ea0;
  --color-acento: #d97706;
  --color-acento-osc: #b45309;
  --color-azul: #2563eb;
  --color-malva: #e58ce5;
  --color-peligro: #e5534b;
  --color-ok: #3fb950;

  --radius-md: 8px;
  --radius-lg: 10px;
  --radius-xl: 14px;

  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto,
    sans-serif;
  --font-mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
}

@layer base {
  body {
    @apply bg-fondo text-tinta antialiased;
    font: 14px/1.5 var(--font-sans);
  }
}
```

Dos formas de hacer que las páginas existentes cambien de golpe:

- **Recomendada:** crear las primitivas (4.3) y sustituir las combinaciones
  repetidas. Es más trabajo, pero el resultado es mantenible.
- **Acelerador temporal:** redefinir la rampa `slate` en `@theme` con los
  valores legacy (`slate-50 = #eef1f5`, `slate-200 = #d9e0e8`,
  `slate-500 = #7e8ea0`, `slate-600 = #48586b`, `slate-950 = #16212e`, etc.).
  Hace que todo el frontend se aproxime a la paleta sin tocar páginas, pero
  deja los botones primarios en tinta, no en ámbar, y puede alterar contrastes.
  Útil solo como paso intermedio con revisión visual.

### 4.3 Capa 1 — primitivas

Crear `frontend/src/components/ui/` con API mínima y clases legacy:

| Primitiva | API propuesta | Sustituye |
|---|---|---|
| `Boton` | `variante: primario \| secundario \| peligro \| icono`, `tamano` | 160 `<button>` y 54 primarios |
| `Campo` | `etiqueta`, `error`, `ayuda`, `children` | 40 inputs + 37 labels |
| `Tarjeta` | `titulo`, `acciones`, `children` | 82 tarjetas |
| `Kpi` | `etiqueta`, `valor`, `detalle`, `tono` | 4 `Tarjeta` locales + `Dato` |
| `Tabla` | `columnas`, `filas`, `vacio`, `acciones` | 26 tablas y 3 estilos |
| `Pestanas` | `items`, `activa`, `onChange` | 22 pestañas |
| `Badge` | `tono: ok \| aviso \| peligro \| neutro` | 33 píldoras |
| `Alerta` | `tono`, `titulo`, `children` | 39 alertas rojas + avisos ámbar/verde |
| `Vacio` | `titulo`, `texto`, `accion` | 28 estados vacíos |
| `PageHeader` | `titulo`, `eyebrow`, `acciones` | 10+ cabeceras |
| `Confirmar` | `titulo`, `texto`, `onConfirmar` | 8 `window.confirm` |
| `Toast` | `mensaje`, `tono` | Mensajes inline dispersos |
| `Formato` | `eur`, `num`, `pct`, `fecha` | 7+ `Intl.NumberFormat` |

Las clases CSS asociadas reproducen los valores del legacy (`.btn`,
`.btn-primario`, `.campo`, `.of-tabla`, `.of-tarjeta`, `.pestana`,
`.vacio-panel`, `.badge`, `.aviso`). Los componentes React son la API; el CSS
es la piel.

### 4.4 Capa 2 — shell

**Oficina:**

```
┌──────────────────────────────────────────────────────────────┐
│ barra 52: marca · contexto · badges · acciones · usuario     │
├──────────────┬───────────────────────────────────────────────┤
│ menú 200 px  │ contenido (padding 22×28, scroll)             │
│ Captar       │                                               │
│ Obra         │                                               │
│ Economía     │                                               │
│ Equipo IA    │                                               │
│ Normativa    │                                               │
│ Aprender     │                                               │
│ Mi estudio   │                                               │
│ Sistema      │                                               │
└──────────────┴───────────────────────────────────────────────┘
```

- Mantener React Router: cada entrada del menú sigue siendo un `NavLink`.
- Conservar los nombres accesibles exactos que usan los tests: Inicio,
  Clientes, Expedientes, Encargos, Órdenes, Certificaciones, Economía, Actas,
  Licencias, Tareas, Lecciones, Peritaciones, Apuntes, Horas, Diario,
  Acta eval., Estudio, Datos estudio, Vigilancia, Trazas, Mesa, Copiloto,
  Normativa, Organización, Asistente.
- Agrupar en `details` o secciones colapsables, como el legacy, sin meter
  texto extra dentro del enlace que rompa `getByRole("link", { name })`.
- En móvil, sustituir el menú por un drawer accesible con botón hamburguesa.

**Mesa:**

```
┌ barra 52 ────────────────────────────────────────────────────┐
├ raíl 58 ┬ escenario (canvas) ─────────────┬ panel 348 ───────┤
│ tools   │                                 │ pestañas         │
│         │                                 │ contenido        │
├─────────┴─────────────────────────────────┴──────────────────┤
│ barra de estado 30                                           │
└──────────────────────────────────────────────────────────────┘
```

- Crear un `MesaLayout` full-bleed (sin `max-w-6xl`) para `/mesa`.
- Mover el selector de proyectos a un modal o drawer, como el legacy.
- Conservar todos los `data-testid` de la mesa y el `h1` "Mesa de obra".
- Mantener el lienzo Konva actual: solo cambia el contenedor y la piel.

**Plataforma:** conservar la estructura actual de backoffice, aplicar tokens y
tipografía, y diferenciarla con un header propio. No hay legacy que replicar.

**Formularios públicos:** conservar la estructura sidebar + main (ya es casi
la del legacy) y decidir si se aplica la identidad teal o la ámbar.

### 4.5 Capa 3 — vistas

Orden recomendado por impacto y coste:

1. `VistaOficina` + las 10 páginas CRUD (un solo componente).
2. `Dashboard` y `Login` (primera impresión).
3. `Horas`, `Diario`, `Tareas`, `Lecciones`, `Expedientes`.
4. `Economía` (la página más grande; 12 tablas).
5. `Normativa`, `Organización`, `Copiloto`, `Asistente`.
6. `Mesa` y sus paneles.
7. `VisorBcf`, plataforma y formularios públicos.

### 4.6 Marca y naming

Hay tres marcas en juego: `TERRAL.IA` (legacy), `Terralia` (nuevo) y `OBRA`
(formularios públicos legacy). Antes de tocar el logo hay que decidir:

- Nombre del producto: Terralia (recomendado, ya está en el código nuevo).
- Marca gráfica: recuperar el cuadrado ámbar legacy o adaptar la "T" nueva a
  la paleta ámbar.
- Formularios públicos: mantener teal como sub-marca "OBRA" o unificar en
  ámbar.

Sin esta decisión, cualquier adaptación del header quedará a medias.

### 4.7 Accesibilidad y responsive

- Mantener contraste AA: `tinta3` sobre `fondo` y `panel2` cumple; el ámbar
  sobre blanco se usa para acentos, no para texto pequeño.
- No eliminar `:focus-visible`; el legacy no lo definía y el nuevo tampoco.
  Añadirlo en la capa base.
- El único corte legacy es 760 px; el nuevo usa `sm/md/lg`. Se propone
  conservar los breakpoints de Tailwind y añadir el drawer móvil.
- Respetar `prefers-reduced-motion` en animaciones de copiloto y voz.

---

## 5. Plan por fases

| Fase | Contenido | Archivos principales | Riesgo | Verificación | Estimación |
|---|---|---|---|---|---|
| F0 | Decisiones: marca, teal vs ámbar, alcance de mesa, huecos funcionales | `docs/` | Bajo | Acta de decisión | 1 j |
| F1 | Tokens + base + primitivas + clases legacy | `index.css`, `components/ui/*` | Medio | `npm run build`, lint, revisión visual | 2-3 j |
| F2 | Shell de oficina: barra 52 + menú 200 agrupado + drawer móvil | `Layout.tsx`, nuevo `OficinaLayout` | Medio | Canario 25 vistas + capturas | 2 j |
| F3 | Shell de mesa: full-bleed + raíl + panel derecho + estado | `App.tsx`, `mesa/Mesa.tsx`, `MesaLayout` | Alto | `mesa.spec` + capturas | 4-5 j |
| F4 | Login/portada split + formularios públicos | `Login.tsx`, `FormularioPublico.tsx` | Bajo | Specs de login/formularios | 1-2 j |
| F5 | `VistaOficina` + 10 CRUD | `VistaOficina.tsx`, páginas CRUD | Bajo | `oficina.spec` + canario | 1-2 j |
| F6 | Dashboard + Economía | `Dashboard.tsx`, `Economia.tsx` | Alto | `ex08`, `ex13`, capturas | 4-5 j |
| F7 | Horas, Diario, Tareas, Lecciones, Expedientes | 5 páginas | Medio | `ex06`, `ex07`, `ex14`, `confianza` | 3-4 j |
| F8 | Normativa, Organización, Copiloto, Asistente | 4 páginas | Alto | `ex17`, `ex19`, `ex20` | 4-5 j |
| F9 | Visor BCF + plataforma | `VisorBcf.tsx`, `plataforma/*` | Bajo | `ex26`, `ex12` | 2 j |
| F10 | QA visual, capturas comparadas, ajustes | — | Medio | `make check`, `make e2e`, revisión | 3 j |
| **Total** | | | | | **26-33 j** |

**Alcance A (piel y shell):** F0 + F1 + F2 + F4 + F5. Entre 8 y 10 jornadas.
Es el 80 % del efecto percibido y no toca las páginas más grandes.

**Alcance B (paridad visual completa):** todas las fases. No incluye
reconstruir los 10 huecos funcionales de 3.4.

Las estimaciones son orientativas y suponen una persona con conocimiento del
repo; no incluyen revisión de producto ni cambios de backend.

---

## 6. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Romper selectores de Playwright | Alto | No renombrar roles, labels, textos de acción, `h1` ni `data-testid`; ejecutar `make e2e` en cada fase |
| Regresión visual silenciosa | Medio | Capturas fijas a 1440×900 y 390×844 por vista; comparación manual o `toHaveScreenshot` opcional |
| Duplicar la deuda legacy | Medio | Prohibido el estilo inline nuevo; toda excepción se justifica en el componente |
| Contraste insuficiente | Medio | Revisar pares tinta/fondo y ámbar/texto; no usar ámbar para texto pequeño sobre blanco |
| El shell lateral rompe el canario | Alto | Mantener los `NavLink` con el mismo nombre accesible y un `h1` por ruta |
| La mesa full-bleed rompe el canvas | Alto | Cambiar primero el contenedor, verificar Konva y medidas, y luego la piel |
| Scope creep hacia funcionalidad | Alto | Separar explícitamente los 10 huecos de 3.4; no se implementan en el restyling |
| Marca sin decidir | Medio | F0 bloquea cualquier cambio de logo/header |
| Dos identidades (ámbar/teal) | Medio | Decidir en F0; si se unifica, documentar la excepción de formularios públicos |

---

## 7. Criterios de aceptación

1. `make check` y `make e2e` en verde (20 specs, 47 tests).
2. Las 25 vistas del canario siguen mostrando su `h1` y no emiten
   `console.error`.
3. Ningún componente nuevo usa colores `slate-*` literales para superficies,
   bordes o texto: todos pasan por tokens o primitivas.
4. Las 10 páginas CRUD comparten `VistaOficina` restylado, sin copias locales
   de tarjeta, tabla, campo, botón o alerta.
5. La barra superior mide 52 px y el menú lateral 200 px en escritorio; en
   móvil hay drawer accesible y el contenido no se solapa.
6. La mesa conserva su estructura actual, el canvas, la calibración, la tabla
   de mediciones y todos los `data-testid`; la piel se aplica sin cambiar la
   geometría (decisión "solo piel").
7. Las capturas comparadas de Panel, Clientes, Economía, Mesa y Login
   demuestran la identidad legacy (fondo, borde, ámbar, tipografía, densidad).
8. No se han añadido dependencias de UI.
9. El informe de fase documenta las diferencias aceptadas y los huecos
   funcionales pendientes.

---

## 8. Decisiones tomadas (2026-10-26)

1. **Marca:** Terralia con la identidad ámbar del legacy. Se adopta el
   cuadrado ámbar con tres líneas como marca y favicon; el nombre sigue siendo
   Terralia.
2. **Formularios públicos:** se conserva la identidad teal "OBRA" del legacy,
   que es la que tenían esos formularios, con su estructura de sidebar + main.
3. **Mesa:** solo piel. No se cambia su estructura actual; se aplican tokens,
   tipografía, botones y modales. Las diferencias estructurales se documentan
   en la sección 9.
4. **Identidad, no defectos:** se adaptan colores, densidad y componentes; no
   se replican estilos inline, variables inexistentes, emojis ni
   `window.confirm`.
5. **Navegación:** sidebar lateral de 200 px en oficina y plataforma, con
   grupos y drawer móvil; se elimina la barra horizontal de 24 enlaces.

### Pendientes de decisión

1. **Huecos funcionales:** Honorarios como vista CRUD, IA y datos, Guía de la
   mesa, Curso, Guía de uso, Comprobaciones, Predimensionado, Terral y Ayuda.
   No son restyling: requieren reconstruir pantallas.
2. **Densidad en plataforma:** hoy comparte tokens y KPI ámbar; falta decidir
   si se mantiene así o se diferencia como backoffice.
3. **Copiloto:** `CopilotoPanel` sigue con la estructura de tarjeta, no con la
   barra ámbar de chips del legacy; es la pieza visual pendiente más grande.
4. **Modo oscuro:** fuera de alcance; el legacy no lo tiene.

---

## 9. Estado de implementación (2026-10-26)

### 9.1 Hecho

- `frontend/src/index.css`: tokens ámbar, remapeo de la rampa `slate` a los
  neutros legacy, tipografía de 14 px, radios 8/10/14 y clases `.btn`,
  `.campo-*`, `.panel-card`, `.of-tabla`, `.of-tarjeta`, `.pestana`,
  `.vacio-panel`, `.aviso-*`, `.nav-lateral` y `.grupo-menu`.
- `frontend/src/components/ShellLayout.tsx`: barra de 52 px, sidebar de
  200 px, grupos colapsables, drawer móvil y salida. Sustituye el header de
  64 px con nav horizontal.
- `Layout.tsx` y `PlatformLayout.tsx`: usan el shell compartido con los
  nombres accesibles que esperan los tests. Oficina agrupada en 8 categorías;
  plataforma con "Plataforma", "Estudios" y "Usuarios".
- `Login.tsx`: portada split 1.1fr/0.9fr, titular ámbar, rasgos y tarjeta de
  acceso de 400 px.
- `VistaOficina.tsx`: cabecera compacta, tabla `of-tabla`, formulario con
  `.campo-*`, botones primario/secundario/peligro y vacío unificado. Cubre
  Clientes, Encargos, Peritaciones, Expedientes, Órdenes, Certificaciones,
  Actas, Licencias, Tareas, Lecciones y Apuntes.
- `Modal.tsx`: overlay oscuro, panel con borde y radio 14, sombra legacy.
- `Dashboard.tsx`, `PanelHechos.tsx`, `Economia.tsx` y
  `PlatformDashboard.tsx`: KPI con cifra ámbar de 22 px y etiqueta 11 px en
  mayúsculas.
- `FormularioPublico.tsx`: ámbito `.obra-publica` con identidad teal, sidebar
  de secciones y formularios con `.campo-input`.
- `public/logo.svg`, `public/favicon.svg` e `index.html`: marca ámbar y
  título "Terralia — tu oficina técnica".

### 9.2 Verificación

- `npm run build`: correcto.
- `npm run lint`: correcto.
- `npm run test:e2e`: **47 tests pasan** (20 specs).
- Capturas revisadas a 1440×900 y 390×844 de Login, Dashboard, Clientes con
  tabla, Economía, Mesa, Normativa, Organización, Plataforma, menú móvil y
  formularios públicos.

### 9.3 Pendiente de piel

- Mesa y sus paneles: solo han recibido los tokens globales y los botones
  ámbar; conservan la estructura nueva.
- Normativa, Organización, Copiloto, Asistente, Horas, Diario, Tareas,
  Expedientes y Visor BCF: conservan sus tablas y tarjetas locales con la
  paleta remapeada, pero aún no usan todas las primitivas.
- `CopilotoPanel`: pendiente de adaptar a la barra de chips legacy.
- Confirmaciones: siguen usando `window.confirm` en 8 puntos.

### 9.4 Diferencias entre la mesa legacy y la mesa nueva

Como la decisión fue "solo piel", estas diferencias se mantienen:

1. **Geometría:** legacy tiene barra de 52 px + raíl de herramientas de
   58 px + lienzo central + panel derecho de 348 px + barra de estado de
   30 px. La nueva tiene cabecera de página + sidebar de proyectos de 300 px
   + toolbar + lienzo en tarjeta de 520 px + paneles apilados debajo.
2. **Pestañas del panel derecho:** legacy tiene 10 (Mediciones, Escala,
   Comprobaciones, Normativa Ed., Predimensionado, Asistente, Automedir, CAD,
   BCF, Ayuda). La nueva no tiene panel derecho ni esas pestañas.
3. **Vistas ausentes:** Comprobaciones, Predimensionado, Normativa de
   edificación (Terral) y Ayuda no existen en la mesa nueva. Asistente pasó a
   ser una ruta independiente (`/asistente`).
4. **Mediciones:** legacy las edita en una tabla dentro del panel derecho;
   la nueva las muestra en una tabla debajo del lienzo.
5. **Escala:** legacy la gestiona en una pestaña del panel; la nueva usa un
   badge y un modal de calibración.
6. **Proyectos:** legacy los abre desde un modal; la nueva los lista en un
   sidebar de 300 px con alta y borrado.
7. **Herramientas:** legacy usa un raíl vertical con 7 herramientas, voz,
   zoom y pan; la nueva usa una toolbar horizontal sobre el lienzo con 7
   herramientas, undo/redo y acciones de guardado, BC3, dossier y asistente.
8. **Estado:** legacy tiene barra inferior con coordenadas, zoom, escala y
   herramienta activa; la nueva muestra badges sobre el lienzo.
9. **Voz:** el dictado de la mesa legacy (`voz-mesa.js`) no está en la mesa
   nueva; sí existe dictado en Diario y Asistente.

---

## Apéndice A — Fuentes principales

- `legacy/app.html` (shell, mesa, oficina, modales).
- `legacy/assets/css/app.css` (tokens y componentes).
- `legacy/index.html` (portada).
- `legacy/diagnostico.html`, `legacy/formulario2.html` (identidad teal).
- `legacy/visor-bcf.html`.
- `legacy/assets/js/oficina.js` (CRUD, panel, expedientes, estudio, trazas).
- `legacy/assets/js/oficina-economia.js`, `oficina-horas.js`,
  `diario-obra.js`, `vigilancia.js`, `urbalex.js`, `curso.js`, `guia.js`,
  `guia-mesa.js`, `datos-estudio.js`, `organizacion.js`, `transparencia.js`,
  `calc.js`, `cad.js`, `bcf.js`, `copiloto.js`, `asistente.js`.
- `frontend/src/index.css`, `App.tsx`, `components/*`, `pages/**/*`.
- `frontend/e2e/*.spec.ts`, `soporte.ts`, `playwright.config.ts`.
- `docs/PLAN_MIGRACION.md`, `docs/PLAN_EXPORTACION_LEGACY.md`,
  `docs/DECISION_EX-24.md`, `docs/DECISION_EX-25.md`,
  `docs/DECISION_EX-26.md`.

## Apéndice B — Correspondencia rápida de tokens

| Legacy | Tailwind actual | Token propuesto |
|---|---|---|
| `--fondo #eef1f5` | `bg-slate-50` | `bg-fondo` |
| `--panel #ffffff` | `bg-white` | `bg-panel` |
| `--panel2 #f5f7fa` | `bg-slate-100` / `bg-slate-50` | `bg-panel-2` |
| `--borde #d9e0e8` | `border-slate-200` | `border-borde` |
| `--tinta #16212e` | `text-slate-950` | `text-tinta` |
| `--tinta2 #48586b` | `text-slate-600` | `text-tinta-2` |
| `--tinta3 #7e8ea0` | `text-slate-500` | `text-tinta-3` |
| `--acento #d97706` | `bg-slate-950` en primarios | `bg-acento` |
| `--peligro #e5534b` | `red-*` | `text-peligro` |
| `--ok #3fb950` | `emerald-*` | `text-ok` |
| `--r 10px` | `rounded-lg` | `rounded-lg` (10 px) |
| `--sombra` | `shadow-sm` | `shadow-[var(--sombra)]` solo modales |

## Apéndice C — Contrato de tests que no se puede romper

- 144 `data-testid` únicos en `frontend/src`.
- 20 specs / 47 tests.
- Selectores por rol: `getByRole("link", { name })` para 20+ entradas del
  menú; `getByRole("heading", { name, level: 1 })` para las 25 vistas.
- `entrar()` exige el heading `/Hola,/` tras el login.
- `getByRole("dialog")` en 9 puntos: el `Modal` debe conservar `role="dialog"`.
- `getByRole("table")`, `getByRole("row")` y `getByRole("region")` para
  tablas y kanban.
- `getByLabel` para campos: las etiquetas visibles deben seguir asociadas.
- No hay ningún `toHaveClass`: las clases son libres.
