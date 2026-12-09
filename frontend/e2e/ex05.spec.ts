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

async function confirmarBorrado(page: Page, texto: string, boton: Locator) {
  page.once("dialog", (dialogo) => {
    const mensaje = dialogo.message();
    void dialogo.accept();
    expect(mensaje).toContain(texto);
    expect(mensaje).toContain("No se puede deshacer");
  });
  await boton.click();
}

test("EX-05: órdenes, certificaciones, actas, licencias y acta de evaluación", async ({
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
  const refExpediente = `E2E-EX05-${marca}`;
  const descripcionOrden = `Replanteo E2E ${marca}`;
  const numeroCertificacion = `CERT-${marca}`;
  const resumenActa = `Acta E2E ${marca}`;
  const tramiteLicencia = `Licencia E2E ${marca}`;
  const pregunta = `Pregunta E2E ${marca}`;

  // --- Expediente base (las cuatro colecciones lo referencian) -------------
  await page.getByRole("link", { name: "Expedientes" }).click();
  await expect(
    page.getByRole("heading", { name: "Expedientes", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nuevo expediente" }).click();
  await page.getByLabel(/^Referencia/).fill(refExpediente);
  await page.getByLabel(/^Título/).fill("Base EX-05");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(
    page.getByRole("row", { name: new RegExp(refExpediente) }),
  ).toBeVisible();

  const opcionExpediente = { label: `${refExpediente} · Base EX-05` };

  // --- Órdenes DF ---------------------------------------------------------
  await page.getByRole("link", { name: "Órdenes" }).click();
  await expect(
    page.getByRole("heading", { name: "Órdenes DF", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nueva orden" }).click();
  await page.getByLabel(/^Fecha/).fill("2026-03-01");
  await page
    .getByRole("combobox", { name: /^Expediente/ })
    .selectOption(opcionExpediente);
  await page
    .getByRole("combobox", { name: "Tipo de orden", exact: true })
    .selectOption("replanteo");
  await page.getByLabel(/^Descripción/).fill(descripcionOrden);
  await page.getByRole("button", { name: "Guardar" }).click();
  const filaOrden = page.getByRole("row", {
    name: new RegExp(descripcionOrden),
  });
  await expect(filaOrden).toBeVisible();

  // --- Certificaciones ----------------------------------------------------
  await page.getByRole("link", { name: "Certificaciones" }).click();
  await expect(
    page.getByRole("heading", { name: "Certificaciones", level: 1 }),
  ).toBeVisible();
  await expect(page.getByText("DSO", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Nueva certificación" }).click();
  await page.getByLabel(/^Nº certificación/).fill(numeroCertificacion);
  await page.getByLabel(/^Fecha/).fill("2026-03-01");
  await page
    .getByRole("combobox", { name: /^Expediente/ })
    .selectOption(opcionExpediente);
  await page.getByLabel("Importe (€)", { exact: true }).fill("1234.56");
  await page
    .getByRole("combobox", { name: "Estado", exact: true })
    .selectOption("emitida");
  await page.getByRole("button", { name: "Guardar" }).click();
  const filaCertificacion = page.getByRole("row", {
    name: new RegExp(numeroCertificacion),
  });
  await expect(filaCertificacion).toBeVisible();

  // --- Actas --------------------------------------------------------------
  await page.getByRole("link", { name: "Actas" }).click();
  await expect(
    page.getByRole("heading", { name: "Actas", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nueva acta" }).click();
  await page.getByLabel(/^Fecha/).fill("2026-05-01");
  await page
    .getByRole("combobox", { name: /^Expediente/ })
    .selectOption(opcionExpediente);
  await page
    .getByRole("combobox", { name: "Tipo", exact: true })
    .selectOption("seguimiento");
  await page.getByLabel("Participantes", { exact: true }).fill("Dirección, contratista");
  await page.getByLabel(/^Resumen/).fill(resumenActa);
  await page.getByRole("button", { name: "Guardar" }).click();
  const filaActa = page.getByRole("row", { name: new RegExp(resumenActa) });
  await expect(filaActa).toBeVisible();

  // --- Licencias (con hecho de >60 días calculado en servidor) ------------
  await page.getByRole("link", { name: "Licencias" }).click();
  await expect(
    page.getByRole("heading", { name: "Licencias", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nueva licencia" }).click();
  await page
    .getByRole("combobox", { name: /^Expediente/ })
    .selectOption(opcionExpediente);
  await page.getByLabel(/^Trámite/).fill(tramiteLicencia);
  await page.getByLabel("Organismo", { exact: true }).fill("Ayuntamiento E2E");
  await page.getByLabel(/^Fecha de solicitud/).fill("2026-07-01");
  await page
    .getByRole("combobox", { name: "Estado", exact: true })
    .selectOption("presentada");
  await page.getByRole("button", { name: "Guardar" }).click();
  const filaLicencia = page.getByRole("row", {
    name: new RegExp(tramiteLicencia),
  });
  await expect(filaLicencia).toBeVisible();
  await expect(filaLicencia).toContainText("Atascada");

  // --- Acta de evaluación: consulta y pronunciamiento ---------------------
  await page.getByRole("link", { name: "Acta eval." }).click();
  await expect(
    page.getByRole("heading", { name: "Acta de evaluación", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nueva consulta" }).click();
  await page.getByLabel(/^Pregunta/).fill(pregunta);
  await page.getByLabel("Respuesta", { exact: true }).fill("Respuesta E2E");
  await page.getByLabel("Valoración (1-5)", { exact: true }).fill("5");
  await page.getByRole("button", { name: "Añadir consulta" }).click();
  await expect(page.getByText(pregunta)).toBeVisible();
  await expect(page.getByText("Valoración: 5/5")).toBeVisible();

  await page.getByRole("button", { name: "GO", exact: true }).click();
  await expect(
    page.getByRole("status", { name: "Pronunciamiento actual" }),
  ).toContainText("GO");

  // --- Borrado con confirmación humana de las cuatro colecciones ---------
  await page.getByRole("link", { name: "Certificaciones" }).click();
  const filaCertificacionBorrar = page.getByRole("row", {
    name: new RegExp(numeroCertificacion),
  });
  await confirmarBorrado(
    page,
    numeroCertificacion,
    filaCertificacionBorrar.getByRole("button", {
      name: new RegExp(`^Borrar ${numeroCertificacion}`),
    }),
  );
  await expect(filaCertificacionBorrar).toHaveCount(0);

  await page.getByRole("link", { name: "Actas" }).click();
  const filaActaBorrar = page.getByRole("row", {
    name: new RegExp(resumenActa),
  });
  await confirmarBorrado(
    page,
    resumenActa,
    filaActaBorrar.getByRole("button", {
      name: new RegExp(`^Borrar 2026-05-01`),
    }),
  );
  await expect(filaActaBorrar).toHaveCount(0);

  await page.getByRole("link", { name: "Licencias" }).click();
  const filaLicenciaBorrar = page.getByRole("row", {
    name: new RegExp(tramiteLicencia),
  });
  await confirmarBorrado(
    page,
    tramiteLicencia,
    filaLicenciaBorrar.getByRole("button", {
      name: `Borrar ${tramiteLicencia}`,
    }),
  );
  await expect(filaLicenciaBorrar).toHaveCount(0);

  await page.getByRole("link", { name: "Órdenes" }).click();
  const filaOrdenBorrar = page.getByRole("row", {
    name: new RegExp(descripcionOrden),
  });
  await confirmarBorrado(
    page,
    descripcionOrden,
    filaOrdenBorrar.getByRole("button", {
      name: new RegExp(`^Borrar 2026-03-01`),
    }),
  );
  await expect(filaOrdenBorrar).toHaveCount(0);

  // El expediente base no se queda huérfano.
  await page.getByRole("link", { name: "Expedientes" }).click();
  const filaExpediente = page.getByRole("row", {
    name: new RegExp(refExpediente),
  });
  await confirmarBorrado(
    page,
    refExpediente,
    filaExpediente.getByRole("button", {
      name: new RegExp(`^Borrar ${refExpediente}`),
    }),
  );
  await expect(filaExpediente).toHaveCount(0);

  expect(errores).toEqual([]);
});
