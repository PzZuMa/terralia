import { expect, test } from "@playwright/test";

import {
  EMAIL_DELINEANTE,
  entrar,
  entrarComo,
  entrarPlataforma,
  vigilarConsola,
} from "./soporte";

/**
 * EX-30 · Paleta de búsqueda.
 *
 * Ctrl/⌘+K abre una paleta tipo Spotlight con las secciones permitidas por el
 * rol. Sin texto lista todo el menú; al escribir filtra, los registros se
 * añaden a partir de dos caracteres y Enter abre la opción activa.
 */
test("EX-30: paleta de búsqueda y acceso directo a secciones", async ({
  page,
}) => {
  const errores = vigilarConsola(page);

  await entrar(page);

  await page.keyboard.press("Control+K");
  const buscador = page.getByLabel("Buscar en oficina");
  await expect(buscador).toBeVisible();
  await expect(buscador).toBeFocused();
  await expect(
    page.getByRole("dialog", { name: "Buscar y navegar" }),
  ).toBeVisible();

  // Sin texto, la paleta lista las secciones del menú. El rol gestor ve
  // tanto Economía como la gestión de Usuarios.
  await expect(
    page.getByRole("option").filter({ hasText: "Economía" }).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("option").filter({ hasText: "Usuarios" }),
  ).toBeVisible();

  // Escribir filtra; Enter abre la primera opción activa.
  await buscador.fill("horas");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/oficina\/horas$/);
  await expect(
    page.getByRole("heading", { name: "Horas", level: 1 }),
  ).toBeVisible();

  // Escape cierra sin navegar y el disparador vuelve a abrirla.
  const disparador = page.getByRole("button", { name: "Abrir buscador" });
  await disparador.click();
  await expect(buscador).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Buscar en oficina")).toHaveCount(0);
  await expect(
    page.getByRole("dialog", { name: "Buscar y navegar" }),
  ).toHaveCount(0);

  // En plataforma la paleta ofrece sus secciones y no consulta registros.
  await page.getByRole("button", { name: "Salir" }).click();
  await entrarPlataforma(page);
  await page.keyboard.press("Control+K");
  const buscadorPlataforma = page.getByLabel("Buscar en plataforma");
  await expect(buscadorPlataforma).toBeVisible();
  await buscadorPlataforma.fill("auditoria");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/plataforma\/auditoria$/);

  // El delineante no ve en la paleta las secciones reservadas a otros roles.
  await page.getByRole("button", { name: "Salir" }).click();
  await entrarComo(page, EMAIL_DELINEANTE);
  await page.keyboard.press("Control+K");
  await expect(page.getByLabel("Buscar en oficina")).toBeVisible();
  await expect(
    page.getByRole("option").filter({ hasText: "Clientes" }),
  ).toBeVisible();
  await expect(
    page.getByRole("option").filter({ hasText: "Economía" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("option").filter({ hasText: "Usuarios" }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");

  expect(errores).toEqual([]);
});
