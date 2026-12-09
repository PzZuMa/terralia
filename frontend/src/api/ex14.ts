import client from "@/api/client";
import type {
  PaqueteObra,
  ResultadoExportacion,
  ResultadoImportacionBc3,
  ResultadoImportacionPaquete,
} from "@/types/ex14";

/** Descarga BC3 calculada en servidor; el navegador nunca arma el FIEBDC-3. */
export async function exportarProyectoBc3(proyectoId: string): Promise<Blob> {
  const { data } = await client.get<Blob>(`/proyectos/${proyectoId}/bc3`, {
    responseType: "blob",
  });
  return data;
}

/** Subida binaria cruda: solo añade partidas, nunca toca las geométricas. */
export async function importarProyectoBc3(
  proyectoId: string,
  contenido: ArrayBuffer,
): Promise<ResultadoImportacionBc3> {
  const { data } = await client.post<ResultadoImportacionBc3>(
    `/proyectos/${proyectoId}/bc3/import`,
    contenido,
    {
      headers: { "Content-Type": "application/octet-stream" },
      transformRequest: [(datos) => datos],
    },
  );
  return data;
}

export async function exportarPaquete(
  expedienteId: string,
): Promise<PaqueteObra> {
  const { data } = await client.post<{ ok: boolean; paquete: PaqueteObra }>(
    "/paquete/export",
    { expedienteId },
  );
  return data.paquete;
}

export async function importarPaquete(
  paquete: PaqueteObra,
): Promise<ResultadoImportacionPaquete> {
  const { data } = await client.post<ResultadoImportacionPaquete>(
    "/paquete/import",
    { paquete },
  );
  return data;
}

export async function exportarTodo(): Promise<ResultadoExportacion> {
  const { data } = await client.post<ResultadoExportacion>("/exportar");
  return data;
}

/** La entrada es de descarga única: el segundo GET responderá 404. */
export async function descargarExportacion(id: string): Promise<Blob> {
  const { data } = await client.get<Blob>(`/exportar/${id}`, {
    responseType: "blob",
  });
  return data;
}
