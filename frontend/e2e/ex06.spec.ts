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

test("EX-06: tareas, lecciones (+ tarea), peritaciones y apuntes", async ({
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
  const tituloTarea = `Tarea E2E ${marca}`;
  const tituloLeccion = `Lección E2E ${marca}`;
  const clientePeritacion = `Cliente peritaje ${marca}`;
  const conceptoApunte = `Apunte E2E ${marca}`;

  // --- Tareas: alta y movimiento entre columnas ---------------------------
  await page.getByRole("link", { name: "Tareas" }).click();
  await expect(
    page.getByRole("heading", { name: "Tareas", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nueva tarea" }).click();
  await page.getByLabel("Tarea *", { exact: true }).fill(tituloTarea);
  await page.getByLabel("Vence", { exact: true }).fill("2026-09-01");
  await page.getByRole("button", { name: "Guardar" }).click();

  const columnaPendiente = page.getByRole("region", {
    name: "Columna Pendiente",
  });
  const tarjeta = page.getByRole("article", {
    name: tituloTarea,
    exact: true,
  });
  await expect(
    columnaPendiente.getByRole("article", {
      name: tituloTarea,
      exact: true,
    }),
  ).toBeVisible();
  await expect(tarjeta).toContainText("vence 2026-09-01");

  await tarjeta.getByRole("button", { name: "Avanzar" }).click();
  await expect(
    page
      .getByRole("region", { name: "Columna En curso" })
      .getByRole("article", { name: tituloTarea, exact: true }),
  ).toBeVisible();

  const enCurso = page.getByRole("article", {
    name: tituloTarea,
    exact: true,
  });
  await enCurso.getByRole("button", { name: "Avanzar" }).click();
  await expect(
    page
      .getByRole("region", { name: "Columna Hecha" })
      .getByRole("article", { name: tituloTarea, exact: true }),
  ).toBeVisible();

  // Vista lista alternativa: el estado canónico viene del servidor.
  await page.getByRole("button", { name: "Ver lista" }).click();
  const filaTarea = page.getByRole("row", { name: new RegExp(tituloTarea) });
  await expect(filaTarea).toBeVisible();
  await expect(filaTarea).toContainText("hecha");
  await page.getByRole("button", { name: "Ver tablero" }).click();

  // --- Lecciones: alta y acción «→ Tarea» --------------------------------
  await page.getByRole("link", { name: "Lecciones" }).click();
  await expect(
    page.getByRole("heading", { name: "Lecciones aprendidas", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nueva lección" }).click();
  await page.getByLabel("Fecha *", { exact: true }).fill("2026-01-04");
  await page.getByRole("combobox", { name: "Ámbito" }).selectOption("técnica");
  await page.getByLabel("Lección *", { exact: true }).fill(tituloLeccion);
  await page
    .getByLabel("Qué pasó y qué cambiar")
    .fill("El replanteo se hizo tarde");
  await page.getByRole("button", { name: "Guardar" }).click();

  const filaLeccion = page.getByRole("row", {
    name: new RegExp(tituloLeccion),
  });
  await expect(filaLeccion).toBeVisible();
  await expect(filaLeccion).toContainText("pendiente de aplicar");

  await page
    .getByRole("button", { name: `Crear tarea de ${tituloLeccion}` })
    .click();
  await expect(filaLeccion).toContainText("aplicada");

  // La tarea de aplicación aparece en el tablero como pendiente.
  await page.getByRole("link", { name: "Tareas" }).click();
  const tituloAplicacion = `Aplicar lección: ${tituloLeccion}`;
  await expect(
    page
      .getByRole("region", { name: "Columna Pendiente" })
      .getByRole("article", { name: tituloAplicacion, exact: true }),
  ).toBeVisible();

  // --- Peritaciones -------------------------------------------------------
  await page.getByRole("link", { name: "Peritaciones" }).click();
  await expect(
    page.getByRole("heading", { name: "Peritaciones", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nueva peritación" }).click();
  await page.getByLabel("Fecha *", { exact: true }).fill("2026-06-01");
  await page.getByRole("combobox", { name: "Tipo" }).selectOption("patología");
  await page.getByLabel("Cliente", { exact: true }).fill(clientePeritacion);
  await page
    .getByLabel("Elemento constructivo afectado")
    .fill("Forjado sanitario");
  await page.getByRole("button", { name: "Guardar" }).click();
  const filaPeritacion = page.getByRole("row", {
    name: new RegExp(clientePeritacion),
  });
  await expect(filaPeritacion).toBeVisible();

  // --- Apuntes ------------------------------------------------------------
  await page.getByRole("link", { name: "Apuntes" }).click();
  await expect(
    page.getByRole("heading", { name: "Apuntes", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nuevo apunte" }).click();
  await page.getByLabel("Fecha *", { exact: true }).fill("2026-02-01");
  await page.getByRole("combobox", { name: "Tipo" }).selectOption("gasto");
  await page
    .getByRole("combobox", { name: "Categoría" })
    .selectOption("software/suscripciones");
  await page.getByLabel("Concepto *", { exact: true }).fill(conceptoApunte);
  await page.getByLabel("Importe (€) *", { exact: true }).fill("49.90");
  await page.getByRole("button", { name: "Guardar" }).click();
  const filaApunte = page.getByRole("row", {
    name: new RegExp(conceptoApunte),
  });
  await expect(filaApunte).toBeVisible();
  await expect(filaApunte).toContainText("49.90 €");

  // --- Borrado con confirmación humana en las cuatro vistas --------------
  await page.getByRole("link", { name: "Apuntes" }).click();
  await confirmarBorrado(
    page,
    conceptoApunte,
    page.getByRole("row", { name: new RegExp(conceptoApunte) }).getByRole(
      "button",
      { name: new RegExp(`^Borrar 2026-02-01`) },
    ),
  );
  await expect(filaApunte).toHaveCount(0);

  await page.getByRole("link", { name: "Peritaciones" }).click();
  await confirmarBorrado(
    page,
    clientePeritacion,
    page.getByRole("row", { name: new RegExp(clientePeritacion) }).getByRole(
      "button",
      { name: new RegExp(`^Borrar 2026-06-01`) },
    ),
  );
  await expect(filaPeritacion).toHaveCount(0);

  await page.getByRole("link", { name: "Lecciones" }).click();
  await confirmarBorrado(
    page,
    tituloLeccion,
    page.getByRole("row", { name: new RegExp(tituloLeccion) }).getByRole(
      "button",
      { name: new RegExp(`^Borrar ${tituloLeccion}`) },
    ),
  );
  await expect(filaLeccion).toHaveCount(0);

  await page.getByRole("link", { name: "Tareas" }).click();
  for (const titulo of [tituloTarea, tituloAplicacion]) {
    const tarjetaBorrar = page.getByRole("article", {
      name: titulo,
      exact: true,
    });
    await confirmarBorrado(
      page,
      titulo,
      tarjetaBorrar.getByRole("button", { name: `Borrar ${titulo}` }),
    );
    await expect(tarjetaBorrar).toHaveCount(0);
  }

  expect(errores).toEqual([]);
});
