import fs from "node:fs";
import path from "node:path";

import { expect, test, type Locator, type Page } from "@playwright/test";

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";
const FIXTURE_PLANO = path.resolve(process.cwd(), "e2e", "fixtures", "plano.png");

test.describe.configure({ mode: "serial" });

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
}

async function api(
  page: Page,
  metodo: "GET" | "POST" | "PUT",
  ruta: string,
  datos?: unknown,
) {
  const token = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  const respuesta = await page.request.fetch(ruta, {
    method: metodo,
    headers: { Authorization: `Bearer ${token}` },
    data: datos,
  });
  expect(respuesta.ok(), `${metodo} ${ruta}: ${await respuesta.text()}`).toBe(
    true,
  );
  return respuesta.json();
}

async function descargar(page: Page, boton: Locator) {
  const [descarga] = await Promise.all([
    page.waitForEvent("download"),
    boton.click(),
  ]);
  const ruta = await descarga.path();
  expect(ruta, "Playwright debe guardar la descarga").not.toBeNull();
  return fs.readFileSync(ruta as string);
}

const GEOMETRICO = {
  tipo: "longitud",
  etiqueta: "Muro E2E dossier",
  puntos: [
    { x: 0, y: 0 },
    { x: 100, y: 0 },
  ],
  precio: 10,
  desperdicio: 10,
  origen: "manual",
  pagina: 1,
};

const PARTIDA_BC3 = {
  tipo: "bc3",
  etiqueta: "Partida BC3 E2E",
  puntos: [],
  precio: 20,
  desperdicio: 0,
  origen: "bc3",
  ref: "bc3:1.1",
  cantidad: 2,
  unidad: "ud",
  pagina: 1,
};

const COMPROBACIONES = [
  {
    elemento: "muro",
    elementoNombre: "Muro exterior E2E",
    detalle: "U = 0,28 W/m²K",
    resultado: "CUMPLE",
    tipo: "norma",
    revision: "revisado",
    evidencia: { id: "EV-E2E", ref: "DB-HE1", estado: "VERIFICADO_OFICIAL" },
  },
  {
    elemento: "cubierta",
    elementoNombre: "Cubierta E2E",
    detalle: "U = 0,55 W/m²K",
    resultado: "NO_CUMPLE",
    tipo: "norma",
    revision: "pendiente",
    evidencia: { id: "EV-E2E-2", ref: "DB-HE1", estado: "DECLARADO" },
  },
];

/** Siembra por API autenticada: plano, proyecto, mediciones y comprobaciones. */
async function sembrarProyecto(page: Page, nombre: string) {
  const token = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  const subida = await page.request.post("/api/planos", {
    headers: {
      Authorization: `Bearer ${token}`,
      "X-Tipo": "image/png",
      "X-Nombre": "plano e2e.png",
    },
    data: fs.readFileSync(FIXTURE_PLANO),
  });
  expect(subida.ok(), await subida.text()).toBe(true);
  const { archivo } = await subida.json();

  const alta = await api(page, "POST", "/api/proyectos", {
    nombre,
    plano: { archivo },
  });
  const proyectoId = alta.proyecto.id as string;
  await api(page, "PUT", `/api/proyectos/${proyectoId}`, {
    proyecto: {
      escala: 0.05,
      zona: "B3",
      items: [GEOMETRICO, PARTIDA_BC3],
      comprobaciones: COMPROBACIONES,
    },
  });
  return proyectoId;
}

async function abrirEnMesa(page: Page, nombre: string) {
  await page.goto("/oficina/mesa");
  await page.getByRole("button", { name: nombre, exact: true }).click();
  await expect(page.getByTestId("badge-escala")).toBeVisible();
}

test("EX-15: dossier PDF desde la mesa con mediciones, BC3 y comprobaciones", async ({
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
  const nombre = `Obra E2E dossier ${marca}`;
  const proyectoId = await sembrarProyecto(page, nombre);
  await abrirEnMesa(page, nombre);

  const pdf = await descargar(
    page,
    page.getByRole("button", { name: "Dossier PDF" }),
  );
  expect(pdf.subarray(0, 5).toString("latin1")).toBe("%PDF-");
  expect(pdf.length).toBeGreaterThan(1024);
  await expect(page.getByTestId("mensaje-pdf")).toContainText("KB");

  // El dossier imprimible del servidor se sirve con la sesión y escapa el texto.
  const token = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  const html = await page.request.get(`/api/proyectos/${proyectoId}/dossier`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(html.status()).toBe(200);
  expect(html.headers()["content-type"]).toContain("text/html");
  const cuerpo = await html.text();
  expect(cuerpo).toContain("Muro E2E dossier");
  expect(cuerpo).toContain("Partida BC3 E2E");
  expect(cuerpo).toContain("NO_CUMPLE");
  expect(errores).toEqual([]);
});

test("EX-15: si el PDF no está disponible, ofrece el dossier imprimible", async ({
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
  const nombre = `Obra E2E fallback ${Date.now()}`;
  await sembrarProyecto(page, nombre);

  await page.route("**/api/pdf", (ruta) =>
    ruta.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({ ok: false, error: "PDF_NO_DISPONIBLE" }),
    }),
  );

  await abrirEnMesa(page, nombre);
  await page.getByRole("button", { name: "Dossier PDF" }).click();

  await expect(page.getByTestId("mensaje-pdf")).toContainText(
    /no está disponible|no está configurado/i,
  );
  const marco = page.frameLocator('[data-testid="dossier-impresion"]');
  await expect(marco.locator("body")).toContainText("Dossier de la obra");
  await expect(marco.locator("body")).toContainText("Muro E2E dossier");

  // El 503 de red esperado no cuenta como error de consola.
  expect(errores.filter((linea) => !linea.includes("503"))).toEqual([]);
});

test("EX-15: 404 de proyecto ajeno y ?asiento= ignorada", async ({ page }) => {
  await entrar(page);
  const nombre = `Obra E2E aislamiento ${Date.now()}`;
  const proyectoId = await sembrarProyecto(page, nombre);
  const token = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  const cabeceras = { Authorization: `Bearer ${token}` };

  const ajeno = await page.request.post("/api/pdf", {
    headers: cabeceras,
    data: { documento: "dossier", proyectoId: "11111111-2222-4333-8444-555555555555" },
  });
  expect(ajeno.status()).toBe(404);
  expect((await ajeno.json()).error).toBe("PROYECTO_NO_EXISTE");

  const conQuery = await page.request.get(
    `/api/proyectos/${proyectoId}/dossier?asiento=OTRO-ASIENTO`,
    { headers: cabeceras },
  );
  expect(conQuery.status()).toBe(200);
});

test("EX-15: boletín de dirección por API con payload sintético", async ({
  page,
}) => {
  await entrar(page);
  const token = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  const respuesta = await page.request.post("/api/pdf", {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      documento: "boletin",
      fecha: "2026-10-22",
      texto: "Cierre de la semana: <b>tres</b> propuestas & una decisión | pendiente.",
      motor: { modelo: "e2e-modelo" },
      nombre: "boletin-e2e",
    },
  });
  expect(respuesta.status(), await respuesta.text()).toBe(200);
  const pdf = await respuesta.body();
  expect(pdf.subarray(0, 5).toString("latin1")).toBe("%PDF-");
  expect(respuesta.headers()["content-disposition"]).toContain(
    "Boletin boletin-e2e.pdf",
  );
});
