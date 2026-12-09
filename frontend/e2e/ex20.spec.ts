import { expect, test, type Page } from "@playwright/test";

/**
 * EX-20 · Organización Grok.
 *
 * No hay proveedor xAI/Grok ni LLM reales en este host: `start-backend.sh`
 * deja `XAI_*`, `ORG_*` y `LLM_*` sin definir. El ciclo real se prueba en su
 * degradación determinista (hechos y boletín sin búsquedas) y las respuestas
 * de la bandeja se interceptan en el navegador para los estados 409/403. Nunca
 * se habla con un proveedor externo.
 */

const EMAIL = "e2e@terralia.es";
const EMAIL_DELINEANTE = "e2e-delineante@terralia.es";
const PASSWORD = "e2e-password-123";

const DEPARTAMENTOS = [
  "secretaria",
  "gestion",
  "contable",
  "oportunidades",
  "proyectos",
  "normativa",
  "investigacion",
  "observatorio",
  "prensa",
  "oficina-bim",
];

function vigilarErrores(page: Page): string[] {
  const errores: string[] = [];
  page.on("console", (mensaje) => {
    if (mensaje.type() === "error") {
      errores.push(mensaje.text());
    }
  });
  page.on("pageerror", (error) => errores.push(error.message));
  return errores;
}

function erroresInesperados(errores: string[]): string[] {
  return errores.filter(
    (error) => !/Failed to load resource.*(403|409)/i.test(error),
  );
}

async function entrar(page: Page, email = EMAIL) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: /Hola,/ })).toBeVisible();
}

async function token(page: Page): Promise<string> {
  const valor = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  expect(valor).toBeTruthy();
  return valor as string;
}

async function api(
  page: Page,
  metodo: "GET" | "POST" | "PUT" | "DELETE",
  ruta: string,
  datos?: unknown,
  cabeceras: Record<string, string> = {},
) {
  return page.request.fetch(ruta, {
    method: metodo,
    headers: {
      Authorization: `Bearer ${await token(page)}`,
      ...cabeceras,
    },
    data: datos,
  });
}

async function apiOk(
  page: Page,
  metodo: "GET" | "POST" | "PUT",
  ruta: string,
  datos?: unknown,
) {
  const respuesta = await api(page, metodo, ruta, datos);
  expect(respuesta.ok(), `${metodo} ${ruta}: ${await respuesta.text()}`).toBe(
    true,
  );
  return respuesta.json();
}

async function abrirOrganizacion(page: Page) {
  await page.goto("/oficina/organizacion");
  await expect(page.getByTestId("organizacion-page")).toBeVisible();
}

async function sembrar(page: Page, sufijo: string) {
  const expediente = await apiOk(page, "POST", "/api/oficina/expedientes", {
    item: {
      ref: `ORG-${sufijo}`,
      titulo: `Expediente organización ${sufijo}`,
      estado: "en obra",
      municipio: "Vélez-Málaga",
    },
  });
  const expedienteId = expediente.item.id as string;
  await apiOk(page, "POST", "/api/oficina/tareas", {
    item: {
      titulo: `Tarea base ${sufijo}`,
      estado: "pendiente",
      expedienteId,
    },
  });
  await apiOk(page, "POST", "/api/oficina/actas", {
    item: {
      fecha: "2026-09-01",
      expedienteId,
      tipo: "seguimiento",
      resumen: "Acuerdos de la visita",
    },
  });
  return expedienteId;
}

test("EX-20: ciclo real sin LLM, boletín, cadencia con traza y detalle", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  await sembrar(page, String(Date.now()));
  await abrirOrganizacion(page);

  await expect(page.getByTestId("motor-estado")).toContainText(
    "Sin modelo",
  );
  await expect(page.getByTestId("motor-estado")).toContainText("sin Grok");
  for (const departamento of DEPARTAMENTOS) {
    await expect(page.getByTestId(`departamento-${departamento}`)).toBeVisible();
  }

  await page.getByTestId("btn-ciclo").click();
  // El ciclo corre en segundo plano: se refresca con el botón para que la
  // prueba no dependa de los temporizadores del navegador headless.
  await expect(async () => {
    await page.getByTestId("btn-refrescar").click();
    await expect(page.getByTestId("estado-ciclo")).toContainText("último ciclo");
  }).toPass({ timeout: 30_000 });
  await expect(page.getByTestId("boletin-texto")).toContainText("Bandeja:", {
    timeout: 30_000,
  });

  // Cadencia: el clic humano deja traza y la vista la muestra.
  const subir = page.getByTestId("btn-cadencia-subir-Panel-riesgos");
  await expect(subir).toBeVisible();
  await subir.click();
  await expect(page.getByTestId("mensaje-organizacion")).toContainText(
    "Cadencia",
  );
  await expect(page.getByTestId("cadencia-historial")).toContainText("Usuario E2E");

  // Detalle del último ciclo: una fila por departamento y sin búsqueda externa.
  await expect(page.getByTestId("ciclo-detalle")).toContainText(
    "sin búsqueda externa",
  );
  await expect(page.getByTestId("ciclo-detalle")).toContainText("secretaria");

  expect(erroresInesperados(errores)).toEqual([]);
});

test("EX-20: bandeja aplicar/descartar, 409 de ciclo en curso y 403 de rol", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const sufijo = String(Date.now());
  await sembrar(page, sufijo);
  await abrirOrganizacion(page);

  const propuestaPendiente = {
    id: "11111111-1111-4111-8111-111111111111",
    departamento: "oportunidades",
    col: "tareas",
    item: { titulo: "Propuesta interceptada", expedienteId: null },
    estado: "pendiente",
    creadoEn: "2026-10-09T08:00:00Z",
  };
  const propuestaDescartada = {
    ...propuestaPendiente,
    id: "22222222-2222-4222-8222-222222222222",
    item: { titulo: "Propuesta a descartar" },
  };

  await page.route("**/api/organizacion", async (ruta) => {
    if (ruta.request().method() !== "GET") {
      await ruta.continue();
      return;
    }
    const respuesta = await ruta.fetch();
    const datos = (await respuesta.json()) as Record<string, unknown>;
    datos.bandeja = [propuestaPendiente, propuestaDescartada];
    datos.metricas = {
      skills: [],
      avisos: [],
      aprendizajes: [],
      progreso: { decididas: 0, objetivo: 10, texto: "llevas 0 decisiones" },
      delCopiloto: {},
    };
    await ruta.fulfill({ response: respuesta, json: datos });
  });
  await page.route("**/api/organizacion/bandeja/*", async (ruta) => {
    const cuerpo = ruta.request().postDataJSON() as { accion?: string };
    await ruta.fulfill({
      json: {
        ok: true,
        propuesta: {
          ...propuestaPendiente,
          estado: cuerpo.accion === "aplicar" ? "aplicada" : "descartada",
          decididoPor: "Usuario E2E",
        },
      },
    });
  });
  await page.route("**/api/organizacion/ciclo", async (ruta) => {
    await ruta.fulfill({
      status: 409,
      json: { ok: false, error: "CICLO_EN_CURSO" },
    });
  });

  await page.reload();
  await expect(page.getByTestId("organizacion-page")).toBeVisible();
  await expect(
    page.getByTestId(`propuesta-${propuestaPendiente.id}`),
  ).toBeVisible();
  await page.getByTestId(`btn-aplicar-${propuestaPendiente.id}`).click();
  await expect(page.getByTestId("mensaje-organizacion")).toContainText(
    "Aplicada",
  );
  await page.getByTestId(`btn-descartar-${propuestaDescartada.id}`).click();
  await expect(page.getByTestId("mensaje-organizacion")).toContainText(
    "Descartada",
  );

  await page.getByTestId("btn-ciclo").click();
  await expect(page.getByTestId("error-organizacion")).toContainText(
    "ciclo en curso",
  );

  // El rol delineante recibe 403 del servidor (la UI no muestra el botón).
  const sesion = await page.request.post("/api/auth/login", {
    data: { email: EMAIL_DELINEANTE, password: PASSWORD },
  });
  expect(sesion.ok()).toBe(true);
  const { access_token: tokenDelineante } = await sesion.json();
  const respuesta = await page.request.post("/api/organizacion/ciclo", {
    headers: { Authorization: `Bearer ${tokenDelineante}` },
    data: {},
  });
  expect(respuesta.status()).toBe(403);
  expect((await respuesta.json()).error).toBe("SOLO_ESTUDIO_TITULAR");

  expect(erroresInesperados(errores)).toEqual([]);
});

test("EX-20: sin Grok el ciclo sigue con hechos y el boletín determinista", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  await sembrar(page, `deg-${Date.now()}`);
  await abrirOrganizacion(page);

  await page.getByTestId("btn-ciclo-dep-secretaria").click();
  await expect(page.getByTestId("estado-ciclo")).toContainText("último ciclo", {
    timeout: 30_000,
  });
  await expect(page.getByTestId("boletin-texto")).toContainText("Bandeja:");
  await expect(page.getByTestId("motor-estado")).toContainText("sin Grok");

  expect(erroresInesperados(errores)).toEqual([]);
});
