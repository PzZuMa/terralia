import { expect, test, type Page } from "@playwright/test";

/**
 * EX-16 · asistente chat.
 *
 * No hay proveedor LLM real en este host y el `.env` no tiene claves: **todas**
 * las llamadas a `/api/chat` se interceptan en el navegador. La siembra del
 * proyecto se hace por la API autenticada dentro del propio spec; `seed_e2e.py`
 * no cambia. La voz se prueba solo en su camino degradado (navegador sin
 * soporte), nunca el reconocimiento real.
 */

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";

test.describe.configure({ mode: "serial" });

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
}

async function api(
  page: Page,
  metodo: "GET" | "POST" | "PUT",
  ruta: string,
  datos?: unknown,
) {
  const token = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  const respuesta = await page.request.fetch(ruta, {
    method: metodo,
    headers: { Authorization: `Bearer ${token}` },
    data: datos,
  });
  expect(respuesta.ok(), `${metodo} ${ruta}: ${await respuesta.text()}`).toBe(
    true,
  );
  return respuesta.json();
}

async function sembrarProyecto(page: Page, nombre: string): Promise<string> {
  const alta = await api(page, "POST", "/api/proyectos", { nombre });
  return alta.proyecto.id as string;
}

function vigilarErrores(page: Page): string[] {
  const errores: string[] = [];
  page.on("console", (mensaje) => {
    if (mensaje.type() === "error") {
      errores.push(mensaje.text());
    }
  });
  page.on("pageerror", (error) => errores.push(error.message));
  return errores;
}

async function abrirAsistente(page: Page, nombre: string) {
  await page.goto("/oficina/asistente");
  const selector = page.getByLabel("Proyecto");
  await expect(selector.locator("option", { hasText: nombre })).toHaveCount(1);
  await selector.selectOption({ label: nombre });
}

test("EX-16: envía solo mensajes y proyectoId, pinta texto plano y no ejecuta HTML", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const nombre = `Obra E2E asistente ${Date.now()}`;
  const proyectoId = await sembrarProyecto(page, nombre);

  let cuerpoRecibido: Record<string, unknown> | null = null;
  const respuestaHtml =
    "<script>window.__ex16Script=1</script>Respuesta en texto plano";

  await page.route("**/api/chat", async (ruta) => {
    cuerpoRecibido = ruta.request().postDataJSON() as Record<string, unknown>;
    await ruta.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        respuesta: respuestaHtml,
        modelo: "modelo-e2e",
      }),
    });
  });

  await abrirAsistente(page, nombre);
  await page.getByLabel("Mensaje").fill("¿Qué hay medido en esta obra?");
  await page.getByRole("button", { name: "Enviar" }).click();

  await expect(page.getByTestId("mensaje-asistente").last()).toContainText(
    respuestaHtml,
  );
  await expect(page.getByTestId("mensaje-asistente").last()).toContainText(
    "Respuesta en texto plano",
  );

  expect(cuerpoRecibido).not.toBeNull();
  const cuerpo = cuerpoRecibido as unknown as {
    mensajes: { role: string; content: string }[];
    proyectoId?: string;
    contexto?: unknown;
  };
  expect(cuerpo.proyectoId).toBe(proyectoId);
  expect(cuerpo.contexto).toBeUndefined();
  expect(cuerpo.mensajes.length).toBeGreaterThan(0);
  expect(cuerpo.mensajes.length).toBeLessThanOrEqual(12);
  expect(
    cuerpo.mensajes.every(
      (mensaje) => mensaje.role === "user" || mensaje.role === "assistant",
    ),
  ).toBe(true);
  expect(cuerpo.mensajes.some((mensaje) => mensaje.role === "system")).toBe(
    false,
  );
  expect(cuerpo.mensajes.at(-1)?.content).toBe("¿Qué hay medido en esta obra?");

  // El <script> se muestra literal: no se ejecuta ni se interpreta como HTML.
  expect(
    await page.evaluate(
      () => (window as unknown as Record<string, unknown>).__ex16Script,
    ),
  ).toBeUndefined();
  expect(errores).toEqual([]);
});

test("EX-16: el asistente de la mesa se abre dentro de la mesa y usa el proyecto abierto", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const nombre = `Obra E2E mesa ${Date.now()}`;
  const proyectoId = await sembrarProyecto(page, nombre);

  let cuerpoRecibido: Record<string, unknown> | null = null;
  await page.route("**/api/chat", async (ruta) => {
    cuerpoRecibido = ruta.request().postDataJSON() as Record<string, unknown>;
    await ruta.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        respuesta: "Respuesta sin salir de la mesa.",
        modelo: "modelo-e2e",
      }),
    });
  });

  await page.goto(`/oficina/mesa#p=${proyectoId}`);
  await expect(page.getByLabel("Nombre del proyecto abierto")).toHaveValue(
    nombre,
  );

  const urlMesa = page.url();
  await page.getByTestId("btn-asistente").click();
  const panel = page.getByTestId("panel-asistente");
  await expect(panel).toBeVisible();
  await expect(panel.getByTestId("asistente-contexto")).toContainText(nombre);
  expect(page.url()).toBe(urlMesa);

  await panel.getByLabel("Pregunta al asistente").fill("¿Qué hay medido?");
  await panel.getByRole("button", { name: "Enviar", exact: true }).click();
  await expect(panel.getByTestId("asistente-mensaje").last()).toContainText(
    "Respuesta sin salir de la mesa.",
  );

  expect(cuerpoRecibido?.proyectoId).toBe(proyectoId);
  expect(page.url()).toBe(urlMesa);
  expect(errores).toEqual([]);
});

test("EX-16: 501, 429 y 404 muestran mensajes claros", async ({ page }) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const nombre = `Obra E2E errores ${Date.now()}`;
  await sembrarProyecto(page, nombre);

  let estado = 501;
  let codigo = "LLM_NO_CONFIGURADO";
  await page.route("**/api/chat", async (ruta) => {
    await ruta.fulfill({
      status: estado,
      contentType: "application/json",
      body: JSON.stringify({ ok: false, error: codigo }),
    });
  });

  await abrirAsistente(page, nombre);
  await page.getByLabel("Mensaje").fill("primera pregunta");
  await page.getByRole("button", { name: "Enviar" }).click();
  await expect(page.getByTestId("error-chat")).toContainText(
    "no está configurado en el servidor",
  );
  await expect(page.getByTestId("error-chat")).toContainText(
    "resto de la aplicación",
  );

  estado = 429;
  codigo = "CUOTA_LLM";
  await page.getByLabel("Mensaje").fill("segunda pregunta");
  await page.getByRole("button", { name: "Enviar" }).click();
  await expect(page.getByTestId("error-chat")).toContainText(
    "Demasiadas consultas en un minuto",
  );

  estado = 404;
  codigo = "PROYECTO_NO_EXISTE";
  await page.getByLabel("Mensaje").fill("tercera pregunta");
  await page.getByRole("button", { name: "Enviar" }).click();
  await expect(page.getByTestId("error-chat")).toContainText(
    "no existe o no pertenece a tu asiento",
  );

  // Los errores HTTP esperados (501/429/404) no cuentan como errores de consola.
  expect(
    errores.filter(
      (linea) =>
        !linea.includes("501") &&
        !linea.includes("429") &&
        !linea.includes("404"),
    ),
  ).toEqual([]);
});

test("EX-16: la voz degrada con un mensaje claro si el navegador no la soporta", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await page.addInitScript(() => {
    const ventana = window as unknown as Record<string, unknown>;
    delete ventana.SpeechRecognition;
    delete ventana.webkitSpeechRecognition;
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: undefined,
    });
  });

  await entrar(page);
  await page.goto("/oficina/asistente");
  await page.getByRole("button", { name: "Dictar" }).click();
  await expect(page.getByTestId("voz-estado")).toContainText(
    "no soporta dictado",
  );

  await page.getByRole("button", { name: "Leer" }).click();
  await expect(page.getByTestId("voz-estado")).toContainText(
    "no soporta lectura",
  );
  expect(errores).toEqual([]);
});
