import { expect, type APIResponse, type Locator, type Page } from "@playwright/test";

/** Credenciales del asiento sintético que siembra `backend/scripts/seed_e2e.py`. */
export const EMAIL_E2E = "e2e@terralia.es";
export const EMAIL_DELINEANTE = "e2e-delineante@terralia.es";
export const EMAIL_PLATAFORMA = "plataforma@terralia.es";
export const PASSWORD_E2E = "e2e-password-123";

/**
 * Deja todos los grupos del menú lateral desplegados. Los specs navegan por
 * enlaces directos y el menú solo abre por defecto el grupo de la ruta activa.
 */
export async function desplegarGruposNav(page: Page): Promise<void> {
  await page
    .getByRole("navigation", { name: "Navegación principal" })
    .first()
    .waitFor();
  await page
    .locator("details.grupo-menu:not([open]) > summary")
    .evaluateAll((resumenes) => {
      for (const resumen of resumenes) {
        (resumen as HTMLElement).click();
      }
    });
  await expect(page.locator("details.grupo-menu:not([open])")).toHaveCount(0);
}

export async function entrarComo(page: Page, email: string): Promise<void> {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD_E2E);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
  await desplegarGruposNav(page);
}

export async function entrar(page: Page): Promise<void> {
  await entrarComo(page, EMAIL_E2E);
}

/** Entra con el admin de plataforma (sin asiento) y espera su backoffice. */
export async function entrarPlataforma(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL_PLATAFORMA);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD_E2E);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page).toHaveURL(/\/plataforma$/);
  await expect(
    page.getByRole("heading", { name: "Plataforma", level: 1 }),
  ).toBeVisible();
  await desplegarGruposNav(page);
}

/**
 * Listener único de la puerta: `console.error` y errores de página, sin
 * filtros. El spec decide en qué momento comprueba el acumulado.
 */
export function vigilarConsola(page: Page): string[] {
  const errores: string[] = [];
  page.on("console", (mensaje) => {
    if (mensaje.type() === "error") {
      errores.push(mensaje.text());
    }
  });
  page.on("pageerror", (error) => errores.push(error.message));
  return errores;
}

export async function tokenAcceso(page: Page): Promise<string> {
  const valor = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  expect(valor).toBeTruthy();
  return valor as string;
}

/** Llamada a la API real con el token de la sesión del navegador. */
export async function api(
  page: Page,
  metodo: "GET" | "POST" | "PUT" | "DELETE",
  ruta: string,
  datos?: unknown,
  cabeceras: Record<string, string> = {},
): Promise<APIResponse> {
  return page.request.fetch(ruta, {
    method: metodo,
    headers: {
      Authorization: `Bearer ${await tokenAcceso(page)}`,
      ...cabeceras,
    },
    data: datos,
  });
}

export async function confirmarBorrado(
  page: Page,
  texto: string,
  boton: Locator,
): Promise<void> {
  page.once("dialog", (dialogo) => {
    const mensaje = dialogo.message();
    void dialogo.accept();
    expect(mensaje).toContain(texto);
  });
  await boton.click();
}
