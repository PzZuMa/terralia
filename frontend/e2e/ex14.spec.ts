import fs from "node:fs";

import { expect, test, type Locator, type Page } from "@playwright/test";

const EMAIL = "e2e@terralia.es";
const EMAIL_DELINEANTE = "e2e-delineante@terralia.es";
const PASSWORD = "e2e-password-123";

test.describe.configure({ mode: "serial" });

async function entrar(page: Page, email = EMAIL) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
}

async function api(
  page: Page,
  metodo: "GET" | "POST" | "PUT" | "DELETE",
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
  etiqueta: "Muro geometrico E2E BC3",
  puntos: [
    { x: 0, y: 0 },
    { x: 100, y: 0 },
  ],
  precio: 10,
  desperdicio: 0,
  origen: "manual",
  pagina: 1,
};

const BC3_IMPORTADO = [
  "~V|FIEBDC-3|3|0|0|TERRAL-IA-BC3|#",
  "~C|9|IMPORTADAS|#",
  "~C|9.1|Partida importada E2E|ud",
  "~P|9.1|12.500|||09102026",
  "~M|9.1|9|1|1|importada en el E2E|2.000|1.000|1.000|1.000||",
].join("\r\n");

function ficheroTemporal(nombre: string, contenido: Buffer) {
  const ruta = `/tmp/${Date.now()}-${nombre}`;
  fs.writeFileSync(ruta, contenido);
  return ruta;
}

test("EX-14: exportar e importar BC3 sin tocar la medición geométrica", async ({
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
  const proyecto = await api(page, "POST", "/api/proyectos", {
    nombre: "Obra E2E BC3",
  });
  const proyectoId = proyecto.proyecto.id as string;
  await api(page, "PUT", `/api/proyectos/${proyectoId}`, {
    proyecto: { items: [GEOMETRICO] },
  });

  await page.goto("/oficina/mesa");
  await page
    .getByRole("button", { name: "Obra E2E BC3", exact: true })
    .click();
  await expect(page.getByTestId("badge-escala")).toBeVisible();

  const bc3 = (await descargar(page, page.getByRole("button", { name: "Exportar BC3" }))).toString(
    "latin1",
  );
  expect(bc3.startsWith("~V|FIEBDC-3|")).toBe(true);
  expect(bc3).toContain("Muro geometrico E2E BC3");
  expect(bc3).toContain("~M|1.1|1|1|1|");

  const ruta = ficheroTemporal("importar.bc3", Buffer.from(BC3_IMPORTADO, "latin1"));
  await page.getByTestId("input-bc3").setInputFiles(ruta);
  await expect(page.getByTestId("mensaje-bc3")).toContainText(/1 partidas añadidas/);

  let detalle = await api(page, "GET", `/api/proyectos/${proyectoId}`);
  let items = detalle.proyecto.items as Array<Record<string, unknown>>;
  expect(items).toHaveLength(2);
  const geometrico = items.find((item) => item.tipo === "longitud");
  expect(geometrico?.puntos).toEqual(GEOMETRICO.puntos);
  const importado = items.find((item) => item.tipo === "bc3");
  expect(importado?.ref).toBe("bc3:9.1");
  expect(importado?.cantidad).toBe(2);

  // Reimportar no duplica: el ref estable bc3:<código> es idempotente.
  await page.getByTestId("input-bc3").setInputFiles(ruta);
  await expect(page.getByTestId("mensaje-bc3")).toContainText(/0 partidas añadidas/);
  detalle = await api(page, "GET", `/api/proyectos/${proyectoId}`);
  items = detalle.proyecto.items as Array<Record<string, unknown>>;
  expect(items).toHaveLength(2);
  expect(new Set(items.map((item) => item.ref)).size).toBe(2);

  expect(errores).toEqual([]);
});

test("EX-14: paquete de expediente con manifiesto y reimportación sin duplicar", async ({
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
  const proyecto = await api(page, "POST", "/api/proyectos", {
    nombre: "Obra paquete E2E",
  });
  const proyectoId = proyecto.proyecto.id as string;
  await api(page, "PUT", `/api/proyectos/${proyectoId}`, {
    proyecto: { items: [GEOMETRICO] },
  });
  const marca = Date.now();
  const expediente = await api(page, "POST", "/api/oficina/expedientes", {
    item: { ref: `PAQ-${marca}`, titulo: "Expediente paquete E2E" },
  });
  const expedienteId = expediente.item.id as string;
  await api(page, "PUT", `/api/oficina/expedientes/${expedienteId}`, {
    item: { obraId: proyectoId },
  });

  await page.goto("/oficina/expedientes");
  const fila = page.getByRole("row", { name: new RegExp(`PAQ-${marca}`) });
  await expect(fila).toBeVisible();
  const paqueteBytes = await descargar(
    page,
    fila.getByRole("button", { name: "Paquete", exact: true }),
  );
  const paquete = JSON.parse(paqueteBytes.toString("utf-8"));

  expect(paquete.formato).toBe("obra-paquete/1");
  expect(paquete.expediente.ref).toBe(`PAQ-${marca}`);
  expect(paquete.expediente.obraId).toBe(proyectoId);
  expect(paquete.proyecto.id).toBe(proyectoId);
  expect(paquete.proyecto.items).toHaveLength(1);
  expect(paquete.evidencias).toEqual([]);
  expect(paquete.bcf.obraIdOriginal).toBe(proyectoId);
  expect(paquete.bcf.topics).toEqual([]);
  expect(paquete.manifiesto.conteos.proyecto).toBe(1);
  expect(paquete.origen.asiento).toBe("E2E-01");

  const ruta = ficheroTemporal("paquete.json", paqueteBytes);
  await page.getByTestId("input-paquete").setInputFiles(ruta);
  await expect(page.getByTestId("mensaje-paquete")).toContainText(
    /omitidos.*expediente/i,
  );

  const expedientes = await api(page, "GET", "/api/oficina/expedientes");
  const mismos = (expedientes.items as Array<Record<string, unknown>>).filter(
    (item) => item.ref === `PAQ-${marca}`,
  );
  expect(mismos).toHaveLength(1);
  const proyectos = await api(page, "GET", "/api/proyectos");
  expect(
    (proyectos.proyectos as Array<Record<string, unknown>>).filter(
      (item) => item.id === proyectoId,
    ),
  ).toHaveLength(1);

  expect(errores).toEqual([]);
});

test("EX-14: ZIP global con CSV/BC3/DOCX/JSON y descarga única", async ({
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
  const proyecto = await api(page, "POST", "/api/proyectos", {
    nombre: "Obra ZIP E2E",
  });
  const proyectoId = proyecto.proyecto.id as string;
  await api(page, "PUT", `/api/proyectos/${proyectoId}`, {
    proyecto: { items: [GEOMETRICO] },
  });
  await api(page, "POST", "/api/oficina/expedientes", {
    item: { ref: `ZIP-${Date.now()}`, titulo: "Expediente ZIP E2E" },
  });

  const zip = await descargar(
    page,
    page.getByRole("button", { name: "Exportar todo (ZIP)" }),
  );
  for (const entrada of [".csv", ".bc3", ".docx", "datos-completos.json"]) {
    expect(zip.includes(entrada), `el ZIP debe incluir ${entrada}`).toBe(true);
  }
  expect(zip.includes("users.csv")).toBe(false);
  expect(zip.includes("auditoria_eventos.csv")).toBe(false);

  const token = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  const alta = await page.request.post("/api/exportar", {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(alta.ok()).toBe(true);
  const { id } = await alta.json();
  const primera = await page.request.get(`/api/exportar/${id}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(primera.status()).toBe(200);
  const segunda = await page.request.get(`/api/exportar/${id}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(segunda.status()).toBe(404);

  expect(errores).toEqual([]);
});

test("EX-14: delineante recibe 403 claro en la exportación global", async ({
  browser,
}) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errores: string[] = [];
  page.on("console", (mensaje) => {
    if (mensaje.type() !== "error") {
      return;
    }
    const texto = mensaje.text();
    const ubicacion = mensaje.location().url;
    if (
      texto.includes("status of 403") &&
      (texto.includes("/api/exportar") || ubicacion.includes("/api/exportar"))
    ) {
      return;
    }
    errores.push(texto);
  });
  page.on("pageerror", (error) => errores.push(error.message));

  await entrar(page, EMAIL_DELINEANTE);
  await page.getByRole("button", { name: "Exportar todo (ZIP)" }).click();
  await expect(page.getByRole("alert")).toContainText(
    /No tienes acceso a la exportación/,
  );
  expect(errores).toEqual([]);

  await context.close();
});
