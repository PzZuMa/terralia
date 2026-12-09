import { expect, test, type Locator, type Page } from "@playwright/test";

import { interpretarDictado } from "../src/lib/dictado";

import { desplegarGruposNav } from "./soporte";

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
  await desplegarGruposNav(page);
}

async function confirmarBorrado(
  page: Page,
  texto: string,
  boton: Locator,
) {
  page.once("dialog", (dialogo) => {
    const mensaje = dialogo.message();
    void dialogo.accept();
    expect(mensaje).toContain(texto);
  });
  await boton.click();
}

test("EX-07: horas por expediente, totales y borrado con confirmación", async ({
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

  const marca = Date.now();
  const ref = `2026-E7-${marca}`;
  const titulo = `Obra E2E ${marca}`;
  const opcion = `${ref} · ${titulo}`;
  const nota60 = `Horas 60 E2E ${marca}`;
  const nota30 = `Horas 30 E2E ${marca}`;

  // --- Expediente base ----------------------------------------------------
  await page.getByRole("link", { name: "Expedientes" }).click();
  await page.getByRole("button", { name: "Nuevo expediente" }).click();
  await page.getByLabel("Referencia *", { exact: true }).fill(ref);
  await page.getByLabel("Título *", { exact: true }).fill(titulo);
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByRole("row", { name: new RegExp(ref) })).toBeVisible();

  // --- Horas: dos imputaciones y totales del servidor ---------------------
  await page.getByRole("link", { name: "Horas" }).click();
  await expect(page.getByRole("heading", { name: "Horas", level: 1 })).toBeVisible();

  await page.getByRole("button", { name: "Imputar horas" }).click();
  await page
    .getByRole("combobox", { name: "Expediente" })
    .selectOption({ label: opcion });
  await page.getByLabel("Fase", { exact: true }).fill("medición");
  await page.getByLabel("Minutos", { exact: true }).fill("60");
  await page.getByLabel("Nota", { exact: true }).fill(nota60);
  await page.getByRole("button", { name: "Imputar", exact: true }).click();

  await expect(page.getByRole("row", { name: new RegExp(nota60) })).toBeVisible();
  await expect(page.getByText("1 h", { exact: true })).toHaveCount(2);

  await page.getByRole("button", { name: "Imputar horas" }).click();
  await page
    .getByRole("combobox", { name: "Expediente" })
    .selectOption({ label: opcion });
  await page.getByLabel("Fase", { exact: true }).fill("visita");
  await page.getByLabel("Minutos", { exact: true }).fill("30");
  await page.getByLabel("Nota", { exact: true }).fill(nota30);
  await page.getByRole("button", { name: "Imputar", exact: true }).click();

  await expect(page.getByRole("row", { name: new RegExp(nota30) })).toBeVisible();
  await expect(page.getByText("1.5 h", { exact: true })).toHaveCount(2);

  // --- Borrado con confirmación humana ------------------------------------
  const fila30 = page.getByRole("row", { name: new RegExp(nota30) });
  await confirmarBorrado(
    page,
    "¿Borrar esta imputación?",
    fila30.getByRole("button", { name: /^Borrar imputación/ }),
  );
  await expect(fila30).toHaveCount(0);
  await expect(page.getByText("1 h", { exact: true })).toHaveCount(2);

  const fila60 = page.getByRole("row", { name: new RegExp(nota60) });
  await confirmarBorrado(
    page,
    "¿Borrar esta imputación?",
    fila60.getByRole("button", { name: /^Borrar imputación/ }),
  );
  await expect(fila60).toHaveCount(0);
  await expect(page.getByText("0 h", { exact: true })).toHaveCount(2);

  expect(errores).toEqual([]);
});

test("EX-07: diario con foto real, miniatura, descarga y borrado", async ({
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

  const marca = Date.now();
  const ref = `2026-E7D-${marca}`;
  const titulo = `Diario E2E ${marca}`;
  const opcion = `${ref} · ${titulo}`;
  const texto = `Cubierta al 80% E2E ${marca}`;

  // --- Expediente base ----------------------------------------------------
  await page.getByRole("link", { name: "Expedientes" }).click();
  await page.getByRole("button", { name: "Nuevo expediente" }).click();
  await page.getByLabel("Referencia *", { exact: true }).fill(ref);
  await page.getByLabel("Título *", { exact: true }).fill(titulo);
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByRole("row", { name: new RegExp(ref) })).toBeVisible();

  // --- Entrada de diario con foto ----------------------------------------
  await page.getByRole("link", { name: "Diario" }).click();
  await expect(
    page.getByRole("heading", { name: "Diario de obra", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Nueva entrada" }).click();
  await page
    .getByRole("combobox", { name: "Expediente" })
    .selectOption({ label: opcion });
  await page.getByRole("combobox", { name: "Tipo" }).selectOption("incidencia");
  await page.getByLabel("Qué ha pasado").fill(texto);
  await page.locator('input[type="file"]').setInputFiles("e2e/fixtures/foto.png");
  await page.getByRole("button", { name: "Añadir" }).click();

  const grupo = page.getByRole("region", {
    name: `Diario de ${opcion}`,
  });
  await expect(grupo).toBeVisible();
  await expect(grupo.getByText(texto)).toBeVisible();
  await expect(grupo).toContainText("1 entradas");
  await expect(grupo.getByRole("img", { name: "foto.png" })).toBeVisible();

  const [descarga] = await Promise.all([
    page.waitForEvent("download"),
    grupo.getByRole("button", { name: "Descargar foto.png" }).click(),
  ]);
  expect(descarga.suggestedFilename()).toBe("foto.png");

  // --- Borrado con confirmación humana ------------------------------------
  await confirmarBorrado(
    page,
    "¿Borrar esta entrada del diario?",
    grupo.getByRole("button", {
      name: `Borrar entrada: ${texto.slice(0, 40)}`,
    }),
  );
  await expect(page.getByText(texto)).toHaveCount(0);

  expect(errores).toEqual([]);
});

test("EX-07: intérprete de comandos del dictado", () => {
  const casos: Array<
    [string, { tipo: "visita" | "incidencia" | "nota" | null; guardar: boolean }]
  > = [
    ["visita, cubierta al 80%", { tipo: "visita", guardar: false }],
    ["hay una incidencia en el forjado", { tipo: "incidencia", guardar: false }],
    ["problema con el fontanero", { tipo: "incidencia", guardar: false }],
    ["fallo en la cubierta", { tipo: "incidencia", guardar: false }],
    ["nota: revisar la escalera", { tipo: "nota", guardar: false }],
    ["recordatorio para el lunes", { tipo: "nota", guardar: false }],
    ["visita y guardar", { tipo: "visita", guardar: true }],
    ["incidencia y guardar", { tipo: "incidencia", guardar: true }],
    ["VISITA, Y GUARDAR", { tipo: "visita", guardar: true }],
    ["visita con una incidencia", { tipo: "visita", guardar: false }],
    ["sin comandos", { tipo: null, guardar: false }],
  ];

  for (const [texto, esperado] of casos) {
    expect(interpretarDictado(texto), texto).toEqual(esperado);
  }
});
