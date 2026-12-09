import { expect, test, type Page } from "@playwright/test";

import { desplegarGruposNav } from "./soporte";

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";
const EMAIL_DELINEANTE = "e2e-delineante@terralia.es";

test.describe.configure({ mode: "serial" });

async function entrar(page: Page, email = EMAIL) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
  await desplegarGruposNav(page);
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

function isoHace(dias: number): string {
  const fecha = new Date();
  fecha.setUTCDate(fecha.getUTCDate() - dias);
  return fecha.toISOString().slice(0, 10);
}

const EQUIPO = [
  {
    nombre: "Socio A",
    categoria: "socio",
    brutoAnual: 60000,
    bonificacion: 0,
    horasAnio: 1200,
  },
  {
    nombre: "Colab B",
    categoria: "colaborador",
    brutoAnual: 30000,
    bonificacion: 2000,
    horasAnio: 1400,
  },
  {
    nombre: "Admin C",
    categoria: "admin",
    brutoAnual: 24000,
    bonificacion: 0,
    horasAnio: 1600,
  },
];

function documentoDorado() {
  return {
    anyo: new Date().getUTCFullYear(),
    reglas: { ssPct: 0.35, fraccionDGSocios: 1 / 3 },
    equipo: EQUIPO,
    ventas: [
      {
        linea: "Proyectos",
        nombre: "Obra E2E",
        contratado: 10000,
        enGestion: 4000,
        pctExito: 50,
        colabEstructuras: 500,
        colabInstalaciones: 0,
        colabMediciones: 0,
        colabOtros: 0,
      },
    ],
    presupuesto: [
      { grupo: "A", cuenta: "705", concepto: "Proyectos", importe: 43000 },
      { grupo: "B", cuenta: "607", concepto: "Colaboradores", importe: 10000 },
      { grupo: "D", cuenta: "621", concepto: "Alquileres", importe: 24060 },
    ],
    tesoreria: { gastos: [], ingresos: [] },
    honorarios: {
      porcentajes: { cd: 40, ce: 30, bb: 30 },
      fases: [
        {
          nombre: "Proyecto",
          semanas: 10,
          lineas: [
            {
              rol: "Arquitecto",
              semanas: 10,
              diasSemana: 5,
              horasDia: 8,
              costeHora: 20,
            },
          ],
        },
      ],
    },
    propuesta: {
      exclusiones: "Exclusiones E2E",
      formaPago: "Pago por fases",
      validez: "Un mes",
      observaciones: "Observaciones E2E",
    },
  };
}

test("EX-13: equipo dorado, honorarios, guardado y recarga", async ({ page }) => {
  const errores: string[] = [];
  page.on("console", (mensaje) => {
    if (mensaje.type() === "error") {
      errores.push(mensaje.text());
    }
  });
  page.on("pageerror", (error) => errores.push(error.message));

  await entrar(page);
  await api(page, "PUT", "/api/economia", { economia: documentoDorado() });
  // La política (CE 25 / BB 10) fija el suelo y el mínimo dorados.
  await api(page, "POST", "/api/politica-precio", {
    ssPct: 0.35,
    fraccionDGSocios: 1 / 3,
    ce: 25,
    bb: 10,
  });

  await page.getByRole("link", { name: "Economía", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Economía", level: 2 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Equipo", exact: true }).click();

  // Cifras calculadas por el servidor con el equipo dorado.
  await expect(page.getByTestId("coste-hora")).toHaveText(/37,50\s*€\/h/);
  await expect(page.getByTestId("costes-directos")).toHaveText(/82\.500\s*€/);
  await expect(page.getByTestId("horas-directas")).toHaveText(/2\.200\s*h/);
  await expect(page.getByTestId("suelo-hora")).toHaveText(/50,00\s*€\/h/);
  await expect(page.getByTestId("minimo-hora")).toHaveText(/57,69\s*€\/h/);

  // La tabla muestra el tercio de los socios fuera del directo.
  const filaSocio = page.getByRole("row", { name: /Socio A/ });
  await expect(filaSocio).toContainText("60.000");
  await expect(filaSocio).toContainText("60.000");

  // Honorarios: CD 8.000, CE 30 %, BB 30 % → H 20.000.
  await page.getByRole("button", { name: "Honorarios", exact: true }).click();
  await expect(page.getByTestId("honorarios-total")).toHaveText(
    /20\.000,00\s*€/,
  );
  await expect(page.getByTestId("coste-directo")).toHaveText(/8\.000,00\s*€/);
  await expect(page.getByTestId("suelo-negociacion")).toHaveText(
    /14\.000,00\s*€/,
  );
  await page.getByRole("button", { name: "Calcular honorarios" }).click();
  await expect(page.getByTestId("honorarios-total")).toHaveText(
    /20\.000,00\s*€/,
  );

  // Propuesta: documento y vista previa separados, con contraste por bloques.
  await page.getByRole("button", { name: "Propuesta", exact: true }).click();
  await expect(page.getByText("Documento comercial")).toBeVisible();
  await expect(page.getByText("Vista previa")).toBeVisible();
  await expect(page.getByText(/Pago por fases/).first()).toBeVisible();

  // Editar, guardar y recargar: el documento vive en el servidor.
  await page.getByRole("button", { name: "Equipo", exact: true }).click();
  await page.getByLabel("bruto anual Socio A").fill("60001");
  await page.getByRole("button", { name: "Guardar plan" }).click();
  await expect(page.getByText(/Guardado/)).toBeVisible();

  await page.reload();
  await page.getByRole("button", { name: "Equipo", exact: true }).click();
  await expect(page.getByLabel("bruto anual Socio A")).toHaveValue("60001");
  await expect(page.getByTestId("coste-hora")).toHaveText(/37,50\s*€\/h/);

  expect(errores).toEqual([]);
});

test("EX-13: panel de precio con política, DSO y desviaciones", async ({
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
  await api(page, "PUT", "/api/economia", { economia: documentoDorado() });
  await api(page, "POST", "/api/politica-precio", {
    ssPct: 0.35,
    fraccionDGSocios: 1 / 3,
    ce: 25,
    bb: 10,
  });

  const marca = Date.now();
  const cliente = await api(page, "POST", "/api/oficina/clientes", {
    item: { nombre: `Cliente panel E2E ${marca}` },
  });
  const expediente = await api(page, "POST", "/api/oficina/expedientes", {
    item: {
      ref: `E13-${marca}`,
      titulo: `Obra panel E2E ${marca}`,
      estado: "en obra",
      clienteId: cliente.item.id,
      horasPrevistas: 10,
    },
  });
  await api(page, "POST", "/api/oficina/certificaciones", {
    item: {
      numero: `C1-${marca}`,
      fecha: isoHace(60),
      expedienteId: expediente.item.id,
      importe: 10000,
      estado: "cobrada",
      fechaEmision: isoHace(60),
      fechaCobro: isoHace(30),
    },
  });
  await api(page, "POST", "/api/oficina/certificaciones", {
    item: {
      numero: `C2-${marca}`,
      fecha: isoHace(45),
      expedienteId: expediente.item.id,
      importe: 5000,
      estado: "emitida",
      fechaEmision: isoHace(45),
    },
  });
  for (const hora of [
    { minutos: 600, expedienteId: expediente.item.id, fase: "obra" },
    { minutos: 300, expedienteId: expediente.item.id, fase: "mediciones" },
    { minutos: 120, tipo: "estructural", fase: "oficina" },
  ]) {
    await api(page, "POST", "/api/horas", hora);
  }
  await api(page, "POST", "/api/oficina/encargos", {
    item: {
      titulo: `Licitación panel E2E ${marca}`,
      estado: "lead",
      importe: 1000,
      probabilidad: 50,
      horasEstimadas: 10,
    },
  });
  await api(page, "POST", "/api/oficina/apuntes", {
    item: {
      fecha: isoHace(0),
      tipo: "ingreso",
      categoria: "Proyectos",
      concepto: `Factura panel E2E ${marca}`,
      importe: 5000,
    },
  });

  await page.getByRole("link", { name: "Economía", exact: true }).click();
  await page.getByRole("button", { name: "Precio", exact: true }).click();
  await page.getByRole("button", { name: "Actualizar panel" }).click();

  // horaCobrada = 10.000 € / 15 h directas = 666,67 €/h
  await expect(page.getByTestId("hora-cobrada")).toHaveText(/666,67\s*€\/h/);
  await expect(page.getByTestId("dso")).toHaveText(/30\s*días/);
  await expect(page.getByTestId("provision")).toHaveText(/5\.000,00\s*€/);
  await expect(page.getByTestId("concentracion")).toHaveText(/100,0\s*%/);
  await expect(page.getByTestId("coste-administracion")).toHaveText(
    /75,00\s*€/,
  );
  await expect(page.getByTestId("cargas-socio")).toContainText("Usuario E2E");
  await expect(page.getByRole("row", { name: /100%/ })).toBeVisible();
  await expect(page.getByRole("row", { name: /E13-/ })).toBeVisible();
  await expect(page.getByText("Previstas vs consumidas")).toBeVisible();

  expect(errores).toEqual([]);
});

test("EX-13: delineante recibe 403 con mensaje claro", async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errores: string[] = [];
  page.on("console", (mensaje) => {
    if (mensaje.type() !== "error") {
      return;
    }
    const texto = mensaje.text();
    const ubicacion = mensaje.location().url;
    // El 403 de rol es el comportamiento esperado y se comprueba en la UI.
    // El navegador lo anota como error de red; se excluye solo ese caso.
    if (
      texto.includes("status of 403") &&
      (texto.includes("/api/economia") || ubicacion.includes("/api/economia"))
    ) {
      return;
    }
    errores.push(texto);
  });
  page.on("pageerror", (error) => errores.push(error.message));

  await entrar(page, EMAIL_DELINEANTE);
  // Economía no aparece en el menú del delineante; entra por URL para
  // comprobar que el servidor sigue devolviendo el 403 y la UI lo explica.
  await expect(
    page.getByRole("link", { name: "Economía", exact: true }),
  ).toHaveCount(0);
  await page.goto("/oficina/economia");
  await expect(page.getByRole("alert")).toContainText(
    /No tienes acceso a Economía/,
  );
  await expect(page.getByText(/socio, estudio o gestor/)).toBeVisible();
  expect(errores).toEqual([]);

  await context.close();
});
