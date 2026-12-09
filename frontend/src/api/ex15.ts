import client from "@/api/client";

export interface ResultadoPdf {
  blob: Blob;
  nombre: string;
}

/** El servidor devuelve el nombre saneado en `Content-Disposition`. */
function nombreDeCabecera(disposicion: unknown): string {
  if (typeof disposicion !== "string") {
    return "dossier.pdf";
  }
  const coincidencia = /filename="([^"]+)"/.exec(disposicion);
  return coincidencia?.[1] ?? "dossier.pdf";
}

/** Descarga autenticada del dossier; el cliente nunca construye el HTML. */
export async function crearDossierPdf(
  proyectoId: string,
): Promise<ResultadoPdf> {
  const respuesta = await client.post<Blob>(
    "/pdf",
    { documento: "dossier", proyectoId },
    { responseType: "blob" },
  );
  return {
    blob: respuesta.data,
    nombre: nombreDeCabecera(respuesta.headers["content-disposition"]),
  };
}

/** Fallback de impresión: el mismo HTML escapado que genera el servidor. */
export async function descargarDossierHtml(proyectoId: string): Promise<string> {
  const { data } = await client.get<string>(
    `/proyectos/${proyectoId}/dossier`,
    { responseType: "text" },
  );
  return data;
}
