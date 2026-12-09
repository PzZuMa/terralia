import { expect, test, type Page } from "@playwright/test";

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

function isoHace(dias: number): string {
  const fecha = new Date();
  fecha.setUTCDate(fecha.getUTCDate() - dias);
  return fecha.toISOString().slice(0, 10);
}

test("EX-08: panel con tarjetas, certificaciones por mes, tareas e indicadores", async ({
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
  const ref = `2026-E8-${marca}`;
  const titulo = `Obra panel E2E ${marca}`;
  const opcion = `${ref} · ${titulo}`;
  const tituloEncargo = `Lead panel E2E ${marca}`;
  const numeroCertificacion = `CERT-E8-${marca}`;
  const tramiteLicencia = `Licencia panel E2E ${marca}`;
  const tituloTarea = `Tarea vencida panel E2E ${marca}`;
  const hoy = new Date().toISOString().slice(0, 10);
  const mesActual = hoy.slice(0, 7);

  // --- Expediente en obra -------------------------------------------------
  await page.getByRole("link", { name: "Expedientes" }).click();
  await page.getByRole("button", { name: "Nuevo expediente" }).click();
  await page.getByLabel(/^Referencia/).fill(ref);
  await page.getByLabel(/^Título/).fill(titulo);
  await page
    .getByRole("combobox", { name: "Estado", exact: true })
    .selectOption("en obra");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByRole("row", { name: new RegExp(ref) })).toBeVisible();

  // --- Encargo lead con importe y probabilidad ----------------------------
  await page.getByRole("link", { name: "Encargos" }).click();
  await page.getByRole("button", { name: "Nuevo encargo" }).click();
  await page.getByLabel(/^Encargo \/ concurso/).fill(tituloEncargo);
  await page.getByLabel("Honorarios propuestos (€)").fill("1000");
  await page.getByLabel("Probabilidad (%)").fill("50");
  await page
    .getByRole("combobox", { name: "Estado", exact: true })
    .selectOption("lead");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(
    page.getByRole("row", { name: new RegExp(tituloEncargo) }),
  ).toBeVisible();

  // --- Certificación emitida del mes actual -------------------------------
  await page.getByRole("link", { name: "Certificaciones" }).click();
  await page.getByRole("button", { name: "Nueva certificación" }).click();
  await page.getByLabel(/^Nº certificación/).fill(numeroCertificacion);
  await page.getByLabel(/^Fecha/).fill(hoy);
  await page
    .getByRole("combobox", { name: /^Expediente/ })
    .selectOption(opcion);
  await page.getByLabel("Importe (€)", { exact: true }).fill("1234.56");
  await page
    .getByRole("combobox", { name: "Estado", exact: true })
    .selectOption("emitida");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(
    page.getByRole("row", { name: new RegExp(numeroCertificacion) }),
  ).toBeVisible();

  // --- Licencia presentada hace más de 60 días ----------------------------
  await page.getByRole("link", { name: "Licencias" }).click();
  await page.getByRole("button", { name: "Nueva licencia" }).click();
  await page
    .getByRole("combobox", { name: /^Expediente/ })
    .selectOption(opcion);
  await page.getByLabel(/^Trámite/).fill(tramiteLicencia);
  await page.getByLabel(/^Fecha de solicitud/).fill(isoHace(61));
  await page
    .getByRole("combobox", { name: "Estado", exact: true })
    .selectOption("presentada");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(
    page.getByRole("row", { name: new RegExp(tramiteLicencia) }),
  ).toBeVisible();

  // --- Tarea vencida ------------------------------------------------------
  await page.getByRole("link", { name: "Tareas" }).click();
  await page.getByRole("button", { name: "Nueva tarea" }).click();
  await page.getByLabel("Tarea *", { exact: true }).fill(tituloTarea);
  await page.getByLabel("Vence", { exact: true }).fill(isoHace(1));
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(
    page.getByRole("article", { name: tituloTarea, exact: true }),
  ).toBeVisible();

  // --- Panel --------------------------------------------------------------
  await page.getByRole("link", { name: "Inicio" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Panel de la oficina", level: 2 }),
  ).toBeVisible();

  const tarjetas = page.getByRole("region", { name: "Panel de la oficina" });
  await expect(tarjetas.getByText("Expedientes", { exact: true })).toBeVisible();
  await expect(
    tarjetas.getByText("Encargos en juego", { exact: true }),
  ).toBeVisible();
  await expect(tarjetas.getByText("Ponderado", { exact: true })).toBeVisible();
  await expect(
    tarjetas.getByText("Tareas abiertas", { exact: true }),
  ).toBeVisible();

  // Bloque del mes actual del gráfico de certificaciones (barras CSS).
  await expect(
    page.getByRole("heading", { name: "Certificaciones por mes" }),
  ).toBeVisible();
  await expect(page.locator(`[title^="${mesActual} ·"]`)).toBeVisible();

  // La tarea vencida aparece marcada.
  const tareaPanel = page
    .getByRole("listitem")
    .filter({ hasText: tituloTarea })
    .first();
  await expect(tareaPanel).toBeVisible();
  await expect(tareaPanel).toContainText("vencida");

  // Indicadores deterministas del asiento.
  await expect(
    page.getByRole("heading", { name: "Indicadores del asiento" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Parte del día" }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Riesgos" })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Plan semanal" }),
  ).toBeVisible();
  await expect(page.getByText("Carga abierta", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Cobros pendientes" }),
  ).toBeVisible();

  expect(errores).toEqual([]);
});
