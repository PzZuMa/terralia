import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * EX-19 · UrbaLex y evidencias.
 *
 * No hay sidecar UrbaLex, Paperless, Gotenberg ni Terral reales en este host.
 * El E2E intercepta **todas** las rutas externas de UrbaLex en el navegador y
 * usa el backend real para las evidencias (PostgreSQL/RLS), de modo que se
 * prueban de verdad el guardado, la revisión derivada, el dossier, el gate
 * humano y el archivo no configurado (501). `start-backend.sh` deja las
 * variables externas sin definir para que la degradación sea determinista.
 */

const EMAIL = "e2e@terralia.es";
const PASSWORD = "e2e-password-123";

const NORMA = "BOE-A-2021-20916";
const EVIDENCIA_ID = "BOE-A-2021-20916:art-72";
const TEXTO_EVIDENCIA =
  "Las actuaciones en suelo rústico requieren título habilitante urbanístico del municipio competente.";
const CIERRE = "Requiere revisión por el arquitecto responsable.";
const URL_BOE = "https://www.boe.es/buscar/act.php?id=BOE-A-2021-20916";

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
    (error) =>
      !/Failed to load resource.*(501|503)/i.test(error) &&
      // La vista del certificado usa un iframe sandbox: bloquear scripts en
      // `about:srcdoc` es el comportamiento buscado, no un fallo de la app.
      !/Blocked script execution in 'about:srcdoc'.*sandboxed/i.test(error),
  );
}

async function entrar(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email y contraseña" }).click();
  await page.getByLabel("Email", { exact: true }).fill(EMAIL);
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
  const respuesta = await page.request.fetch(ruta, {
    method: metodo,
    headers: {
      Authorization: `Bearer ${await token(page)}`,
      ...cabeceras,
    },
    data: datos,
  });
  return respuesta;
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

interface Semilla {
  proyectoId: string;
  expedienteId: string;
}

async function sembrar(page: Page, sufijo: string): Promise<Semilla> {
  const proyecto = await apiOk(page, "POST", "/api/proyectos", {
    nombre: `Obra E2E normativa ${sufijo}`,
  });
  const proyectoId = proyecto.proyecto.id as string;
  const expediente = await apiOk(page, "POST", "/api/oficina/expedientes", {
    item: {
      ref: `NORM-${sufijo}`,
      titulo: `Expediente normativa ${sufijo}`,
    },
  });
  const expedienteId = expediente.item.id as string;
  await apiOk(page, "PUT", `/api/oficina/expedientes/${expedienteId}`, {
    item: { obraId: proyectoId },
  });
  return { proyectoId, expedienteId };
}

function respuestaConsulta(abstencion: boolean) {
  return {
    ok: true,
    pregunta_original: "¿Qué actuaciones se permiten en suelo rústico?",
    pregunta_usada: "¿Qué actuaciones se permiten en suelo rústico?",
    normalizada: false,
    abstencion,
    resultado: {
      status: abstencion ? "abstained" : "ok",
      result_type: abstencion ? "abstained" : "norma",
      confidence: abstencion ? 0 : 0.91,
      answer: abstencion
        ? "No hay evidencia suficiente en el corpus."
        : "Consulta recuperada de forma extractiva.",
      reason: null,
      warnings: [],
      guardrails: [],
      verification: { estado: "VERIFICADO_OFICIAL" },
      primary_evidence: abstencion
        ? []
        : [
            {
              evidence_id: EVIDENCIA_ID,
              title: "Ley 7/2021, art. 72",
              document: "LISTA",
              locator: "art. 72",
              excerpt: TEXTO_EVIDENCIA,
              source_url: URL_BOE,
              norm_id: NORMA,
              article: "72",
            },
          ],
      abstencion,
    },
    respuesta: abstencion
      ? null
      : {
          citacion_valida: true,
          texto: `Las actuaciones en suelo rústico requieren título habilitante [${EVIDENCIA_ID}].\n\n${CIERRE}`,
          citas: [EVIDENCIA_ID],
          urls: { [EVIDENCIA_ID]: URL_BOE },
        },
    aviso: null,
  };
}

interface Interceptacion {
  forzarPendiente: (valor: boolean) => void;
}

async function interceptarUrbaLex(page: Page): Promise<Interceptacion> {
  let forzarPendiente = false;

  await page.route("**/api/urbalex/health", (ruta) =>
    ruta.fulfill({
      json: {
        ok: true,
        estado: "disponible",
        version: "1.4.2",
        release: "2026.10",
      },
    }),
  );
  await page.route("**/api/urbalex/official/norms", (ruta) =>
    ruta.fulfill({
      json: {
        ok: true,
        norms: [
          { id: NORMA, name: "Ley 7/2021, de impulso para la sostenibilidad" },
        ],
      },
    }),
  );
  await page.route("**/api/urbalex/consulta", async (ruta) => {
    const cuerpo = ruta.request().postDataJSON() as { q?: string };
    const abstencion = /absten|sin evidencia/i.test(cuerpo.q ?? "");
    await ruta.fulfill({ json: respuestaConsulta(abstencion) });
  });
  await page.route("**/api/enlaces/urbalex", (ruta) =>
    ruta.fulfill({ json: { ok: true, url: "https://urbalex.example/" } }),
  );
  await page.route("**/api/evidencias**", async (ruta: Route) => {
    if (ruta.request().method() !== "GET") {
      await ruta.continue();
      return;
    }
    const respuesta = await ruta.fetch();
    if (!forzarPendiente) {
      await ruta.fulfill({ response: respuesta });
      return;
    }
    const datos = (await respuesta.json()) as {
      evidencias: Array<Record<string, unknown>>;
    };
    datos.evidencias = (datos.evidencias ?? []).map((evidencia, indice) =>
      indice === 0
        ? { ...evidencia, revision_efectiva: "pendiente_revision" }
        : evidencia,
    );
    await ruta.fulfill({ json: datos });
  });

  return {
    forzarPendiente: (valor: boolean) => {
      forzarPendiente = valor;
    },
  };
}

async function abrirNormativa(page: Page, expedienteId: string) {
  await page.goto(`/oficina/normativa?expedienteId=${expedienteId}`);
  await expect(page.getByTestId("normativa-page")).toBeVisible();
  await expect(page.getByTestId("expediente-activo")).toHaveValue(expedienteId);
}

test("EX-19: consulta, fuentes, abstención, guardado, revisión, dossier y gate", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const sufijo = Date.now();
  const semilla = await sembrar(page, String(sufijo));
  const interceptacion = await interceptarUrbaLex(page);
  await abrirNormativa(page, semilla.expedienteId);

  await expect(page.getByTestId("urbalex-estado")).toContainText("Servicio activo");

  // Consulta normal: fuentes visibles y respuesta con cita.
  await page.getByTestId("consulta-q").fill("¿Qué actuaciones se permiten en suelo rústico?");
  await page.getByTestId("btn-consultar").click();
  await expect(page.getByTestId("consulta-resultado")).toContainText(
    "Las actuaciones en suelo rústico",
  );
  await expect(page.getByTestId("consulta-fuentes")).toContainText("art. 72");
  await expect(page.getByTestId("consulta-fuentes")).toContainText(NORMA);

  // Abstención explícita: no se inventa texto.
  await page.getByTestId("consulta-q").fill("consulta sin evidencia suficiente");
  await page.getByTestId("btn-consultar").click();
  await expect(page.getByTestId("consulta-abstencion")).toContainText(
    "abstiene",
  );

  // Guardado real en PostgreSQL.
  await page.getByTestId("consulta-q").fill("¿Qué actuaciones se permiten en suelo rústico?");
  await page.getByTestId("btn-consultar").click();
  interceptacion.forzarPendiente(true);
  await page.getByTestId("btn-guardar-evidencia").click();
  await expect(page.getByTestId("btn-guardar-evidencia")).toContainText(
    "Guardada",
  );
  const listado = await apiOk(
    page,
    "GET",
    `/api/evidencias?expedienteId=${semilla.expedienteId}`,
  );
  const evidencia = listado.evidencias[0] as Record<string, unknown>;
  const evidenciaId = evidencia.id as string;
  expect(evidencia.tipo).toBe("consulta");
  expect(evidencia.expedienteId).toBe(semilla.expedienteId);

  // Enlace condicional desde el expediente a la última consulta citada.
  await page.goto("/oficina/expedientes");
  const enlace = page.getByTestId(`ultima-consulta-${semilla.expedienteId}`);
  await expect(enlace).toBeVisible();
  await expect(enlace).toContainText("suelo rústico");
  await enlace.click();
  await expect(page).toHaveURL(/\/oficina\/normativa\?expedienteId=/);

  // Revisión derivada (el corpus cambió): se marca revisada.
  await page.getByTestId("tab-evidencias").click();
  await expect(page.getByTestId("evidencias-lista")).toBeVisible();
  await expect(page.getByTestId(`evidencia-${evidenciaId}`)).toContainText(
    "revisar: el corpus cambió",
  );
  interceptacion.forzarPendiente(false);
  await page.getByTestId(`btn-revisada-${evidenciaId}`).click();
  await expect(page.getByTestId("mensaje-evidencias")).toContainText(
    "marcada como revisada",
  );
  await expect(page.getByTestId(`evidencia-${evidenciaId}`)).toContainText(
    "revisada",
  );

  // Dossier: se añade y el servidor lo persiste.
  await page.getByTestId(`btn-dossier-${evidenciaId}`).click();
  await expect(page.getByTestId("mensaje-evidencias")).toContainText(
    "añadida al dossier",
  );
  const conDossier = await apiOk(
    page,
    "GET",
    `/api/evidencias?expedienteId=${semilla.expedienteId}`,
  );
  expect(conDossier.evidencias[0].dossier).toBe(true);

  // Gate humano: sin X-Confirmar el backend responde 428 y no borra.
  const sinGate = await api(page, "DELETE", `/api/evidencias/${evidenciaId}`);
  expect(sinGate.status()).toBe(428);
  expect((await apiOk(page, "GET", `/api/evidencias?expedienteId=${semilla.expedienteId}`))
    .evidencias).toHaveLength(1);

  // Borrado confirmado desde la UI (envía X-Confirmar: SI).
  await page.getByTestId(`btn-borrar-${evidenciaId}`).click();
  await page.getByTestId(`btn-confirmar-borrado-${evidenciaId}`).click();
  await expect(page.getByTestId("mensaje-evidencias")).toContainText(
    "Evidencia borrada",
  );
  await expect(page.getByTestId("evidencias-vacio")).toBeVisible();

  await page.unroute("**/api/urbalex/consulta");
  expect(erroresInesperados(errores)).toEqual([]);
});

test("EX-19: sin sidecar, el estado y la consulta se degradan sin inventar", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const sufijo = Date.now();
  const semilla = await sembrar(page, `deg-${sufijo}`);
  await abrirNormativa(page, semilla.expedienteId);

  await expect(page.getByTestId("urbalex-estado")).toContainText(
    "Servicio no disponible",
  );
  await page.getByTestId("consulta-q").fill("¿Qué actuaciones se permiten?");
  await page.getByTestId("btn-consultar").click();
  await expect(page.getByRole("alert")).toContainText("no está configurado");
  await expect(page.getByTestId("consulta-fuentes")).toHaveCount(0);
  await expect(page.getByTestId("consulta-abstencion")).toHaveCount(0);

  expect(erroresInesperados(errores)).toEqual([]);
});

test("EX-19: certificado, vista sandbox y archivo 501 sin Paperless", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const sufijo = Date.now();
  const semilla = await sembrar(page, `cert-${sufijo}`);
  const certificadoId = "0123456789abcdef0123456789abcdef";
  const htmlCertificado =
    "<html><body><h1>Certificado documental</h1><p>Comprobación de vigencia.</p></body></html>";

  await page.route("**/api/urbalex/health", (ruta) =>
    ruta.fulfill({
      json: {
        ok: true,
        estado: "disponible",
        version: "1.4.2",
        release: "2026.10",
      },
    }),
  );
  await page.route("**/api/urbalex/official/norms", (ruta) =>
    ruta.fulfill({
      json: { ok: true, norms: [{ id: NORMA, name: "Ley 7/2021" }] },
    }),
  );
  await page.route("**/api/urbalex/official/certificates", (ruta) =>
    ruta.fulfill({
      json: {
        ok: true,
        certificate_id: certificadoId,
        status: "vigente",
        verification: "official_norm",
        checked_at: "2026-10-21T09:31:00Z",
        warnings: ["No es certificación administrativa."],
      },
    }),
  );
  await page.route("**/api/urbalex/certificates/**", (ruta) =>
    ruta.fulfill({
      status: 200,
      contentType: "text/html; charset=utf-8",
      body: htmlCertificado,
    }),
  );
  await page.route("**/api/enlaces/urbalex", (ruta) =>
    ruta.fulfill({ json: { ok: true, url: "https://urbalex.example/" } }),
  );

  await abrirNormativa(page, semilla.expedienteId);
  await page.getByTestId("tab-certificados").click();
  await page.getByTestId("certificado-norma").selectOption(NORMA);
  await page.getByTestId("btn-certificado").click();
  await expect(page.getByTestId("certificado-resultado")).toContainText(
    certificadoId,
  );
  await expect(page.getByTestId("certificado-resultado")).toContainText(
    "No es certificación administrativa",
  );
  await page.getByTestId("btn-certificado-html").click();
  const marco = page.frameLocator('[data-testid="certificado-html"]');
  await expect(marco.getByText("Certificado documental")).toBeVisible();

  await page.getByTestId("btn-guardar-certificado").click();
  await expect(page.getByTestId("btn-guardar-certificado")).toContainText(
    /guardada/i,
  );
  await page.getByTestId("tab-evidencias").click();
  const filas = page.getByTestId("evidencias-lista");
  await expect(filas).toContainText("certificado");
  const botonArchivar = page.locator('[data-testid^="btn-archivar-"]').first();
  await botonArchivar.click();
  await expect(page.getByRole("alert")).toContainText("Paperless");
  await expect(page.getByRole("alert")).toContainText("Gotenberg");

  expect(erroresInesperados(errores)).toEqual([]);
});

test("EX-19: vigencia derogada y jurisprudencia con cobertura limitada", async ({
  page,
}) => {
  const errores = vigilarErrores(page);
  await entrar(page);
  const sufijo = Date.now();
  const semilla = await sembrar(page, `vig-${sufijo}`);

  await page.route("**/api/urbalex/health", (ruta) =>
    ruta.fulfill({
      json: {
        ok: true,
        estado: "disponible",
        version: "1.4.2",
        release: "2026.10",
      },
    }),
  );
  await page.route("**/api/urbalex/official/norms", (ruta) =>
    ruta.fulfill({
      json: {
        ok: true,
        norms: [
          { id: "BOE-A-2003-811", name: "Ley 7/2002 (LOUA)" },
        ],
      },
    }),
  );
  await page.route("**/api/urbalex/official/verify/**", (ruta) =>
    ruta.fulfill({
      json: {
        ok: true,
        title: "Ley 7/2002 (LOUA)",
        verification: "official_norm_derogated",
        status_: "derogada",
        derogada: true,
        checked_at: "2026-10-21T09:30:00Z",
        metadata: {},
        affectations: ["Disposición derogatoria única"],
        article_text: "Texto del precepto",
        warnings: ["El BOE publica esta disposición como DEROGADA."],
      },
    }),
  );
  await page.route("**/api/urbalex/chat_decide**", (ruta) =>
    ruta.fulfill({
      json: {
        ok: true,
        status: "ok",
        result_type: "jurisprudencia",
        confidence: 0.6,
        answer: "Resolución de muestra.",
        reason: null,
        warnings: [],
        guardrails: [],
        verification: null,
        primary_evidence: [
          {
            evidence_id: "CENDOJ:1",
            title: "STS 100/2026",
            locator: "FJ 2",
            excerpt: "Sobre licencias urbanísticas.",
            source_url: "https://www.poderjudicial.es/",
          },
        ],
        abstencion: false,
      },
    }),
  );
  await page.route("**/api/enlaces/urbalex", (ruta) =>
    ruta.fulfill({ json: { ok: true, url: "https://urbalex.example/" } }),
  );

  await abrirNormativa(page, semilla.expedienteId);
  await page.getByTestId("tab-vigencia").click();
  await page.getByTestId("vigencia-norma").selectOption("BOE-A-2003-811");
  await page.getByTestId("btn-vigencia").click();
  await expect(page.getByTestId("vigencia-resultado")).toContainText("DEROGADA");
  await expect(page.getByTestId("vigencia-panel")).toContainText(
    "no acredita cumplimiento urbanístico",
  );

  await page.getByTestId("tab-jurisprudencia").click();
  await expect(page.getByTestId("jurisprudencia-panel")).toContainText(
    "Cobertura limitada",
  );
  await page.getByTestId("btn-jurisprudencia").click();
  await expect(page.getByTestId("jurisprudencia-resultado")).toContainText(
    "STS 100/2026",
  );

  expect(erroresInesperados(errores)).toEqual([]);
});
