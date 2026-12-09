import { expect, test } from "@playwright/test";

import {
  api,
  confirmarBorrado,
  entrar,
  entrarPlataforma,
  PASSWORD_E2E,
  vigilarConsola,
} from "./soporte";

test("EX-27: identidad separada, gestión del estudio y asistencia", async ({
  page,
}) => {
  test.setTimeout(240_000);
  const errores = vigilarConsola(page);
  const sufijo = Date.now();
  const emailTecnico = `tecnico-ex27-${sufijo}@terralia.es`;
  const emailGestor2 = `gestor2-ex27-${sufijo}@terralia.es`;
  const passwordNueva = "clave-ex27-nueva-123";

  // --- El gestor del estudio crea y gestiona a un técnico ------------------
  await entrar(page);
  await page.goto("/oficina/usuarios");
  await expect(
    page.getByRole("heading", { name: "Usuarios del estudio", level: 1 }),
  ).toBeVisible();
  await expect(page.getByTestId("usuarios-estudio-tabla")).toBeVisible();

  await page.getByRole("button", { name: "Nuevo usuario" }).click();
  const alta = page.getByRole("dialog");
  await expect(alta).toBeVisible();
  await alta.getByLabel("Email", { exact: true }).fill(emailTecnico);
  await alta
    .getByLabel("Nombre completo", { exact: true })
    .fill("Técnico EX27");
  await alta
    .getByLabel("Contraseña inicial", { exact: true })
    .fill(PASSWORD_E2E);
  const opcionesRol = (
    await alta
      .getByTestId("alta-usuario-equipo-rol")
      .locator("option")
      .allTextContents()
  ).map((texto) => texto.trim());
  expect(opcionesRol).toEqual([
    "Delineante",
    "Operador",
    "Técnico",
    "Socio",
    "Estudio",
  ]);
  await expect(alta.getByTestId("diferencias-roles")).toBeVisible();
  await alta.getByTestId("alta-usuario-equipo-rol").selectOption("tecnico");
  await alta.getByRole("button", { name: "Crear usuario" }).click();

  await expect(
    page.getByText(`Usuario creado: ${emailTecnico}.`),
  ).toBeVisible();
  const filaTecnico = page.getByRole("row", {
    name: new RegExp(emailTecnico),
  });
  await expect(filaTecnico).toBeVisible();

  await filaTecnico.getByRole("button", { name: "Gestionar" }).click();
  const gestion = page.getByRole("dialog");
  await expect(gestion.getByTestId("gestion-usuario-estudio")).toBeVisible();
  await expect(gestion.getByTestId("diferencias-roles")).toBeVisible();
  await gestion
    .getByLabel("Nombre completo", { exact: true })
    .fill("Técnico EX27 Editado");
  await gestion.getByRole("button", { name: "Guardar usuario" }).click();
  await expect(gestion.getByText("Usuario actualizado.")).toBeVisible();

  await confirmarBorrado(
    page,
    "¿Desactivar",
    gestion.getByRole("button", { name: "Desactivar usuario" }),
  );
  await expect(gestion.getByText("Usuario desactivado.")).toBeVisible();
  await gestion.getByRole("button", { name: "Reactivar usuario" }).click();
  await expect(gestion.getByText("Usuario reactivado.")).toBeVisible();
  await gestion
    .getByTestId("gestion-usuario-estudio")
    .getByRole("button", { name: "Cerrar" })
    .click();

  // --- El admin de plataforma crea otra cuenta y asiste al técnico ---------
  await page.getByRole("button", { name: "Salir" }).click();
  await entrarPlataforma(page);

  await page.getByRole("link", { name: "Admins", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Admins de plataforma", level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Nuevo admin" }).click();
  const altaAdmin = page.getByRole("dialog");
  await altaAdmin.getByLabel("Email", { exact: true }).fill(emailGestor2);
  await altaAdmin
    .getByLabel("Nombre completo", { exact: true })
    .fill("Admin EX27 Segundo");
  await altaAdmin
    .getByLabel("Contraseña inicial", { exact: true })
    .fill(PASSWORD_E2E);
  await altaAdmin.getByRole("button", { name: "Crear admin" }).click();
  await expect(
    page.getByRole("row", { name: new RegExp(emailGestor2) }),
  ).toBeVisible();

  // No existe conversión de cuenta de plataforma a usuario de estudio.
  const admins = await api(page, "GET", "/api/plataforma/admins");
  const listaAdmins = (await admins.json()) as Array<{
    id: string;
    email: string;
  }>;
  const segundo = listaAdmins.find((fila) => fila.email === emailGestor2);
  expect(segundo).toBeTruthy();
  const asientos = await api(page, "GET", "/api/asientos");
  const listaAsientos = (await asientos.json()) as Array<{
    id: string;
    codigo: string;
  }>;
  const e2e = listaAsientos.find((fila) => fila.codigo === "E2E-01");
  expect(e2e).toBeTruthy();
  const conversion = await api(
    page,
    "POST",
    `/api/plataforma/usuarios/${segundo?.id}/asiento`,
    { asiento_id: e2e?.id },
  );
  expect(conversion.status()).toBe(409);
  expect((await conversion.json()).error).toBe(
    "CUENTA_PLATAFORMA_NO_ASIGNABLE",
  );

  await page.getByRole("link", { name: "Asistencia", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Asistencia", level: 1 }),
  ).toBeVisible();
  await page
    .getByLabel("Buscar por email, nombre o código", { exact: true })
    .fill(emailTecnico);
  await page.getByRole("button", { name: "Buscar" }).click();
  const filaAsistencia = page.getByRole("row", {
    name: new RegExp(emailTecnico),
  });
  await expect(filaAsistencia).toBeVisible();
  await filaAsistencia.getByRole("button", { name: "Asistir" }).click();
  const asistencia = page.getByRole("dialog");
  await expect(asistencia.getByTestId("gestion-asistencia")).toBeVisible();
  await asistencia
    .getByLabel("Nueva contraseña (mínimo 12 caracteres)", { exact: true })
    .fill(passwordNueva);
  await asistencia
    .getByRole("button", { name: "Restablecer contraseña" })
    .click();
  await expect(
    asistencia.getByText("Contraseña restablecida."),
  ).toBeVisible();
  await asistencia
    .getByTestId("gestion-asistencia")
    .getByRole("button", { name: "Cerrar" })
    .click();

  // El admin de plataforma no entra en la gestión de usuarios de estudio.
  await page.goto("/oficina/usuarios");
  await expect(page).toHaveURL(/\/plataforma$/);

  // --- El técnico entra, no ve las vistas de titular y no abre su ruta -----
  await page.getByRole("button", { name: "Salir" }).click();
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(emailTecnico);
  await page.getByLabel("Contraseña", { exact: true }).fill(passwordNueva);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();

  await expect(page.locator('a[href="/oficina/usuarios"]')).toHaveCount(0);
  await expect(page.locator('a[href="/oficina/economia"]')).toHaveCount(0);
  await expect(page.locator('a[href="/oficina/estudio"]')).toHaveCount(0);
  await expect(page.locator('a[href="/oficina/trazas"]')).toHaveCount(0);
  await page.goto("/oficina/usuarios");
  await expect(page).toHaveURL(/\/oficina$/);
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();

  // --- El gestor del estudio no entra en /plataforma -----------------------
  await page.getByRole("button", { name: "Salir" }).click();
  await entrar(page);
  await page.goto("/plataforma");
  await expect(page).toHaveURL(/\/oficina$/);
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();

  expect(errores, "errores acumulados en el flujo EX-27").toEqual([]);
});
