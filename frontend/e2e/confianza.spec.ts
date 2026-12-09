import { expect, test, type Page } from "@playwright/test";

import { api, confirmarBorrado, entrar, vigilarConsola } from "./soporte";

/**
 * EX-24 · Flujos reales que no cubrían los specs anteriores.
 *
 * La voz del diario se prueba con un `SpeechRecognition` falso inyectado antes
 * de cargar la página (Chromium headless no implementa Web Speech API). El
 * doble reproduce la forma estándar de los eventos; no se afirma que se haya
 * probado voz real del navegador. La degradación sin API también se comprueba.
 */

async function instalarDictadoFalso(page: Page): Promise<void> {
  await page.addInitScript(() => {
    interface EventoFalso {
      resultIndex: number;
      results: {
        length: number;
        [indice: number]: {
          [alternativa: number]: { transcript: string };
        };
      };
    }

    class FalsoReconocimiento {
      lang = "";
      continuous = false;
      interimResults = false;
      onresult: ((evento: EventoFalso) => void) | null = null;
      onend: (() => void) | null = null;
      onerror: ((evento: { error: string }) => void) | null = null;

      start(): void {
        const ventana = window as unknown as {
          __dictadoFalso?: { emitir: (texto: string) => void };
        };
        ventana.__dictadoFalso = {
          emitir: (texto: string) => {
            this.onresult?.({
              resultIndex: 0,
              results: {
                length: 1,
                0: { 0: { transcript: texto } },
              },
            });
            // En un navegador real `onend` llega cuando React ya pintó el
            // texto. Aquí esperamos a que el textarea tenga el valor para no
            // chocar con el `required` del formulario.
            const esperarPintado = () => {
              const area = document.querySelector("textarea");
              if (area instanceof HTMLTextAreaElement && area.value === texto) {
                this.onend?.();
                return;
              }
              window.setTimeout(esperarPintado, 10);
            };
            window.setTimeout(esperarPintado, 0);
          },
        };
      }

      stop(): void {
        this.onend?.();
      }
    }

    Object.defineProperty(window, "SpeechRecognition", {
      configurable: true,
      value: FalsoReconocimiento,
    });
    Object.defineProperty(window, "webkitSpeechRecognition", {
      configurable: true,
      value: FalsoReconocimiento,
    });
  });
}

async function sinWebSpeech(page: Page): Promise<void> {
  await page.addInitScript(() => {
    Object.defineProperty(window, "SpeechRecognition", {
      configurable: true,
      value: undefined,
    });
    Object.defineProperty(window, "webkitSpeechRecognition", {
      configurable: true,
      value: undefined,
    });
  });
}

async function emitirDictado(page: Page, texto: string): Promise<void> {
  await page.evaluate((frase) => {
    const ventana = window as unknown as {
      __dictadoFalso?: { emitir: (texto: string) => void };
    };
    if (!ventana.__dictadoFalso) {
      throw new Error("El dictado falso no se instaló en la página.");
    }
    ventana.__dictadoFalso.emitir(frase);
  }, texto);
}

async function crearEntrada(
  page: Page,
  texto: string,
): Promise<{ id: string; texto: string }> {
  const respuesta = await api(page, "POST", "/api/oficina/diarioobra", {
    item: {
      fecha: new Date().toISOString(),
      tipo: "nota",
      texto,
      origen: "diario",
    },
  });
  expect(respuesta.ok()).toBe(true);
  const cuerpo = (await respuesta.json()) as {
    item: { id: string; texto: string };
  };
  return cuerpo.item;
}

async function borrarEntrada(page: Page, id: string): Promise<void> {
  const respuesta = await api(
    page,
    "DELETE",
    `/api/oficina/diarioobra/${id}`,
    undefined,
    { "X-Confirmar": "SI" },
  );
  expect(respuesta.ok()).toBe(true);
}

test("EX-24: dictado simulado guarda con «y guardar» y la ✕ borra con confirmación", async ({
  page,
}) => {
  const errores = vigilarConsola(page);
  await instalarDictadoFalso(page);
  await entrar(page);

  await page.getByRole("link", { name: "Diario", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Diario de obra", level: 1 }),
  ).toBeVisible();

  const frase = "visita, cubierta al 80% y guardar";
  await page.getByRole("button", { name: "Nueva entrada" }).click();
  await page.getByRole("button", { name: "Dictar la entrada", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Escuchando");

  await emitirDictado(page, frase);

  await expect(page.getByText("✓ Guardada")).toBeVisible();
  await expect(page.getByText(frase, { exact: true })).toBeVisible();

  const entrada = page
    .locator("article")
    .filter({ hasText: "visita, cubierta al 80%" })
    .first();
  await expect(entrada.getByText("visita", { exact: true })).toBeVisible();
  await confirmarBorrado(
    page,
    "¿Borrar esta entrada del diario?",
    entrada.getByRole("button", { name: /^Borrar entrada: visita/ }),
  );
  await expect(page.getByText(frase, { exact: true })).toHaveCount(0);

  expect(errores).toEqual([]);
});

test("EX-24: diario sin Web Speech muestra la degradación visible", async ({
  page,
}) => {
  const errores = vigilarConsola(page);
  await sinWebSpeech(page);
  await entrar(page);

  await page.getByRole("link", { name: "Diario", exact: true }).click();
  await page.getByRole("button", { name: "Nueva entrada" }).click();
  await page.getByRole("button", { name: "Dictar la entrada", exact: true }).click();

  await expect(page.getByRole("status")).toContainText("no soporta dictado");
  expect(errores).toEqual([]);
});

test("EX-24: el borrado del diario exige X-Confirmar y el 428 no borra", async ({
  page,
}) => {
  const errores = vigilarConsola(page);
  await entrar(page);

  const marca = `Borrado E2E ${Date.now()}`;
  const entrada = await crearEntrada(page, marca);

  await page.goto("/oficina/diario");
  await expect(page.getByText(marca, { exact: true })).toBeVisible();

  const sinCabecera = await api(
    page,
    "DELETE",
    `/api/oficina/diarioobra/${entrada.id}`,
  );
  expect(sinCabecera.status()).toBe(428);
  expect(await sinCabecera.json()).toMatchObject({
    ok: false,
    error: "HUMAN_GATE_CONFIRMACION",
  });

  await page.reload();
  await expect(page.getByText(marca, { exact: true })).toBeVisible();

  await borrarEntrada(page, entrada.id);
  await page.reload();
  await expect(page.getByText(marca, { exact: true })).toHaveCount(0);

  expect(errores).toEqual([]);
});

test("EX-24: el HTML almacenado del diario se pinta escapado", async ({
  page,
}) => {
  const errores = vigilarConsola(page);
  await entrar(page);

  const marca = `XSS E2E ${Date.now()}`;
  const payload = `<img src=x onerror="window.__xss=true"><b>negrita</b> ${marca}`;
  const entrada = await crearEntrada(page, payload);

  await page.goto("/oficina/diario");
  await expect(page.getByText(marca, { exact: false }).first()).toBeVisible();

  const resultado = await page.evaluate(() => {
    const ventana = window as unknown as { __xss?: boolean };
    const principal = document.querySelector("main");
    return {
      xss: ventana.__xss === true,
      imgs: document.querySelectorAll('main img[src="x"]').length,
      literal: (principal?.textContent ?? "").includes("<img src=x"),
    };
  });
  expect(resultado.xss).toBe(false);
  expect(resultado.imgs).toBe(0);
  expect(resultado.literal).toBe(true);

  await page.goto("/oficina/diario");
  await borrarEntrada(page, entrada.id);
  expect(errores).toEqual([]);
});
