import { expect, test, type Page } from "@playwright/test";

import { entrar, entrarPlataforma, vigilarConsola } from "./soporte";

/**
 * EX-24 · Canario de navegación.
 *
 * Recorre una a una las 25 rutas protegidas del Layout con el gestor del
 * asiento sintético. Falla si una vista no pinta su cabecera o si aparece
 * **cualquier** `console.error` o `pageerror`; no hay allowlist.
 *
 * Normativa consulta al montar tres rutas de un sidecar opcional. Aquí se
 * interceptan con respuestas deterministas de servicio activo; la degradación
 * real sin sidecar (503/501) se prueba en `ex19.spec.ts`. El resto de vistas
 * hablan con el backend real de test.
 */

interface Vista {
  nombre: string;
  ruta: string;
  titulo: string | RegExp;
  /** Elemento que confirma que la consulta de datos terminó. */
  listo: (page: Page) => Promise<void>;
}

const tablaOVacio = async (page: Page) => {
  await expect(
    page
      .getByRole("table")
      .or(page.getByText(/Todavía no hay registros\./))
      .first(),
  ).toBeVisible();
};

const VISTAS: Vista[] = [
  {
    nombre: "Panel",
    ruta: "/oficina",
    titulo: /Hola,/,
    listo: async (page) => {
      await expect(
        page.getByRole("heading", { name: "Panel de la oficina" }),
      ).toBeVisible();
    },
  },
  {
    nombre: "Clientes",
    ruta: "/oficina/clientes",
    titulo: "Clientes",
    listo: tablaOVacio,
  },
  {
    nombre: "Encargos",
    ruta: "/oficina/encargos",
    titulo: "Encargos",
    listo: tablaOVacio,
  },
  {
    nombre: "Peritaciones",
    ruta: "/oficina/peritaciones",
    titulo: "Peritaciones",
    listo: tablaOVacio,
  },
  {
    nombre: "Expedientes",
    ruta: "/oficina/expedientes",
    titulo: "Expedientes",
    listo: tablaOVacio,
  },
  {
    nombre: "Ordenes",
    ruta: "/oficina/ordenes",
    titulo: "Órdenes DF",
    listo: tablaOVacio,
  },
  {
    nombre: "Certificaciones",
    ruta: "/oficina/certificaciones",
    titulo: "Certificaciones",
    listo: tablaOVacio,
  },
  {
    nombre: "Actas",
    ruta: "/oficina/actas",
    titulo: "Actas",
    listo: tablaOVacio,
  },
  {
    nombre: "Licencias",
    ruta: "/oficina/licencias",
    titulo: "Licencias",
    listo: tablaOVacio,
  },
  {
    nombre: "Tareas",
    ruta: "/oficina/tareas",
    titulo: "Tareas",
    listo: async (page) => {
      await expect(
        page.getByRole("region", { name: "Columna Pendiente" }),
      ).toBeVisible();
    },
  },
  {
    nombre: "Economia",
    ruta: "/oficina/economia",
    titulo: "Economía",
    listo: async (page) => {
      await expect(
        page.getByRole("button", { name: "Honorarios", exact: true }),
      ).toBeVisible();
    },
  },
  {
    nombre: "Horas",
    ruta: "/oficina/horas",
    titulo: "Horas",
    listo: async (page) => {
      await expect(
        page
          .getByRole("table")
          .or(page.getByText("Todavía no hay horas imputadas."))
          .first(),
      ).toBeVisible();
    },
  },
  {
    nombre: "Diario",
    ruta: "/oficina/diario",
    titulo: "Diario de obra",
    listo: async (page) => {
      await expect(
        page
          .getByText("Todavía no hay entradas en el diario.")
          .or(page.locator("section[aria-label^='Diario de ']"))
          .first(),
      ).toBeVisible();
    },
  },
  {
    nombre: "Normativa",
    ruta: "/oficina/normativa",
    titulo: "Normativa urbanística",
    listo: async (page) => {
      await expect(page.getByTestId("urbalex-estado")).toContainText(
        "Servicio activo",
      );
    },
  },
  {
    nombre: "Lecciones",
    ruta: "/oficina/lecciones",
    titulo: "Lecciones aprendidas",
    listo: tablaOVacio,
  },
  {
    nombre: "Estudio",
    ruta: "/oficina/estudio",
    titulo: "Datos del estudio",
    listo: async (page) => {
      await expect(
        page.getByRole("button", { name: "Guardar datos del estudio" }),
      ).toBeVisible();
    },
  },
  {
    nombre: "DatosEstudio",
    ruta: "/oficina/datos-estudio",
    titulo: "Datos del estudio · formularios",
    listo: async (page) => {
      await expect(
        page.getByRole("heading", { name: "Diagnóstico", exact: true }),
      ).toBeVisible();
    },
  },
  {
    nombre: "Vigilancia",
    ruta: "/oficina/vigilancia",
    titulo: "Vigilancia",
    listo: async (page) => {
      await expect(
        page
          .getByText("Ninguna empresa ha empezado todavía el diagnóstico.")
          .or(page.getByRole("article"))
          .first(),
      ).toBeVisible();
    },
  },
  {
    nombre: "Perfil",
    ruta: "/oficina/perfil",
    titulo: "Perfil",
    listo: async (page) => {
      await expect(
        page.getByRole("heading", { name: "Datos personales" }),
      ).toBeVisible();
    },
  },
  {
    nombre: "Organizacion",
    ruta: "/oficina/organizacion",
    titulo: "Organización del estudio",
    listo: async (page) => {
      await expect(
        page.getByTestId("btn-ciclo"),
      ).toBeVisible();
    },
  },
  {
    nombre: "Apuntes",
    ruta: "/oficina/apuntes",
    titulo: "Apuntes",
    listo: tablaOVacio,
  },
  {
    nombre: "ActaEvaluacion",
    ruta: "/oficina/acta-evaluacion",
    titulo: "Acta de evaluación",
    listo: async (page) => {
      await expect(
        page
          .getByText("Todavía no hay consultas registradas.")
          .or(page.locator("ul.divide-y li"))
          .first(),
      ).toBeVisible();
    },
  },
  {
    nombre: "Mesa",
    ruta: "/oficina/mesa",
    titulo: "Mesa de obra",
    listo: async (page) => {
      await expect(
        page
          .getByText("Todavía no hay proyectos en tu asiento.")
          .or(page.locator("aside ul li"))
          .first(),
      ).toBeVisible();
    },
  },
  {
    nombre: "Asistente",
    ruta: "/oficina/asistente",
    titulo: "Asistente",
    listo: async (page) => {
      await expect(page.locator("#chat-proyecto")).toBeEnabled();
    },
  },
  {
    nombre: "Copiloto",
    ruta: "/oficina/copiloto",
    titulo: "Copiloto",
    listo: async (page) => {
      await expect(page.getByTestId("copiloto-estado")).toBeVisible();
    },
  },
  {
    nombre: "Usuarios del estudio",
    ruta: "/oficina/usuarios",
    titulo: "Usuarios del estudio",
    listo: tablaOVacio,
  },
];

async function interceptarSidecars(page: Page): Promise<void> {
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
    ruta.fulfill({ json: { ok: true, norms: [] } }),
  );
  await page.route("**/api/enlaces/urbalex", (ruta) =>
    ruta.fulfill({ json: { ok: true, url: "https://urbalex.example/" } }),
  );
}

test("EX-24: las 26 vistas del menú se pintan sin errores de consola", async ({
  page,
}) => {
  test.setTimeout(180_000);
  await interceptarSidecars(page);
  const errores = vigilarConsola(page);

  await entrar(page);

  for (const vista of VISTAS) {
    const antes = errores.length;
    await page.goto(vista.ruta);
    await expect(
      page.getByRole("heading", { name: vista.titulo }).first(),
      `${vista.nombre}: cabecera`,
    ).toBeVisible();
    await vista.listo(page);
    expect(
      errores.slice(antes),
      `${vista.nombre}: errores de consola en ${vista.ruta}`,
    ).toEqual([]);
  }

  expect(errores, "errores acumulados al terminar el canario").toEqual([]);
});

/**
 * EX-26 · Canario del backoffice de plataforma.
 *
 * El admin de plataforma recorre sus tres pantallas sin `console.error` ni
 * `pageerror`. La vista de detalle de un estudio se cubre en `ex26.spec.ts`,
 * que es quien crea el estudio sintético.
 */
test("EX-26: el admin de plataforma recorre su backoffice sin errores", async ({
  page,
}) => {
  const errores = vigilarConsola(page);
  await entrarPlataforma(page);

  const vistas = [
    { ruta: "/plataforma", titulo: "Plataforma" },
    { ruta: "/plataforma/estudios", titulo: "Estudios" },
    { ruta: "/plataforma/usuarios", titulo: "Usuarios de estudio" },
    { ruta: "/plataforma/admins", titulo: "Admins de plataforma" },
    { ruta: "/plataforma/asistencia", titulo: "Asistencia" },
    { ruta: "/plataforma/auditoria", titulo: "Trazas de auditoría" },
    { ruta: "/plataforma/perfil", titulo: "Perfil" },
  ];

  for (const vista of vistas) {
    const antes = errores.length;
    await page.goto(vista.ruta);
    await expect(
      page.getByRole("heading", { name: vista.titulo, level: 1 }),
    ).toBeVisible();
    expect(
      errores.slice(antes),
      `${vista.ruta}: errores de consola`,
    ).toEqual([]);
  }

  expect(errores, "errores acumulados en el backoffice").toEqual([]);
});
