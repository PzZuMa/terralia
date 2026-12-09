import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";
const FIXTURE = path.resolve(process.cwd(), "e2e", "fixtures", "plano.png");

// Viewport fijo: las coordenadas del canvas son deterministas.
test.use({ viewport: { width: 1280, height: 800 } });

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
}

test("EX-10: proyecto con plano, calibración y mediciones persistidas", async ({
  page,
}) => {
  const errores: string[] = [];
  page.on("console", (mensaje) => {
    if (mensaje.type() === "error") {
      errores.push(mensaje.text());
    }
  });
  page.on("pageerror", (error) => errores.push(error.message));

  await entrar(page);

  await page.getByRole("link", { name: "Mesa", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Mesa de obra", level: 1 }),
  ).toBeVisible();

  const marca = Date.now();
  const nombre = `Mesa E2E ${marca}`;

  // --- Alta con plano PNG real -----------------------------------------
  await page
    .getByRole("button", { name: "Nuevo proyecto", exact: true })
    .click();
  const alta = page.getByRole("dialog");
  await alta
    .getByLabel("Nombre del proyecto", { exact: true })
    .fill(nombre);
  await alta
    .getByLabel("Plano (PNG, JPG, WebP o PDF)", { exact: true })
    .setInputFiles(FIXTURE);
  await alta.getByRole("button", { name: "Crear proyecto" }).click();

  await expect(page.getByLabel("Nombre del proyecto abierto")).toHaveValue(
    nombre,
  );
  await expect(page.getByTestId("estado-plano")).toHaveText("Plano cargado");

  const canvas = page.getByTestId("mesa-canvas");
  const caja = await canvas.boundingBox();
  expect(caja).not.toBeNull();
  const { x, y, width, height } = caja!;
  const punto = (fx: number, fy: number) => ({
    x: x + width * fx,
    y: y + height * fy,
  });

  // --- Cota y cierre con Enter -----------------------------------------
  await page.getByRole("button", { name: "Longitud", exact: true }).click();
  const cotaA = punto(0.2, 0.3);
  const cotaB = punto(0.6, 0.3);
  await page.mouse.click(cotaA.x, cotaA.y);
  await page.mouse.click(cotaB.x, cotaB.y);
  await page.keyboard.press("Enter");

  const tabla = page.getByTestId("tabla-mediciones");
  await expect(tabla).toContainText("Medida");
  // El valor y la unidad los calcula el servidor tras el autosave; la columna
  // Precio puede seguir mostrando «—» porque el precio es opcional.
  const primeraFila = tabla.locator("tbody tr").first();
  await expect(primeraFila.locator("td").nth(2)).toHaveText(/[\d.,]+/);
  await expect(primeraFila.locator("td").nth(3)).toHaveText("px");

  // --- Calibración con dos puntos y 2 m --------------------------------
  await page.getByRole("button", { name: "Calibrar", exact: true }).click();
  const calA = punto(0.2, 0.45);
  const calB = punto(0.6, 0.45);
  await page.mouse.click(calA.x, calA.y);
  await page.mouse.click(calB.x, calB.y);

  await expect(
    page.getByRole("heading", { name: "Calibrar escala" }),
  ).toBeVisible();
  await page.getByLabel("Distancia real").fill("2");
  await page.getByLabel("Unidad").selectOption("m");
  await page.getByRole("button", { name: "Aplicar calibración" }).click();

  const badge = page.getByTestId("badge-escala");
  await expect(badge).toContainText("cm");
  await expect(badge).not.toContainText("sin calibrar");

  // --- Área y valor en m² ----------------------------------------------
  // Un área de ~4 × 2,5 m (escala calibrada) supera el umbral de la mesa
  // proactiva y muestra el banner con m²: la comprobación de la batería
  // #test del legacy que faltaba en este spec.
  await canvas.scrollIntoViewIfNeeded();
  const cajaArea = await canvas.boundingBox();
  expect(cajaArea).not.toBeNull();
  const puntoArea = (fx: number, fy: number) => ({
    x: cajaArea!.x + cajaArea!.width * fx,
    y: cajaArea!.y + cajaArea!.height * fy,
  });
  await page.getByRole("button", { name: "Área", exact: true }).click();
  for (const esquina of [
    puntoArea(0.1, 0.1),
    puntoArea(0.9, 0.1),
    puntoArea(0.9, 0.9),
    puntoArea(0.1, 0.9),
  ]) {
    await page.mouse.click(esquina.x, esquina.y);
  }
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("banner-sugerencia")).toContainText("m²");

  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("Proyecto guardado.")).toBeVisible();
  await expect(tabla).toContainText("m²");

  const filas = tabla.locator("tbody tr");
  expect(await filas.count()).toBeGreaterThanOrEqual(2);

  // --- Recarga: el servidor persistió escala y mediciones --------------
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Mesa de obra", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: nombre, exact: true }).click();
  await expect(page.getByTestId("estado-plano")).toHaveText("Plano cargado");
  await expect(page.getByTestId("badge-escala")).toContainText("cm");
  await expect(page.getByTestId("tabla-mediciones")).toContainText("Medida");
  await expect(page.getByTestId("tabla-mediciones")).toContainText("m²");

  expect(errores).toEqual([]);
});
