import { expect, test, type Page } from "@playwright/test";

/**
 * EX-17 · copiloto de skills.
 *
 * No hay clave LLM real en este host: en el camino con propuestas **todo**
 * `/api/ia/skill` se intercepta en el navegador y la siembra se hace por la
 * API autenticada dentro del propio spec (`seed_e2e.py` no cambia). El segundo
 * test ejecuta una skill contra el backend real: sin `LLM_API_KEY` responde
 * 200 con hechos deterministas y aviso. El tercero fija el 403 de un rol
 * vetado (delineante en Economía).
 */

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

async function token(page: Page): Promise<string> {
  const valor = await page.evaluate(() =>
    localStorage.getItem("terralia_access_token"),
  );
  expect(valor).toBeTruthy();
  return valor as string;
}

async function api(
  page: Page,
  metodo: "GET" | "POST" | "PUT",
  ruta: string,
  datos?: unknown,
) {
  const respuesta = await page.request.fetch(ruta, {
    method: metodo,
    headers: { Authorization: `Bearer ${await token(page)}` },
    data: datos,
  });
  expect(respuesta.ok(), `${metodo} ${ruta}: ${await respuesta.text()}`).toBe(
    true,
  );
  return respuesta.json();
}

async function crear(page: Page, coleccion: string, item: unknown) {
  return (
    await api(page, "POST", `/api/oficina/${coleccion}`, { item })
  ).item;
}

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

async function abrirCopiloto(page: Page, vista: string) {
  await page.goto("/oficina/copiloto");
  await page.getByLabel("Vista").selectOption(vista);
}

test("EX-17: intercepta la skill, pinta hechos/texto y aplica o descarta propuestas", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const sufijo = Date.now();
  const tituloAplicar = `Tarea E2E aplicar ${sufijo}`;
  const tituloDescartar = `Tarea E2E descartar ${sufijo}`;

  let cuerpoRecibido: Record<string, unknown> | null = null;
  await page.route("**/api/ia/skill", async (ruta) => {
    cuerpoRecibido = ruta.request().postDataJSON() as Record<string, unknown>;
    await ruta.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        vista: "Panel",
        skill: "parte-dia",
        nombre: "Parte del día ⇢",
        salida: "propuesta",
        col: "tareas",
        hechos: [
          "1 tarea vencida · 3.000 € pendientes de cobro",
          "1 trámite con más de 60 días desde la solicitud",
        ],
        fecha: "2026-10-23",
        llm: true,
        modelo: "modelo-e2e",
        texto:
          "Texto en plano con <script>window.__ex17Script=1</script> y **sin** markdown ejecutado.",
        propuesta: [
          {
            titulo: tituloAplicar,
            vence: "2030-01-15",
            estado: "pendiente",
            origen: "ia-propuesta",
          },
          {
            titulo: tituloDescartar,
            vence: "2030-01-16",
            estado: "pendiente",
            origen: "ia-propuesta",
          },
        ],
        descartados: 1,
        aviso: null,
      }),
    });
  });

  await abrirCopiloto(page, "Panel");
  await page.getByRole("button", { name: "Parte del día ⇢" }).click();
  await page.getByRole("button", { name: "Ejecutar" }).click();

  await expect(page.getByTestId("copiloto-hechos")).toContainText(
    "3.000 € pendientes de cobro",
  );
  await expect(page.getByTestId("copiloto-texto")).toContainText(
    "<script>window.__ex17Script=1</script>",
  );
  expect(await page.evaluate(() => (window as unknown as { __ex17Script?: number }).__ex17Script)).toBeUndefined();

  expect(cuerpoRecibido).not.toBeNull();
  const enviado = cuerpoRecibido as Record<string, unknown>;
  expect(enviado.vista).toBe("Panel");
  expect(enviado.skill).toBe("parte-dia");
  expect(enviado).not.toHaveProperty("contextoNavegador");
  expect(enviado).not.toHaveProperty("datos");
  expect(enviado).not.toHaveProperty("items");
  expect(enviado).not.toHaveProperty("asiento_id");
  expect(enviado).not.toHaveProperty("asientoId");

  // Aplicar la primera propuesta: usa el CRUD existente de oficina.
  await page.getByRole("button", { name: "Aplicar" }).first().click();
  await expect(page.getByText(/Tarea creada/i)).toBeVisible();

  // Descartar la segunda: no llama al servidor.
  await page.getByRole("button", { name: "Descartar" }).first().click();
  await expect(page.getByText(tituloDescartar)).toHaveCount(0);

  const tareas = (await api(page, "GET", "/api/oficina/tareas")).items as Array<
    Record<string, unknown>
  >;
  expect(tareas.some((tarea) => tarea.titulo === tituloAplicar)).toBe(true);
  expect(tareas.some((tarea) => tarea.titulo === tituloDescartar)).toBe(false);

  expect(errores).toEqual([]);
});

test("EX-17: sin LLM devuelve hechos deterministas y aviso", async ({ page }) => {
  await entrar(page);
  const sufijo = Date.now();
  const cliente = await crear(page, "clientes", {
    nombre: `Cliente E2E copiloto ${sufijo}`,
    email: "cliente-e2e@example.es",
    telefono: "600000000",
  });
  const expediente = await crear(page, "expedientes", {
    ref: `2026-E2E-${sufijo}`,
    titulo: "Rehabilitación E2E",
    clienteId: cliente.id,
    estado: "en obra",
    honorarios: 20000,
  });
  await crear(page, "certificaciones", {
    numero: "E2E-1",
    fecha: "2020-01-01",
    expedienteId: expediente.id,
    importe: 3000,
    estado: "emitida",
  });
  await crear(page, "tareas", {
    titulo: "Tarea vencida E2E",
    vence: "2020-01-01",
    estado: "pendiente",
    expedienteId: expediente.id,
  });
  await crear(page, "licencias", {
    expedienteId: expediente.id,
    tramite: "obra menor",
    estado: "presentada",
    fechaSolicitud: "2020-01-01",
  });

  await abrirCopiloto(page, "Certificaciones");
  await page.getByRole("button", { name: "Control de cobros ⇢" }).click();
  await page.getByRole("button", { name: "Ejecutar" }).click();

  await expect(page.getByTestId("copiloto-hechos")).toContainText(
    "Pendiente de cobro:",
  );
  await expect(page.getByTestId("copiloto-hechos")).toContainText(
    "certificaciones emitidas",
  );
  // Los hechos son de todo el asiento y otros specs pueden haber dejado más
  // certificaciones: se fija el tramo de la sembrada (fecha 2020), no el total.
  await expect(page.getByTestId("copiloto-hechos")).toContainText(">90 d 3.000");
  await expect(page.getByTestId("copiloto-aviso")).toContainText(
    "LLM no configurado",
  );
  await expect(page.getByTestId("copiloto-estado")).toContainText(
    "solo hechos calculados",
  );
});

test("EX-17: delineante recibe un 403 claro en Economía", async ({ page }) => {
  await entrar(page, EMAIL_DELINEANTE);
  await page.goto("/oficina/copiloto?vista=Economia");
  await expect(page.getByRole("alert")).toContainText(
    "No tienes acceso a esta vista",
  );
  await expect(page.getByRole("alert")).toContainText("ROL_SIN_ACCESO");
});
