import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";
const PUENTE = path.resolve(process.cwd(), "e2e", "fixtures", "puente.ifc");

test.use({ viewport: { width: 1400, height: 1000 } });

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
}

async function abrirMesa(page: Page) {
  await page.getByRole("link", { name: "Mesa", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Mesa de obra", level: 1 }),
  ).toBeVisible();
}

test("EX-12: IFC de solo lectura y BCF sin sidecar (503, sin geometría simulada)", async ({
  page,
}) => {
  const errores: string[] = [];
  page.on("console", (mensaje) => {
    if (mensaje.type() !== "error") {
      return;
    }
    const texto = mensaje.text();
    const ubicacion = mensaje.location().url;
    // El 503 del sidecar BCF es el comportamiento esperado y se comprueba en
    // la UI. El navegador lo anota como error de red; se excluye solo ese caso.
    if (
      texto.includes("status of 503") &&
      (texto.includes("/api/bcf/") || ubicacion.includes("/api/bcf/"))
    ) {
      return;
    }
    errores.push(texto);
  });
  page.on("pageerror", (error) => errores.push(error.message));

  await entrar(page);
  await abrirMesa(page);

  // --- Panel IFC: fixture sancionado puente.ifc ------------------------
  const panelIfc = page.getByTestId("panel-ifc");
  await expect(panelIfc).toContainText("IFC de solo lectura");
  await page.getByTestId("ifc-archivo").setInputFiles(PUENTE);
  await expect(page.getByTestId("ifc-resumen")).toHaveText(
    "5 elementos · 4 con cantidad",
  );
  await expect(page.getByTestId("ifc-aviso")).toHaveCount(0);

  const filas = page.getByTestId("ifc-tabla").locator("tbody tr");
  await expect(filas).toHaveCount(5);

  const salon = filas.filter({ hasText: "Salón principal; Ampliado" });
  await expect(salon).toContainText("IfcSpace");
  await expect(salon).toContainText("24,5");
  await expect(salon).toContainText("m²");
  await expect(salon).toContainText("NetFloorArea");

  const fachada = filas.filter({ hasText: "Muro fachada norte" });
  await expect(fachada).toContainText("IfcWall");
  await expect(fachada).toContainText("6,2");
  await expect(fachada).toContainText("NetLength");

  const interior = filas.filter({ hasText: "Muro interior, división (baño)" });
  await expect(interior).toContainText("9,75");
  await expect(interior).toContainText("m²");

  const sinCantidades = filas.filter({ hasText: "Muro sin cantidades" });
  await expect(sinCantidades).toContainText("—");

  const losa = filas.filter({ hasText: "Losa sanitaria" });
  await expect(losa).toContainText("IfcSlab");
  await expect(losa).toContainText("20");
  await expect(losa).toContainText("NetArea");

  // La puerta no es candidata y la tabla no la lista.
  await expect(page.getByTestId("ifc-tabla")).not.toContainText("Puerta");

  // --- BCF sin sidecar: estado, 503 y visor sin geometría --------------
  await expect(page.getByTestId("bcf-estado")).toContainText(
    "Sidecar BCF sin comprobar",
  );

  await page.getByTestId("bcf-ver-3d").click();
  await expect(page.getByTestId("bcf-estado")).toContainText(
    "BCF no configurado",
  );
  await expect(page.getByTestId("bcf-estado")).toContainText(
    "BCF_NO_CONFIGURADO",
  );
  await expect(page.getByTestId("bcf-mensaje")).toContainText(
    "BCF_NO_CONFIGURADO",
  );
  await expect(page.getByTestId("bcf-mensaje")).toContainText("503");

  // El visor tampoco simula geometría: sin sidecar enseña el 503.
  await page.goto("/oficina/visor-bcf?modelo=model-123&obra=00000000-0000-4000-8000-000000000000");
  await expect(page.getByTestId("visor-bcf")).toBeVisible();
  await expect(page.getByTestId("visor-estado")).toContainText(
    "BCF_NO_CONFIGURADO",
  );
  await expect(page.getByTestId("visor-listo")).toHaveCount(0);
  await expect(page.getByTestId("visor-canvas")).toHaveCount(0);

  expect(errores).toEqual([]);
});
