import { expect, test } from "@playwright/test";

import { api, entrar, entrarPlataforma, vigilarConsola } from "./soporte";

/**
 * EX-29 · Perfil y auditoría de plataforma.
 *
 * Comprueba que la oficina ya no expone trazas, que el perfil guarda las
 * preferencias del navegador y que el backoffice puede abrir la auditoría con
 * sus filtros.
 */
test("EX-29: perfil de oficina y auditoría en plataforma", async ({ page }) => {
  const errores = vigilarConsola(page);

  await entrar(page);
  await expect(page.locator('a[href="/oficina/trazas"]')).toHaveCount(0);

  // El buscador (paleta Ctrl+K) encuentra un registro recién creado y lleva
  // a su fila.
  const nombreCliente = `Cliente buscador ${Date.now()}`;
  const creado = await api(page, "POST", "/api/oficina/clientes", {
    item: { nombre: nombreCliente },
  });
  expect(creado.ok()).toBeTruthy();

  await page.keyboard.press("Control+K");
  const buscador = page.getByLabel("Buscar en oficina");
  await expect(buscador).toBeVisible();
  await expect(buscador).toBeFocused();
  await buscador.fill("Cliente buscador");
  const resultado = page
    .getByRole("option")
    .filter({ hasText: nombreCliente })
    .first();
  await expect(resultado).toBeVisible();
  await resultado.click();
  await expect(page).toHaveURL(/\/oficina\/clientes\?destacar=/);
  await expect(
    page.getByText("Mostrando el resultado del buscador", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("row").filter({ hasText: nombreCliente }).first(),
  ).toBeVisible();

  await page.goto("/oficina/perfil");
  await expect(
    page.getByRole("heading", { name: "Perfil", level: 1 }),
  ).toBeVisible();
  await expect(page.getByLabel("Nombre visible")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Datos personales" }),
  ).toBeVisible();
  await expect(page.getByLabel("Email")).toBeVisible();

  // Las preferencias son locales y se aplican de inmediato.
  await page.getByLabel("Densidad de las tablas").selectOption("compacta");
  await page.getByRole("button", { name: "Guardar preferencias" }).click();
  await expect(
    page.getByText("Preferencias guardadas en este navegador."),
  ).toBeVisible();
  await expect
    .poll(() =>
      page.evaluate(() => document.documentElement.dataset.densidad),
    )
    .toBe("compacta");

  // La validación de la contraseña es del cliente antes de llamar al servidor.
  await page.getByLabel("Contraseña actual").fill("actual");
  await page.getByLabel("Contraseña nueva", { exact: true }).fill("corta");
  await page.getByLabel("Repetir contraseña nueva").fill("distinta");
  await page.getByRole("button", { name: "Cambiar contraseña" }).click();
  await expect(
    page.getByText("La contraseña nueva debe tener al menos 12 caracteres."),
  ).toBeVisible();

  // El backoffice ve el ledger global con filtros.
  await page.getByRole("button", { name: "Salir" }).click();
  await entrarPlataforma(page);
  await page.goto("/plataforma/auditoria");
  await expect(
    page.getByRole("heading", { name: "Trazas de auditoría", level: 1 }),
  ).toBeVisible();
  await expect(page.getByLabel("Estudio")).toBeVisible();
  await expect(page.getByLabel("Método")).toBeVisible();
  await expect(page.getByLabel("Módulo")).toBeVisible();
  await expect(page.getByTestId("auditoria-total")).toContainText("evento");

  expect(errores).toEqual([]);
});
