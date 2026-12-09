import { expect, test, type Locator, type Page } from "@playwright/test";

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
    expect(mensaje).toContain("No se puede deshacer");
  });
  await boton.click();
}

test("oficina: login, alta, listado y borrado con confirmación humana", async ({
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
  const nombreCliente = `E2E Cliente ${marca}`;
  const refExpediente = `E2E-${marca}`;
  const tituloEncargo = `E2E Encargo ${marca}`;

  // --- Clientes: alta y listado -------------------------------------------
  await page.getByRole("link", { name: "Clientes" }).click();
  await expect(
    page.getByRole("heading", { name: "Clientes", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Nuevo cliente" }).click();
  await page.getByLabel(/^Nombre \/ razón social/).fill(nombreCliente);
  await page.getByLabel("NIF / CIF", { exact: true }).fill("B-E2E-001");
  await page.getByLabel("Persona de contacto", { exact: true }).fill("Contacto E2E");
  await page.getByLabel("Email", { exact: true }).fill("e2e-cliente@terralia.es");
  await page.getByRole("button", { name: "Guardar" }).click();

  const filaCliente = page.getByRole("row", { name: new RegExp(nombreCliente) });
  await expect(filaCliente).toBeVisible();

  // --- Expedientes: alta con el cliente recién creado ---------------------
  await page.getByRole("link", { name: "Expedientes" }).click();
  await expect(
    page.getByRole("heading", { name: "Expedientes", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Nuevo expediente" }).click();
  await page.getByLabel(/^Referencia/).fill(refExpediente);
  await page.getByLabel(/^Título/).fill("Reforma E2E");
  await page
    .getByRole("combobox", { name: "Cliente", exact: true })
    .selectOption({ label: nombreCliente });
  await page
    .getByRole("combobox", { name: "Estado", exact: true })
    .selectOption("en obra");
  await page.getByLabel(/^Honorarios pactados/).fill("1234.56");
  await page.getByRole("button", { name: "Guardar" }).click();

  const filaExpediente = page.getByRole("row", {
    name: new RegExp(refExpediente),
  });
  await expect(filaExpediente).toBeVisible();
  await expect(filaExpediente).toContainText(nombreCliente);

  // --- Encargos: alta y listado -------------------------------------------
  await page.getByRole("link", { name: "Encargos" }).click();
  await expect(
    page.getByRole("heading", { name: "Encargos", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Nuevo encargo" }).click();
  await page.getByLabel(/^Encargo \/ concurso/).fill(tituloEncargo);
  await page
    .getByLabel(/^Cliente \/ convocante/)
    .fill("Ayuntamiento E2E");
  await page.getByLabel(/^Probabilidad/).fill("75");
  await page
    .getByRole("combobox", { name: "Estado", exact: true })
    .selectOption("lead");
  await page.getByRole("button", { name: "Guardar" }).click();

  const filaEncargo = page.getByRole("row", {
    name: new RegExp(tituloEncargo),
  });
  await expect(filaEncargo).toBeVisible();

  // --- Borrado con confirmación humana (cabecera X-Confirmar: SI) ---------
  await confirmarBorrado(
    page,
    tituloEncargo,
    filaEncargo.getByRole("button", { name: `Borrar ${tituloEncargo}` }),
  );
  await expect(filaEncargo).toHaveCount(0);

  await page.getByRole("link", { name: "Expedientes" }).click();
  const filaExpedienteBorrar = page.getByRole("row", {
    name: new RegExp(refExpediente),
  });
  await confirmarBorrado(
    page,
    refExpediente,
    filaExpedienteBorrar.getByRole("button", {
      name: new RegExp(`^Borrar ${refExpediente}`),
    }),
  );
  await expect(filaExpedienteBorrar).toHaveCount(0);

  await page.getByRole("link", { name: "Clientes" }).click();
  const filaClienteBorrar = page.getByRole("row", {
    name: new RegExp(nombreCliente),
  });
  await confirmarBorrado(
    page,
    nombreCliente,
    filaClienteBorrar.getByRole("button", {
      name: `Borrar ${nombreCliente}`,
    }),
  );
  await expect(filaClienteBorrar).toHaveCount(0);

  expect(errores).toEqual([]);
});
