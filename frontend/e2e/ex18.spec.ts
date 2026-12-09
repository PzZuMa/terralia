import { expect, test, type Page } from "@playwright/test";

/**
 * EX-18 · automedición por visión.
 *
 * No hay clave de visión real en este host. La siembra (planos y proyectos) se
 * hace por la API autenticada dentro del propio spec (`seed_e2e.py` no cambia)
 * y en el camino feliz **todo** `POST /api/ia/automedir` se intercepta en el
 * navegador. El estado `GET /api/ia/automedir` sí llega al backend real y
 * devuelve `configurada: false`; el segundo test ejecuta el POST real para
 * fijar el 501 `VISION_NO_CONFIGURADA`. El tercero siembra un plano PDF y
 * comprueba el 415 `PLANO_NO_AUTOMEDIBLE`.
 *
 * La aplicación no captura imágenes en el cliente: el cuerpo que viaja es solo
 * `{proyectoId, buscar?}` y la imagen la lee el servidor de `PLANOS_DIR`.
 */

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";

const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA" +
    "60e6kgAAAABJRU5ErkJggg==",
  "base64",
);
const PDF = Buffer.from("%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n");

test.describe.configure({ mode: "serial" });

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
}

async function token(page: Page): Promise<string> {
  const valor = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  expect(valor).toBeTruthy();
  return valor as string;
}

async function api(
  page: Page,
  metodo: "GET" | "POST" | "PUT",
  ruta: string,
  datos?: unknown,
) {
  const respuesta = await page.request.fetch(ruta, {
    method: metodo,
    headers: { Authorization: `Bearer ${await token(page)}` },
    data: datos,
  });
  expect(respuesta.ok(), `${metodo} ${ruta}: ${await respuesta.text()}`).toBe(
    true,
  );
  return respuesta.json();
}

async function sembrarProyecto(
  page: Page,
  nombre: string,
  contenido: Buffer,
  tipo: string,
  extension: string,
): Promise<{ id: string; archivo: string }> {
  const subida = await page.request.post("/api/planos", {
    headers: {
      Authorization: `Bearer ${await token(page)}`,
      "X-Tipo": tipo,
      "X-Nombre": `plano-${nombre}.${extension}`,
    },
    data: contenido,
  });
  expect(subida.ok(), await subida.text()).toBe(true);
  const { archivo } = await subida.json();
  const alta = await api(page, "POST", "/api/proyectos", {
    nombre,
    plano: { archivo },
  });
  return { id: alta.proyecto.id as string, archivo };
}

async function abrirProyecto(page: Page, nombre: string) {
  await page.goto("/oficina/mesa");
  const boton = page.getByRole("button", { name: nombre, exact: true });
  await expect(boton).toBeVisible();
  await boton.click();
  await expect(page.getByTestId("panel-automedir")).toBeVisible();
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

test("EX-18: automedir interceptado, aplica un elemento y descarta otro", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const sufijo = Date.now();
  const nombre = `Obra E2E automedir ${sufijo}`;
  const proyecto = await sembrarProyecto(
    page,
    nombre,
    PNG,
    "image/png",
    "png",
  );

  let cuerpoRecibido: Record<string, unknown> | null = null;
  await page.route("**/api/ia/automedir", async (ruta) => {
    if (ruta.request().method() !== "POST") {
      await ruta.continue();
      return;
    }
    cuerpoRecibido = ruta.request().postDataJSON() as Record<string, unknown>;
    await ruta.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        proveedor: "openai",
        modelo: "modelo-e2e",
        descartados: 1,
        aviso: null,
        elementos: [
          {
            tipo: "area",
            etiqueta: "Salón E2E",
            poligono: [
              [100, 100],
              [500, 100],
              [500, 400],
              [100, 400],
            ],
            confianza: 0.42,
          },
          {
            tipo: "recuento",
            etiqueta: "Puerta E2E",
            poligono: [[250, 250]],
            confianza: null,
          },
        ],
      }),
    });
  });

  await abrirProyecto(page, nombre);
  await expect(page.getByTestId("automedir-estado")).toContainText(
    "no configurada",
  );
  await page.getByLabel("Buscar en el plano").fill("salones y puertas");
  await page.getByTestId("btn-automedir").click();

  await expect(page.getByTestId("automedir-elementos")).toContainText(
    "Salón E2E",
  );
  await expect(page.getByTestId("automedir-elementos")).toContainText(
    "Puerta E2E",
  );
  await expect(page.getByTestId("automedir-descartados")).toContainText("1");

  expect(cuerpoRecibido).not.toBeNull();
  const enviado = cuerpoRecibido as Record<string, unknown>;
  expect(enviado.proyectoId).toBe(proyecto.id);
  expect(enviado.buscar).toBe("salones y puertas");
  expect(enviado).not.toHaveProperty("imagen");
  expect(enviado).not.toHaveProperty("contexto");
  expect(enviado).not.toHaveProperty("asiento");
  expect(enviado).not.toHaveProperty("asiento_id");

  // Aplicar el primero: PUT existente de la mesa y refresco de la tabla.
  await page.getByTestId("btn-automedir-aplicar-0").click();
  await expect(page.getByTestId("automedir-mensaje")).toContainText("Aplicada");
  await expect(page.getByTestId("tabla-mediciones")).toContainText("Salón E2E");

  // Descartar el segundo: no guarda nada.
  await page.getByTestId("btn-automedir-descartar-0").click();
  await expect(page.getByTestId("automedir-elementos")).not.toContainText(
    "Puerta E2E",
  );

  const guardado = await api(page, "GET", `/api/proyectos/${proyecto.id}`);
  const items = guardado.proyecto.items as Array<Record<string, unknown>>;
  const aplicados = items.filter((item) => item.origen === "ia");
  expect(aplicados).toHaveLength(1);
  expect(aplicados[0].etiqueta).toBe("Salón E2E");
  expect(aplicados[0].tipo).toBe("area");
  expect(aplicados[0].confianza).toBe(0.42);
  expect(items.some((item) => item.etiqueta === "Puerta E2E")).toBe(false);

  await page.unroute("**/api/ia/automedir");
  expect(errores).toEqual([]);
});

test("EX-18: sin visión el backend real responde 501 con aviso claro", async ({
  page,
}) => {
  await entrar(page);
  const sufijo = Date.now();
  const nombre = `Obra E2E sin visión ${sufijo}`;
  await sembrarProyecto(page, nombre, PNG, "image/png", "png");

  await abrirProyecto(page, nombre);
  await expect(page.getByTestId("automedir-estado")).toContainText(
    "no configurada",
  );
  await page.getByTestId("btn-automedir").click();

  await expect(page.getByTestId("automedir-mensaje")).toContainText(
    "VISION_NO_CONFIGURADA",
  );
  await expect(page.getByTestId("automedir-mensaje")).toContainText(
    "no está configurada",
  );
});

test("EX-18: un plano PDF responde 415 y se explica sin captura en cliente", async ({
  page,
}) => {
  await entrar(page);
  const sufijo = Date.now();
  const nombre = `Obra E2E PDF ${sufijo}`;
  await sembrarProyecto(page, nombre, PDF, "application/pdf", "pdf");

  await abrirProyecto(page, nombre);
  await expect(page.getByTestId("automedir-aviso-plano")).toContainText("PDF");
  await page.getByTestId("btn-automedir").click();

  await expect(page.getByTestId("automedir-mensaje")).toContainText(
    "PLANO_NO_AUTOMEDIBLE",
  );
  await expect(page.getByTestId("automedir-mensaje")).toContainText(
    "no lo convierte a imagen",
  );
  await expect(page.getByTestId("automedir-elementos")).toHaveCount(0);
});
