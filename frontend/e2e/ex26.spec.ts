import { expect, test } from "@playwright/test";

import {
  confirmarBorrado,
  desplegarGruposNav,
  entrarPlataforma,
  vigilarConsola,
} from "./soporte";

const CODIGO = "EX26-01";
const EMAIL_GESTOR = "gestor-ex26@terralia.es";
const PASSWORD_GESTOR = "clave-ex26-123";

/**
 * EX-26 · Backoffice de plataforma.
 *
 * Recorre el flujo completo con la UI real:
 * admin de plataforma → alta de estudio en modal (sin gestor obligatorio) →
 * alta de un gestor del estudio desde el modal de usuarios → el gestor del
 * estudio entra en su oficina y crea un cliente → ninguno de los dos ve el
 * shell del otro → consola sin `console.error` ni `pageerror`.
 *
 * El arranque E2E borra los asientos `EX26-*` de ejecuciones anteriores, así
 * que el mismo código se puede reutilizar.
 */
test("EX-26: alta de estudio, separación de shells y oficina operativa", async ({
  page,
}) => {
  test.setTimeout(180_000);
  const errores = vigilarConsola(page);

  // --- Admin de plataforma: aterriza en su backoffice ---------------------
  await entrarPlataforma(page);
  expect(errores, "errores al entrar en plataforma").toEqual([]);

  // La oficina no se renderiza para el admin de plataforma.
  await page.goto("/");
  await expect(page).toHaveURL(/\/plataforma$/);
  await expect(
    page.getByRole("heading", { name: "Plataforma", level: 1 }),
  ).toBeVisible();
  // La recarga completa reinicia el menú al grupo activo; aquí no hay ninguno.
  await desplegarGruposNav(page);

  // --- Estudios: alta del estudio solo con su nombre ----------------------
  await page.getByRole("link", { name: "Estudios", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Estudios", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Nuevo estudio" }).click();
  const dialogoEstudio = page.getByRole("dialog");
  await expect(dialogoEstudio).toBeVisible();
  await dialogoEstudio
    .getByLabel("Nombre del estudio", { exact: true })
    .fill("Estudio EX26");
  // El código es opcional; aquí se fija para que la limpieza del arranque
  // (códigos EX26-*) sea repetible. La generación automática está cubierta por
  // los tests de backend.
  await dialogoEstudio
    .getByLabel("Código (opcional)", { exact: true })
    .fill(CODIGO);
  await dialogoEstudio.getByRole("button", { name: "Crear estudio" }).click();

  await expect(page.getByText(`Estudio ${CODIGO} creado`)).toBeVisible();
  const tarjetaEstudio = page.locator("article").filter({ hasText: CODIGO });
  await expect(tarjetaEstudio).toBeVisible();
  await expect(tarjetaEstudio.getByText("Estudio EX26")).toBeVisible();
  expect(errores, "errores en el alta del estudio").toEqual([]);

  // --- Detalle: datos a la vista y edición en modal ------------------------
  await tarjetaEstudio.getByRole("link", { name: "Abrir estudio" }).click();
  await expect(
    page.getByRole("heading", { name: "Estudio EX26", level: 1 }),
  ).toBeVisible();
  await expect(
    page.getByText("Este estudio todavía no tiene usuarios."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Editar estudio" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Cancelar" })
    .click();
  expect(errores, "errores en el detalle del estudio").toEqual([]);

  // --- Usuarios: alta de un gestor perteneciente al estudio ---------------
  await page.getByRole("link", { name: "Usuarios", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Usuarios de estudio", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Nuevo usuario" }).click();
  const dialogoUsuario = page.getByRole("dialog");
  await expect(dialogoUsuario).toBeVisible();

  await dialogoUsuario.getByLabel("Email", { exact: true }).fill(EMAIL_GESTOR);
  await dialogoUsuario
    .getByLabel("Nombre completo", { exact: true })
    .fill("Gestor EX26");
  await dialogoUsuario
    .getByLabel("Contraseña inicial", { exact: true })
    .fill(PASSWORD_GESTOR);
  await dialogoUsuario
    .getByTestId("alta-usuario-estudio")
    .selectOption({ label: `${CODIGO} · Estudio EX26` });
  const opcionesRol = (
    await dialogoUsuario
      .getByTestId("alta-usuario-rol")
      .locator("option")
      .allTextContents()
  ).map((texto) => texto.trim());
  expect(opcionesRol).toEqual([
    "Delineante",
    "Operador",
    "Técnico",
    "Socio",
    "Estudio",
    "Gestor",
  ]);
  await expect(dialogoUsuario.getByTestId("diferencias-roles")).toBeVisible();
  await dialogoUsuario.getByTestId("alta-usuario-rol").selectOption("gestor");
  await dialogoUsuario.getByRole("button", { name: "Crear usuario" }).click();

  await expect(
    page.getByText(`Usuario creado y asignado al estudio ${CODIGO}.`),
  ).toBeVisible();
  const filaGestor = page.getByRole("row", { name: new RegExp(EMAIL_GESTOR) });
  await expect(filaGestor).toBeVisible();
  const codigoAcceso = (
    await filaGestor.getByTestId("codigo-usuario").textContent()
  )?.trim();
  expect(codigoAcceso).toMatch(
    new RegExp(`^TER-${CODIGO}-[A-Z0-9]{10}$`),
  );
  expect(errores, "errores en el alta del usuario").toEqual([]);

  // --- Logout y entrada con el código de acceso ---------------------------
  await page.getByRole("button", { name: "Salir" }).click();
  await expect(page).toHaveURL(/\/login$/);

  await page.getByRole("button", { name: "Código de acceso" }).click();
  await page
    .getByLabel("Código de acceso", { exact: true })
    .fill(codigoAcceso ?? "");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
  await desplegarGruposNav(page);

  // --- El gestor del estudio opera su oficina -----------------------------
  await page.getByRole("link", { name: "Clientes" }).click();
  await expect(
    page.getByRole("heading", { name: "Clientes", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nuevo cliente" }).click();
  const nombreCliente = `Cliente EX26 ${Date.now()}`;
  await page.getByLabel(/^Nombre \/ razón social/).fill(nombreCliente);
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(
    page.getByRole("row", { name: new RegExp(nombreCliente) }),
  ).toBeVisible();

  // --- El gestor del estudio no puede abrir el backoffice -----------------
  await page.goto("/plataforma");
  await expect(page).toHaveURL(/\/oficina$/);
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();

  expect(errores, "errores acumulados en el flujo EX-26").toEqual([]);
});

/**
 * EX-26 · Borrado definitivo.
 *
 * Crea un usuario en el asiento E2E (independiente del alta anterior), lo
 * localiza en la tabla global y lo borra desde el modal de gestión. El
 * borrado definitivo elimina la fila y deja de aparecer en la lista.
 */
test("EX-26: borrado definitivo de un usuario desde el backoffice", async ({
  page,
}) => {
  test.setTimeout(120_000);
  const errores = vigilarConsola(page);
  const email = `borrado-ex26-${Date.now()}@terralia.es`;

  await entrarPlataforma(page);
  await page.getByRole("link", { name: "Usuarios", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Usuarios de estudio", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Nuevo usuario" }).click();
  const alta = page.getByRole("dialog");
  await alta.getByLabel("Email", { exact: true }).fill(email);
  await alta
    .getByLabel("Nombre completo", { exact: true })
    .fill("Usuario Borrable EX26");
  await alta
    .getByLabel("Contraseña inicial", { exact: true })
    .fill("clave-borrado-123");
  await alta
    .getByTestId("alta-usuario-estudio")
    .selectOption({ label: "E2E-01 · Asiento E2E" });
  await alta.getByRole("button", { name: "Crear usuario" }).click();

  await expect(
    page.getByText("Usuario creado y asignado al estudio E2E-01."),
  ).toBeVisible();
  const fila = page.getByRole("row", { name: new RegExp(email) });
  await expect(fila).toBeVisible();

  await fila.getByRole("button", { name: "Gestionar" }).click();
  const gestion = page.getByRole("dialog");
  await expect(gestion.getByTestId("gestion-usuario")).toBeVisible();

  await confirmarBorrado(
    page,
    email,
    gestion.getByRole("button", {
      name: "Borrar usuario definitivamente",
    }),
  );

  await expect(
    page.getByRole("row", { name: new RegExp(email) }),
  ).toHaveCount(0);
  expect(errores, "errores en el borrado definitivo").toEqual([]);
});

/**
 * EX-26 · Borrado de estudio.
 *
 * Crea un estudio, le añade un usuario y abre el borrado. El modal debe
 * enseñar el desglose (usuarios incluidos) y exigir el código del estudio
 * antes de permitir el borrado físico.
 */
test("EX-26: borrado de estudio con desglose y confirmación", async ({
  page,
}) => {
  test.setTimeout(180_000);
  const errores = vigilarConsola(page);
  const codigoEstudio = "EX26-DEL";
  const nombreEstudio = "Estudio Borrar EX26";
  const email = `borrar-estudio-${Date.now()}@terralia.es`;

  await entrarPlataforma(page);
  await page.getByRole("link", { name: "Estudios", exact: true }).click();
  await page.getByRole("button", { name: "Nuevo estudio" }).click();
  const altaEstudio = page.getByRole("dialog");
  await altaEstudio
    .getByLabel("Nombre del estudio", { exact: true })
    .fill(nombreEstudio);
  await altaEstudio
    .getByLabel("Código (opcional)", { exact: true })
    .fill(codigoEstudio);
  await altaEstudio.getByRole("button", { name: "Crear estudio" }).click();
  await expect(page.getByText(`Estudio ${codigoEstudio} creado`)).toBeVisible();

  const tarjeta = page.locator("article").filter({ hasText: codigoEstudio });
  await tarjeta.getByRole("link", { name: "Abrir estudio" }).click();
  await expect(
    page.getByRole("heading", { name: nombreEstudio, level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Nuevo usuario" }).click();
  const altaUsuario = page.getByRole("dialog");
  await altaUsuario.getByLabel("Email", { exact: true }).fill(email);
  await altaUsuario
    .getByLabel("Nombre completo", { exact: true })
    .fill("Usuario Borrar Estudio");
  await altaUsuario
    .getByLabel("Contraseña inicial", { exact: true })
    .fill("clave-borrar-estudio-123");
  await altaUsuario.getByRole("button", { name: "Crear usuario" }).click();
  await expect(
    page.getByRole("row", { name: new RegExp(email) }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Borrar estudio" }).click();
  const borrado = page.getByRole("dialog");
  await expect(borrado.getByText(nombreEstudio)).toBeVisible();
  const secciones = borrado.getByTestId("borrado-secciones");
  await expect(secciones).toContainText("Usuarios");
  await expect(secciones).toContainText("1");

  const botonBorrar = borrado.getByRole("button", {
    name: "Borrar estudio definitivamente",
  });
  await expect(botonBorrar).toBeDisabled();
  await borrado
    .getByLabel("Escribe el código del estudio para confirmar")
    .fill(codigoEstudio);
  await expect(botonBorrar).toBeEnabled();
  await botonBorrar.click();

  await expect(page).toHaveURL(/\/plataforma\/estudios$/);
  await expect(page.getByText(codigoEstudio)).toHaveCount(0);
  expect(errores, "errores en el borrado del estudio").toEqual([]);
});
