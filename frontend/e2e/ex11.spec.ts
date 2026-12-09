import { expect, test, type Locator, type Page } from "@playwright/test";
import path from "node:path";

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";
const VIVIENDA = path.resolve(process.cwd(), "e2e", "fixtures", "vivienda.dxf");
const SIN_UNIDADES = path.resolve(
  process.cwd(),
  "e2e",
  "fixtures",
  "sin_unidades.dxf",
);

test.use({ viewport: { width: 1400, height: 1000 } });

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
}

async function abrirMesa(page: Page) {
  await page.getByRole("link", { name: "Mesa", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Mesa de obra", level: 1 }),
  ).toBeVisible();
}

async function crearProyecto(page: Page, nombre: string, fichero: string) {
  await page
    .getByRole("button", { name: "Nuevo proyecto", exact: true })
    .click();
  const alta = page.getByRole("dialog");
  await alta.getByLabel("Nombre del proyecto", { exact: true }).fill(nombre);
  await alta
    .getByLabel("Plano (PNG, JPG, WebP o PDF)", { exact: true })
    .setInputFiles(fichero);
  await alta.getByRole("button", { name: "Crear proyecto" }).click();
  await expect(page.getByLabel("Nombre del proyecto abierto")).toHaveValue(
    nombre,
  );
}

function filaCapa(page: Page, nombre: string): Locator {
  return page
    .getByTestId("panel-cad")
    .locator("tbody tr", { hasText: nombre })
    .first();
}

async function guardar(page: Page) {
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("Proyecto guardado.")).toBeVisible();
}

test("EX-11: DXF en mm, capas, importación y persistencia; sin unidades y 501", async ({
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
  await abrirMesa(page);

  const marca = Date.now();
  const nombre = `CAD E2E ${marca}`;
  await crearProyecto(page, nombre, VIVIENDA);

  // --- Unidades mm y escala automática --------------------------------
  await expect(page.getByTestId("estado-plano")).toHaveText("DXF cargado (mm)");
  const badge = page.getByTestId("badge-escala");
  await expect(badge).not.toContainText("sin calibrar");
  await expect(badge).toContainText("cm");
  await expect(page.getByTestId("cad-resumen")).toContainText("ezdxf");
  await expect(page.getByTestId("cad-unidades")).toHaveValue("mm");
  await guardar(page);

  // --- Capas visibles/ocultas -----------------------------------------
  const visMuros = filaCapa(page, "MUROS").locator(
    'input[data-testid^="cad-vis-"]',
  );
  await expect(visMuros).toBeChecked();
  await visMuros.uncheck();
  await expect(visMuros).not.toBeChecked();
  await visMuros.check();
  await expect(visMuros).toBeChecked();

  // --- Importar recintos, longitud de MUROS y bloques ------------------
  await filaCapa(page, "RECINTOS")
    .locator('input[data-testid^="cad-rec-"]')
    .check();
  await filaCapa(page, "MUROS")
    .locator('input[data-testid^="cad-lin-"]')
    .check();
  await filaCapa(page, "PUERTAS")
    .locator('input[data-testid^="cad-blk-"]')
    .check();
  await page.getByTestId("cad-importar").click();
  await expect(page.getByText(/partidas importadas/)).toBeVisible();
  await guardar(page);

  const tabla = page.getByTestId("tabla-mediciones");
  const salon = tabla.locator("tbody tr", { hasText: "Salón" });
  const cocina = tabla.locator("tbody tr", { hasText: "Cocina" });
  const muros = tabla.locator("tbody tr", { hasText: "Longitud capa MUROS" });
  const puertas = tabla.locator("tbody tr", { hasText: "PUERTA_82" });
  await expect(salon).toContainText("12");
  await expect(cocina).toContainText("7,5");
  await expect(muros).toContainText("23,14");
  await expect(puertas).toContainText("3");

  // --- Recarga: escala y mediciones persistidas en servidor -----------
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Mesa de obra", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: nombre, exact: true }).click();
  await expect(page.getByTestId("estado-plano")).toHaveText("DXF cargado (mm)");
  await expect(page.getByTestId("badge-escala")).not.toContainText(
    "sin calibrar",
  );
  await expect(page.getByTestId("tabla-mediciones")).toContainText("Salón");
  await expect(page.getByTestId("tabla-mediciones")).toContainText("Cocina");
  await expect(page.getByTestId("tabla-mediciones")).toContainText("PUERTA_82");

  // --- DXF sin unidades: aviso, corrección a m y Local 20 m² ----------
  const nombreSin = `CAD sin unidades ${marca}`;
  await crearProyecto(page, nombreSin, SIN_UNIDADES);
  await expect(page.getByTestId("estado-plano")).toHaveText(
    "DXF cargado (sin unidades)",
  );
  await expect(page.getByTestId("cad-avisos")).toContainText(
    "no declara unidades",
  );
  await page.getByTestId("cad-unidades").selectOption("m");
  await page.getByTestId("cad-aplicar-unidades").click();
  await expect(page.getByTestId("estado-plano")).toHaveText("DXF cargado (m)");
  await expect(page.getByTestId("cad-avisos")).toHaveCount(0);

  await page.getByTestId("cad-rec-0").check();
  await page.getByTestId("cad-importar").click();
  await guardar(page);
  const tablaSin = page.getByTestId("tabla-mediciones");
  const local = tablaSin.locator("tbody tr", { hasText: "Local" });
  await expect(local).toContainText("20");

  // --- FreeCAD no disponible: estado y 501, sin simular generación ----
  await expect(page.getByTestId("freecad-estado")).toContainText(
    "no instalado",
  );
  // El 501 se comprueba por API para no ensuciar la consola del navegador con
  // el error de red esperado (la UI solo anuncia que no está instalado).
  const token = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  const respuestaFreecad = await page.request.post(
    "http://127.0.0.1:8010/api/freecad/modelo",
    {
      headers: { Authorization: `Bearer ${token}` },
      data: {
        nombre: "E2E sin FreeCAD",
        escala: 0.01,
        items: [
          {
            tipo: "recuento",
            etiqueta: "P",
            puntos: [{ x: 10, y: 10 }],
          },
        ],
      },
    },
  );
  expect(respuestaFreecad.status()).toBe(501);
  expect((await respuestaFreecad.json()).error).toBe("FREECAD_NO_DISPONIBLE");
  await expect(page.getByTestId("freecad-informe")).toHaveCount(0);

  expect(errores).toEqual([]);
});
