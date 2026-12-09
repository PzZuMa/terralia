# EX-24 · Decisiones de la puerta final

Este documento fija las decisiones **antes** de escribir los specs. La fuente de
comportamiento es `legacy/` en solo lectura; no se copia código.

## 1. Lista de vistas

### Lo que dice la fuente

`legacy/assets/js/oficina.js` declara `VISTAS_OFICINA` con **25 entradas** y
`legacy/app.html` tiene **25 botones** `data-of`. La batería `#test` de
`legacy/assets/js/app.js` hace clic real en **todos** los botones del menú y
comprueba que cada panel se pinta con contenido y sin errores de página.

El plan habla de «24 vistas». La re-derivación da 25: 24 vistas de trabajo más
`Guia` (ayuda general). No se inventa ninguna vista para cuadrar el número; se
documenta la lista real y se recorren las 25 rutas de navegación actuales.

### Mapa legacy → frontend actual

| # | Legacy | Ruta actual | Estado |
|---|---|---|---|
| 1 | Panel | `/` | portada |
| 2 | Clientes | `/oficina/clientes` | portada |
| 3 | Encargos | `/oficina/encargos` | portada |
| 4 | Peritaciones | `/oficina/peritaciones` | portada |
| 5 | Expedientes | `/oficina/expedientes` | portada |
| 6 | Ordenes | `/oficina/ordenes` | portada |
| 7 | Certificaciones | `/oficina/certificaciones` | portada |
| 8 | Actas | `/oficina/actas` | portada |
| 9 | Licencias | `/oficina/licencias` | portada |
| 10 | Tareas | `/oficina/tareas` | portada |
| 11 | Honorarios | `/oficina/economia` (pestaña Honorarios) | fusionada en Economía |
| 12 | Economia | `/oficina/economia` | portada |
| 13 | Horas | `/oficina/horas` | portada |
| 14 | Diario | `/oficina/diario` | portada |
| 15 | Normativa | `/normativa` | portada |
| 16 | IADatos | — | no portada: el contrato `/api/ia-uso` existe, pero no hay vista de transparencia |
| 17 | GuiaMesa | — | no portada: la ayuda de mesa no tiene pantalla propia |
| 18 | Curso | — | no portada: el temario estático vive en `backend/app/services/ia/prompts/curso.json` y lo consume el copiloto |
| 19 | Lecciones | `/oficina/lecciones` | portada |
| 20 | Estudio | `/oficina/estudio` | portada |
| 21 | DatosEstudio | `/oficina/datos-estudio` | portada |
| 22 | Vigilancia | `/oficina/vigilancia` | portada |
| 23 | Trazas | `/oficina/trazas` | portada |
| 24 | Organizacion | `/organizacion` | portada |
| 25 | Guia | — | no portada: la guía general no tiene pantalla propia |

Rutas actuales que no eran entradas del menú legacy y sí entran en el canario:

| Ruta | Origen |
|---|---|
| `/oficina/apuntes` | sección CRUD dentro de Economía en el legacy; aquí es vista propia (EX-06) |
| `/oficina/acta-evaluacion` | vista nueva de EX-05 |
| `/mesa` | mesa de obra, fuera del menú de oficina legacy |
| `/asistente` | asistente, fuera del menú de oficina legacy |
| `/copiloto` | panel de copiloto por vista, antes embebido en cada pantalla (EX-17) |

Quedan fuera del canario, con motivo: `/visor-bcf` (visor especializado de
EX-12, cubierto por `ex12.spec.ts` y sin equivalente legacy de menú), `/login`
y los formularios públicos `/diagnostico` y `/formulario2` (cubiertos por
`ex09.spec.ts`). No son vistas del menú de oficina ni se recorren con sesión de
admin.

**Decisión:** el canario recorre las **25 rutas de navegación protegidas** una a
una, con el admin E2E, y falla si alguna no pinta su cabecera. Las vistas no
portadas se documentan; no se añade UI para llegar a un número.

## 2. Errores de consola

**Decisión: sin allowlist.** El canario registra `console.error` y `pageerror`
desde antes del login y falla con **cualquier** entrada. No se filtran códigos
HTTP, no se filtran mensajes de red y no se excluyen páginas.

Para que la ausencia de sidecars opcionales no convierta una degradación
esperada en un error de red, el canario **intercepta en el navegador** las
rutas externas de UrbaLex que la vista Normativa consulta al montar
(`/api/urbalex/health`, `/api/urbalex/official/norms` y
`/api/enlaces/urbalex`) con respuestas deterministas de servicio activo. La
degradación real sin sidecar (503/501) ya la prueba `ex19.spec.ts`; el canario
no la duplica ni la tapa con un filtro de consola. Cualquier otro error,
incluido un fallo real de una vista o una petición inesperada, rompe el
canario.

No hay allowlist, así que no hace falta el test que demuestre que una allowlist
no oculta errores reales. El listener es el mismo que usan los specs existentes
y se aplica a todas las páginas.

## 3. Voz

Chromium headless no implementa Web Speech API. **Decisión:** probar el camino
completo del diario con un `SpeechRecognition` falso inyectado con
`page.addInitScript` y eventos con la forma estándar
(`resultIndex`/`results[i][0].transcript`/`onend`), más el intérprete
determinista `frontend/src/lib/dictado.ts` (ya cubierto en `ex07.spec.ts`) y la
degradación visible cuando el navegador no ofrece la API.

El test comprueba que «visita, cubierta al 80% y guardar» cambia el tipo a
`visita`, rellena el texto y dispara el guardado al terminar de hablar. **No se
afirma que se haya probado voz real del navegador**: se prueba la integración de
los callbacks y el intérprete con un doble de test, y la degradación sin API.
El reconocimiento real depende del navegador y del micrófono y queda fuera del
alcance headless.

## 4. Mesa con ratón sintético

`ex10.spec.ts` ya cubre el flujo completo: alta de proyecto con plano PNG,
cota con `page.mouse`, calibración con dos puntos y 2 m, rectángulo de área,
valor en m² calculado en servidor, guardado, recarga y reapertura con escala y
mediciones persistidas. También cubre cero errores de consola.

**Decisión:** no se duplica el flujo. Se añade **solo** la comprobación que
faltaba de la batería `#test` legacy: tras dibujar el área, la mesa proactiva
muestra el banner de sugerencia con «m²». Es una aserción nueva en
`ex10.spec.ts`, no un spec nuevo, y no cambia el comportamiento de producto.

## 5. Borrado con la ✕

La ✕ del legacy es el botón de papelera (`Trash2`, `aria-label="Borrar
entrada: …"`) en el diario actual. `ex07.spec.ts` ya prueba el clic, la
confirmación humana y la desaparición de la fila en diario y horas.

**Decisión:** el spec de confianza usa la ✕ real sobre la entrada creada por
voz (clic, `window.confirm`, desaparición) y añade lo que no estaba cubierto:
el **rechazo 428** del mismo recurso sin `X-Confirmar: SI`, comprobando que la
entrada sigue existiendo, y el borrado con la cabecera. Se reutilizan los
patrones de `ex07.spec.ts` y el gate global de EX-03; no se duplica la regla en
el cliente.

## 6. Higiene del legacy «sin datos del estudio»

La sección 4b de `legacy/tools/puerta.sh` busca datos reales del estudio con
tres familias: precios con coma decimal próximos a contexto de coste/hora/
suelo/mínimo/SS, el porcentaje de cotización próximo a cotización/SS/empresa, y
el código de diagnóstico del estudio. El grep exacto vive en
`scripts/gate_sin_datos_estudio.sh`; este documento no reproduce los literales
para no convertirse en un falso positivo.

**Ámbito:** árbol de trabajo. La imagen Docker se construye desde ese mismo
árbol y `.dockerignore` excluye `legacy/`, así que el escaneo cubre también lo
que puede entrar en la imagen sin un segundo escaneo.

**Exclusiones justificadas:**

- `legacy/`: es la referencia solo-lectura que contiene los datos originales a
  propósito; no entra en la imagen.
- `scripts/gate_sin_datos_estudio.sh`: es el detector y contiene su propio
  patrón, igual que el legacy excluía `puerta.sh`.
- `*.log`, `data/`, `backups/`, `.venv/`, `node_modules/`, `dist/` y artefactos
  de test: no son código ni se publican; los ignora `.gitignore`/`.dockerignore`.

No se excluyen `docs/`, fixtures ni docstrings. El repo limpio pasa; si un
documento o fixture necesitara un literal, se describe sin el dato o se
construye en el self-test fuera del árbol. Los fixtures sintéticos actuales no
contienen los marcadores.

**Self-test:** `scripts/gate_sin_datos_estudio.sh --self-test` ejecuta primero
el escaneo limpio (debe pasar) y después crea un directorio temporal con un
marcador sintético (debe fallar) y un fichero benigno con números parecidos
pero sin el contexto (debe pasar). El job de CI ejecuta el self-test, de modo
que cada corrida demuestra las dos direcciones.

**CI:** job `higiene-datos` en `.github/workflows/ci.yml`, sin servicios, con
`actions/checkout` y el script. No se toca el job `e2e` ni
`scripts/gate_no_legacy.sh`.

## 7. Clasificación de los flujos F1–F10

| Flujo legacy | Cobertura actual | Decisión EX-24 |
|---|---|---|
| F1 diario: escribir, guardar y verlo | `ex07.spec.ts` | cubierto; no se duplica |
| F2 horas: imputar y ver la fila | `ex07.spec.ts` | cubierto; no se duplica |
| F3 horas: ✕ quita la fila | `ex07.spec.ts` | cubierto; no se duplica |
| F4 diario: borrar la entrada | `ex07.spec.ts` | cubierto; no se duplica |
| F5 mesa: dibujar área con ratón | `ex10.spec.ts` | cubierto; se añade solo el banner proactivo |
| F6 cero errores de página | todos los specs | el canario aplica el listener global sin allowlist |
| F7 proyecto con plano, línea y calibración | `ex10.spec.ts` | cubierto; no se duplica |
| F8 área en m² y panel de mediciones | `ex10.spec.ts` | cubierto; se añade la aserción del banner |
| F9 guardar y recargar persistido | `ex10.spec.ts` | cubierto; no se duplica |
| F10 HTML almacenado se pinta escapado | backend y specs de chat/IA, no diario | **nuevo** en `confianza.spec.ts` |

## 8. Specs y artefactos nuevos

- `frontend/e2e/canario.spec.ts`: 25 rutas de navegación, login admin,
  listener global sin allowlist, interceptación determinista de UrbaLex.
- `frontend/e2e/confianza.spec.ts`: dictado simulado con guardado y ✕,
  degradación sin Web Speech, 428 sin cabecera y borrado con cabecera, HTML del
  diario escapado.
- `frontend/e2e/soporte.ts`: helpers compartidos por los dos specs nuevos
  (login, listener, token/API) sin tocar los 17 specs existentes.
- `scripts/gate_sin_datos_estudio.sh`: gate de higiene con `--self-test`.
- `Makefile`: objetivo `gate-datos`.
- `.github/workflows/ci.yml`: job `higiene-datos`.

Sin dependencias nuevas, sin UI nueva, sin rutas HTTP nuevas y sin tocar
`terralia_db`. La suite completa se lanza solo en la puerta de salida.
