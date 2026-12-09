import { expect, test, type Page } from "@playwright/test";

import { desplegarGruposNav } from "./soporte";

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";
const CODIGO_DIAG = "E2E-DIAG-0001";

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
  await desplegarGruposNav(page);
}

test("EX-09: estudio, formulario público y vigilancia (sin trazas en oficina)", async ({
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
  const nombreEstudio = `Estudio E2E ${marca}`;
  const cif = `B${String(marca).slice(-8)}`;
  const nombreEmpresa = `Empresa E2E ${marca}`;

  // --- Estudio: guardar y releer ---------------------------------------
  await page.getByRole("link", { name: "Estudio", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Datos del estudio" }),
  ).toBeVisible();
  await page.getByLabel(/Nombre del estudio/).fill(nombreEstudio);
  await page.getByLabel("CIF", { exact: true }).fill(cif);
  await page.getByRole("button", { name: "Guardar datos del estudio" }).click();
  await expect(page.getByText("Datos del estudio guardados.")).toBeVisible();

  await page.reload();
  await expect(page.getByLabel(/Nombre del estudio/)).toHaveValue(
    nombreEstudio,
  );
  await expect(page.getByLabel("CIF", { exact: true })).toHaveValue(cif);

  // --- Panel: bloque no económico del estudio --------------------------
  await page.getByRole("link", { name: "Inicio" }).click();
  await expect(
    page.getByRole("heading", { name: "Datos del estudio", level: 2 }),
  ).toBeVisible();
  await expect(
    page.getByText(/Formulario 2:\s*pendiente de completar/),
  ).toBeVisible();

  // --- Formulario público de diagnóstico -------------------------------
  await page.goto("/diagnostico");
  await expect(
    page.getByRole("heading", { name: "Diagnóstico de empresa" }),
  ).toBeVisible();
  await page.getByLabel("Código de acceso").fill(CODIGO_DIAG);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(
    page.getByRole("heading", { name: "1 · Datos de la empresa" }),
  ).toBeVisible();
  await page.getByLabel(/Nombre \/ razón social/).fill(nombreEmpresa);
  await page
    .getByLabel(/Nº de personas en plantilla/)
    .fill("3");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(
    page.getByText(/[1-8] de 8 secciones completadas/),
  ).toBeVisible();

  // --- Vigilancia: la empresa y su progreso ----------------------------
  await page.goto("/oficina/vigilancia");
  await expect(page.getByRole("heading", { name: "Vigilancia" })).toBeVisible();
  const tarjeta = page
    .getByRole("article")
    .filter({ hasText: nombreEmpresa })
    .first();
  await expect(tarjeta).toBeVisible();
  await expect(tarjeta.getByText("ACTIVA ahora")).toBeVisible();
  await expect(tarjeta.getByText(/^[1-8]\/8$/)).toBeVisible();

  // --- DatosEstudio: solo lectura de lo entregado ----------------------
  await page.goto("/oficina/datos-estudio");
  await expect(
    page.getByRole("heading", { name: /Datos del estudio · formularios/ }),
  ).toBeVisible();
  await expect(page.getByText(nombreEmpresa).first()).toBeVisible();

  // --- Trazas: fuera de la oficina --------------------------------------
  // La auditoría se consulta desde /plataforma. Un usuario de estudio que
  // conserva el enlace antiguo vuelve al panel, sin ver el ledger global.
  await page.goto("/oficina/trazas");
  await expect(page).toHaveURL(/\/oficina$/);
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Trazas de auditoría" }),
  ).toHaveCount(0);

  expect(errores).toEqual([]);
});
